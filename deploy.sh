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

# oauth2-proxy only decodes URL-safe base64. With a + or / in it (3 secrets out of 4) it
# takes the text itself for the key, finds 44 bytes instead of 32 and refuses to start.
gen_cookie_secret() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -base64 32 | tr '+/' '-_' | tr -d '\n'
  else
    head -c 32 /dev/urandom | base64 | tr '+/' '-_' | tr -d '\n'
  fi
}

compose_default_tag() {  # docker-compose.prod.yml 里 image: 的默认 tag,即这个包的版本
  sed -n 's/.*rst-ai-copilot-for-prometheus-gateway:\${GATEWAY_IMAGE_TAG:-\([^}]*\)}.*/\1/p' docker-compose.prod.yml | head -1
}

is_version() { [[ "$1" =~ ^[0-9]+(\.[0-9]+)*$ ]]; }

newer() { [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1)" = "$1" ]; }  # $1 > $2

env_value() {  # 现有 .env 里一个键的值(最后一行为准,去掉引号)
  sed -n "s/^$1=//p" .env 2>/dev/null | tail -1 | tr -d '\r' | sed -E "s/^([\"'])(.*)\1$/\2/"
}

installed_version() {  # the version this directory runs now; empty on a new install
  local v c
  # The container first: an old .env may have no tag (it then follows the compose default).
  for c in rst-ai-copilot-for-prometheus-gateway rst-ai-copilot-for-prometheus-sso-gateway \
           rst-prometheus-ai-copilot-gateway rst-prometheus-ai-copilot-sso-gateway; do
    v=$(docker inspect --format '{{.Config.Image}}' "$c" 2>/dev/null) || continue
    v="${v##*:}"; is_version "$v" && { printf '%s' "$v"; return 0; }
  done
  v=$(env_value GATEWAY_IMAGE_TAG)
  # No container and no .env (removed, or lost): what the last update or deploy.sh recorded.
  [ -n "$v" ] || v=$(sed -n 's/.*"installed_version":"\([^"]*\)".*/\1/p' .updater/installed.json 2>/dev/null | head -1)
  is_version "$v" && printf '%s' "$v"
  return 0
}

gateway_image() {  # 本机有的网关镜像:先要启动的版本,再是这个包的、已装的
  local t
  for t in "$TARGET_TAG" "$(compose_default_tag)" "$INSTALLED_TAG"; do
    [ -n "$t" ] && docker image inspect "rst-ai-copilot-for-prometheus-gateway:$t" >/dev/null 2>&1 && break
  done
  printf 'rst-ai-copilot-for-prometheus-gateway:%s' "${t:-$(compose_default_tag)}"
}

# ───────────────────────────── 两套部署 / the two stacks ─────────────────────────────
# prod(网关自带登录)和 sso 各有一套数据卷和容器名,同一时间只跑一套。直接换 compose 文件
# 会起一个空的、未激活的网关,所以切换时要把数据复制过去(plan_switch / switch_stack)。
# Each stack has its own volumes and container names; only one runs at a time. Starting the
# other compose file as is means an empty, unactivated gateway, so a switch copies the data.
other_stack() { [ "$1" = sso ] && printf prod || printf sso; }
stack_file()  { printf 'docker-compose.%s.yml' "$1"; }
stack_label() { [ "$1" = sso ] && printf 'SSO' || printf '网关自带登录 / built-in login'; }

own_database() {  # .env 的 RST_DB_URL 指向客户自己的 PostgreSQL,不是自带的 / not the bundled one
  local host; host=$(own_database_host)
  [ -n "$(env_value RST_DB_URL)" ] || return 1
  ! { printf 'postgres\n'; stack_containers prod postgres; stack_containers sso postgres; } | grep -xF -- "$host" >/dev/null
}
own_database_host() {  # RST_DB_URL 的主机,不含账号口令 / the host only: the URL holds a password
  local h; h=$(env_value RST_DB_URL)
  h="${h#*://}"; h="${h%%[/?]*}"; h="${h##*@}"; printf '%s' "${h%:*}"
}

stack_containers() {  # <stack> [service...] —— 容器名,含 0.2.0 改名前的
  local infix='' p c; [ "$1" = sso ] && infix='-sso'; shift
  [ $# -gt 0 ] || set -- caddy oauth2-proxy gateway keycloak openldap postgres
  for p in rst-ai-copilot-for-prometheus rst-prometheus-ai-copilot; do
    for c in "$@"; do printf '%s\n' "$p$infix-$c"; done
  done
}

compose_project() {  # compose 的项目名,也就是数据卷名的前缀;默认取目录名
  local n="${COMPOSE_PROJECT_NAME:-}"
  [ -n "$n" ] || n=$(env_value COMPOSE_PROJECT_NAME)
  [ -n "$n" ] || n=$(basename "$PWD")
  printf '%s' "$n" | tr 'A-Z' 'a-z' | tr -cd 'a-z0-9_-' | sed 's/^[_-]*//'
}
stack_volume() {  # <stack> <pg_data|gateway_state|caddy_data|caddy_config>
  local infix=''; [ "$1" = sso ] && infix='sso_'
  printf '%s_%s%s' "$PROJECT" "$infix" "$2"
}
helper_image() { sed -n 's/^ *image: *\(pgvector\/pgvector:[^[:space:]]*\).*/\1/p' docker-compose.prod.yml | head -1; }

volume_has_data() {  # <volume>;查不了时按「有数据」处理 / unreadable counts as data
  local out
  docker volume inspect "$1" >/dev/null 2>&1 || return 1
  out=$(docker run --rm --pull never --network none --user 0:0 --entrypoint sh -v "$1:/v:ro" "$(helper_image)" \
    -c 'ls -A /v' 2>/dev/null) || return 0
  [ -n "$out" ]
}
stack_has_data() {  # <stack>:数据库或网关状态
  volume_has_data "$(stack_volume "$1" pg_data)" || volume_has_data "$(stack_volume "$1" gateway_state)"
}

detect_stack() {  # 正在跑的,否则上次用的那套;新装为空 / the running stack, else the last one used
  local s c st rec have=''
  for s in prod sso; do
    for c in $(stack_containers "$s" gateway); do
      st=$(docker inspect --format '{{.State.Running}}' "$c" 2>/dev/null) || continue
      [ "$st" = true ] && { printf '%s' "$s"; return 0; }
      case "$have" in *"$s"*) ;; *) have+="$s" ;; esac
    done
  done
  case "$have" in prod|sso) printf '%s' "$have"; return 0 ;; esac
  # 没复制完的那套不算 / the target of an unfinished copy is not in use
  rec=$(cat .updater/switching 2>/dev/null)
  case "$rec" in prod|sso) other_stack "$rec"; return 0 ;; esac
  rec=$(cat .updater/stack 2>/dev/null)
  case "$rec" in prod|sso) printf '%s' "$rec"; return 0 ;; esac
  have=''
  for s in prod sso; do
    docker volume inspect "$(stack_volume "$s" gateway_state)" >/dev/null 2>&1 && have+="$s"
  done
  case "$have" in prod|sso) printf '%s' "$have"; return 0 ;; esac
  if [ -n "$(env_value OIDC_ISSUER_URL)" ]; then printf sso
  elif [ -f .env ] || [ -n "$have" ]; then printf prod; fi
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
INSTALLED_TAG=''        # 运行这个脚本之前装的版本 / the version installed before this run
TARGET_TAG=''           # 这次要启动的版本 / the version this run starts
PROJECT=''              # compose project name = volume name prefix
LAST_STACK=''           # prod | sso | '' (new install), see detect_stack
STACK=''                # prod | sso: what this run starts
SWITCH=''               # copy | plain: this run changes stacks (plan_switch)
SWITCH_BUSY=0           # 1 while the services are down for the copy
SWITCH_STOPPED=()       # containers stopped for the switch
STOPPED_LIST=.updater/switch-stopped   # the same on disk, until the switch is done: a killed run can't start them
SWITCH_CREATED=()       # volumes this run is filling
DB_PW_MARK=.updater/db-password-reset  # .<stack>: that stack's database still has the password of a lost .env
UPGRADE_FROM=''         # the version this run replaces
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
  # The documented upgrade unpacks the new tarball over the same directory, and an online
  # update leaves the archive of the version before it: only this bundle's own image counts.
  # Loading an older one (and pinning its tag) put the old gateway on a migrated database.
  local t v load_out want; want=$(compose_default_tag)
  for t in "${tarballs[@]}"; do
    if [[ "$t" =~ images-([0-9]+(\.[0-9]+)*)\.(tar|tar\.gz|tgz)$ ]]; then
      v="${BASH_REMATCH[1]}"
      if is_version "$want" && [ "$v" != "$want" ]; then
        say "跳过 $t:不是这个包的版本($want) / skipping $t: not this bundle's version ($want)"
        continue
      fi
    fi
    say "发现离线包 / loading ${C_BOLD}$t${C_RESET} ..."
    if [[ "$t" =~ \.(gz|tgz)$ ]]; then
      load_out=$(gunzip -c "$t" | docker load) || fail "docker load 失败 / docker load failed"
    else
      load_out=$(docker load < "$t") || fail "docker load 失败 / docker load failed"
    fi
    say "$load_out"
  done
  ok "镜像就绪 / images ready"
}

check_existing_env() {
  banner "[3/7] 现状 / Existing install"
  if [ ! -f .env ]; then
    ENV_ACTION='create'
    if stack_has_data prod || stack_has_data sso; then
      warn "没有 .env,但以前的安装留有数据卷(${PROJECT}_*) / no .env, but volumes of an earlier install exist (${PROJECT}_*)"
      say "  有 .env 的备份(.env.*.bak,或 scripts/backup.sh 的 host-files)就先放回来再运行:数据源、大模型、SSO 的配置都在里面。"
      say "  没有也能继续:沿用原来的数据,数据库口令换成新生成的。"
      say "  If you have a copy of .env (.env.*.bak, or host-files from scripts/backup.sh), put it back first: it holds the"
      say "  data-source, model and SSO settings. Without one you can go on: the data is kept, the database gets a new password."
      if [ -n "$INSTALLED_TAG" ]; then
        say "  上次的版本 / last version: $INSTALLED_TAG"
      else
        warn "不知道上次运行的版本。如果比这个包($(compose_default_tag))新,请换成那个版本的交付包:旧版本读不了新的表结构。"
        warn "The last version is unknown. If it was newer than this bundle ($(compose_default_tag)), use that version's bundle: an older gateway can't read a newer schema."
      fi
      ask_yn "用现有数据继续? / Go on with the existing data?" "N" || fail "已中止,未做任何修改 / Aborted, nothing changed"
    else
      ok "未发现 .env,将新建 / no .env, creating one"
    fi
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

choose_stack() {
  banner "[4/7] 部署选项 / Options"
  local def=1; [ "$LAST_STACK" = sso ] && def=2
  [ -z "$LAST_STACK" ] || say "现在是 / currently: $(stack_label "$LAST_STACK")($(stack_file "$LAST_STACK"))"
  say "${C_BOLD}认证方式 / Login${C_RESET}:"
  AUTH_CHOICE=$(choice "选择 / Choose" "$def" \
    "网关自带登录 / Built-in login (docker-compose.prod.yml)" \
    "SSO(OIDC,需企业版许可 + 客户 IdP) / SSO (OIDC; requires an Enterprise license and your IdP; docker-compose.sso.yml)")
  STACK=prod; [ "$AUTH_CHOICE" = '2' ] && STACK=sso
  plan_switch
}

plan_switch() {  # 换部署方式时先问清楚数据怎么办;这里不做任何改动 / decides, changes nothing
  local other k v current=0 target=0
  other=$(other_stack "$STACK")
  stack_has_data "$other" && current=1
  stack_has_data "$STACK" && target=1
  [ "$current" = 1 ] || [ "$LAST_STACK" = "$other" ] || return 0
  if [ "$LAST_STACK" = "$STACK" ] && [ "$target" = 1 ]; then
    say "  提示:另一套部署($(stack_file "$other"))也留有数据,这次不用它。见 docs/DEPLOYMENT.md §13.5。"
    say "  Note: the other stack ($(stack_file "$other")) has data too; it is not used here. See docs/DEPLOYMENT.en.md §13.5."
    return 0
  fi

  warn "部署方式要从 $(stack_file "$other") 换成 $(stack_file "$STACK");两套各有自己的数据卷。"
  warn "This changes the stack from $(stack_file "$other") to $(stack_file "$STACK"); each has its own volumes."
  if [ "$STACK" = sso ] && [ "$ENV_ACTION" = 'keep' ] && [ -z "$(env_value OIDC_ISSUER_URL)" ]; then
    fail "现有 .env 里没有 OIDC 配置,SSO 起不来。重新运行,选择覆盖 .env(旧文件会备份,数据库口令沿用)。未做任何修改。 / .env has no OIDC settings, so SSO can't start. Run this again and let it replace .env (the old file is saved, the database password kept). Nothing changed."
  fi

  if own_database; then
    say "  数据库是你们自己的($(own_database_host)),两套部署都连它,不用复制。"
    say "  The database is your own ($(own_database_host)); both stacks use it, so it is not copied."
  fi

  if [ "$target" = 1 ]; then
    local -a vols=()
    for k in pg_data gateway_state caddy_data caddy_config; do
      v=$(stack_volume "$STACK" "$k"); docker volume inspect "$v" >/dev/null 2>&1 && vols+=("$v")
    done
    if [ "$(cat .updater/switching 2>/dev/null)" = "$STACK" ]; then
      warn "$(stack_file "$STACK") 的卷是上次没复制完的,不能用。 / The volumes of $(stack_file "$STACK") are an unfinished copy and can't be used."
      start_stopped
    else
      warn "$(stack_file "$STACK") 的卷里已有另一份数据(以前用过,或上次切换的原数据),不是现在这份,也不会被覆盖。"
      warn "The volumes of $(stack_file "$STACK") already hold another set of data (used before, or the originals of an earlier switch). It is not the current data and is never overwritten."
      if ask_yn "就用那份旧数据启动? / Start with that older data?" "N"; then SWITCH=plain; return 0; fi
    fi
    say "  要把现在的数据带过去,先备份,再删掉那份,然后重新运行 ./deploy.sh:"
    say "  To take the current data along, back up, remove that other set, then run ./deploy.sh again:"
    say "    bash scripts/backup.sh"
    say "    docker volume rm ${vols[*]}"
    fail "已中止,未做任何修改 / Aborted, nothing changed"
  fi
  if [ "$current" = 0 ]; then SWITCH=plain; return 0; fi

  say "  会停掉现在的服务,把数据库、网关状态(含许可激活)和 Caddy 证书复制到 $(stack_file "$STACK") 的空卷里,"
  say "  逐字节核对后再启动;原来的卷保留。数据多时停机较久,磁盘要放得下两份。"
  say "  The running services are stopped, and the database, the gateway state (license activation included) and the Caddy"
  say "  certificates are copied into the empty volumes of $(stack_file "$STACK") and compared before the start. The original"
  say "  volumes stay. Large databases mean a longer downtime, and the disk must hold both copies."
  if ask_yn "停止服务并复制数据? / Stop the services and copy the data?" "Y"; then SWITCH=copy; return 0; fi
  if ask_yn "不带数据,从空的开始? / Start empty, without the data?" "N"; then SWITCH=plain; return 0; fi
  fail "已中止,未做任何修改 / Aborted, nothing changed"
}

# 要启动的版本:只看这个包(compose 里的默认 tag),不看目录里有哪些旧镜像包。
# The version to start: this bundle's (the compose default), never lower than the
# installed one unless the operator says so.
decide_version() {
  local bundle known cur
  bundle=$(compose_default_tag); cur=$(env_value GATEWAY_IMAGE_TAG)
  TARGET_TAG="$bundle"
  known="$INSTALLED_TAG"
  if is_version "$cur" && { [ -z "$known" ] || newer "$cur" "$known"; }; then known="$cur"; fi
  if [ -n "$known" ] && is_version "$bundle" && newer "$known" "$bundle"; then
    warn "已装的是 $known,这个目录里的交付包是 $bundle,更旧。数据库已是新版本的表结构,旧版本不保证能用。"
    warn "$known is installed; the bundle in this directory is $bundle, which is older. The database already has the newer schema, which an older version may not read."
    if ask_yn "降级到 / Downgrade to $bundle ?" "N"; then return 0; fi
    TARGET_TAG="$known"
    ok "保持 / keeping $known"
  elif [ "$ENV_ACTION" = 'keep' ] && [ -n "$cur" ] && [ "$cur" != "$bundle" ]; then
    warn ".env 当前指向 $cur，这个包是 $bundle / .env runs $cur, this bundle is $bundle"
    if ! docker image inspect "rst-ai-copilot-for-prometheus-gateway:$bundle" >/dev/null 2>&1; then
      TARGET_TAG="$cur"
      warn "本机没有 $bundle 的镜像,保持 $cur / no $bundle image on this host, keeping $cur"
    elif ! ask_yn "升级到 / Upgrade to $bundle ?" "Y"; then
      TARGET_TAG="$cur"
      warn "保持 $cur —— $bundle 不会被启用 / keeping $cur; $bundle will not run"
    fi
  fi
}

set_env_tag() {  # 把要启动的版本写进 .env
  local tmp
  if grep -q '^GATEWAY_IMAGE_TAG=' .env; then
    # In-place edit (portable: no sed -i, which differs on BSD/macOS).
    tmp="$(mktemp)"
    sed "s/^GATEWAY_IMAGE_TAG=.*/GATEWAY_IMAGE_TAG=$TARGET_TAG/" .env > "$tmp" && cat "$tmp" > .env && rm -f "$tmp"
  else
    echo "GATEWAY_IMAGE_TAG=$TARGET_TAG" >> .env
  fi && ok "GATEWAY_IMAGE_TAG=$TARGET_TAG"
}

copy_volume() {  # <from> <to> <compose 里的卷名>
  # 带上 compose 的标签,compose 才认它是自己的卷。
  docker volume inspect "$2" >/dev/null 2>&1 \
    || docker volume create --label "com.docker.compose.project=$PROJECT" \
         --label "com.docker.compose.volume=$3" "$2" >/dev/null || return 1
  SWITCH_CREATED+=("$2")
  docker run --rm --pull never --name "rst-copy-$$" --network none --user 0:0 --entrypoint sh \
    -v "$1:/from:ro" -v "$2:/to" "$(helper_image)" \
    -c 'cp -a /from/. /to/ && diff -r --no-dereference /from /to >/dev/null && sync'
}

clear_leftover_copy() {  # deploy.sh 被 kill 后,复制用的容器可能还在 / may outlive a killed run
  local c
  for c in $(docker ps -a --filter name=rst-copy- --format '{{.Names}}' 2>/dev/null); do
    [ ! -d "/proc/${c#rst-copy-}" ] \
      || fail "另一个 deploy.sh 正在复制数据(容器 $c),等它结束。确认没有的话:docker rm -f $c / another deploy.sh is copying data (container $c); wait for it. If there is none: docker rm -f $c"
    docker rm -f "$c" >/dev/null 2>&1
  done
}

start_stopped() {  # 启动切换时停掉的容器,包括上次被中断的那次 / also those an interrupted run left stopped
  [ -f "$STOPPED_LIST" ] || return 0
  local c; local -a names=()
  for c in $(stack_containers prod) $(stack_containers sso); do
    grep -qxF -- "$c" "$STOPPED_LIST" && docker inspect "$c" >/dev/null 2>&1 && names+=("$c")
  done
  if [ "${#names[@]}" -eq 0 ]; then
    warn "没有需要重新启动的服务 / there were no services to start"
  elif docker start "${names[@]}" >/dev/null 2>&1; then
    ok "原来的服务已重新启动 / the previous services were started again: ${names[*]}"
  else
    warn "原来的服务没能全部启动,请手动执行 / not all previous services could be started, run: docker start ${names[*]}"
    return 0
  fi
  rm -f "$STOPPED_LIST"
}

undo_switch() {  # 复制没成:删掉没复制完的卷,原来的服务照旧起来
  docker rm -f "rst-copy-$$" >/dev/null 2>&1
  if [ "${#SWITCH_CREATED[@]}" -eq 0 ] || docker volume rm "${SWITCH_CREATED[@]}" >/dev/null 2>&1; then rm -f .updater/switching; fi
  warn "没有切换,原数据未动 / Not switched; the original data is untouched"
  start_stopped
  SWITCH_BUSY=0
}

switch_stack() {
  [ -n "$SWITCH" ] || return 0
  local other c k src dst
  other=$(other_stack "$STACK")
  # .env 填得不全要在停服务之前发现 / find an incomplete .env before anything stops
  docker compose -f "$(stack_file "$STACK")" config -q \
    || fail "$(stack_file "$STACK") 的配置不完整(见上),原来的服务没有动 / configuration incomplete (see above); the running services were not touched"
  for c in $(stack_containers "$other") $(stack_containers "$STACK"); do
    case "$(docker inspect --format '{{.State.Running}}' "$c" 2>/dev/null)" in
      true) SWITCH_STOPPED+=("$c") ;;
      false) grep -qxF -- "$c" "$STOPPED_LIST" 2>/dev/null && SWITCH_STOPPED+=("$c") ;;   # by an interrupted run
    esac
  done
  { [ "${#SWITCH_STOPPED[@]}" -eq 0 ] || printf '%s\n' "${SWITCH_STOPPED[@]}"; } > "$STOPPED_LIST" \
    || fail "写不了 .updater,原来的服务没有动 / cannot write .updater; the running services were not touched"
  if [ "$SWITCH" = copy ]; then
    printf '%s\n' "$STACK" > .updater/switching || fail "写不了 .updater,原来的服务没有动 / cannot write .updater; the running services were not touched"
  fi
  SWITCH_BUSY=1   # on_exit → undo_switch
  if [ "${#SWITCH_STOPPED[@]}" -gt 0 ]; then
    say "停止 / stopping: ${SWITCH_STOPPED[*]}"
    docker stop -t 60 "${SWITCH_STOPPED[@]}" >/dev/null || fail "停不掉原来的服务 / could not stop the running services"
  fi
  if [ "$SWITCH" = copy ]; then
    for k in pg_data gateway_state caddy_data; do
      src=$(stack_volume "$other" "$k"); dst=$(stack_volume "$STACK" "$k")
      if [ "$k" = pg_data ] && own_database; then
        ok "数据库不复制:两套都连你们自己的 PostgreSQL / database not copied: both stacks use your own PostgreSQL ($(own_database_host))"
        continue
      fi
      if ! volume_has_data "$src"; then
        [ "$k" != pg_data ] || warn "$src 不存在或是空的,没有数据库可复制,新的一套从空库开始 / is empty or missing: no database to copy, the new stack starts with an empty one"
        continue
      fi
      volume_has_data "$dst" && { [ "$k" = caddy_data ] && continue; fail "$dst 不是空的 / is not empty"; }
      [ -z "$(docker ps -q --filter "volume=$src"; docker ps -q --filter "volume=$dst")" ] \
        || fail "还有容器在用 / still in use by a container: $src, $dst"
      say "复制 / copying: $src → $dst ..."
      copy_volume "$src" "$dst" "${dst#"${PROJECT}_"}" || fail "复制失败(磁盘空间?) / copy failed (disk space?): $src"
    done
    # 口令还没改过来的库,复制过去的也一样 / the copy has the old password too
    if [ -e "$DB_PW_MARK.$other" ]; then : > "$DB_PW_MARK.$STACK" || fail "写不了 .updater / cannot write .updater"; fi
    ok "数据已复制并核对 / data copied and compared"
  fi
  [ "$(cat .updater/switching 2>/dev/null)" != "$STACK" ] || rm -f .updater/switching
  SWITCH_BUSY=0
  # From here on this stack is the current one, even if its first start fails. The old
  # containers hold no data; compose would otherwise recreate them (same service names).
  printf '%s\n' "$STACK" 2>/dev/null > .updater/stack || true
  rm -f "$STOPPED_LIST"
  for c in $(stack_containers "$other"); do docker rm "$c" >/dev/null 2>&1; done
  return 0
}

# .env 丢了,库还在:库里是旧口令。容器内走本地 socket 不要口令,把它改成新 .env 里的。
# 标记在写 .env 之前落盘,改成功才删:中途停了,下次运行接着改。
# The mark is on disk before .env is written and goes once the password is set, so a run that
# stops in between is made up for by the next one.
reset_db_password() {
  [ -e "$DB_PW_MARK.$STACK" ] && ! own_database || return 0
  local pg pw user i up=0 q="'"
  pg=$(stack_containers "$STACK" postgres | head -1); user=$(env_value RST_DB_USER); user="${user:-rst}"
  pw=$(env_value RST_DB_PASSWORD); pw="${pw//\$\$/\$}"; pw="${pw//"$q"/$q$q}"   # as compose reads it, then as SQL
  say "更新现有数据库的口令 / giving the existing database the new password ..."
  docker compose -f "$(stack_file "$STACK")" up -d postgres || fail "PostgreSQL 起不来 / PostgreSQL did not start"
  for i in $(seq 1 60); do
    docker exec "$pg" pg_isready -q -U "$user" && { up=1; break; }
    sleep 1
  done
  [ "$up" = 1 ] && printf "ALTER ROLE \"%s\" PASSWORD '%s';\n" "$user" "$pw" \
    | docker exec -i "$pg" psql -q -v ON_ERROR_STOP=1 -U "$user" -d postgres >/dev/null \
    || fail "改不了现有数据库的口令;请找回原来的 .env / could not set the database password; restore the original .env"
  rm -f "$DB_PW_MARK.$STACK"
  ok "RST_DB_PASSWORD"
}

collect_and_write_env() {
  [ "$ENV_ACTION" = 'keep' ] && return 0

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
  local gateway_secret db_pw db_url db_user db_name db_lost=0 admin_hash='' project_name s
  project_name=$(env_value COMPOSE_PROJECT_NAME)   # 卷名跟着它走,不能丢 / it names the volumes
  gateway_secret=$(gen_hex_secret); ok "RST_GATEWAY_SHARED_SECRET"
  ADMIN_TOKEN=$(gen_hex_secret);   ok "RST_ADMIN_TOKEN"
  # compose 里 postgres 服务是常驻的,POSTGRES_PASSWORD 是硬性要求;不生成这一项
  # `docker compose up` 会在插值阶段直接失败。重跑 deploy.sh 时沿用旧口令 ——
  # 数据卷里的库是用旧口令初始化的,换一个新的网关就连不上了。
  db_pw=$(grep -E '^RST_DB_PASSWORD=' .env 2>/dev/null | tail -1 | cut -d= -f2- || true)
  if [ -z "$db_pw" ]; then
    db_pw=$(gen_hex_secret); db_lost=1
  fi
  ok "RST_DB_PASSWORD"
  # 数据库连到哪里也不能丢:换成自带的空库,看起来就像数据没了。原样写回(已经转义过)。
  # Where the database is must survive too: the bundled, empty one would look like lost data. Written back as it was.
  db_user=$(env_value RST_DB_USER); db_name=$(env_value RST_DB_NAME)
  db_url="postgresql://${db_user:-rst}:$db_pw@postgres:5432/${db_name:-rst}"
  if own_database; then
    db_url=$(sed -n 's/^RST_DB_URL=//p' .env | tail -1 | tr -d '\r')
    ok "RST_DB_URL 沿用:你们自己的 PostgreSQL / kept: your own PostgreSQL ($(own_database_host))"
  fi
  [ -z "$db_user$db_name" ] || ok "RST_DB_USER / RST_DB_NAME 沿用 / kept: ${db_user:-rst} / ${db_name:-rst}"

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

  if [ "$db_lost" = 1 ]; then
    for s in prod sso; do   # see reset_db_password
      volume_has_data "$(stack_volume "$s" pg_data)" || continue
      mkdir -p .updater && chmod 700 .updater && : > "$DB_PW_MARK.$s" \
        || fail "写不了 .updater,没有写 .env / cannot write .updater; .env was not written"
    done
  fi

  # ── Write .env ──
  umask 077
  {
    echo "# Generated by deploy.sh on $(date '+%Y-%m-%d %H:%M:%S')"
    echo "# Re-run deploy.sh to regenerate;手工编辑请知道自己在做什么。"
    echo ""
    [ -z "$project_name" ] || printf 'COMPOSE_PROJECT_NAME=%s\n\n' "$project_name"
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
    [ -z "$db_user" ] || echo "RST_DB_USER=$db_user"
    [ -z "$db_name" ] || echo "RST_DB_NAME=$db_name"
    printf 'RST_DB_URL=%s\n' "$db_url"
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
    echo "# RST_PROM_RULES_DIR=/app/prom-rules   # 规则写回 Prometheus,步骤见 docs/DEPLOYMENT.md §8 / rule write-back"
    echo "# RST_MASKING_MODE=cloud   # cloud / private / airgapped(离线 + 本地大模型时用)"
  } > .env
  chmod 600 .env
  umask 022
  ok ".env 写入完毕(权限 600) / .env written (mode 600)"
}

start_stack() {
  banner "[7/7] 启动 / Start"

  local compose_file; compose_file=$(stack_file "$STACK")
  if [ "$ENV_ACTION" = 'keep' ]; then
    SITE_ADDR=$(   grep -E '^CADDY_SITE_ADDRESS='    .env | cut -d= -f2- || true)
    ADMIN_TOKEN=$( grep -E '^RST_ADMIN_TOKEN='       .env | cut -d= -f2- || true)
    # Up to 0.3.0 the generated secret could hold + or /: same key, spelled the way oauth2-proxy reads it.
    if [ "$STACK" = sso ] && grep -qE '^OAUTH2_PROXY_COOKIE_SECRET=.*[+/]' .env; then
      sed -i.cookie.bak '/^OAUTH2_PROXY_COOKIE_SECRET=/s#[+]#-#g;/^OAUTH2_PROXY_COOKIE_SECRET=/s#/#_#g' .env && rm -f .env.cookie.bak
      ok "OAUTH2_PROXY_COOKIE_SECRET 已改为 oauth2-proxy 能读的写法 / rewritten so that oauth2-proxy can read it"
    fi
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
  done < <(GATEWAY_IMAGE_TAG="$TARGET_TAG" docker compose -f "$compose_file" config --images 2>/dev/null)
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

  # existing containers? (On a switch they are the other stack's, and already dealt with.)
  local existing_n=0
  [ -n "$SWITCH" ] || existing_n=$(docker compose -f "$compose_file" ps -q 2>/dev/null | grep -c . || true)
  local -a extra_args=()
  if [ "$existing_n" -gt 0 ]; then
    warn "$compose_file 已有 $existing_n 个容器在跑 / $existing_n containers already running"
    if ask_yn "重建并启动(--force-recreate)? / Recreate and start?" "Y"; then
      extra_args=(--force-recreate)
    else
      fail "已中止 / Aborted"
    fi
  fi

  # Pin the version. The tag must be UPDATED, not just written when absent: an upgrade that
  # kept .env used to load the new image, start the OLD version and print 部署完成.
  set_env_tag || fail "写不了 .env / cannot write .env"

  # Before compose runs: docker would create the missing mount source itself, as root.
  mkdir -p .updater/public/history 2>/dev/null && chmod 700 .updater && chmod 755 .updater/public .updater/public/history || true
  # The gateway writes rule files here when RST_PROM_RULES_DIR=/app/prom-rules (its entrypoint
  # takes ownership); Prometheus has to be able to read them.
  [ -d prom-rules ] || { mkdir prom-rules && chmod 755 prom-rules; } || true
  if is_version "$TARGET_TAG" && [ -n "$INSTALLED_TAG" ] && [ "$INSTALLED_TAG" != "$TARGET_TAG" ]; then
    UPGRADE_FROM="$INSTALLED_TAG"
    UPGRADE_STARTED=$(date -u +%Y-%m-%dT%H:%M:%SZ)   # on_exit → record_upgrade
  fi
  switch_stack
  reset_db_password

  say ""
  say "${C_BOLD}启动 / Starting${C_RESET}: docker compose -f $compose_file up -d ${extra_args[*]}"
  if ! docker compose -f "$compose_file" up -d "${extra_args[@]}"; then
    [ -z "$SWITCH" ] || warn "原来那套部署的数据没有动。修好后重新运行 ./deploy.sh 继续;要退回,重新运行,选原来的认证方式,并对「就用那份旧数据启动」答 y。 / The previous stack's data is untouched. Fix the cause and run ./deploy.sh again, or run it, choose the previous login type and answer y to the older data to go back."
    fail "docker compose up 失败 / failed —— 查 / see 'docker compose logs'"
  fi
  printf '%s\n' "$STACK" 2>/dev/null > .updater/stack || true
  rm -f "$STOPPED_LIST"
  # rst-update.sh --rollback goes by these records, whichever way the version was installed.
  bash deploy/rst-update.sh --installed "$TARGET_TAG" "$UPGRADE_FROM" >/dev/null 2>&1 || true

  # ── wait for healthy ──
  say ""
  say "等待服务 healthy(最多 90s) / Waiting for healthy services (up to 90s)..."
  # Health is empty for a service without a healthcheck (caddy, oauth2-proxy), so it comes last.
  # Three good looks in a row: a container that keeps crashing is "running" for a moment each time.
  local i healthy=0 steady=0
  for i in $(seq 1 45); do
    local statuses bad total
    statuses=$(docker compose -f "$compose_file" ps \
      --format '{{.State}} {{.Health}}' 2>/dev/null)
    total=$(printf '%s\n' "$statuses" | grep -c . || true)
    bad=$(printf '%s\n' "$statuses" \
      | awk 'NF && ($1 != "running" || ($2 != "healthy" && $2 != ""))' | wc -l)
    if [ "$total" -gt 0 ] && [ "$bad" = '0' ]; then steady=$((steady + 1)); else steady=0; fi
    if [ "$steady" -ge 3 ]; then healthy=1; break; fi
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
  running_tag="$(docker inspect --format '{{.Config.Image}}' "$(stack_containers "$STACK" gateway | head -1)" 2>/dev/null)"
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
  if [ "$SWITCH" = copy ]; then
    local other; other=$(other_stack "$STACK")
    say "${C_BOLD}切换前的数据 / Data from before the switch${C_RESET}: 还在原来的卷里,之后的改动不会写回去。确认没问题后可删 /"
    say "    still in the original volumes; later changes don't reach them. Once you are satisfied:"
    say "    docker volume rm $(stack_volume "$other" pg_data) $(stack_volume "$other" gateway_state) $(stack_volume "$other" caddy_data) $(stack_volume "$other" caddy_config)"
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
  say "    docker compose -f $compose_file ps"
  say "    docker compose -f $compose_file logs gateway caddy"
  say ""
}

# The notes of every version from the installed one to this bundle.
show_upgrade_notes() {
  local to; to=$(compose_default_tag)
  if [ -z "$INSTALLED_TAG" ] || ! is_version "$to" || ! newer "$to" "$INSTALLED_TAG"; then return 1; fi
  bash deploy/rst-update.sh --notes "$INSTALLED_TAG" "$to" docs/RELEASE-NOTES.md || true
}

# The console's update history. Without the right to write .updater, the gateway only
# notes the version change itself (backend/release_history.py).
record_upgrade() {  # record_upgrade EXIT_CODE — from the EXIT trap
  [ -n "$UPGRADE_STARTED" ] || return 0
  local rc=$1 msg=$FAIL_REASON method=offline
  # Slow is not failed: the new version is in place and this run ends with a warning.
  if [ "$rc" = 0 ] && [ "$NOT_HEALTHY" = 1 ]; then msg='some services were not healthy within 90 s'; fi
  [ "${RST_DEPLOY_METHOD:-}" != cli ] || method=cli
  bash deploy/rst-update.sh --record "$method" "$rc" "$UPGRADE_FROM" "$TARGET_TAG" \
    "$(installed_version)" "$UPGRADE_STARTED" docs/RELEASE-NOTES.md "$msg" >/dev/null 2>&1 || true
}

on_exit() {  # on_exit EXIT_CODE
  # The list is still there when an earlier run was killed during a switch and this one gave up.
  if [ "$SWITCH_BUSY" = 1 ]; then undo_switch; elif [ "$1" != 0 ]; then start_stopped; fi
  record_upgrade "$1"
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

[ "${1:-}" = -h ] || [ "${1:-}" = --help ] || INSTALLED_TAG=$(installed_version)
case "${1:-}" in
  -h|--help) usage; exit 0 ;;
  --notes) show_upgrade_notes || say "没有可更新的内容:新装,或已是这个版本或更新的 / Nothing to update: a new install, or already this version or a newer one ($(compose_default_tag))"
           exit 0 ;;
esac

banner "${C_BOLD}RST AI Copilot for Prometheus${C_RESET} — 交互式部署 / interactive deployment ($(compose_default_tag))"

preflight
show_upgrade_notes || true
load_images_if_present
PROJECT=$(compose_project)
LAST_STACK=$(detect_stack)
clear_leftover_copy
trap 'on_exit $?' EXIT
check_existing_env
choose_stack
decide_version
collect_and_write_env
start_stack
