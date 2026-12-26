#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# deploy.sh — interactive deployment for RST AI Copilot for Prometheus
#
# Run on the customer target host from the project root after unpacking the
# delivery (compose files + .env.example + optional RST-AI-Copilot-for-Prometheus-images*.tar.gz).
# Walks through the data sources (customer's Prometheus / Alertmanager / Grafana),
# the built-in-login and SSO variants, generates
# internal secrets, writes .env, loads the offline image
# tarball if present, and starts the stack.
#
# Target: bash 4+, Linux (Ubuntu / RHEL / CentOS / 麒麟 / 统信), Docker 24+,
# Compose v2. No internet required when images are bundled.

set -uo pipefail

# ───────────────────────────── 颜色 / 输出 ─────────────────────────────
if [ -t 1 ] && command -v tput >/dev/null 2>&1 && tput setaf 1 >/dev/null 2>&1; then
  C_RED=$(tput setaf 1); C_GREEN=$(tput setaf 2); C_YELLOW=$(tput setaf 3)
  C_BLUE=$(tput setaf 4); C_BOLD=$(tput bold);   C_RESET=$(tput sgr0)
else
  C_RED=''; C_GREEN=''; C_YELLOW=''; C_BLUE=''; C_BOLD=''; C_RESET=''
fi

say()    { printf '%s\n' "$*"; }
ok()     { printf '  %s✓%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn()   { printf '  %s!%s %s\n' "$C_YELLOW" "$C_RESET" "$*"; }
err()    { printf '  %s✗%s %s\n' "$C_RED"   "$C_RESET" "$*" >&2; }
fail()   { FAIL_REASON="$*"; err "$*"; exit 1; }
banner() {
  local s='────────────────────────────────────────────────────────'
  printf '\n%s%s%s\n'  "$C_BLUE" "$s" "$C_RESET"
  printf '  %s%s%s\n' "$C_BOLD" "$*" "$C_RESET"
  printf '%s%s%s\n'   "$C_BLUE" "$s" "$C_RESET"
}

# ───────────────────────────── 输入助手 ─────────────────────────────
ask() {  # required, with optional default
  local prompt="$1" default="${2-}" ans
  if [ -n "$default" ]; then
    read -r -p "$prompt [$default]: " ans
    printf '%s' "${ans:-$default}"
  else
    while true; do
      read -r -p "$prompt: " ans
      if [ -n "$ans" ]; then printf '%s' "$ans"; return; fi
      warn "必填,不能为空 / required" >&2
    done
  fi
}

ask_optional() {  # optional, may be empty
  local prompt="$1" default="${2-}" ans
  read -r -p "$prompt${default:+ [$default]}: " ans
  printf '%s' "${ans:-$default}"
}

ask_secret() {
  local prompt="$1" ans
  while true; do
    read -r -s -p "$prompt: " ans; printf '\n' >&2
    if [ -n "$ans" ]; then printf '%s' "$ans"; return; fi
    warn "必填,不能为空 / required" >&2
  done
}

ask_secret_confirm() {
  local prompt="$1" pw1 pw2
  while true; do
    pw1=$(ask_secret "$prompt")
    pw2=$(ask_secret "再输一次 / Repeat")
    if [ "$pw1" = "$pw2" ]; then printf '%s' "$pw1"; return; fi
    warn "两次输入不一致,重来 / Entries differ, try again" >&2
  done
}

ask_yn() {
  local prompt="$1" default="$2" ans
  while true; do
    if [ "$default" = "Y" ]; then read -r -p "$prompt [Y/n]: " ans; ans=${ans:-Y}
    else                          read -r -p "$prompt [y/N]: " ans; ans=${ans:-N}
    fi
    case "${ans,,}" in
      y|yes) return 0 ;;
      n|no)  return 1 ;;
      *)     warn "输入 y 或 n / Enter y or n" >&2 ;;
    esac
  done
}

choice() {  # choice "prompt" default "opt1" "opt2" ... → echoes chosen 1-based index
  local prompt="$1" default="$2"; shift 2
  local total=$# i=1 n
  # Menu to STDERR: choice() runs in $(...) so STDOUT is captured as the return
  # value — printing options to STDOUT contaminated it (AUTH_CHOICE became the
  # whole menu + digit, so every "= 1" test failed and fell through to SSO).
  for opt in "$@"; do printf '    %d) %s\n' "$i" "$opt" >&2; i=$((i+1)); done
  while true; do
    read -r -p "$prompt [$default]: " n
    n=${n:-$default}
    if [[ "$n" =~ ^[0-9]+$ ]] && [ "$n" -ge 1 ] && [ "$n" -le "$total" ]; then
      printf '%s' "$n"; return
    fi
    warn "输入 1 到 $total 之间的数字 / Enter a number from 1 to $total" >&2
  done
}

# ───────────────────────────── 工具函数 ─────────────────────────────
gen_hex_secret() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 32
  elif [ -r /dev/urandom ]; then
    od -A n -t x1 -N 32 /dev/urandom | tr -d ' \n'
  else
    fail "无 openssl 也无 /dev/urandom,无法生成密钥 / No openssl or /dev/urandom: cannot generate secrets"
  fi
}

gen_cookie_secret() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -base64 32 | tr -d '\n'
  else
    head -c 32 /dev/urandom | base64 | tr -d '\n'
  fi
}

compose_default_tag() {  # docker-compose.prod.yml 里 image: 的默认 tag,即这个包的版本
  sed -n 's/.*rst-ai-copilot-for-prometheus-gateway:\${GATEWAY_IMAGE_TAG:-\([^}]*\)}.*/\1/p' docker-compose.prod.yml | head -1
}

is_version() { [[ "$1" =~ ^[0-9]+(\.[0-9]+)*$ ]]; }

installed_version() {  # the version this directory runs now; empty on a new install
  local v c
  [ -f .env ] || return 0
  # The container first: an old .env may have no tag (it then follows the compose default).
  for c in rst-ai-copilot-for-prometheus-gateway rst-ai-copilot-for-prometheus-sso-gateway \
           rst-prometheus-ai-copilot-gateway rst-prometheus-ai-copilot-sso-gateway; do
    v=$(docker inspect --format '{{.Config.Image}}' "$c" 2>/dev/null) || continue
    v="${v##*:}"; is_version "$v" && { printf '%s' "$v"; return 0; }
  done
  v=$(sed -n 's/^GATEWAY_IMAGE_TAG=//p' .env | tail -1)
  is_version "$v" && printf '%s' "$v"
  return 0
}

gateway_image() {  # 刚 load 的 tag,否则回落到包自带的默认 tag
  printf 'rst-ai-copilot-for-prometheus-gateway:%s' "${LOADED_GATEWAY_TAG:-$(compose_default_tag)}"
}

admin_password_hash() {  # 用网关镜像自己算 scrypt hash,和登录时的算法一致
  # -e PW without a value: the password stays out of the process list
  PW="$1" docker run --rm -e PW "$(gateway_image)" \
    python -c 'import os,sys; from backend.session_auth import hash_password; sys.stdout.write(hash_password(os.environ["PW"]))'
}

# collect_source_auth <PREFIX> <名字> —— 问一个数据源的认证方式,结果写进全局
# <PREFIX>_USER / <PREFIX>_PW / <PREFIX>_TOKEN(未选的留空)。
collect_source_auth() {
  local p="$1" name="$2" a user='' pw='' token=''
  a=$(choice "$name 认证 / auth" 1 \
    "无 / none" \
    "Basic(用户名 + 口令 / username + password)" \
    "Bearer token")
  case "$a" in
    2) user=$(ask "$name 用户名 / username"); pw=$(ask_secret "$name 口令 / password") ;;
    3) token=$(ask_secret "$name bearer token") ;;
  esac
  printf -v "${p}_USER" '%s' "$user"
  printf -v "${p}_PW" '%s' "$pw"
  printf -v "${p}_TOKEN" '%s' "$token"
}

escape_compose_dollars() {  # compose expands $ in .env: anything typed in needs them doubled
  printf '%s' "$1" | sed 's/\$/\$\$/g'
}

url_hostport() {  # https://idp.corp:8443/realms/x → idp.corp:8443
  printf '%s' "$1" | sed -E 's#^[a-zA-Z][a-zA-Z0-9+.-]*://##; s#[/?#].*$##; s#^[^@]*@##'
}

oidc_end_session() {  # issuer → end_session_endpoint from its discovery document, or nothing
  command -v curl >/dev/null 2>&1 || return 0
  # Certificate checked: whoever answers here decides where users go to sign out. For a
  # private CA run deploy.sh with CURL_CA_BUNDLE=/path/ca.pem.
  local u
  u=$(curl -fsS --max-time 10 "${1%/}/.well-known/openid-configuration" 2>/dev/null \
    | tr -d '\n' | sed -nE 's/.*"end_session_endpoint"[[:space:]]*:[[:space:]]*"([^"]+)".*/\1/p') || return 0
  local re='^https?://[A-Za-z0-9._~:/?&=%+-]+$'
  if [[ "$u" =~ $re ]]; then printf '%s' "$u"; fi
}

# ───────────────────────────── 全局状态(供 start_stack 用) ─────────────────────────────
ENV_ACTION=''      # create | replace | keep
AUTH_CHOICE=''     # 1=basic, 2=sso
PROM_USER='' PROM_PW='' PROM_TOKEN=''   # collect_source_auth PROM 填
AM_USER=''   AM_PW=''   AM_TOKEN=''     # collect_source_auth AM 填
SITE_ADDR=''
ADMIN_TOKEN=''
LOADED_GATEWAY_TAG=''   # gateway image tag captured from `docker load` (§ pin GATEWAY_IMAGE_TAG)
UPGRADE_FROM=''         # set when this bundle is another version than the one installed
UPGRADE_STARTED=''      # set once this run starts replacing that version
NOT_HEALTHY=0
FAIL_REASON=''

# ───────────────────────────── 步骤 ─────────────────────────────
preflight() {
  banner "[1/7] 预检 / Preflight"
  command -v docker >/dev/null 2>&1 || fail "未找到 docker。请装 Docker Engine 24+。 / docker not found: install Docker Engine 24+."
  local dv
  dv=$(docker version --format '{{.Server.Version}}' 2>/dev/null) || \
    fail "docker daemon 不可达。确认 Docker 已起来,且当前用户能访问 docker socket(可能要 sudo 或加入 docker 组)。 / Docker daemon unreachable: start Docker and make sure this user can use the docker socket (sudo or the docker group)."
  ok "Docker $dv"

  docker compose version >/dev/null 2>&1 || \
    fail "未找到 docker compose v2(旧版 docker-compose 不支持)。 / docker compose v2 not found (legacy docker-compose is not supported)."
  ok "Compose $(docker compose version --short 2>/dev/null)"

  local f
  for f in docker-compose.prod.yml docker-compose.sso.yml Caddyfile .env.example; do
    [ -f "$f" ] && ok "$f" || fail "缺失 / missing: $f(确认在交付包目录运行 / run from the unpacked bundle directory)"
  done

  # ── machine-id —— 容器硬件指纹源(license 激活要用) ────────────────────────
  # 这个文件挂进容器作 /etc/machine-id;slim 镜像里它是空的,docker veth 的 MAC
  # 又被 SDK 当作随机地址拒掉,不挂进去就 "no hardware identifier available"。
  # 千万别二次生成 —— 文件变 = 硬件指纹变 = license 要重激活。
  mkdir -p state
  if [ ! -s state/machine-id ]; then
    if command -v openssl >/dev/null 2>&1; then
      openssl rand -hex 16 > state/machine-id
    else
      head -c 16 /dev/urandom | od -A n -t x1 -N 16 | tr -d ' \n' > state/machine-id
    fi
    ok "生成 state/machine-id(容器硬件指纹源) / created state/machine-id (host fingerprint source)"
  else
    ok "复用已有 state/machine-id / reusing state/machine-id"
  fi
  # 644 而不是 600:脚本通常以 root 跑,网关进程却是 uid 10001,600 会让它读不到
  # /etc/machine-id → "no hardware identifier available",license 永远激活不了。
  # 这个值不是秘密(只要求不变),所以可读没关系。老安装也顺手修掉。
  chmod 644 state/machine-id

  # ── server_guid —— 指纹的另一半 ──────────────────────────────────────────
  # 硬件指纹 = machine-id + server_guid。1.1.21 前 server_guid 只存在 gateway_state
  # 卷里(容器首启自动生成),卷一丢(down -v / 换 compose 项目名)指纹就变、license
  # 全失效,而 ./state/machine-id 还好好的 —— 两半寿命不同步。现在和 machine-id
  # 放一起,卷可以丢,./state 不能丢。老安装先把卷里的原值抄出来,别生成新的。
  if [ ! -s state/server_guid ]; then
    # exec 优先:docker cp 落到 WSL / Docker Desktop 的 bind 目录会报 mount 错;
    # cp 兜底:容器已经停了 exec 不了,cp 还能从停着的容器里拿。
    local c
    # rst-prometheus-ai-copilot-*: container names before the 0.2.0 rename
    for c in rst-ai-copilot-for-prometheus-gateway rst-ai-copilot-for-prometheus-sso-gateway              rst-prometheus-ai-copilot-gateway rst-prometheus-ai-copilot-sso-gateway; do
      docker exec "$c" cat /app/state/server_guid > state/server_guid 2>/dev/null         || docker cp "$c:/app/state/server_guid" state/server_guid >/dev/null 2>&1
      [ -s state/server_guid ] && break
    done
    if [ -s state/server_guid ]; then
      ok "server_guid 从旧 gateway_state 卷迁出(指纹不变) / server_guid migrated from the old volume (fingerprint unchanged)"
    else
      if command -v uuidgen >/dev/null 2>&1; then uuidgen | tr 'A-Z' 'a-z' > state/server_guid
      else cat /proc/sys/kernel/random/uuid > state/server_guid; fi
      ok "生成 state/server_guid(容器指纹另一半) / created state/server_guid (second half of the fingerprint)"
    fi
  else
    ok "复用已有 state/server_guid / reusing state/server_guid"
  fi
  chmod 644 state/server_guid
}

load_images_if_present() {
  banner "[2/7] 镜像 / Images"
  shopt -s nullglob
  local tarballs=( RST-AI-Copilot-for-Prometheus-images*.tar.gz RST-AI-Copilot-for-Prometheus-images*.tgz RST-AI-Copilot-for-Prometheus-images*.tar )
  shopt -u nullglob
  if [ "${#tarballs[@]}" -eq 0 ]; then
    ok "未发现离线镜像包(将使用主机已有镜像或在线拉取) / no image archive found (using local images or pulling)"
    return 0
  fi
  # Load every bundle found, not just the first glob match: the documented
  # upgrade unpacks the new tarball over the same directory, so the old
  # images-1.1.20.tar is still there and sorts before images-1.1.21.tar —
  # loading only [0] re-loaded the OLD image and printed 部署完成 on it.
  local t load_out all_out=''
  for t in "${tarballs[@]}"; do
    say "发现离线包 / loading ${C_BOLD}$t${C_RESET} ..."
    if [[ "$t" =~ \.(gz|tgz)$ ]]; then
      load_out=$(gunzip -c "$t" | docker load) || fail "docker load 失败 / docker load failed"
    else
      load_out=$(docker load < "$t") || fail "docker load 失败 / docker load failed"
    fi
    say "$load_out"
    all_out+="$load_out"$'\n'
  done
  # Capture the newest gateway image tag from the load output so start_stack can
  # pin GATEWAY_IMAGE_TAG in .env — the compose image defaults to :-1.1.0, so
  # without this a 1.1.3 bundle would still start the 1.1.0 tag (wrong/missing image).
  LOADED_GATEWAY_TAG=$(printf '%s\n' "$all_out" \
    | grep -oE 'rst-ai-copilot-for-prometheus-gateway:[^ ]+' | cut -d: -f2- | sort -V | tail -1)
  ok "镜像加载完毕 / images loaded${LOADED_GATEWAY_TAG:+ (gateway tag: $LOADED_GATEWAY_TAG)}"
}

check_existing_env() {
  banner "[3/7] 现状 / Existing install"
  if [ ! -f .env ]; then
    ENV_ACTION='create'
    ok "未发现 .env,将新建 / no .env, creating one"
    return 0
  fi
  warn "已存在 .env / .env exists"
  if ask_yn "保留现有 .env,直接启动? / Keep the existing .env and start?" "N"; then
    ENV_ACTION='keep'
    ok "保留现有 .env / keeping .env"
  else
    ENV_ACTION='replace'
    ok "将备份并覆盖 / will back it up and replace it"
  fi
}

collect_and_write_env() {
  [ "$ENV_ACTION" = 'keep' ] && return 0

  banner "[4/7] 部署选项 / Options"

  say "${C_BOLD}认证方式 / Login${C_RESET}:"
  AUTH_CHOICE=$(choice "选择 / Choose" 1 \
    "网关自带登录(默认) / Built-in login (default)" \
    "SSO(OIDC,需企业版许可 + 客户 IdP) / SSO (OIDC; requires an Enterprise license and your IdP)")

  banner "[5/7] 填写配置 / Configuration"
  # LLM
  local llm_url='' llm_key='' llm_model=''
  say "${C_BOLD}大模型 / LLM${C_RESET}"
  # 可选(D25):不配也能用,查询页退回关键词生成;之后可在「设置」里配。
  if ask_yn "现在配置大模型? / Configure an LLM now? (可稍后在设置里配 / can be set later in Settings)" "Y"; then
    llm_url=$(ask_optional "大模型地址 / LLM endpoint URL" "https://ark.cn-beijing.volces.com/api/v3")
    llm_key=$(ask_secret  "大模型 API key / LLM API key")
    llm_model=$(ask       "模型 id / model id(火山方舟 coding 计划用 ark-code-latest,自建 endpoint 用 ep-xxx)")
  fi

  # 时区:模型理解「今天」「昨天」靠它;不设就是 UTC,国内客户每个日界都会错一天。
  say ""
  local timezone
  timezone=$(ask_optional "时区偏移(模型解释「今天/昨天」用) / UTC offset (how the model reads today/yesterday)" "+08:00")

  # 数据源:客户已有的 Prometheus / Alertmanager / Grafana。留空的项之后可在
  # 「设置 → 数据源连接」里填(会先测连通再保存)。
  say ""
  say "${C_BOLD}数据源 / Data sources${C_RESET}"
  say "  客户已有的 Prometheus / Alertmanager / Grafana;可留空,装完在「设置 → 数据源连接」里填。"
  say "  Your existing Prometheus / Alertmanager / Grafana; leave blank to set them later under Settings → Data sources."
  local prom_url am_url grafana_url grafana_uid
  prom_url=$(ask_optional "Prometheus URL(如 / e.g. http://prometheus.corp.local:9090)" "")
  [ -n "$prom_url" ] && collect_source_auth PROM "Prometheus"
  am_url=$(ask_optional "Alertmanager URL(如 / e.g. http://alertmanager.corp.local:9093)" "")
  [ -n "$am_url" ] && collect_source_auth AM "Alertmanager"
  # Grafana 只用来生成「在 Grafana 中打开」的浏览器跳转链接,网关不调它的 API,
  # 所以没有认证项 —— 跳过去以后用的是运维自己的 Grafana 登录态。
  grafana_url=$(ask_optional "Grafana URL(浏览器能打开的地址,只用于跳转链接 / browser-facing, links only)" "")
  grafana_uid=''
  [ -n "$grafana_url" ] && grafana_uid=$(ask_optional "Grafana 里 Prometheus 数据源的 UID / Prometheus datasource UID in Grafana" "prometheus")

  # Caddy site
  say ""
  say "${C_BOLD}访问入口 / Access address${C_RESET}"
  say "  域名或 IP 均可;证书由 Caddy 内置 CA 签发(自签名),浏览器首次访问会提示。"
  say "  Domain or IP; the certificate comes from Caddy's internal CA (self-signed), so browsers warn at first."
  SITE_ADDR=$(ask "访问域名或 IP / domain or IP (analysts open https://<this>/v2/)")

  # Auth-mode specific
  local oidc_issuer='' oidc_client_id='' oidc_client_secret='' oidc_redirect=''
  local oidc_logout='' oidc_whitelist=''
  local cookie_secret=''

  # 两种认证方式都要管理员口令。不设口令 hash 时,出厂口令只允许从网关所在机器登录;
  # 经 Caddy 进来的都算远程,会被拒。SSO 部署平时用不到它,但许可失效后 SSO 停用、
  # 改回密码登录,管理员要靠它登录去激活新许可。
  local admin_pw=''
  say ""
  say "${C_BOLD}登录 / Login${C_RESET}"
  if [ "$AUTH_CHOICE" = '1' ]; then
    say "  管理员账号 admin 的口令(浏览器登录用;之后可在「用户」页里改)。"
    say "  Password for the admin account (browser login; change it later on the Users page)."
  else
    say "  本地管理员 admin 的口令:许可失效、SSO 停用时用它登录并激活新许可,请妥善保存。"
    say "  Password for the local admin account: if the licence lapses, SSO stops and you sign in with it to activate a new licence. Keep it safe."
  fi
  admin_pw=$(ask_secret_confirm "管理员口令(至少 8 位) / Admin password (8+ chars)")
  while [ "${#admin_pw}" -lt 8 ]; do
    warn "至少 8 位 / at least 8 characters" >&2
    admin_pw=$(ask_secret_confirm "管理员口令(至少 8 位) / Admin password (8+ chars)")
  done

  if [ "$AUTH_CHOICE" != '1' ]; then
    say ""
    say "${C_BOLD}SSO (OIDC)${C_RESET}"
    say "SSO 需要企业版许可;没有企业版许可时请选网关自带登录。"
    say "SSO requires an Enterprise license; without one, choose the built-in login."
    say "在客户 IdP 注册一个 OIDC client,回调 URI 填 / Register an OIDC client at your IdP with redirect URI:"
    say "    ${C_BOLD}https://${SITE_ADDR}/oauth2/callback${C_RESET}"
    say "拿到凭据后填这里 / then enter its credentials:"
    oidc_issuer=$(ask        "OIDC issuer URL(如 / e.g. https://idp.corp.local/realms/corp)")
    oidc_client_id=$(ask     "OIDC client id")
    oidc_client_secret=$(ask_secret "OIDC client secret")
    oidc_redirect="https://${SITE_ADDR}/oauth2/callback"
    # 退出登录要连 IdP 的会话一起结束,否则下次打开又静默登录回来。登出地址取自 IdP
    # 的 discovery 文档;oauth2-proxy 只肯跳到白名单里的主机,所以把它的主机也加上。
    # Signing out must end the IdP session too, or the next visit logs straight back
    # in. The logout URL comes from the IdP's discovery document; oauth2-proxy only
    # redirects to whitelisted hosts, so its host is added as well.
    local end_session; end_session=$(oidc_end_session "$oidc_issuer")
    if [ -n "$end_session" ]; then
      case "$end_session" in
        *\?*) oidc_logout="$end_session" ;;
        *)    oidc_logout="${end_session}?client_id=${oidc_client_id}" ;;
      esac
      oidc_whitelist="${SITE_ADDR%% *},$(url_hostport "$end_session")"
      ok "IdP 登出地址 / IdP logout: $end_session"
    else
      oidc_whitelist="${SITE_ADDR%% *},$(url_hostport "$oidc_issuer")"
      warn "读不到 IdP 的登出地址,按 Keycloak 的路径处理;其他 IdP 请在 .env 里设 OIDC_LOGOUT_URL。IdP 用私有 CA 时可带 CURL_CA_BUNDLE=/path/ca.pem 重跑。" >&2
      warn "Could not read the IdP's logout URL; assuming Keycloak's path. For another IdP set OIDC_LOGOUT_URL in .env. If the IdP uses a private CA, re-run with CURL_CA_BUNDLE=/path/ca.pem." >&2
    fi
  fi

  # ── Generate internal secrets ──
  say ""
  say "${C_BOLD}生成内部密钥 / Generating internal secrets${C_RESET}..."
  local gateway_secret db_pw admin_hash=''
  gateway_secret=$(gen_hex_secret); ok "RST_GATEWAY_SHARED_SECRET"
  ADMIN_TOKEN=$(gen_hex_secret);   ok "RST_ADMIN_TOKEN"
  # compose 里 postgres 服务是常驻的,POSTGRES_PASSWORD 是硬性要求;不生成这一项
  # `docker compose up` 会在插值阶段直接失败。重跑 deploy.sh 时沿用旧口令 ——
  # 数据卷里的库是用旧口令初始化的,换一个新的网关就连不上了。
  db_pw=$(grep -E '^RST_DB_PASSWORD=' .env 2>/dev/null | tail -1 | cut -d= -f2- || true)
  db_pw=${db_pw:-$(gen_hex_secret)}; ok "RST_DB_PASSWORD"

  if [ "$AUTH_CHOICE" = '2' ]; then
    cookie_secret=$(gen_cookie_secret); ok "OAUTH2_PROXY_COOKIE_SECRET"
  fi
  admin_hash=$(admin_password_hash "$admin_pw") || fail "算不出管理员口令 hash(镜像加载了吗?) / Could not hash the admin password (is the gateway image loaded?)"
  ok "RST_ADMIN_PASSWORD_HASH"

  # ── Confirm ──
  banner "确认 / Confirm"
  say "  认证 / Login : $([ "$AUTH_CHOICE" = '1' ] && echo '网关自带登录 / built-in' || echo 'OIDC SSO')"
  say "  Prometheus   : ${prom_url:-(稍后在设置里填 / set later)}"
  say "  Alertmanager : ${am_url:-(稍后在设置里填 / set later)}"
  say "  Grafana      : ${grafana_url:-(未配置 / none)}"
  say "  地址 / URL   : https://${SITE_ADDR}/v2/"
  say "  LLM          : ${llm_model:+$llm_url  ($llm_model)}${llm_model:-(未配置,稍后在设置里填 / set later)}"
  say "  时区 / TZ    : $timezone"
  if [ "$AUTH_CHOICE" = '1' ]; then
    say "  账号 / User  : admin / (刚才设的口令 / the password you just set)"
  else
    say "  OIDC         : $oidc_issuer"
  fi
  say ""
  if ! ask_yn "继续写 .env 并启动? / Write .env and start?" "Y"; then
    fail "已中止,未做任何修改 / Aborted, nothing changed"
  fi

  # ── Backup existing .env ──
  banner "[6/7] 写 .env / Writing .env"
  if [ "$ENV_ACTION" = 'replace' ]; then
    local backup=".env.$(date +%Y%m%d-%H%M%S).bak"
    cp .env "$backup" && ok "备份旧 .env / old .env saved → $backup"
  fi

  # ── Write .env ──
  umask 077
  {
    echo "# Generated by deploy.sh on $(date '+%Y-%m-%d %H:%M:%S')"
    echo "# Re-run deploy.sh to regenerate;手工编辑请知道自己在做什么。"
    echo ""
    echo "# ── LLM ──"
    echo "LLM_API_KEY=$(escape_compose_dollars "$llm_key")"
    echo "LLM_BASE_URL=$(escape_compose_dollars "$llm_url")"
    echo "LLM_MODEL=$(escape_compose_dollars "$llm_model")"
    echo ""
    echo "RST_TIMEZONE=$timezone"
    echo ""
    echo "# ── 网关认证 ──"
    echo "RST_GATEWAY_SHARED_SECRET=$gateway_secret"
    echo "RST_ADMIN_TOKEN=$ADMIN_TOKEN"
    if [ -n "$admin_hash" ]; then
      echo "# scrypt hash 里有 \$,compose 读 .env 会当变量展开,所以写成 \$\$。"
      echo "# 换口令:docker exec rst-ai-copilot-for-prometheus-gateway python -m backend.session_auth '<新口令>',同样把 \$ 双写。"
      echo "RST_ADMIN_PASSWORD_HASH=$(escape_compose_dollars "$admin_hash")"
    fi
    echo ""
    echo "# ── PostgreSQL(compose 自带的 pgvector/pgvector:pg16;账号、审计、报表、通知都在这里)──"
    echo "# 用客户自己的 PostgreSQL 16 + pgvector:改 RST_DB_URL,并只启动 gateway caddy。"
    echo "RST_DB_PASSWORD=$db_pw"
    echo "RST_DB_URL=postgresql://rst:$db_pw@postgres:5432/rst"
    echo ""
    echo "# ── 数据源(留空 = 在「设置 → 数据源连接」里填)──"
    echo "PROMETHEUS_URL=$(escape_compose_dollars "$prom_url")"
    [ -n "$PROM_USER" ]  && echo "PROMETHEUS_USER=$(escape_compose_dollars "$PROM_USER")"
    [ -n "$PROM_PW" ]    && echo "PROMETHEUS_PASSWORD=$(escape_compose_dollars "$PROM_PW")"
    [ -n "$PROM_TOKEN" ] && echo "PROMETHEUS_BEARER_TOKEN=$(escape_compose_dollars "$PROM_TOKEN")"
    echo "ALERTMANAGER_URL=$(escape_compose_dollars "$am_url")"
    [ -n "$AM_USER" ]    && echo "ALERTMANAGER_USER=$(escape_compose_dollars "$AM_USER")"
    [ -n "$AM_PW" ]      && echo "ALERTMANAGER_PASSWORD=$(escape_compose_dollars "$AM_PW")"
    [ -n "$AM_TOKEN" ]   && echo "ALERTMANAGER_BEARER_TOKEN=$(escape_compose_dollars "$AM_TOKEN")"
    echo "GRAFANA_URL=$(escape_compose_dollars "$grafana_url")"
    [ -n "$grafana_uid" ] && echo "GRAFANA_DATASOURCE_UID=$(escape_compose_dollars "$grafana_uid")"
    echo ""
    echo "# ── Caddy (HTTPS) ──"
    echo "CADDY_SITE_ADDRESS=$(escape_compose_dollars "$SITE_ADDR")"
    # Bare-IP access sends no SNI; default_sni needs a single name. Take the
    # first token so a multi-address site address still yields a valid value.
    echo "CADDY_DEFAULT_SNI=${SITE_ADDR%% *}"
    if [ "$AUTH_CHOICE" = '2' ]; then
      echo ""
      echo "# ── SSO (OIDC) ──"
      echo "OIDC_ISSUER_URL=$(escape_compose_dollars "$oidc_issuer")"
      echo "OIDC_CLIENT_ID=$(escape_compose_dollars "$oidc_client_id")"
      echo "OIDC_CLIENT_SECRET=$(escape_compose_dollars "$oidc_client_secret")"
      echo "OAUTH2_PROXY_REDIRECT_URL=$(escape_compose_dollars "$oidc_redirect")"
      echo "OAUTH2_PROXY_COOKIE_SECRET=$cookie_secret"
      echo "OAUTH2_PROXY_COOKIE_SECURE=true"
      echo "OAUTH2_PROXY_REVERSE_PROXY=true"
      echo "OAUTH2_PROXY_SKIP_OIDC_DISCOVERY=false"
      echo "# 退出登录 = 清 oauth2-proxy 的 cookie,再结束 IdP 会话 / sign-out also ends the IdP session"
      [ -n "$oidc_logout" ] && echo "OIDC_LOGOUT_URL=$(escape_compose_dollars "$oidc_logout")"
      echo "OAUTH2_PROXY_WHITELIST_DOMAINS=$(escape_compose_dollars "$oidc_whitelist")"
      echo "# 角色来自 IdP 组;哪个组都不在的人只读 / roles come from IdP groups; everyone else is read-only"
      echo "# RST_RBAC_ADMIN_GROUPS=netops-admins"
      echo "# RST_RBAC_OPERATOR_GROUPS=netops-l1"
      echo "RST_RBAC_DEFAULT_ROLE=viewer"
    fi
    echo ""
    echo "# ── 可选调优(按需取消注释) ──"
    echo "# LLM_TIMEOUT_S=180"
    echo "# RST_PROMETHEUS_VERIFY_TLS=false   # 私有 CA 改用 RST_PROMETHEUS_CA_CERT=/certs/ca.pem"
    echo "# RST_RATELIMIT_GENERATE=30"
    echo "# RST_MASKING_MODE=cloud   # cloud / private / airgapped(离线 + 本地大模型时用)"
  } > .env
  chmod 600 .env
  umask 022
  ok ".env 写入完毕(权限 600) / .env written (mode 600)"
}

start_stack() {
  banner "[7/7] 启动 / Start"

  local compose_file='docker-compose.prod.yml'
  local -a profiles=()

  if [ "$ENV_ACTION" = 'keep' ]; then
    say "复用已有 .env;选 compose 文件 / Keeping .env; choose the compose file:"
    local cf
    cf=$(choice "选择 / Choose" 1 \
      "docker-compose.prod.yml(网关自带登录 / built-in login)" \
      "docker-compose.sso.yml(SSO,需企业版许可 / requires Enterprise)")
    [ "$cf" = '2' ] && compose_file='docker-compose.sso.yml'
    SITE_ADDR=$(   grep -E '^CADDY_SITE_ADDRESS='    .env | cut -d= -f2- || true)
    ADMIN_TOKEN=$( grep -E '^RST_ADMIN_TOKEN='       .env | cut -d= -f2- || true)
  else
    [ "$AUTH_CHOICE" = '2' ] && compose_file='docker-compose.sso.yml'
  fi

  # Every image the compose file starts must already be on this host. Up to
  # 1.1.24 the bundle lacked postgres:16-alpine, so `compose up` went to Docker
  # Hub and an air-gapped customer got "registry-1.docker.io: i/o timeout"
  # with no hint of why. Check first, and say exactly which image is missing.
  local -a missing=()
  local img
  while IFS= read -r img; do
    [ -n "$img" ] || continue
    docker image inspect "$img" >/dev/null 2>&1 || missing+=("$img")
  done < <(docker compose -f "$compose_file" "${profiles[@]}" config --images 2>/dev/null)
  if [ "${#missing[@]}" -gt 0 ]; then
    warn "以下镜像本机没有 / images missing on this host: ${missing[*]}"
    say "  网关、Caddy、PostgreSQL 镜像都在交付包里,缺的话说明交付包不完整或没解压到这个目录。"
    say "  The gateway, Caddy and PostgreSQL images are all in the bundle; a missing one means the bundle is incomplete or unpacked elsewhere."
    say "  在线环境:可以现在从镜像仓库拉取。 / Online: they can be pulled now."
    if ask_yn "现在在线拉取缺失镜像? / Pull the missing images now?" "N"; then
      for img in "${missing[@]}"; do docker pull "$img" || fail "镜像拉取失败 / pull failed: $img"; done
    else
      fail "缺少镜像,中止。离线主机可在有网的机器上 docker pull 后 docker save,再在本机 docker load。 / Missing images, aborting: docker pull + docker save elsewhere, then docker load here."
    fi
  fi

  # existing containers?
  local existing_n
  existing_n=$(docker compose -f "$compose_file" "${profiles[@]}" ps -q 2>/dev/null | grep -c . || true)
  local -a extra_args=()
  if [ "$existing_n" -gt 0 ]; then
    warn "$compose_file 已有 $existing_n 个容器在跑 / $existing_n containers already running"
    if ask_yn "重建并启动(--force-recreate)? / Recreate and start?" "Y"; then
      extra_args=(--force-recreate)
    else
      fail "已中止 / Aborted"
    fi
  fi

  # Pin the image tag to the loaded bundle version. compose defaults to
  # :-1.1.0, so without this a newer bundle would still run the 1.1.0 tag.
  #
  # The tag must be UPDATED, not just written when absent. Writing it only when
  # missing meant the normal upgrade — unpack the new bundle over the same
  # directory, run ./deploy.sh, answer "保留现有 .env" so you don't re-enter the
  # LLM key and data-source passwords — loaded the new image, skipped the already-present
  # key, started the OLD version, and printed 部署完成. The customer then
  # reported bugs fixed in the new release as still present.
  if [ -n "$LOADED_GATEWAY_TAG" ]; then
    local cur_tag
    cur_tag="$(sed -n 's/^GATEWAY_IMAGE_TAG=//p' .env 2>/dev/null | tail -1)"
    if [ -z "$cur_tag" ]; then
      echo "GATEWAY_IMAGE_TAG=$LOADED_GATEWAY_TAG" >> .env
      ok "写入 / set GATEWAY_IMAGE_TAG=$LOADED_GATEWAY_TAG"
    elif [ "$cur_tag" != "$LOADED_GATEWAY_TAG" ]; then
      warn ".env 当前指向 $cur_tag，本次离线包是 $LOADED_GATEWAY_TAG / .env runs $cur_tag, this bundle is $LOADED_GATEWAY_TAG"
      if ask_yn "升级到 / Upgrade to $LOADED_GATEWAY_TAG ?" "Y"; then
        # In-place edit (portable: no sed -i, which differs on BSD/macOS).
        local tmp; tmp="$(mktemp)"
        sed "s/^GATEWAY_IMAGE_TAG=.*/GATEWAY_IMAGE_TAG=$LOADED_GATEWAY_TAG/" .env > "$tmp" \
          && cat "$tmp" > .env && rm -f "$tmp"
        ok "GATEWAY_IMAGE_TAG: $cur_tag → $LOADED_GATEWAY_TAG"
      else
        warn "保持 $cur_tag —— 新加载的 $LOADED_GATEWAY_TAG 镜像不会被启用 / keeping $cur_tag; $LOADED_GATEWAY_TAG will not run"
      fi
    fi
  fi

  # Before compose runs: docker would create the missing mount source itself, as root.
  mkdir -p .updater/public/history 2>/dev/null && chmod 700 .updater && chmod 755 .updater/public .updater/public/history || true
  if [ -n "$UPGRADE_FROM" ] && [ -n "$LOADED_GATEWAY_TAG" ] && [ "$UPGRADE_FROM" != "$LOADED_GATEWAY_TAG" ] \
     && grep -qx "GATEWAY_IMAGE_TAG=$LOADED_GATEWAY_TAG" .env; then
    UPGRADE_STARTED=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    trap 'record_upgrade $?' EXIT
  fi

  say ""
  say "${C_BOLD}启动 / Starting${C_RESET}: docker compose -f $compose_file ${profiles[*]} up -d ${extra_args[*]}"
  if ! docker compose -f "$compose_file" "${profiles[@]}" up -d "${extra_args[@]}"; then
    fail "docker compose up 失败 / failed —— 查 / see 'docker compose logs'"
  fi

  # ── wait for healthy ──
  say ""
  say "等待服务 healthy(最多 90s) / Waiting for healthy services (up to 90s)..."
  local i healthy=0
  for i in $(seq 1 45); do
    local statuses bad total
    statuses=$(docker compose -f "$compose_file" "${profiles[@]}" ps \
      --format '{{.Service}} {{.Health}} {{.State}}' 2>/dev/null)
    total=$(printf '%s\n' "$statuses" | grep -c . || true)
    bad=$(printf '%s\n' "$statuses" \
      | awk 'NF >= 3 && ($3 != "running" || ($2 != "healthy" && $2 != ""))' | wc -l)
    if [ "$total" -gt 0 ] && [ "$bad" = '0' ]; then healthy=1; break; fi
    sleep 2
  done
  if [ "$healthy" = '1' ]; then
    ok "全部服务 running / healthy — all services running / healthy"
  else
    NOT_HEALTHY=1
    warn "部分服务尚未 healthy / some services are not healthy yet —— 查 / see 'docker compose -f $compose_file logs'"
  fi

  # ── final summary ──
  banner "${C_GREEN}部署完成 / Deployment complete${C_RESET}"
  say ""
  # State the version actually running. "部署完成" used to be printed even when
  # the tag hadn't moved, so an upgrade that silently kept the old image looked
  # identical to one that worked.
  local running_tag
  running_tag="$(docker inspect --format '{{.Config.Image}}' rst-ai-copilot-for-prometheus-gateway 2>/dev/null)"
  say "${C_BOLD}运行版本 / Running${C_RESET}: ${running_tag:-未知 / unknown}"
  say ""
  say "${C_BOLD}访问地址 / URL${C_RESET}:"
  say "    https://${SITE_ADDR:-<CADDY_SITE_ADDRESS>}/v2/"
  say ""
  if [ "$AUTH_CHOICE" != '2' ]; then
    say "${C_BOLD}登录 / Login${C_RESET}:"
    if grep -qE '^RST_ADMIN_PASSWORD_HASH=.' .env 2>/dev/null; then
      say "    账号 admin,口令是部署时设的那个 / user admin, the password set during deployment"
    else
      say "    .env 里没有 RST_ADMIN_PASSWORD_HASH —— 浏览器登录会被拒。 / .env has no RST_ADMIN_PASSWORD_HASH: browser logins are refused."
      say "    补一个:docker exec rst-ai-copilot-for-prometheus-gateway python -m backend.session_auth '<口令>',"
      say "    把输出写进 .env(\$ 要双写成 \$\$),然后 docker compose up -d"
      say "    Fix: hash a password with the command above, put it in .env (\$ doubled as \$\$), then docker compose up -d"
    fi
    say ""
  fi
  say "${C_BOLD}管理 token / Admin token${C_RESET}: .env 的 RST_ADMIN_TOKEN(X-RST-Admin-Token 请求头用;不在这里打印 / not printed here)"
  say ""
  say "${C_BOLD}后续 / Next steps${C_RESET}:"
  say "    1. 浏览器打开上面的地址,接受自签名证书(要换自有证书改 Caddyfile)"
  say "       Open the URL and accept the self-signed certificate (use your own via the Caddyfile)."
  say "    2. 以 admin 登录 → 侧栏「产品激活」/v2/license:开源版无需激活;在线激活粘贴 license key 点「激活」;"
  say "       离线激活(企业版)复制主机指纹换取 .lic 文件后上传。"
  say "       Log in as admin → License (/v2/license): the open source edition needs none; Online: paste the license key"
  say "       and click Activate; Offline (Enterprise): copy the host fingerprint, get a .lic file for it, upload it."
  say "    3. 「设置 → 数据源连接」核对 Prometheus / Alertmanager / Grafana,再看脱敏档位与审计 — Settings: check the data sources, then masking and audit."
  say "    文档 / Docs: docs/DEPLOYMENT.md (中文), docs/DEPLOYMENT.en.md (English)"
  say ""
  say "${C_BOLD}排障 / Troubleshooting${C_RESET}:"
  say "    docker compose -f $compose_file ${profiles[*]} ps"
  say "    docker compose -f $compose_file ${profiles[*]} logs gateway caddy"
  say ""
}

# The notes of every version from the installed one to this bundle.
show_upgrade_notes() {
  local to; to=$(compose_default_tag)
  UPGRADE_FROM=$(installed_version)
  if [ -z "$UPGRADE_FROM" ] || ! is_version "$to" || [ "$UPGRADE_FROM" = "$to" ]; then UPGRADE_FROM=''; return 1; fi
  bash deploy/rst-update.sh --notes "$UPGRADE_FROM" "$to" docs/RELEASE-NOTES.md || true
}

# The console's update history. Without the right to write .updater, the gateway only
# notes the version change itself (backend/release_history.py).
record_upgrade() {  # record_upgrade EXIT_CODE — from the EXIT trap
  local rc=$1 msg=$FAIL_REASON method=offline
  # Slow is not failed: the new version is in place and this run ends with a warning.
  if [ "$rc" = 0 ] && [ "$NOT_HEALTHY" = 1 ]; then msg='some services were not healthy within 90 s'; fi
  [ "${RST_DEPLOY_METHOD:-}" != cli ] || method=cli
  bash deploy/rst-update.sh --record "$method" "$rc" "$UPGRADE_FROM" "$LOADED_GATEWAY_TAG" \
    "$(installed_version)" "$UPGRADE_STARTED" docs/RELEASE-NOTES.md "$msg" >/dev/null 2>&1 || true
}

# ───────────────────────────── main ─────────────────────────────
usage() {
  cat <<EOF
deploy.sh — 交互式部署 RST AI Copilot for Prometheus / interactive deployment

用法 / Usage: ./deploy.sh [--notes] [--help]

无参数:走完整交互流程(预检 → 镜像加载 → 现状 → 配置 → 写 .env → 启动)
No arguments: the full interactive flow (preflight → images → existing install → options → .env → start)
--notes: 只看从当前版本到这个包的更新说明,不做任何改动 / print the release notes from the installed version to this bundle, change nothing
--help : 显示本帮助 / show this help

要求 / Requirements (target host):
  • bash 4+
  • Docker Engine 24+ 与 / and Docker Compose v2
  • 同目录下有 / in this directory: docker-compose.prod.yml / docker-compose.sso.yml / Caddyfile / .env.example

离线交付:若同目录有 RST-AI-Copilot-for-Prometheus-images*.tar.gz / .tgz / .tar,自动 docker load。
Offline: RST-AI-Copilot-for-Prometheus-images*.tar.gz / .tgz / .tar in this directory are docker-loaded automatically.
EOF
}

case "${1:-}" in
  -h|--help) usage; exit 0 ;;
  --notes) show_upgrade_notes || say "没有可更新的内容:新装,或已是这个版本 / Nothing to update: a new install, or already this version ($(compose_default_tag))"
           exit 0 ;;
esac

banner "${C_BOLD}RST AI Copilot for Prometheus${C_RESET} — 交互式部署 / interactive deployment ($(compose_default_tag))"

preflight
show_upgrade_notes || true
load_images_if_present
check_existing_env
collect_and_write_env
start_stack
