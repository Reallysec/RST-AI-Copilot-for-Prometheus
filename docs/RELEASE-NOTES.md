# Release Notes

Customer-facing changes per release. Versions are the gateway image tag
(`GATEWAY_IMAGE_TAG` in `docker-compose.prod.yml`), which is also what the
delivery archive is named after.

From 0.2.5 on, the release workflow publishes each section to
reallysec.com/changelog as well (`scripts/release_notes.py --site`), and the tag
does not publish unless the section has this shape:

```markdown
## <version> — <date>

Summary: one line on what this release brings

- English notes …

<!-- zh -->
摘要：一句话说明这个版本带来了什么

- 中文说明……
```

Both summary lines are required, and so is the Chinese half. Write for
customers: everything in the section is public on the website.

---

## 0.2.9 — 2026-12-24

Summary: a security release; every install should update. It also fixes errors on the License, alert, report and settings pages

**Update every install.** From 0.2.7 or earlier, install 0.2.8 first. Do not run `rst-update.sh --rollback` on a host
that is still on 0.2.8 or earlier.

- **Errors on several pages**: in 0.2.8 the license status, alerts, report history and settings could answer with a
  server error.
- **Updater on the host**: `rst-update.sh` no longer trusts records in the directory the gateway can write to. Before,
  an attacker who had already taken over the gateway container could have run commands on the host through a rollback.
  Files in the archive belong to root when they are unpacked as root.
- **What the model sees**: device names, and in some cases IP addresses, are now masked in batch triage, incident
  reports, the platform check, query explanations and knowledge base lookups as well. In the *airgapped* masking mode
  nothing is masked, as before.
- **Stored credentials** no longer travel to a new address when a data source, model or embedding address is changed
  without entering them again.
- **Sign-in**: the limit on failed attempts can no longer be bypassed.
- **Single sign-on installs**: stored credentials were unreadable after each restart, and online update did not work;
  both do now. To update, run the install command again instead of the online update, then enter the stored credentials
  (data sources, notification channels) once more. Rate limits and the audit log see each user's own address. New
  installs make users outside every mapped group read-only; for existing installs we recommend adding
  `RST_RBAC_DEFAULT_ROLE=viewer` to `.env`.
- **Smaller changes**: very large query results (over 32 MiB) are refused with a hint; the device inventory export
  escapes formulas; the API description pages are gone; model addresses are visible to administrators only; libraries
  with known vulnerabilities are updated.

<!-- zh -->
摘要：安全修复版本，所有部署都应升级；同时修复许可、告警、报表和设置页面报错的问题

**请升级所有部署。** 0.2.7 及更早的版本要先装 0.2.8。主机上还是 0.2.8 或更早版本时，请不要运行 `rst-update.sh --rollback`。

- **多个页面报错**：0.2.8 的许可状态、告警、报表历史和设置页面可能返回服务器错误，现已修复。
- **主机上的更新脚本**：`rst-update.sh` 不再相信网关可写目录里的记录。此前，如果攻击者已经控制了网关容器，
  可以借回滚在主机上执行命令。以 root 解包时，交付包里的文件也统一归 root 所有。
- **发给模型的内容**：批量研判、事件报告、平台体检、查询解读和知识库检索现在也会对设备名（部分场景还有 IP）脱敏。
  「离线」脱敏模式和以前一样不做脱敏。
- **已保存的凭据**：修改数据源、模型或向量化服务的地址而没有重填凭据时，旧凭据不会再发往新地址。
- **登录**：失败次数限制不能再被绕过。
- **单点登录部署**：此前每次重启后已保存的凭据都无法读取，在线更新也用不了，现在都已修复。这类部署请重新运行安装命令来升级，
  不要用在线更新，升级后把已保存的凭据（数据源、通知渠道）重新填写一次。限流和审计日志现在能看到每个用户自己的地址。
  新部署里，不属于任何已映射组的用户只读；老部署建议在 `.env` 里加上 `RST_RBAC_DEFAULT_ROLE=viewer`。
- **其他**：超过 32 MiB 的查询结果会被拒绝并给出提示；设备台账导出会转义公式；去掉了 API 说明页面；
  模型地址只有管理员能看到；更新了有已知漏洞的依赖库。

## 0.2.8 — 2026-12-24

Summary: install this version before any later one; SSO sign-in recovers when a license lapses, plus security fixes

**Install 0.2.8 before any later version.** Releases after 0.2.8 are signed with a new key, kept apart from the
license key, and 0.2.8 is the first version that accepts it. From 0.2.7 or earlier, online update to a later release
fails the signature check until 0.2.8 is installed. Licenses are not affected; there is nothing to reactivate.

- **A lapsed license no longer locks out single sign-on installs**: with `RST_SSO_ENFORCE` on, everyone got a 401
  once the license lapsed. The gateway now falls back to password login. SSO installs from before 0.2.8 never set a
  local administrator password: set `RST_ADMIN_PASSWORD_HASH` in `.env` now (see the deployment guide).
- **Turn off update checks**: with `RST_UPDATE_CHECK=0` in `.env` the gateway never contacts the update sources.
- **Security fixes**: the factory password is refused from remote hosts in every case; a user name sent in a request
  header is ignored while password login is on; pointing a data source or the audit webhook at another host requires
  entering its credentials again; reports no longer load images from links; the audit CSV export escapes formulas; the
  bundled root certificates are updated, dropping ones whose issuing keys were compromised.
- **Conversations**: the conversation list is one list grouped by Today and Earlier, without the *Pinned* tab. The copy,
  like and dislike buttons under a reply did nothing and are gone; feedback stays on the answer card. Starting a new
  conversation clears a question you typed but did not send.
- **Charts**: the *warning* segment of the severity donut was drawn black.

<!-- zh -->
摘要：升级到后续版本前请先装这一版；许可失效时单点登录可恢复登录，并包含安全修复

**升级到后续版本前，请先安装 0.2.8。** 0.2.8 之后的版本改用新的签名密钥，与许可证密钥分开，0.2.8 是第一个认得新密钥的版本。
0.2.7 及更早的版本要先装 0.2.8，否则在线更新到后续版本时签名校验会失败。许可证不受影响，不需要重新激活。

- **许可失效不再锁死单点登录**：开启 `RST_SSO_ENFORCE` 后，许可一旦失效，所有人都会收到 401。现在网关会退回密码登录。
  0.2.8 之前的 SSO 部署没有设置过本地管理员口令，请现在就在 `.env` 里设置 `RST_ADMIN_PASSWORD_HASH`（见部署指南）。
- **可以关闭更新检查**：`.env` 设 `RST_UPDATE_CHECK=0` 后，网关不再联系更新源。
- **安全修复**：任何情况下都拒绝用出厂口令远程登录；启用密码登录时忽略请求头里传来的用户名；把数据源或审计 webhook
  改到另一台主机时，需要重新填写凭据；报表不再加载链接里的图片；审计日志导出 CSV 时转义公式；
  更新内置根证书，移除签发密钥已泄露的证书。
- **对话**：会话列表改为按「今天」「更早」分组的一个列表，不再有「已置顶」标签页。回复下方的复制、赞、踩按钮原本不起作用，
  已移除；反馈仍在答案卡片上提交。新建会话时，会清空输入了但没发送的问题。
- **图表**：告警级别环形图的「警告」部分之前显示成黑色，现已修复。

## 0.2.7 — 2026-12-04

Summary: dates and numbers follow the UI language instead of the browser's

- **Dates and numbers follow the UI language**: they were formatted in the browser's language, so the Chinese UI in an
  English browser showed dates such as `12/4/2026, 1:05:00 AM`, and the English UI in a Chinese browser showed
  Chinese-style dates. Times on the Audit, Inventory, Reports, Triage, Silences and realtime alert pages, chart axes
  and counts now use the language chosen in the UI.

<!-- zh -->
摘要：日期和数字跟随界面语言显示，不再跟随浏览器语言

- **日期和数字跟随界面语言**：之前按浏览器语言格式化，中文界面配英文浏览器时日期会显示成 `12/4/2026, 1:05:00 AM`，
  英文界面配中文浏览器时则显示成中文格式。现在审计、设备台账、报表、告警研判、静默、实时告警等页面的时间，
  以及图表坐标轴和计数，都按界面里选择的语言显示。

## 0.2.6 — 2026-12-04

Summary: the one-line install works again, and Sign out ends the single sign-on session

- **The one-line install works again**: the 0.2.3, 0.2.4 and 0.2.5 archives shipped `deploy.sh` and
  `deploy/rst-update.sh` without the executable bit, so `install.sh` stopped at *Permission denied*, and so did
  `./deploy.sh` and `./deploy/rst-update.sh` run by hand. The scripts are executable again, and `install.sh` and the
  guides now run them as `bash ./deploy.sh` and `bash deploy/rst-update.sh`, which also works on hosts installed from
  those archives.
- **Sign out under single sign-on**: with SSO on, the account menu had no **Sign out**. It now has one, and it also
  ends the session at the identity provider, so the next visit asks for the password again. `deploy.sh` finds the
  provider's logout address by itself; manual installs can set `OIDC_LOGOUT_URL` (see the deployment guide).
- **A way to request a trial**: an unactivated **License** page has a card that links to the 14-day trial request on
  reallysec.com, and the upgrade dialog links there too.
- **The query you fixed is the one kept**: when you edit the PromQL of an answer, the conversation keeps and shows
  the query that actually ran, also after reopening it, and also when Prometheus had rejected the generated query.
  Asking about a metric by name runs that metric instead of an unrelated example query.
- **EULA 2.0**: the agreement now states the 7-day grace period after a license expires and what the product sends
  in license heartbeats and update checks. Every user is asked to accept it once after upgrading.
- **Fixes**: the English UI is announced as English to screen readers and browser translation after a page reload;
  `install.sh --version 0.1.x` downloads the renamed 0.1 archives.

<!-- zh -->
摘要：一行安装恢复可用，单点登录下「退出登录」会同时结束身份提供方的会话

- **一行安装恢复可用**：0.2.3、0.2.4、0.2.5 的交付包里 `deploy.sh` 和 `deploy/rst-update.sh` 缺少执行权限，
  `install.sh` 会停在 *Permission denied*，手动执行 `./deploy.sh`、`./deploy/rst-update.sh` 也一样。现在脚本恢复可执行，
  `install.sh` 和部署文档改为用 `bash ./deploy.sh`、`bash deploy/rst-update.sh` 运行，从上述版本安装的主机同样适用。
- **单点登录下可以退出**：开启 SSO 时，账户菜单里没有 **退出登录**。现在有了，并且会同时结束身份提供方的会话，
  下次访问需要重新输入密码。`deploy.sh` 会自动获取身份提供方的登出地址；手动部署可设置 `OIDC_LOGOUT_URL`（见部署文档）。
- **申请试用的入口**：未激活时，**产品激活** 页有一张卡片，链接到 reallysec.com 的 14 天试用申请；升级对话框里也有同样的链接。
- **保留你改过的查询**：手动修改回答里的 PromQL 后，对话保存并显示实际执行的查询，重新打开对话也一样，
  生成的查询被 Prometheus 拒绝时也一样。直接问某个指标时，执行的是这个指标本身，而不是不相关的示例查询。
- **EULA 2.0**：协议写明了许可到期后的 7 天宽限期，以及许可心跳和更新检查会发送哪些信息。升级后每位用户需要重新同意一次。
- **修复**：英文界面刷新后，屏幕阅读器和浏览器翻译会按英文处理；`install.sh --version 0.1.x` 能下载改名后的 0.1 交付包。

## 0.2.5 — 2026-12-03

- **Built-in runbooks are in the image**: every image up to 0.2.4 shipped without the network runbooks, so the
  content pack on the Runbooks page had nothing to import and investigations and triage never cited a runbook.
  After upgrading, an admin opens **Runbooks** and clicks **Import** on *Built-in network runbooks (content pack)*.
- **Investigations look at how a port got there**: investigating an alert on a port now also fetches that port's
  receive power and input error rate over the three hours before the alert, so the conclusion and its timeline can
  say when an optic started to fade or errors started to rise before the link dropped. The timeline is shown with the
  conclusion, not folded away. Receive-power trends leave out the readings a port reports once it has no light
  (≤ -30 dBm), which made a port that had just gone dark look like a steep decline. Investigations started from batch
  triage look back from the investigated device's own first alert.
- **An open investigation stays put**: on the realtime alerts page, newly pushed alerts restarted an investigation
  that was already open and threw away its result.
- **Fixes**: result-explanation records in Analysis records open with their content (they opened empty); alerts from
  the network rule pack show their Chinese summary and description in the Chinese UI; copying a device name in a
  triage cluster ticks only that row and says so when the browser blocks the clipboard; rejecting an alert rule,
  deleting a failed case and deactivating a license now ask for confirmation; when the audit log is off, the Audit
  page links straight to its switch under Notifications → Audit; the Audit page's time range applies as soon as it is
  picked.
- **Less text, same controls**: pages carry less helper text (explanations moved behind the ? icon next to a title) and
  keep rarely changed settings under **Advanced**. Things that moved: on Inventory, *Add*, *Import* and *Export* are
  under the **⋯** button next to *Discover*; saved alert views are under **Views** in the alert filter bar; on the
  License page, pasting a new key is behind **Replace or renew**; scheduled report delivery on the Reports page is
  collapsed under its title.

## 0.2.4 — 2026-11-23

- **Installing an older version works again**: `install.sh --version 0.1.x` failed with a 404, because releases
  before 0.2.0 are archived under the old name `RST-Prometheus-AI-Copilot-<version>.tar.gz`. The installer now
  downloads those versions under that name and verifies them against the signed manifest as before;
  `--download-only` prints the matching directory name.

## 0.2.3 — 2026-10-12

- **Optical power and BGP sessions**: the snmp_exporter config shipped in `deploy/snmp_exporter/` now reads receive
  and transmit optical power, with the device's own low-power thresholds, on H3C and Cisco optics, and BGP peer state
  through BGP4-MIB (new `bgp` module). Three new alerts come with runbooks: `NetworkTransceiverRxPowerLow`,
  `NetworkBgpSessionDown` and `NetworkBgpSessionFlapping`. To collect the new metrics, replace `snmp.yml` on your
  snmp_exporter and add `bgp` to the modules of routers and layer-3 switches (see `deploy/snmp_exporter/README.md`).
- **Investigations look at the optic and the BGP peer**: investigating an alert on a port now also fetches that port's
  receive power, its warning threshold and its trend over the last hour; an alert on a BGP peer fetches the session
  state and how often it re-established.
- **Network-lab demo removed from customer docs**: it needed the repository's `lab/` directory, which is not in the
  bundle. README no longer mentions it, DEPLOYMENT §9 is kept as an empty section so later section numbers stay the
  same, and the bundle no longer ships `deploy/lab-demo`.

## 0.2.2 — 2026-10-08

- **Investigations finish with a conclusion**: when the AI had used all its query rounds it sometimes kept writing
  its reasoning instead of the verdict, and the result showed as "degraded". The last round now asks for the
  verdict explicitly, and an unreadable reply gets one more try before falling back.
- **License time check uses HTTPS only**: trusted time now comes from the license server's signed time or an HTTPS
  `Date` header, no longer from UDP NTP. Nothing to configure; `RSTLIC_NTP` is no longer read. Closed networks that
  relied on an internal NTP server set `RSTLIC_TIME_URL` to an internal HTTPS source instead.

## 0.2.1 — 2026-10-08

- **Investigation timelines show the right times**: the model now receives metric samples and the alert start as
  readable times in the product timezone (`RST_TIMEZONE`) instead of raw Unix timestamps it sometimes converted wrong.
- **Lost license-server contact falls back to Community**: when an online install has not reached the license
  server for longer than the 3-day offline grace period, paid features pause and only one user can sign in, the
  same as an expired license; free features keep working and everything returns once contact resumes. Before,
  paid features kept running while queries were blocked. Offline licenses are not affected.
- **Edition wording matches the product**: only AI rule generation needs Professional; writing, approving, writing
  back and rolling back alert rules by hand is free, and the Alert rules menu no longer shows a lock. The reports
  page as a whole needs Professional.
- **Corrected hints**: the audit page explains that auditing is controlled by `RST_AUDIT_ENABLED` in `.env`; the
  online update card names `./deploy/rst-update.sh`; investigation reports are titled "Alert investigation report"
  and pushing a conclusion goes to every destination subscribed to findings.
- **Smaller bundle**: vendor test and repository files (`deploy/e2e/`, `deploy/public-repo/`) are no longer shipped.

## 0.2.0 — 2026-10-08

- **New names**: the repositories are now `Reallysec/RST-AI-Copilot-for-Prometheus` (public download) and
  `RST-AI-Copilot-for-Prometheus-Enterprise`; GitHub redirects the old addresses. The bundle and its top directory
  are `RST-AI-Copilot-for-Prometheus-<version>`, images and containers `rst-ai-copilot-for-prometheus-*`, and new
  installs go to `/opt/rst-ai-copilot-for-prometheus`. The license product ID is unchanged.
- **Upgrading from 0.1.x needs one manual step**: a 0.1.x gateway cannot update online to 0.2.0, because it looks for
  the old bundle name. Run `install.sh` (it upgrades an existing `/opt/rst-prometheus-ai-copilot` in place) or unpack
  the bundle into the existing install directory and re-run `deploy.sh`. Keep the install directory: it names the
  data volumes and holds the host fingerprint. Online updates work again from 0.2.0 on. See section 14 of the
  deployment guide.
- **EULA dialog**: switching the agreement language switches the whole dialog (title, checkbox, buttons), not only
  the text.

## 0.1.1 — 2026-10-08

- **Settings in `.env` now take effect**: the gateway in `docker-compose.prod.yml` reads `.env` as a whole
  (`env_file`) in addition to the keys it lists. In 0.1.0, keys documented only in the deployment guide, such as
  `RST_CONTENT_AUTO_APPLY` and `RST_DISCOVERY_INTERVAL_SECONDS`, were silently ignored. Works with every
  Docker Compose v2; `RST_ENV_FILE` can point at another file.

## 0.1.0 — 2026-10-07

First preview of RST AI Copilot for Prometheus, an AI copilot for network operations (switches, routers and
firewalls monitored with snmp_exporter and blackbox_exporter). For demos and pilots, not for production.

- **Data sources**: connects to your existing Prometheus and Alertmanager; Grafana is optional and used for links.
  Addresses and Basic / Bearer credentials are asked by `deploy.sh` or set later under Settings → Data sources,
  with a connection test before saving.
- **Storage**: one bundled PostgreSQL 16 with pgvector (`pgvector/pgvector:pg16`) holds accounts, audit events,
  report history, the notification outbox and knowledge-base vectors. A customer PostgreSQL can be used instead
  through `RST_DB_URL`.
- **Reports**: daily and weekly network operations reports (alert overview, top-utilised links, errors and
  discards, device availability, capacity risk, AI investigation summaries) with history, schedules and export.
- **Notifications**: Feishu, DingTalk, WeCom, email and webhook. Only AI output is delivered (investigation
  conclusions, reports); alert routing stays with Alertmanager.
- **Deployment**: Caddy TLS front end, optional OIDC single sign-on, an offline all-in-one bundle with SHA-256
  checksum, and `docker-compose.lab-demo.yml`, which layers 30 simulated network devices on the deployment stack
  for demos.
- **Roles**: `admin`, `operator`, `viewer`.
- **Product name**: the product is now called RST AI Copilot for Prometheus. Image, bundle, repository and
  configuration names are unchanged (`rst-prometheus-ai-copilot-*`, `RST-Prometheus-AI-Copilot-*`).
- **EULA 1.1** (effective 2026-10-06): aligned with the other Reallysec products: Chinese text prevails, liability
  cap (Paid Editions: fees paid in the prior 12 months; Community, trial and preview: the greater of fees paid and
  RMB 50), warranty for the Subscription Term, IP indemnity for Paid Editions, audit terms, export control and
  sanctions, privacy and cross-border sections, and a verified list of what the gateway sends outside your
  network. Every user now confirms the EULA at first sign-in and after each EULA version change; acceptances are
  stored in PostgreSQL and in the audit log.
- **Content packs**: `RST_CONTENT_AUTO_APPLY=0` stores newer content packs without activating them, so an
  administrator decides when to switch.
- **Model endpoint**: there is no built-in default any more; `LLM_BASE_URL` (or `llm_providers.yml`) must name the
  endpoint, otherwise no model is configured. A model is optional: without one, queries fall back to keyword
  generation and are marked low-confidence; `deploy.sh` lets you skip it and configure it later in Settings.
- **EULA dialog**: a 中文 | English switch shows either language of the agreement whatever the browser language.
- **Device discovery**: runs hourly; an empty or failed run (for example right after installation, before
  Prometheus has data) is retried after 5 minutes.

Known limits of the preview: several pages are still being reworked for network operations; the edition matrix
for this product is not final.

<!-- zh -->

RST AI Copilot for Prometheus 首个预览版：面向网络运维（交换机、路由器、防火墙，用 snmp_exporter 和 blackbox_exporter
采集）的 AI 副驾。用于演示和试点，不建议用于生产。

- **数据源**：连接已有的 Prometheus 和 Alertmanager，Grafana 可选（用于跳转链接）。地址和 Basic / Bearer 认证由
  `deploy.sh` 询问，也可以之后在「设置 → 数据源连接」里填，保存前先测连通。
- **存储**：自带一套 PostgreSQL 16 + pgvector（`pgvector/pgvector:pg16`），存账号、审计事件、报表历史、通知出站队列和
  知识库向量；也可以通过 `RST_DB_URL` 改用客户自己的 PostgreSQL。
- **报表**：网络运维日报、周报（告警概况、利用率 TOP 链路、错包 / 丢包、设备可用率、容量风险、AI 调查结论摘要），
  支持历史、定时生成和导出。
- **通知**：飞书、钉钉、企业微信、邮件、Webhook。只投递 AI 产出（调查结论、报表），告警路由仍由 Alertmanager 负责。
- **部署**：Caddy TLS 入口、可选 OIDC 单点登录、带 SHA-256 校验的离线一体包，以及 `docker-compose.lab-demo.yml`：
  在部署栈上叠加 30 台模拟网络设备做演示。
- **角色**：`admin`（管理员）、`operator`（运维工程师）、`viewer`（只读）。
- **产品名称**：产品更名为 RST AI Copilot for Prometheus。镜像、交付包、仓库和配置名称不变
  （`rst-prometheus-ai-copilot-*`、`RST-Prometheus-AI-Copilot-*`）。
- **EULA 1.1**（2026-10-06 生效）：与斯普朗克其他产品对齐：以中文文本为准；责任上限（付费版本为前 12 个月实付，
  社区版、试用和预览功能为实付与人民币 50 元取高）；付费版本订阅期内担保；付费版本知识产权赔偿；审计条款；出口
  管制与制裁；隐私与数据出境条款；以及按代码核实的数据外发清单。每位用户首次登录及 EULA 版本变更后都需勾选同意，
  同意记录写入 PostgreSQL 和审计日志。
- **内容包**：`RST_CONTENT_AUTO_APPLY=0` 时较新的内容包只保存不启用，由管理员决定何时切换。
- **模型端点**：不再有内置默认端点，须通过 `LLM_BASE_URL`（或 `llm_providers.yml`）指定，否则视为未配置模型。
  模型是可选的：不配时查询退回关键词生成并标为低可信度；`deploy.sh` 可以跳过，之后在「设置」里再配。
- **EULA 弹窗**：可在「中文 | English」之间切换协议正文，不受浏览器语言限制。
- **设备自动发现**：每小时一次；某次结果为空或失败（例如刚安装、Prometheus 还没有数据）时，5 分钟后重试。

预览版已知限制：部分页面仍在按网络运维场景改造；本产品的版本功能矩阵尚未最终确定。
