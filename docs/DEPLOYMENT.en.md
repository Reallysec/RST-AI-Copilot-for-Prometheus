# Deployment guide — RST AI Copilot for Prometheus

For implementers and operators. This is the **authoritative deployment guide**; backup details are in
[`BACKUP.md`](BACKUP.md), license terms in [`LICENSE`](../LICENSE) and
[`LICENSE-COMMERCIAL.md`](../LICENSE-COMMERCIAL.md). 中文：[`DEPLOYMENT.md`](DEPLOYMENT.md).

> 0.1.0 is a preview for demos and pilots.

---

## 1. Overview

- **Purpose**: an AI copilot for network operations. The devices are switches, routers and firewalls; their
  metrics are collected into Prometheus by snmp_exporter (SNMP) and blackbox_exporter (ICMP / TCP / HTTP probes).
- **Shape**: Docker only. Three containers: gateway, PostgreSQL (pgvector) and Caddy. The official image also
  holds the Enterprise modules, compiled and locked without a license.
- **No Prometheus inside**: the gateway connects to the customer's **existing Prometheus and Alertmanager**;
  Grafana is optional (used for links only).
- **Editions**: one bundle. Without activation it runs as the free open source edition, with no limit on
  users; Enterprise is activated in the UI (§10).
- **Single replica, built-in login by default**; multiple users and SSO in §13.

```
operator browser ──HTTPS(443)──▶ Caddy ──HTTP(internal)──▶ AI gateway (FastAPI)
                                 TLS                        │
                                                            ├─▶ PostgreSQL + pgvector (same compose project)
                                                            ├─▶ customer Prometheus :9090 / Alertmanager :9093
                                                            ├─▶ model endpoint (Volcengine Ark / self-hosted) :443
                                                            ├─▶ notification channels (Feishu / DingTalk / WeCom / email / webhook)
                                                            └─▶ license.reallysec.com :443 (Enterprise activated online only)
```

Containers: `rst-ai-copilot-for-prometheus-gateway`, `rst-ai-copilot-for-prometheus-postgres`, `rst-ai-copilot-for-prometheus-caddy`.

---

## 2. Requirements

| Item | Requirement |
|---|---|
| OS | x86_64 Linux: Ubuntu 20.04 / 22.04 / 24.04, RHEL / CentOS 8+, Kylin, UOS or any distribution that runs Docker 24+ |
| Runtime | Docker Engine **24+** and Docker Compose **v2** (the `docker compose` plugin), bash 4+. `deploy.sh` checks both |
| CPU / memory | 2 vCPU / 4 GB minimum (the gateway container is capped at 2 CPU / 2 GB by default, see `RST_GATEWAY_CPUS` / `RST_GATEWAY_MEM`) |
| Disk | 20 GB+ (images, PostgreSQL data, state) |
| Prometheus | 2.43 or later, reachable from the gateway host; HTTP API (`/api/v1/*`); Basic / Bearer auth and private CAs are supported |
| Alertmanager | 0.25 or later with API v2 (read alerts, create / expire silences) |
| Grafana | optional, 9 or later; only the operators' browsers need to reach it |
| Collection | snmp_exporter, blackbox_exporter (vendors are recognised by `sysObjectID`, see §8) |
| Model | `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`: Volcengine Ark, any OpenAI-compatible endpoint, local vLLM / Ollama |
| Access name | **host name or IP** (see §3); the certificate is self-signed by default |
| License | none for the open source edition; Enterprise is activated in the UI (§10) |

---

## 3. Firewall: ports and host names

**Inbound** (to the gateway host):

| Port | Protocol | Source | Purpose |
|---|---|---|---|
| 443 | TCP | operator network | `https://<host>/v2/`, the only entry point |
| 80 | TCP | operator network | HTTP → HTTPS redirect (optional) |

> Gateway port 8000 and PostgreSQL 5432 are **not published**; they live on the internal compose network.
> On a cloud VM open 443 in the **security group** as well.

**Outbound** (from the gateway host):

| Destination | Port | Purpose | Required |
|---|---|---|---|
| customer Prometheus | 9090 (or proxy port) | metric queries, PromQL validation, rule status | ✅ |
| customer Alertmanager | 9093 (or proxy port) | read alerts, create / expire silences | ✅ |
| model endpoint (e.g. `ark.cn-beijing.volces.com`) | 443 | inference and embeddings | ✅ |
| `license.reallysec.com` | 443 | activation and heartbeat (with a license; not with an offline license) | with a license |
| notification channels (`open.feishu.cn`, `oapi.dingtalk.com`, `qyapi.weixin.qq.com`, SMTP, your webhook) | 443 / 25 / 465 / 587 | deliver investigation conclusions and reports | when used |
| `github.com`, `release-assets.githubusercontent.com` | 443 | online update: daily version check, bundle download (never with `RST_UPDATE_CHECK=0`) | when used |

Grafana is not in the outbound list: the gateway only builds browser links to it and never calls its API.

**Site address**: set `CADDY_SITE_ADDRESS` to the host name or IP the operators use. A **bare IP**
(`https://192.0.2.10/v2/`) works too: a browser sends no SNI to an IP literal, so Caddy falls back to
`default_sni` (`CADDY_DEFAULT_SNI`, which defaults to the site address). `deploy.sh` writes both; when editing by
hand with several space-separated addresses in `CADDY_SITE_ADDRESS`, set `CADDY_DEFAULT_SNI` to one of them.

**Certificate**, chosen by `CADDY_TLS` in `.env` (an upgrade never overwrites it):

| `CADDY_TLS` | Effect |
|---|---|
| `internal` (default) | **self-signed** certificate from Caddy's internal CA, for IPs and host names; distribute the root certificate to operator machines (`docker exec rst-ai-copilot-for-prometheus-caddy cat /data/caddy/pki/authorities/local/root.crt`) |
| `/etc/caddy/certs/cert.pem /etc/caddy/certs/key.pem` | your own certificate: put `cert.pem` and `key.pem` into `./certs` in the install directory |
| `you@example.com` | Let's Encrypt: needs a public DNS name with 80/443 reachable from the internet |

Apply with `docker compose -f docker-compose.prod.yml up -d caddy`.

---

## 4. Get the bundle

The all-in-one bundle `RST-AI-Copilot-for-Prometheus-<version>.tar.gz` holds the image tar (gateway, Caddy,
`pgvector/pgvector:pg16`) and every deployment file (compose files, Caddyfiles, `.env.example`, `deploy.sh`, the
`deploy/` update scripts, the `scripts/` backup scripts, `docs/`). Every edition is the same bundle, shipped with a
`.sha256` file:

```bash
sha256sum -c RST-AI-Copilot-for-Prometheus-<version>.tar.gz.sha256
```

Offline hosts: download and verify on a connected machine, then copy the bundle and its `.sha256` over. The bundle
contains every image, so deployment never needs a registry.

---

## 5. Install Docker (target host)

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER          # log out and back in
docker version && docker compose version
```

On an offline host install Docker Engine 24+ and the Compose plugin from your distribution's offline packages.

---

## 6. Install

Unpack the bundle into a fixed directory (`/opt/rst-ai-copilot-for-prometheus` is recommended; upgrades unpack into the
same directory) and run `deploy.sh`:

```bash
sudo mkdir -p /opt/rst-ai-copilot-for-prometheus
sudo tar xzf RST-AI-Copilot-for-Prometheus-<version>.tar.gz -C /opt/rst-ai-copilot-for-prometheus --strip-components=1 --no-same-owner
cd /opt/rst-ai-copilot-for-prometheus && sudo bash ./deploy.sh
```

`deploy.sh` walks through (prompts are bilingual):

1. **Preflight**: Docker 24+ / Compose v2; creates `state/machine-id` and `state/server_guid` (the two halves of the
   license host fingerprint; **never regenerate them**).
2. **`docker load`** of the image tar in the bundle.
3. **Login**: 1 = built-in `/v2` login; 2 = SSO (OIDC, **requires an Enterprise license**).
4. **Model** endpoint, key and model id, and the **time zone** (default `+08:00`; the model reads "today" and
   "yesterday" against it).
5. **Data sources**, each optional (fill them later under Settings → Data sources):
   - Prometheus URL with auth "none / Basic (username + password) / Bearer token";
   - Alertmanager URL, same auth choices;
   - Grafana URL (as the browser reaches it) and the UID of its Prometheus data source (default `prometheus`).
     Grafana has no auth question: the gateway only builds links, and the operator's own Grafana session opens them.
6. **Access host name or IP** and the **`admin` password** (8+ characters, stored as
   `RST_ADMIN_PASSWORD_HASH`); with SSO, also the OIDC issuer, client id and client secret. An SSO install does
   not use that password day to day; it is how you sign in if the licence lapses.
7. Generates the internal secrets (gateway shared secret, admin token, PostgreSQL password), asks for confirmation
   and writes `.env` (mode 600).
8. `docker compose -f docker-compose.prod.yml up -d`, waits for every service to be healthy and prints the URL and
   next steps.

Re-running `deploy.sh` and choosing "keep the existing .env" only loads new images and recreates the containers.
Choosing to replace it backs the old file up as `.env.<timestamp>.bak` and keeps the PostgreSQL password (the data
volume was initialised with it).

**Manual path**: `cp .env.example .env`, fill in the required keys (§18), then
`docker load < RST-AI-Copilot-for-Prometheus-images-<version>.tar` and `docker compose -f docker-compose.prod.yml up -d`.

**Your own PostgreSQL**: PostgreSQL 16 with the pgvector extension. Point `RST_DB_URL` in `.env` at it and start only
the gateway and Caddy: `docker compose -f docker-compose.prod.yml up -d --no-deps gateway caddy`. The gateway creates
its tables on start; migrations only touch this product's own tables. When `deploy.sh` replaces `.env`, it keeps
`RST_DB_URL`, `RST_DB_USER` and `RST_DB_NAME`.

---

## 7. Smoke test

```bash
curl -k https://copilot.corp.local/healthz     # → {"status":"ok"}
curl -k https://copilot.corp.local/readyz      # check db / prometheus
```

- `/healthz`: the process is alive.
- `/readyz` needs the database and Prometheus. `prometheus_configured: false` means the data sources are not set yet,
  which is expected until you fill them in on the Settings page.
- After signing in, press "Test" for each data source under Settings → Data sources; Prometheus and Alertmanager
  answer with their versions.

---

## 8. Preparing the data sources

**Prometheus**

- The gateway uses the read-only HTTP API: `/api/v1/query`, `query_range`, `series`, `labels`, `metadata`,
  `targets`, `rules`, `status/*`. If a reverse proxy authenticates in front of Prometheus, give the gateway a
  read-only account (Basic or Bearer).
- Private CA: put the CA into `./certs` and set `RST_PROMETHEUS_CA_CERT=/certs/ca.pem`; do not turn verification off.
- **Label conventions** (the network content pack relies on them): snmp scrape jobs have a `job` starting with
  `snmp`; the blackbox probe and the snmp scrape of the same device share one `instance`; `site` / `role` / `vendor`
  target labels are optional and are carried into recording rules and alerts when present.
- **Vendor recognition**: by the enterprise-number prefix of `sysObjectID`. Huawei, H3C, Cisco, Ruijie, Juniper,
  Fortinet, Sangfor and others use their private MIBs; anything unrecognised falls back to IF-MIB, ENTITY-MIB,
  ENTITY-SENSOR-MIB and HOST-RESOURCES-MIB.
- **Device-inventory metrics (required)**: the network rule pack depends on three `rst_*` metrics exported from the
  device inventory (interface alert policy, firewall session capacity, HA flag), served by the Copilot at
  `/metrics/inventory`. The customer's Prometheus is usually not part of this product's compose, so add a scrape job
  to its `prometheus.yml` (use the Copilot's address; add `authorization` when `RST_METRICS_TOKEN` is set):

  ```yaml
  - job_name: rst-inventory
    honor_labels: true
    metrics_path: /metrics/inventory
    scrape_interval: 60s
    scheme: https
    # authorization:
    #   credentials: <RST_METRICS_TOKEN>
    static_configs:
      - targets: ["copilot.example.com:443"]
  ```

  Without it, interface-down alerts fall back to the default policy (non-empty `ifAlias` only), firewalls never
  report "near session capacity" and HA alerts stay silent. The Prometheus in the dev stack (`deploy/dev/prometheus`)
  already carries this job.
- **Alert-rule write-back** (optional): rules the Copilot generates are written, after approval, into its own rule
  file; Prometheus has to load that directory and run with `--web.enable-lifecycle` for hot reloads.

  To write rules back to Prometheus:

  1. Set `RST_PROM_RULES_DIR=/app/prom-rules` in `.env` and run `docker compose -f docker-compose.prod.yml up -d`
     (`docker-compose.sso.yml` for SSO). In the container that directory is `prom-rules/` from the install directory.
     On start the gateway gives it to its own uid 10001; the files are readable for other users.
  2. Let Prometheus read the directory and start it with `--web.enable-lifecycle`. If Prometheus runs in a container,
     mount `/opt/rst-ai-copilot-for-prometheus/prom-rules:/etc/prometheus/rst-rules:ro` into it and add to `prometheus.yml`:

     ```yaml
     rule_files:
       - /etc/prometheus/rst-rules/*.yml
     ```

     If Prometheus is installed directly on the same host, use
     `/opt/rst-ai-copilot-for-prometheus/prom-rules/*.yml` in `rule_files`.
  3. If Prometheus runs on another host, both must see the same directory (NFS, for example, writable for uid 10001 on
     the gateway's side). A periodic copy does not work: the gateway has Prometheus reload right
     after writing.

  With the older setting `/app/state/prom-rules` the files stayed in the gateway's volume, where Prometheus can't read
  them. Change it as above, recreate the container, then bring the existing files along:
  `docker exec rst-ai-copilot-for-prometheus-gateway cp -a /app/state/prom-rules/. /app/prom-rules/`.

**snmp_exporter configuration**

The network content pack's metric names and labels follow `deploy/snmp_exporter/snmp.yml`, generated by the
official generator from public MIBs, with module names matching `vendors.yaml`. Use it as-is for the customer's
snmp_exporter (keep community strings / SNMPv3 in a separate `auths.yml`) and pick modules per device type;
regenerate on site when adding vendor MIBs. Sangfor AF has no public MIB: `sangfor.snmp.yml` is an unverified
placeholder until the MIB is exported from the AF UI (System Settings → Download MIB) and the config regenerated.
Steps: `deploy/snmp_exporter/README.md`.

**Alertmanager**

- The gateway reads `/api/v2/alerts` and `/api/v2/status` and reads / writes `/api/v2/silences` (every silence is
  audited).
- **Alert routing stays where it is**: grouping, inhibition and paging remain in Alertmanager's own `route` /
  `receivers`. The Copilot's notification module only delivers AI output (§12) and never re-sends alerts.

**Grafana** (optional): `GRAFANA_URL` is the address the browser opens, `GRAFANA_DATASOURCE_UID` the UID of the
Prometheus data source in that Grafana. Alerts and query results then get "Open in Grafana" links.

---

## 9. (Removed)

The former network-lab demo needed the repository's `lab/` directory, which is not in the delivery bundle, so it could not be used on customer hosts. The number is kept because later sections are referenced by number in scripts, the UI and earlier release notes.

---

## 10. Activate a license (bound to this host)

**The open source edition needs no activation.** For Enterprise or a trial:

Sign in as **admin** at `https://<host>/v2/` → **License** in the sidebar (`/v2/license`). Only admins can activate.

**Online** (default, needs outbound `license.reallysec.com:443`):

1. Paste the license key on the "Online" tab.
2. Read the Commercial License Agreement and tick the box to accept it.
3. Click **Activate**; the status turns "valid" and the license binds to this host's fingerprint.

**Offline** (Enterprise, for hosts without internet access):

1. On the "Offline" tab copy the **host fingerprint**.
2. Give it to the vendor and receive an offline license file (`.lic`) bound to that fingerprint.
3. Upload the file, accept the Commercial License Agreement and **Activate**; it is verified locally.

> ⚠️ **Never regenerate `state/machine-id` / `state/server_guid`**: new files mean new hardware and a new activation.

---

## 11. Access and passwords

```
https://copilot.corp.local/v2/
```

Sign in as `admin` with **the password set during deployment**. Without `RST_ADMIN_PASSWORD_HASH` in `.env` the
gateway refuses every login that comes through the browser (Caddy) and warns on every start.

**Forgotten / changed admin password** (single-account install), in the install directory:

```bash
docker exec rst-ai-copilot-for-prometheus-gateway python -m backend.session_auth '<new password>'
# put the output into RST_ADMIN_PASSWORD_HASH= in .env, writing every $ as $$
docker compose -f docker-compose.prod.yml up -d gateway
```

Changing it signs out every open session. With multiple accounts, admins reset others' passwords on the Users page.

---

## 12. Reports and notifications

- **Reports** (`/v2/reports`): daily and weekly network operations reports covering the alert overview, top-utilised
  links, errors and discards, device availability, capacity risk and summaries of AI investigations. Generate on
  demand or on a schedule; the history is kept in PostgreSQL and can be exported.
  Scheduled reports need an Enterprise license (`scheduled_reports`).
  Capacity risk: without capacity forecast (`capacity_forecast`) in the license it lists the current utilization
  ranking only; with it, it fits the trend over
  the report period (daily 1 day, weekly 7 days, monthly 30 days) and extrapolates it, and objects with less history
  than the fit window read "insufficient data" instead of a forecast.
- A notification target has two independent switches, "Subscribe to AI findings" (investigation conclusions) and
  "Receive alert escalations" (alert clusters escalated from triage).
- **Notifications** (`/v2/notify`): Feishu, DingTalk, WeCom, email and webhook. **Only AI output is delivered**:
  investigation conclusions and daily / weekly reports. This is not alert routing and does not forward Alertmanager
  alerts; paging stays with Alertmanager, so nobody receives the same alert twice. Deliveries go through an outbox in
  PostgreSQL with backoff retries; after the last attempt they are dead-lettered and can be re-queued from the page
  once the channel is fixed.
- Webhook URLs, signing secrets and the SMTP password are stored encrypted (key in `.rst_secret_key` on the
  `gateway_state` volume) and never shown back in the UI.

---

## 13. Multiple users and SSO

Neither edition limits the number of users. SSO is an Enterprise feature.

Pick one of two paths depending on whether the customer has an IdP; **never both**.

### 13.1 Accounts managed by the gateway

Accounts live in the same PostgreSQL, no extra setup. On first start `RST_ADMIN_USERNAME` /
`RST_ADMIN_PASSWORD_HASH` become the first administrator. Admins then add, re-role and disable accounts on the Users
page, **effective immediately**.

### 13.2 SSO (Enterprise)

**Requires an Enterprise license** (`sso_oidc`). Choose login option 2 in `deploy.sh`; it uses
`docker-compose.sso.yml` (Caddy → oauth2-proxy → gateway). On an install that already runs the built-in login, do not
just start the other compose file: switch as described in §13.5. Register an OIDC client at the IdP with redirect URI
`https://<host>/oauth2/callback` and set `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`,
`OAUTH2_PROXY_REDIRECT_URL`, `OAUTH2_PROXY_COOKIE_SECRET` (`openssl rand -base64 32 | tr '+/' '-_'`), `OAUTH2_PROXY_COOKIE_SECURE=true`,
`OAUTH2_PROXY_REVERSE_PROXY=true` and `OAUTH2_PROXY_SKIP_OIDC_DISCOVERY=false` (`deploy.sh` writes all of them).
Signing out clears oauth2-proxy's cookie and then ends the IdP session; otherwise the next visit logs straight back
in. For that, set `OIDC_LOGOUT_URL` (the IdP's end-session URL; not needed for Keycloak) and add the IdP's host
(`host:port` when it has a port) to `OAUTH2_PROXY_WHITELIST_DOMAINS`, comma-separated after the site address.
`deploy.sh` reads both from the IdP's discovery document.
The SSO stack bundles the same `pgvector/pgvector:pg16` with the same `RST_DB_URL`.

**If the licence lapses**, SSO turns off and the gateway falls back to password login: after the IdP login the
gateway's own sign-in page appears. Sign in as `admin` with the password set during deployment, activate a new
licence, and SSO comes back. SSO installs from before 0.2.8 never set that password: add `RST_ADMIN_PASSWORD_HASH`
to `.env` (see §11 for how to generate it; double every `$`), then `docker compose -f docker-compose.sso.yml up -d`.
On start the gateway moves an `admin` account still on the factory password to it.

The `--profile bundled-idp` services (Keycloak + OpenLDAP) are **a demo / test fixture only**: they listen on
`127.0.0.1` and refuse to start without `KEYCLOAK_ADMIN_PASSWORD`. Do not use them in production.

### 13.3 Roles

| Role | Can do |
|---|---|
| `admin` | everything, including users, license and AI settings |
| `operator` | everything except users, license and AI settings: queries, investigations, deploying alert rules (single approval), silences, settings |
| `viewer` | read-only; every write request except signing in / out and changing one's own password returns 403 |

Under SSO roles come from IdP groups:

```bash
RST_RBAC_ADMIN_GROUPS=netops-admins
RST_RBAC_OPERATOR_GROUPS=netops-l1,netops-l2
RST_RBAC_VIEWER_GROUPS=auditors
```

A user in several groups gets the highest role. A user in none of them is read-only when
`RST_RBAC_DEFAULT_ROLE=viewer` is set, which `deploy.sh` does on new installs. Without it that user may write but not
administer: this is how 0.2.8 and earlier behave, and an upgrade does not change it. We recommend adding the setting to
existing installs as well (apply with `docker compose up -d`).

### 13.4 Audit

When the database is available, audit is **on by default**: every write (rule deployment, creating / expiring silences,
settings, user and license changes, and so on) and every model call is recorded in PostgreSQL and shown on the Audit
log page. To turn it off, set `RST_AUDIT_ENABLED=false` in `.env` (`0` / `no` also work) and recreate the gateway
container with `docker compose up -d`. Without a database nothing is recorded.

**License agreement**: the open source edition asks nobody to accept anything. Activating a license requires the
administrator to accept the Commercial License Agreement; who accepted, when and which version is kept in
`license_acceptances.jsonl` on the `gateway_state` volume and audited as `license_terms_accept`. Administrators can export
all records, including EULA acceptances from 0.2.x, from `GET /api/admin/license/acceptances`.

### 13.5 Switching between the built-in login and SSO

The two stacks have separate volumes: `docker-compose.prod.yml` uses `pg_data`, `gateway_state` and `caddy_data`,
`docker-compose.sso.yml` uses `sso_pg_data`, `sso_gateway_state` and `sso_caddy_data` (all prefixed with the directory
name). Starting the other compose file directly gives you an empty, unactivated gateway. Switch with `deploy.sh`:

1. `bash scripts/backup.sh`.
2. `sudo ./deploy.sh` and choose the other login type. To move to SSO, let it replace `.env` (you enter the OIDC
   settings; the old file is saved and the database password kept). To move back to the built-in login you can keep
   `.env`, provided it has `RST_ADMIN_PASSWORD_HASH`.
3. Confirm "Stop the services and copy the data". The script checks the new configuration, stops the services, copies
   the database, the gateway state (license activation and encryption key included) and the Caddy certificates into the
   other stack's **empty** volumes, compares every file, and starts. The fingerprint stays the same, so there is no new
   activation. If the copy fails, the unfinished volumes are removed and the previous services started again.

With your own PostgreSQL both stacks use it: the database is not copied, the gateway state still is.

If the script is killed or the host restarts during the copy, the previous services stay stopped. Run `deploy.sh` again:
choose the other login type and it starts the previous services, then prints how to remove the unfinished volumes;
choose the previous login type and it starts as before.

The original volumes are kept, and later changes are not written back to them. Once everything works, remove them with
the command the script prints at the end.

**If the target's volumes already hold data** (used before, or you are switching back), the script never overwrites it
and stops by default:

- To take the current data along: back up, run the `docker volume rm` it prints, and run `deploy.sh` again.
- To go straight back after a switch that didn't work out: choose the previous login type and answer `y` to "Start with
  that older data". Anything written since the switch is left behind
  (except in your own PostgreSQL, which both stacks share).
- If you once started the other compose file directly and found an empty gateway, the original data is still in the
  other set of volumes; get it back the same way.

---

## 14. Upgrade / roll back

**Bundle upgrade** (works offline): unpack the new bundle into **the same install directory** and re-run
`deploy.sh`, choosing "keep the existing .env". It loads the new images and moves `GATEWAY_IMAGE_TAG` to the new
version. Image archives of older versions left in the directory are not loaded. If the bundle is older than the
installed version, `deploy.sh` keeps the installed one unless you answer `y` to a downgrade (the database already has
the newer schema, which an older version may not read). `.env`, `state/` and the volumes stay; the fingerprint does not change and no re-activation is needed. The
gateway migrates the database schema on start.
To read what changes first, run `bash ./deploy.sh --notes` in the unpacked bundle: it lists every version from the
installed one to the new one, with everything under "Before you upgrade" at the top, and changes nothing.
`deploy.sh` shows it too.

**Update history**: Settings → Online update keeps the last three updates (online, offline bundle or command line)
with their time, result and changes; a failed one states why and which version runs afterwards. The host script writes
the records to `.updater/public/history/`, which the gateway sees read-only. When it may not write there, the gateway
notes only the version change, without an operator.

**Upgrading from 0.1.x to 0.2.0 (once, by hand)**: from 0.2.0 the bundle, its top directory, the images and the
containers are named `RST-AI-Copilot-for-Prometheus-*` / `rst-ai-copilot-for-prometheus-*`. A 0.1.x gateway looks for
the old file name, so **online update cannot reach 0.2.0**. Upgrade by hand once; online updates work again after that:

- Connected host: `curl -fsSL https://github.com/Reallysec/RST-AI-Copilot-for-Prometheus/releases/latest/download/install.sh | sudo bash`.
  It finds `.env` in the old directory `/opt/rst-prometheus-ai-copilot` and upgrades there.
- Offline host: unpack the 0.2.0 bundle into **the existing install directory** (default `/opt/rst-prometheus-ai-copilot`)
  and re-run `deploy.sh`, choosing "keep the existing .env".

**Do not move the install directory**: its name is the compose project name, which names the data volumes, and
`state/server_guid` lives in it. A new directory starts with empty volumes: the data seems lost, the fingerprint
changes and the license must be activated again. Only new installs use `/opt/rst-ai-copilot-for-prometheus`. The
containers are recreated under the new names (same volumes); the backup and restore scripts find either name.

**Online update**, in two steps (signed, health-gated):

1. **Gateway**: the heartbeat announces a new version → start the download on the License / update page. Signature
   and per-artifact sha256 are checked, fail-closed, into `./release/staging`.
2. **Host**:
   ```bash
   bash deploy/rst-update.sh           # release notes, then ask (--yes: don't) → load the staged image → switch GATEWAY_IMAGE_TAG → health probe
   bash deploy/rst-update.sh --rollback # back to the previous version
   ```
   Success needs a container that starts and is healthy three times in a row, otherwise it **rolls back
   automatically**. If the host lost power or the script was killed halfway, `--rollback` returns to the version from
   before the update; it always goes back one version, bundle upgrades included. The compose files
   and Caddyfiles from the bundle replace the installed ones (old files kept as `*.bak` and restored on rollback);
   `.env` and `./certs` are left alone.

Back up first (§15), PostgreSQL in particular: migrations are one-way, and rolling back the image does not roll back
the schema.

**Content packs**: when the daily update check finds a newer signed content pack, it is verified and activated by
default. To decide yourself, set `RST_CONTENT_AUTO_APPLY=0` in `.env`: new packs are only stored, and an administrator
activates one with `POST /api/admin/content/rollback/<version>` (which also returns to an earlier pack);
`GET /api/admin/content/status` lists the stored versions.

**No update checks at all**: set `RST_UPDATE_CHECK=0` in `.env` and the gateway never contacts the update sources
(neither releases nor content packs); the settings page disables "Check now". Upgrade with a new bundle instead.

---

## 15. Backup

Back up:

- `.env` and `./state/` (machine-id + server_guid, the two halves of the fingerprint), and `./prom-rules/` if you use
  rule write-back
- the `gateway_state` volume (settings, model configuration, activation record, encryption key)
- the `pg_data` volume (PostgreSQL: accounts, audit, report history, notification deliveries, knowledge-base vectors)
- the `caddy_data` volume (internal CA root; losing it means browsers must trust a new one)

`scripts/backup.sh` takes all of them (run it in the install directory); `scripts/restore.sh` restores. See
[`BACKUP.md`](BACKUP.md).

---

## 16. Troubleshooting

| Symptom | Check |
|---|---|
| `/v2/` does not open | `docker compose -f docker-compose.prod.yml logs caddy gateway`; inbound 443; `CADDY_SITE_ADDRESS` is the name or IP actually used |
| Browser certificate warning | self-signed by default (§3): trust the Caddy root or use your own certificate |
| Remote login refused | `.env` lacks `RST_ADMIN_PASSWORD_HASH`; see §11 |
| TLS handshake fails on a bare IP | caddy must receive `CADDY_DEFAULT_SNI`; `docker restart rst-ai-copilot-for-prometheus-caddy` |
| `/readyz` 503 with `db: unreachable` | `docker compose -f docker-compose.prod.yml ps postgres`; the password in `RST_DB_URL` must equal `RST_DB_PASSWORD` |
| `/readyz` 503, `prometheus` not `ok` | can the gateway reach Prometheus (`docker exec rst-ai-copilot-for-prometheus-gateway curl -s $PROMETHEUS_URL/-/ready`); auth and CA |
| Query errors / empty results | test the data sources on the Settings page; failed PromQL validation shows Prometheus' own error; model key / endpoint |
| Alerts page empty | Alertmanager URL and auth; does Alertmanager itself have active alerts |
| Notifications not delivered | the error in the delivery list on the Notifications page; outbound access to the channel; re-queue once fixed |
| "cannot reach the license server" | outbound `license.reallysec.com:443`; offline hosts use offline activation (§10) |
| Problems after an update | `bash deploy/rst-update.sh --rollback` |
| License suddenly invalid | was `state/machine-id` or `state/server_guid` regenerated? |

---

## 17. Uninstall

In the install directory (default `/opt/rst-ai-copilot-for-prometheus`). Back up first (§15) unless you are sure.

```bash
cd /opt/rst-ai-copilot-for-prometheus
# SSO installs use docker-compose.sso.yml instead

# A. remove the containers, keep the volumes (re-running bash ./deploy.sh here restores everything)
docker compose -f docker-compose.prod.yml down

# B. remove the volumes too: gateway state, database and Caddy certificates are gone for good
docker compose -f docker-compose.prod.yml down -v

# remove the images (use the versions `docker image ls` shows)
docker image rm rst-ai-copilot-for-prometheus-gateway:<version> caddy:2 pgvector/pgvector:pg16

# remove the install directory (including .env and state/)
cd / && sudo rm -rf /opt/rst-ai-copilot-for-prometheus
```

- **The customer's Prometheus / Alertmanager are untouched**: remove rule files and silences the Copilot wrote
  yourself if you no longer want them.
- **License**: uninstalling does not notify the license server; the host's fingerprint still counts as a used node.
  To move hosts, restore `state/` (§15) so the fingerprint stays the same, or ask the vendor to release the old node.

---

## 18. Appendix: key `.env` entries

```bash
# —— Model (optional; unset = keyword fallback, can also be set in Settings) ——
LLM_API_KEY=<key>
LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3   # required when a model is configured; no built-in default
LLM_MODEL=<model or endpoint id>
RST_TIMEZONE=+08:00

# —— Data sources (may stay empty; fill them in under Settings → Data sources) ——
PROMETHEUS_URL=http://prometheus.corp.local:9090
# PROMETHEUS_USER= / PROMETHEUS_PASSWORD=     or  PROMETHEUS_BEARER_TOKEN=
# RST_PROMETHEUS_CA_CERT=/certs/ca.pem        # private CA
ALERTMANAGER_URL=http://alertmanager.corp.local:9093
# ALERTMANAGER_USER= / ALERTMANAGER_PASSWORD= or  ALERTMANAGER_BEARER_TOKEN=
GRAFANA_URL=https://grafana.corp.local       # as the browser reaches it; links only
GRAFANA_DATASOURCE_UID=prometheus

# —— PostgreSQL (bundled pgvector/pgvector:pg16; same password in both) ——
RST_DB_PASSWORD=<openssl rand -hex 32>
RST_DB_URL=postgresql://rst:<same>@postgres:5432/rst

# —— Gateway auth (required, 32+ random characters each) ——
RST_GATEWAY_SHARED_SECRET=<openssl rand -hex 32>
RST_ADMIN_TOKEN=<openssl rand -hex 32>
RST_ADMIN_PASSWORD_HASH=<docker exec rst-ai-copilot-for-prometheus-gateway python -m backend.session_auth 'PWD', every $ as $$>

# —— Caddy (required) ——
CADDY_SITE_ADDRESS=copilot.corp.local   # host name or IP
# CADDY_DEFAULT_SNI=                    # one of the addresses when several are listed (needed for bare IPs)

# —— Optional ——
# RST_AUDIT_ENABLED=false               # audit is on by default (with a database); false turns it off, see 13.4
# RST_DISCOVERY_INTERVAL_SECONDS=3600   # device auto-discovery interval, default hourly, minimum 300, 0 = no schedule (manual button still works)
# RST_MASKING_MODE=cloud                # masking level; defaults from the license; can be off with a local model
# RST_CONTENT_PUBLIC_KEY_PATH=/certs/content_public.pem
# RST_CONTENT_AUTO_APPLY=0              # store new content packs without activating them, see 14
```

> `deploy.sh` generates the secrets, the password hash and the fingerprint files; the list above is the minimum for a
> manual install.
