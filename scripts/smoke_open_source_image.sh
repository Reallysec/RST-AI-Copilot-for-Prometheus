#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# 开源版镜像冒烟：没有 ee/、Prometheus、数据库、许可证和大模型时网关也能启动，企业功能全部关着。
#   bash scripts/smoke_open_source_image.sh IMAGE
set -euo pipefail

image="${1:?usage: $0 IMAGE}"
docker="${DOCKER:-docker}"
name="rst-open-source-smoke-$$"
token=smoke-admin-token
trap '"$docker" rm -f "$name" >/dev/null 2>&1 || true' EXIT

# 在容器里发请求，不占宿主机端口。
"$docker" run -d --name "$name" -e RST_ADMIN_TOKEN="$token" -e RST_UPDATE_CHECK=0 "$image" >/dev/null
call() { "$docker" exec "$name" curl -s --noproxy '*' -m 20 -H "X-RST-Admin-Token: $token" -H 'Content-Type: application/json' "$@"; }

for _ in $(seq 1 60); do
  call -f -o /dev/null http://localhost:8000/healthz && up=1 && break
  sleep 1
done
[ -n "${up:-}" ] || { echo "FAIL: gateway did not start" >&2; "$docker" logs "$name" 2>&1 | tail -40 >&2; exit 1; }
echo "PASS: gateway starts"

check() { # <说明> <期望片段> <实际>
  case "$3" in *"$2"*) echo "PASS: $1" ;; *) echo "FAIL: $1 — got: ${3:0:400}" >&2; exit 1 ;; esac
}
"$docker" exec "$name" test ! -e /app/backend/ee || { echo "FAIL: ee/ is in the image" >&2; exit 1; }
echo "PASS: no ee/ in the image"
check "web UI is served" '<div id="root"' "$(call http://localhost:8000/v2/)"
status="$(call http://localhost:8000/api/license/status)"
check "runs as the open source edition" '"edition":"community"' "$status"
check "offers nothing to activate" '"can_activate":false' "$status"
check "has no activation endpoint" 404 \
  "$(call -o /dev/null -w '%{http_code}' -X POST http://localhost:8000/api/license/activate -d '{"license_key":"x"}')"
check "reports the Enterprise features" '"incident_report":false' "$status"
case "${status#*\"entitled\":}" in *true*) echo "FAIL: an Enterprise feature is on: $status" >&2; exit 1 ;; esac
check "Enterprise endpoint answers 403, not a crash" incident_report_needs_enterprise \
  "$(call -X POST http://localhost:8000/api/report/incident -d '{"investigation":{"alert_type":"T"}}')"
