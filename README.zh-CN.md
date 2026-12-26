<p align="center">
  <img src="app/frontend/public/product-mark.svg" width="96" height="96" alt="RST AI Copilot for Prometheus">
</p>

<h1 align="center">RST AI Copilot for Prometheus</h1>

<p align="center">
  <b>用自然语言管你的网络监控。</b><br>
  接在已有 Prometheus® / Alertmanager / Grafana 上的私有化网络运维 AI 副驾：<br>
  交换机、路由器、防火墙的指标查询、告警分诊与根因调查、告警规则生成、日报周报。<br>
  开源、只读查询、可离线部署，每一次模型调用都有审计。
</p>

<p align="center">
  <a href="README.md">English</a> · <b>简体中文</b> · <a href="https://reallysec.com/docs/prometheus-ai-copilot">文档</a> · <a href="https://github.com/Reallysec/RST-AI-Copilot-for-Prometheus/releases">下载</a> · <a href="docs/RELEASE-NOTES.md">发版说明</a>
</p>

<p align="center">
  <img src=".github/assets/chat-result.zh.png" alt="智能查询：问题、生成的 PromQL 和图表" width="92%">
</p>

## 为什么选 RST AI Copilot for Prometheus

- **直接用你现有的监控。** 一个 Docker 网关，接在已有的 Prometheus、Alertmanager 和 Grafana 旁边。设备指标由
  snmp_exporter、blackbox_exporter 照常采集，Copilot 不装采集端、不另存一份时序数据。
- **懂网络设备。** 预置 IF-MIB、HOST-RESOURCES-MIB、ENTITY-SENSOR-MIB 和华为、H3C、Cisco、锐捷、Juniper、
  Fortinet、深信服等厂商私有 MIB 的指标字典与告警规则包；厂商按 `sysObjectID` 识别，识别不出的走通用 MIB。
- **只读查询，可控写入。** 生成的 PromQL 执行前先在真实 Prometheus 上校验。Copilot 只写自己的规则文件和
  Alertmanager 静默，规则部署要审批，可回滚。
- **数据留在你的网络里。** 发给大模型之前，指标标签里的 IP、主机名、用户名先脱敏。大模型可以接火山方舟、
  任意 OpenAI 兼容端点，或自建 vLLM / Ollama 完全离线运行。
- **每一步都可追溯。** 每次登录、查询、模型调用、设置变更都是一条审计事件，存在 PostgreSQL 里。

## 快速开始

需要一台 Linux 主机（Docker Engine 24+、Compose v2），能访问你的 Prometheus 和 Alertmanager（Grafana 可选），
以及一个给运维人员用的域名或 IP。建议配一个 OpenAI 兼容的大模型端点；不配也能用，查询退回关键词生成并标为低可信度（[完整要求](https://reallysec.com/docs/prometheus-ai-copilot/install/requirements)）。

一条命令安装：

```bash
curl -fsSL https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/releases/latest/download/install.sh | sudo bash
```

脚本下载最新安装包，校验、解压后运行 `deploy.sh`，不需要账号、注册或激活。也可以自己从
[Releases](https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/releases) 下载安装包：

```bash
sha256sum -c RST-AI-Copilot-for-Prometheus-<版本>.tar.gz.sha256
tar xzf RST-AI-Copilot-for-Prometheus-<版本>.tar.gz
cd RST-AI-Copilot-for-Prometheus-<版本> && bash ./deploy.sh
```

`deploy.sh` 加载镜像、生成密钥和主机指纹，询问大模型、Prometheus / Alertmanager / Grafana 地址与认证，让你设定
管理员口令，然后在 Caddy TLS 后面起网关和自带的 PostgreSQL（pgvector）。约两分钟后打开 `https://<域名或 IP>/v2/`，
用 `admin` 登录。数据源地址也可以留空，装完在「设置 → 数据源连接」里填，保存前会先测连通。

升级、回滚、备份、单点登录和 `.env` 的全部配置项见[安装文档](https://reallysec.com/docs/prometheus-ai-copilot/install/deploy)。

想从源码构建镜像，而不是安装官方包：

```bash
docker build --build-arg BACKEND_STAGE=backend-plain -t rst-copilot .
```

## 功能

除标注「企业版」的几项外，下面全部开源，不限用户、设备、查询、告警和模型调用次数。大模型用你自己的。

- **智能查询**：自然语言生成 PromQL，执行前在 Prometheus 上校验，校验失败自动修正；多轮追问，结果出时序图和表格。
- **指标字典与知识库**：标准 MIB 和厂商私有 MIB 的指标说明；运行手册知识库（pgvector 检索）供调查引用。
- **实时告警与静默**：读取 Alertmanager 的告警，跳转 Grafana；创建、撤销静默，全部写审计。
- **告警分诊与根因调查**：批量分诊，按设备、接口聚合，附降噪建议；调查做一轮取证，给出结论和处置建议。
  「企业版」：AI 多轮自主调查、事件报告。
- **告警规则**：手写或由 AI 生成规则，审批 → 写回 Copilot 自己的规则文件 → Prometheus 热加载 → 可回滚。
- **网络运维专项**：设备台账（含接口 `ifAlias`）、网络运行态势、监控覆盖基线、Prometheus / Alertmanager 自检。「企业版」：容量预测。
- **报表**：网络运维日报、周报：告警概况、利用率 TOP 链路、错包 / 丢包、设备可用率、当前利用率、AI 调查结论摘要；
  历史归档、导出。「企业版」：定时生成、报表里的容量预测。
- **通知**：飞书、钉钉、企业微信、邮件、Webhook。**只投递 AI 产出**（调查结论、日报周报），不做告警路由；
  告警的分组、抑制和通知仍由你的 Alertmanager 负责，避免重复告警。
- **隐私与审计**：标签脱敏三档（云端 / 私有 / 本地模型）、审计事件。「企业版」：审计转发。
- **登录与权限**：本地账户（`admin` 管理员 / `operator` 运维工程师 / `viewer` 只读，三档角色）。
  「企业版」：OIDC 单点登录（Okta、Microsoft Entra ID、Google Workspace、Keycloak，可接 LDAP / AD）。

<table>
  <tr>
    <td width="50%"><img src=".github/assets/alerts.zh.png" alt="实时告警"></td>
    <td width="50%"><img src=".github/assets/posture.zh.png" alt="网络运行态势"></td>
  </tr>
</table>

## 企业版

适合想让 AI 多做一些工作，或需要接入公司现有体系的团队：

| | 开源版 | 企业版 |
|---|:---:|:---:|
| [功能](#功能)一节中未标注「企业版」的全部内容 | ✅ | ✅ |
| **自主调查**：AI 多轮检索取证 | — | ✅ |
| **事件报告**、**定时报表**、**容量预测** | — | ✅ |
| **单点登录**（OIDC）、**审计转发**到 SIEM、**多模型自动切换** | — | ✅ |
| **离线激活许可证** | — | ✅ |
| 授权 | AGPL-3.0 | 商业许可，无 AGPL 义务 |

官方安装包里已经带有编译后的企业版模块，默认锁定。管理员在「产品激活」页激活许可证后原地解锁，不用重装，也不用迁移
数据。

**每个安装（一个节点）每年 4,800 美元**，不限用户数。需要多个节点请[联系销售](https://reallysec.com/contact)。
[在线购买](https://reallysec.com/products/prometheus-ai-copilot) · [申请 14 天试用](https://reallysec.com/products/prometheus-ai-copilot/trial) · [版本对比](EDITIONS.zh-CN.md)

**我们承诺：**已经开源的功能不会移进企业版；开源版不限制用户、设备、查询、告警和模型调用次数。
[承诺全文](EDITIONS.zh-CN.md#开源承诺)

<table>
  <tr>
    <td width="50%"><img src=".github/assets/alerts-investigate.zh.png" alt="告警调查"></td>
    <td width="50%"><img src=".github/assets/rules-result.zh.png" alt="AI 生成的告警规则"></td>
  </tr>
</table>

<p align="center">
  <img src=".github/assets/triage.zh.png" alt="批量分诊" width="92%">
</p>

## 架构与数据边界

<p align="center">
  <img src=".github/assets/arch.zh.svg" alt="架构" width="92%">
</p>

- 入站只有运维人员浏览器的 443。出站：大模型端点、你的 Prometheus / Alertmanager、你配置的通知渠道，
  以及每天到 GitHub 查一次新版本（`RST_UPDATE_CHECK=0` 可关闭）。只有在线激活的企业版许可证才会连接
  `license.reallysec.com`。Grafana 只用于生成浏览器跳转链接，网关不调它的 API。
- 发给模型之前，标签里的 IP、主机名、用户名按脱敏档处理；本地模型档不出网。

## 支持的版本

| 组件 | 支持情况 |
|---|---|
| Prometheus | 2.43 及以上（实验室用 2.53 验证） |
| Alertmanager | 0.25 及以上（实验室用 0.27 / 0.28 验证） |
| Grafana | 9 及以上，可选（用于跳转链接） |
| 采集 | snmp_exporter、blackbox_exporter |
| 大模型端点 | 火山方舟、任意 OpenAI 兼容 API、自建 vLLM / Ollama |
| 主机 | Linux，Docker Engine 24+ 与 Docker Compose v2 |

## 文档

- [产品文档](https://reallysec.com/docs/prometheus-ai-copilot)（reallysec.com）：快速开始、安装、使用指南、常见问题
- [部署手册](docs/DEPLOYMENT.md)（[English](docs/DEPLOYMENT.en.md)），也随每个交付包提供
- [备份与恢复](docs/BACKUP.md)
- [发版说明](docs/RELEASE-NOTES.md)
- [第三方组件声明](THIRD-PARTY-NOTICES.md)

## 支持

- **新版本和安全修复**：在本仓库选 Watch › Custom，勾选 Releases 和 Security alerts。
- **问题和 Bug**：提交 [issue](https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/issues)。
- **安全漏洞**：不要公开提 issue，请按[安全策略](https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/security/policy)报告。
- **参与贡献**：见[贡献指南](https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/blob/main/CONTRIBUTING.md)。

## 许可

本仓库的代码以 [GNU AGPL-3.0](LICENSE)（AGPL-3.0-only）授权。官方安装包里的企业版模块不是开源软件，适用
[商业许可](LICENSE-COMMERCIAL.md)；付费客户还可以依据该许可使用核心部分，不承担 AGPL 义务。
「RST」「Reallysec」「斯普朗克」和产品标识是[商标](https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/blob/main/TRADEMARKS.md)。

## 商标

Prometheus® 是 The Linux Foundation 在美国和/或其他国家的注册商标。RST AI Copilot for Prometheus 是斯普朗克的独立产品，
可与 Prometheus 配合使用，但与 The Linux Foundation 或 Prometheus 项目不存在隶属、认可或赞助关系。Grafana 及其他名称
可能是其各自所有者的商标。

© 安徽斯普朗克信息技术有限公司（Anhui Reallysec Information Technology Ltd.）
