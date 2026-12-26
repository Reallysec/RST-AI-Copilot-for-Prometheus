# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Synthetic history for the lab Prometheus: replay labgen's value model back in time.

Runs inside the rst-lab-snmpsim image on the lab network (see run.sh). For every
tick t from now-DAYS to now it advances labgen's counters to t, writes the
.snmprec files, scrapes them through the real lab-snmp-exporter (and probes
through lab-blackbox), stamps every sample with t and appends it to an
OpenMetrics file per day. promtool turns those into TSDB blocks.

Same metric names, labels and value model as the live lab; no scenarios are
active in the history (baseline only). Blackbox probes are taken live and
stamped with t (lab latencies are flat anyway).

Writes to OUT: history-NN.om, counters.json (labgen state at the last tick, so
the live labgen continues the same counters) and meta.json ({start, end}).
"""
import concurrent.futures as cf
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, "/lab/sim")
import labgen  # noqa: E402

DAYS = float(os.environ.get("BACKFILL_DAYS", "9"))
STEP = int(os.environ.get("BACKFILL_STEP", "120"))  # >= 2 samples per rate[5m] window
OUT = os.environ.get("BACKFILL_OUT", "/out")
SHARDS = int(os.environ.get("BACKFILL_SHARDS", "6"))  # snmpsim is single-threaded; one process per shard
WORK = "/tmp/backfill"
SNMP_EXPORTER = "http://lab-snmp-exporter:9116"
BLACKBOX = "http://lab-blackbox:9115"
TARGET_KEYS = re.compile(r'(^|,)(job|instance|device|vendor|role|site|model)="')


def fetch(url):
    t0 = time.monotonic()
    with urllib.request.urlopen(url, timeout=30) as r:
        body = r.read().decode()
    return body, time.monotonic() - t0


def lbl(d):
    return ",".join(f'{k}="{v}"' for k, v in d.items())


def samples(body, target, ts):
    """Exposition text -> OpenMetrics lines with target labels and timestamp ts."""
    head = lbl(target)
    out = []
    for line in body.split("\n"):  # not splitlines(): label values may hold a raw \r
        if not line or line[0] == "#":
            continue
        series, value = line.rsplit(" ", 1)
        name, brace, raw = series.partition("{")
        raw = raw[:-1] if brace else ""
        raw = TARGET_KEYS.sub(lambda m: m.group(1) + "exported_" + m.group(2) + '="', raw)  # like honor_labels: false
        out.append(f"{name}{{{head}{',' + raw if raw else ''}}} {value} {ts}\n")
    return out


def scrape(url, target, ts):
    try:
        body, took = fetch(url)
        up = 1
    except OSError:
        body, took, up = "", 0.0, 0
    lines = samples(body, target, ts)
    head = lbl(target)
    lines += [f"up{{{head}}} {up} {ts}\n",
              f"scrape_duration_seconds{{{head}}} {took:.6f} {ts}\n",
              f"scrape_samples_scraped{{{head}}} {len(lines)} {ts}\n"]
    return lines


def main():
    me = socket.gethostbyname(socket.gethostname())
    lab = labgen.Lab()
    names = list(lab.devs)
    shard = {n: i % SHARDS for i, n in enumerate(names)}
    for k in range(SHARDS):
        os.makedirs(f"{WORK}/{k}", exist_ok=True)

    def write(recs):
        for n, r in recs.items():
            p = f"{WORK}/{shard[n]}/{n}.snmprec"
            with open(p + ".tmp", "w", newline="\n") as f:
                f.write(labgen.render_snmprec(r))
            os.replace(p + ".tmp", p)

    end_goal = time.time()
    t = int((end_goal - DAYS * 86400) // STEP * STEP)
    start = t
    write(lab.step(t, 0.0, {}))
    procs = [subprocess.Popen([sys.executable, "/lab/sim/labgen.py", "snmpsim", f"--data-dir={WORK}/{k}",
                               f"--agent-udpv4-endpoint=0.0.0.0:{11610 + k}", f"--cache-dir={WORK}/cache-{k}",
                               "--log-level=error"])
             for k in range(SHARDS)]
    time.sleep(5)
    if any(p.poll() is not None for p in procs):
        sys.exit("backfill: snmpsim did not start (it refuses to run as root)")

    jobs = []  # (url, target labels)
    for n, d in lab.devs.items():
        tl = labgen.target_labels(d)
        q = urllib.parse.urlencode({"target": f"{me}:{11610 + shard[n]}", "auth": n, "module": ",".join(d["modules"])})
        jobs.append((f"{SNMP_EXPORTER}/snmp?{q}", {"job": "snmp", "instance": n, "device": n, **tl}))
        jobs.append((f"{BLACKBOX}/probe?module=icmp&target={n}", {"job": "blackbox-icmp", "instance": n, "device": n, **tl}))
    for tgt in ("lab-alertmanager:9093", "lab-snmp-exporter:9116"):
        jobs.append((f"{BLACKBOX}/probe?module=tcp_connect&target={tgt}", {"job": "blackbox-tcp", "instance": tgt}))
    for tgt in ("http://lab-prometheus:9090/-/healthy", "http://lab-alertmanager:9093/-/healthy"):
        jobs.append((f"{BLACKBOX}/probe?module=http_2xx&target={urllib.parse.quote(tgt, safe='')}",
                     {"job": "blackbox-http", "instance": tgt}))

    os.makedirs(OUT, exist_ok=True)
    pool = cf.ThreadPoolExecutor(max_workers=16)
    day, f, last, ticks = -1, None, t, 0
    try:
        # catch up to the wall clock, so the history ends right where the live labgen takes over
        while t + STEP <= time.time():
            t += STEP
            write(lab.step(t, t - last, {}))
            last = t
            d = int((t - start) // 86400)
            if d != day:
                if f:
                    f.write("# EOF\n")
                    f.close()
                day, f = d, open(f"{OUT}/history-{d:02d}.om", "w", newline="\n")
            for lines in pool.map(lambda j: scrape(j[0], j[1], t), jobs):
                f.writelines(lines)
            ticks += 1
            if ticks % 100 == 0:
                print(f"backfill: {ticks} ticks, at {time.strftime('%Y-%m-%d %H:%M', time.gmtime(t))}Z", flush=True)
    finally:
        if f:
            f.write("# EOF\n")
            f.close()
        for p in procs:
            p.terminate()
    with open(f"{OUT}/counters.json", "w") as c:
        json.dump(lab.c, c)
    with open(f"{OUT}/meta.json", "w") as m:
        json.dump({"start": start, "end": last, "step": STEP, "ticks": ticks}, m)
    print(f"backfill: done, {ticks} ticks {start}..{last}", flush=True)


if __name__ == "__main__":
    main()
