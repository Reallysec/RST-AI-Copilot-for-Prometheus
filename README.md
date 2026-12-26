<p align="center">
  <img src="app/frontend/public/product-mark.svg" width="96" height="96" alt="RST AI Copilot for Prometheus">
</p>

<h1 align="center">RST AI Copilot for Prometheus</h1>

<p align="center">
  <b>Run your network monitoring in plain language.</b><br>
  A self-hosted AI copilot for network operations that sits next to your existing Prometheus®, Alertmanager and Grafana:<br>
  metric queries, alert triage and root-cause investigation, alert-rule generation, and daily / weekly reports<br>
  for switches, routers and firewalls. Open source, read-only queries, offline deployment, every model call audited.
</p>

<p align="center">
  <b>English</b> · <a href="README.zh-CN.md">简体中文</a> · <a href="https://reallysec.com/en/docs/prometheus-ai-copilot">Docs</a> · <a href="https://github.com/Reallysec/RST-AI-Copilot-for-Prometheus/releases">Download</a> · <a href="docs/RELEASE-NOTES.md">Release notes</a>
</p>

<p align="center">
  <img src=".github/assets/chat-result.en.png" alt="Smart query: question, generated PromQL and chart" width="92%">
</p>

## Why RST AI Copilot for Prometheus

- **Uses the monitoring you already run.** One Docker gateway next to your Prometheus, Alertmanager and Grafana.
  snmp_exporter and blackbox_exporter keep collecting device metrics as before; the Copilot installs no agents
  and keeps no second copy of your time series.
- **Knows network devices.** Ships a metric dictionary and an alert-rule pack for IF-MIB, HOST-RESOURCES-MIB,
  ENTITY-SENSOR-MIB and the private MIBs of Huawei, H3C, Cisco, Ruijie, Juniper, Fortinet, Sangfor and more.
  Vendors are recognised by `sysObjectID`; anything unrecognised falls back to the standard MIBs.
- **Read-only queries, controlled writes.** Every generated PromQL expression is validated against your real
  Prometheus before it runs. The Copilot only writes its own rule files and Alertmanager silences; rule
  deployment needs an approval and can be rolled back.
- **Data stays in your network.** IP addresses, host names and user names in metric labels are masked before
  anything reaches the model. Use Volcengine Ark, any OpenAI-compatible endpoint, or a local vLLM / Ollama to
  run fully offline.
- **Every step is traceable.** Every login, query, model call and settings change is an audit event in PostgreSQL.

## Quick start

You need a Linux host (Docker Engine 24+, Compose v2) that can reach your Prometheus and Alertmanager
(Grafana is optional) and a host name or IP for the operators. An OpenAI-compatible model endpoint is
recommended; without one, queries fall back to keyword generation and are marked low-confidence
([full requirements](https://reallysec.com/en/docs/prometheus-ai-copilot/install/requirements)).

Install with one command:

```bash
curl -fsSL https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/releases/latest/download/install.sh | sudo bash
```

The script downloads the latest bundle, verifies it, unpacks it and runs `deploy.sh`. No account, registration or
activation is needed. Or download the bundle from
[Releases](https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/releases) yourself:

```bash
sha256sum -c RST-AI-Copilot-for-Prometheus-<version>.tar.gz.sha256
tar xzf RST-AI-Copilot-for-Prometheus-<version>.tar.gz
cd RST-AI-Copilot-for-Prometheus-<version> && bash ./deploy.sh
```

`deploy.sh` loads the images, generates secrets and the host fingerprint, asks for the model endpoint and the
Prometheus / Alertmanager / Grafana addresses and credentials, lets you set the admin password, and starts the
gateway and the bundled PostgreSQL (pgvector) behind Caddy TLS. After about two minutes open
`https://<host or IP>/v2/` and sign in as `admin`. You can leave the data sources blank and fill them in later
under Settings → Data sources, which tests the connection before saving.

Upgrade, rollback, backup, SSO and every `.env` key: [installation docs](https://reallysec.com/en/docs/prometheus-ai-copilot/install/deploy).

To build the image from this source instead of installing the official bundle:

```bash
docker build --build-arg BACKEND_STAGE=backend-plain -t rst-copilot .
```

## Features

Everything here is open source, with no limit on users, devices, queries, alerts or model calls, except the points
marked *Enterprise*. You bring your own model.

- **Natural-language queries**: questions become PromQL, validated on Prometheus before running and repaired
  automatically when validation fails; multi-turn follow-ups; results as time-series charts and tables.
- **Metric dictionary and knowledge base**: descriptions for standard and vendor MIB metrics; a runbook
  knowledge base (pgvector retrieval) that investigations cite.
- **Live alerts and silences**: alerts read from Alertmanager with Grafana links; create and expire silences,
  all audited.
- **Alert triage and root-cause investigation**: batch triage grouped by device and interface, noise
  reduction, and an investigation that gathers evidence once and ends with a conclusion and actions.
  *Enterprise*: autonomous investigation over several rounds, and incident reports.
- **Alert rules**: write a rule by hand or have the AI draft it, then approve → write the Copilot's own rule file →
  Prometheus hot reload → roll back.
- **Network operations**: device inventory (with interface `ifAlias`), network posture, monitoring-coverage
  baseline, Prometheus / Alertmanager self-check. *Enterprise*: capacity forecasting.
- **Reports**: daily and weekly network operations reports covering alerts, top-utilised links, errors and
  discards, device availability, current utilisation and AI investigation summaries; history and export.
  *Enterprise*: schedules and capacity forecasts in reports.
- **Notifications**: Feishu, DingTalk, WeCom, email and webhook. **Only AI output is delivered**
  (investigation conclusions, daily / weekly reports). Alert routing is not replaced: grouping, inhibition
  and paging stay with your Alertmanager, so nobody gets the same alert twice.
- **Privacy and audit**: three label-masking levels (cloud / private / local model), audit events.
  *Enterprise*: audit forwarding.
- **Sign-in and roles**: local accounts with three roles (`admin` / `operator` / `viewer`). *Enterprise*: OIDC
  single sign-on (Okta, Microsoft Entra ID, Google Workspace, Keycloak, which can federate LDAP / AD).

<table>
  <tr>
    <td width="50%"><img src=".github/assets/alerts.en.png" alt="Live alerts"></td>
    <td width="50%"><img src=".github/assets/posture.en.png" alt="Network posture"></td>
  </tr>
</table>

## Enterprise edition

For teams that want the AI to do more of the legwork, or that have to fit into an organisation:

| | Open source | Enterprise |
|---|:---:|:---:|
| Everything under [Features](#features) not marked *Enterprise* | ✅ | ✅ |
| **Autonomous investigation**: the AI gathers evidence over several rounds | — | ✅ |
| **Incident reports**, **scheduled reports**, **capacity forecasts** | — | ✅ |
| **Single sign-on** (OIDC), **audit forwarding** to a SIEM, **failover** between models | — | ✅ |
| **Offline license activation** | — | ✅ |
| License | AGPL-3.0 | Commercial, no AGPL obligations |

The official bundle already contains the Enterprise modules, compiled and locked. An administrator unlocks them on the
**License** page: no reinstall, no data migration.

**$4,800 per installation (one node) per year**, with no user limit. For more nodes,
[contact sales](https://reallysec.com/en/contact).
[Buy online](https://reallysec.com/en/products/prometheus-ai-copilot) ·
[Start a 14-day trial](https://reallysec.com/en/products/prometheus-ai-copilot/trial) ·
[Compare the editions](EDITIONS.md)

**Our commitment:** we will never move a feature that is open source into Enterprise, and we will never cap users,
devices, queries, alerts or model calls in the open source edition. [Full text](EDITIONS.md#open-source-commitment)

<table>
  <tr>
    <td width="50%"><img src=".github/assets/alerts-investigate.en.png" alt="Alert investigation"></td>
    <td width="50%"><img src=".github/assets/rules-result.en.png" alt="Generated alert rule"></td>
  </tr>
</table>

<p align="center">
  <img src=".github/assets/triage.en.png" alt="Batch triage" width="92%">
</p>

## Architecture and data boundary

<p align="center">
  <img src=".github/assets/arch.en.svg" alt="Architecture" width="92%">
</p>

- Inbound: only 443 from the operators' browsers. Outbound: the model endpoint, your Prometheus / Alertmanager,
  the notification channels you configure, and a daily check for new releases on GitHub (`RST_UPDATE_CHECK=0` turns
  it off). Only an online-activated Enterprise license contacts `license.reallysec.com`.
  Grafana is only used to build links for the browser; the gateway never calls its API.
- Labels are masked according to the masking level before they reach the model; the local-model level sends
  nothing out.

## Supported versions

| Component | Support |
|---|---|
| Prometheus | 2.43 or later (lab-verified on 2.53) |
| Alertmanager | 0.25 or later (lab-verified on 0.27 / 0.28) |
| Grafana | 9 or later, optional (links only) |
| Collection | snmp_exporter, blackbox_exporter |
| Model endpoint | Volcengine Ark, any OpenAI-compatible API, local vLLM / Ollama |
| Host | Linux, Docker Engine 24+ and Docker Compose v2 |

## Documentation

- [Product documentation](https://reallysec.com/en/docs/prometheus-ai-copilot) on reallysec.com: quick start, installation, user guide, FAQ
- [Deployment guide](docs/DEPLOYMENT.en.md) ([中文](docs/DEPLOYMENT.md)), also shipped in every bundle
- [Backup and restore](docs/BACKUP.md)
- [Release notes](docs/RELEASE-NOTES.md)
- [Third-party notices](THIRD-PARTY-NOTICES.md)

## Support

- **New versions and security fixes**: choose Watch › Custom on this repository and tick Releases and Security alerts.
- **Questions and bugs**: open an [issue](https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/issues).
- **Security vulnerabilities**: do not open a public issue; follow the [security policy](https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/security/policy).
- **Contributing**: see the [contributing guide](https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/blob/main/CONTRIBUTING.md).

## License

The code in this repository is licensed under the [GNU AGPL-3.0](LICENSE) (AGPL-3.0-only). The Enterprise modules in the
official bundle are not open source; they are covered by the [commercial license](LICENSE-COMMERCIAL.md), which also lets
paying customers use the core without the AGPL's obligations. "RST", "Reallysec", "斯普朗克" and the product logos are
[trademarks](https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/blob/main/TRADEMARKS.md).

## Trademarks

Prometheus® is a registered trademark of The Linux Foundation in the United States and/or other countries.
RST AI Copilot for Prometheus is an independent product of Reallysec. It works with Prometheus but is not
affiliated with, endorsed by, or sponsored by The Linux Foundation or the Prometheus project. Grafana and other
names may be trademarks of their respective owners.

© Anhui Reallysec Information Technology Ltd.
