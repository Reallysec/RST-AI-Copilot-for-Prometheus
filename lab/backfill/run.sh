#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# Give the running lab ~9 days of synthetic history (labgen's value model, replayed
# through the real snmp/blackbox exporters), so offset 1d/7d, 7-day trends and
# predict_linear have data without waiting a week.
#
#   sh lab/backfill/run.sh            # from the repo root, lab running; ~45 min
#
# What it does:
#   1. backfill.py writes OpenMetrics history up to "now" into a scratch volume
#   2. stops lab-snmpsim/lab-acc-04/lab-prometheus, MOVES the old TSDB into the
#      volume <prometheus volume>-pre-backfill (nothing is deleted) and hands the
#      history's final counters to labgen, so live counters continue seamlessly
#   3. promtool turns the history into blocks, the lab is started again
#   4. recording rules are backfilled (twice: rules that read other recorded series
#      only see them on the second pass). ALERTS history is not backfilled.
#
# Env: BACKFILL_DAYS (9), BACKFILL_STEP (120 s). Prometheus retention must exceed
# the history (compose default LAB_RETENTION=15d).
set -eu
export MSYS_NO_PATHCONV=1  # Git Bash: keep container paths as-is
LAB=$(cd "$(dirname "$0")/.." && { pwd -W 2>/dev/null || pwd; })
PROM_IMAGE=prom/prometheus:v2.53.0

svc() { docker ps -aq --filter "label=com.docker.compose.service=$1" | head -n 1; }
SIM=$(svc lab-snmpsim); ACC4=$(svc lab-acc-04); PROM=$(svc lab-prometheus)
[ -n "$SIM" ] && [ -n "$PROM" ] || { echo "lab is not running" >&2; exit 1; }
if docker inspect "$PROM" --format '{{json .Config.Cmd}}' | grep -q 'retention.time=7d'; then
  echo "lab-prometheus keeps only 7d; recreate it with the current compose file (retention 15d) first" >&2
  exit 1
fi
vol() { docker inspect "$1" --format "{{range .Mounts}}{{if eq .Destination \"$2\"}}{{.Name}}{{end}}{{end}}"; }
NET=$(docker inspect "$PROM" --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}')
PROM_VOL=$(vol "$PROM" /prometheus); STATE_VOL=$(vol "$SIM" /state); IMAGE=$(docker inspect "$SIM" --format '{{.Config.Image}}')
RULES=$LAB/../app/backend/content/network/rule_pack
OUT=lab-backfill-scratch

docker volume rm -f "$OUT" >/dev/null
docker run --rm -v "$OUT:/out" alpine chown 1000 /out
docker run --rm --network "$NET" -v "$LAB:/lab:ro" -v "$OUT:/out" \
  -e BACKFILL_DAYS="${BACKFILL_DAYS:-9}" -e BACKFILL_STEP="${BACKFILL_STEP:-120}" \
  "$IMAGE" python /lab/backfill/backfill.py 2>&1 | grep '^backfill'
META=$(docker run --rm -v "$OUT:/out" alpine cat /out/meta.json)
START=$(echo "$META" | sed 's/.*"start": \([0-9]*\).*/\1/'); END=$(echo "$META" | sed 's/.*"end": \([0-9]*\).*/\1/')

docker stop -t 10 "$SIM" ${ACC4:+"$ACC4"} "$PROM" >/dev/null
docker run --rm -v "$PROM_VOL:/src" -v "$PROM_VOL-pre-backfill:/dst" alpine \
  sh -c 'd=/dst/$(date +%Y%m%d-%H%M%S) && mkdir -p "$d" && mv /src/* "$d"/ 2>/dev/null; echo "old TSDB moved to '"$PROM_VOL"'-pre-backfill:${d#/dst/}"'
docker run --rm -v "$STATE_VOL:/state" -v "$OUT:/out" alpine sh -c \
  'cp /state/counters.json /state/counters.json.pre-backfill 2>/dev/null; cp /out/counters.json /state/counters.json && chown 1000 /state/counters.json'
docker start "$SIM" ${ACC4:+"$ACC4"} >/dev/null
docker run --rm -u 0 --entrypoint sh -v "$OUT:/out" -v "$PROM_VOL:/prometheus" "$PROM_IMAGE" -c \
  'for f in /out/history-*.om; do promtool tsdb create-blocks-from openmetrics --quiet --max-block-duration=24h "$f" /prometheus/data || exit 1; done; chown -R 65534:65534 /prometheus'
docker start "$PROM" >/dev/null

prom() { docker run --rm -u 0 --network "$NET" --entrypoint sh -v "$OUT:/out" -v "$RULES:/rules:ro" -v "$LAB/prometheus:/lab:ro" "$PROM_IMAGE" -c "$1"; }
prom 'until wget -qO- http://lab-prometheus:9090/-/ready >/dev/null 2>&1; do sleep 2; done'
for pass in 1 2; do
  prom "rm -rf /out/rules && promtool tsdb create-blocks-from rules --start=$START --end=$END --eval-interval=60s \
        --url=http://lab-prometheus:9090 --output-dir=/out/rules /rules/network.rules.yml /lab/inventory-stub.rules.yml >/dev/null"
  docker run --rm -u 0 -v "$OUT:/out" -v "$PROM_VOL:/prometheus" alpine sh -c \
    'cp -r /out/rules/* /prometheus/data/ && chown -R 65534:65534 /prometheus'
  sleep 90  # Prometheus picks up new block directories on its 1-minute reload
done
docker volume rm "$OUT" >/dev/null
echo "backfill: history $(date -u -d "@$START" +%FT%TZ 2>/dev/null || echo "$START") .. $(date -u -d "@$END" +%FT%TZ 2>/dev/null || echo "$END")"
