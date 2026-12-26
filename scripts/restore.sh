#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# RST AI Copilot for Prometheus — 从备份恢复 / restore from scripts/backup.sh output.
#
# 用法 / Usage:
#   bash scripts/restore.sh <备份文件>...
# 按文件名识别,可以一次给多个 / files are recognised by name, any order:
#   gateway-state-*.tar.gz   -> 网关 /app/state
#   host-files-*.tar.gz      -> 安装目录的 .env + state/machine-id + state/server_guid
#   caddy-data-*.tar.gz      -> Caddy /data(内置 CA + 证书)
#   postgres-*.dump          -> 自带 PostgreSQL(pg_restore --clean,覆盖现有数据)
#   failed_cases-*.yaml      -> /app/eval/failed_cases.yaml
# 旧用法 `restore.sh <gateway-state> [failed_cases]` 照旧可用。
#
# 换机恢复顺序 / New host: 解压同版本交付包 → 先恢复 host-files → ./deploy.sh
# (选「保留现有 .env」)→ 再恢复 gateway-state、caddy-data → 重启。
# 恢复后重启 / afterwards restart:
#   docker compose -f docker-compose.prod.yml up -d --force-recreate gateway caddy
# (recreate, not restart: .env and the bind-mounted state/ files are only re-read
# when the container is created; SSO installs use docker-compose.sso.yml)

set -euo pipefail

# Linux 上无影响;Windows Git-Bash 下防止 /app/state 被 MSYS 改写成 Windows 路径。
export MSYS_NO_PATHCONV=1

ROOT=$(cd "$(dirname "$0")/.." && pwd)
# 0.2.0 起容器叫 rst-ai-copilot-for-prometheus-*；还没升级的安装仍是 rst-prometheus-ai-copilot-*。
named() { docker inspect "rst-ai-copilot-for-prometheus-$1" >/dev/null 2>&1             && echo "rst-ai-copilot-for-prometheus-$1" || echo "rst-prometheus-ai-copilot-$1"; }
CONTAINER=${RST_GATEWAY_CONTAINER:-$(named gateway)}
CADDY=${RST_CADDY_CONTAINER:-$(named caddy)}
PG=${RST_PG_CONTAINER:-$(named postgres)}
[ $# -gt 0 ] || { sed -n '6,20p' "$0" >&2; exit 2; }

need_container() {
  docker inspect "$1" >/dev/null 2>&1 || {
    echo "[restore] 错误 / error: 找不到容器 $1 (start the stack first)" >&2; exit 1; }
}

for f in "$@"; do
  [ -f "$f" ] || { echo "[restore] 错误 / error: 没有这个文件 / no such file: $f" >&2; exit 1; }
  case "$(basename "$f")" in
    gateway-state-*)
      need_container "$CONTAINER"
      echo "[restore] /app/state  <-  $f"
      docker exec -i "$CONTAINER" sh -c 'rm -rf /app/state/* /app/state/.[!.]* && tar xzf - -C /app/state' < "$f"
      ;;
    host-files-*)
      # 覆盖前把现有 .env 留一份;指纹文件按备份原样放回(恢复的目的就是指纹不变)。
      if [ -f "$ROOT/.env" ]; then
        bak="$ROOT/.env.$(date +%Y%m%d-%H%M%S).pre-restore.bak"
        (umask 077; cp "$ROOT/.env" "$bak")
        echo "[restore] 现有 .env 备份到 / saved current .env to $bak"
      fi
      echo "[restore] .env + state/  <-  $f"
      mkdir -p "$ROOT/state"
      tar xzf "$f" -C "$ROOT"
      chmod 600 "$ROOT/.env" 2>/dev/null || true
      # 644:网关以 uid 10001 读这两个文件,见 deploy.sh。
      chmod 644 "$ROOT/state/machine-id" "$ROOT/state/server_guid" 2>/dev/null || true
      ;;
    caddy-data-*)
      need_container "$CADDY"
      echo "[restore] caddy /data  <-  $f"
      docker exec -i "$CADDY" sh -c 'rm -rf /data/* && tar xzf - -C /data' < "$f"
      ;;
    postgres-*)
      need_container "$PG"
      echo "[restore] postgres  <-  $f"
      docker exec -i "$PG" sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < "$f"
      ;;
    failed_cases-*)
      need_container "$CONTAINER"
      echo "[restore] failed_cases.yaml  <-  $f"
      docker exec -i "$CONTAINER" sh -c 'cat > /app/eval/failed_cases.yaml' < "$f"
      ;;
    *)
      echo "[restore] 错误 / error: 认不出的文件名 / unrecognised file: $f" >&2; exit 1 ;;
  esac
done

echo "[restore] 完成 / done. 现在重启 / now restart:"
echo "  docker compose -f docker-compose.prod.yml up -d --force-recreate gateway caddy"
