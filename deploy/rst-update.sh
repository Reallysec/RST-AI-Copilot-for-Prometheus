#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# rst-update.sh — host-side installer for a STAGED release (design §8/§9/§10).
#
# The gateway (release_store.py, P3) has already downloaded the release into
# $RELEASE_DIR/staging. This script — which runs on the host as root, NOT in a
# container, so it can drive docker/compose — verifies it again HERE, loads the
# image, switches the compose tag, and health-checks the new container, rolling
# back on any failure.
#
# Nothing the gateway wrote is trusted: the gateway is the internet-facing part
# and owns $RELEASE_DIR, so if it were compromised, anything it staged would be
# attacker input that root then executes. The host checks the signed manifest
# (staging/manifest.token) against the release public key embedded below,
# re-hashes a private copy of the delivery bundle against it, and takes the
# version and the image only from that verified bundle. What this script itself
# remembers (installed / previous version, lock) is kept in $STATE_DIR, which the
# gateway cannot write. The console's update history is a separate copy in
# $STATE_DIR/public, mounted read-only into the gateway; it is never read back here.
#
# The compose files and Caddyfiles are vendor-owned and come from the same
# verified bundle (so an online update carries new mounts / TLS settings, not
# only the image). The copy being replaced is kept as <file>.bak and put back
# on rollback. .env and ./certs are the customer's and are never touched.
#
# It NEVER auto-replaces itself: if the staged release needs a newer installer
# (min_updater_version > UPDATER_VERSION) it refuses with an actionable message
# and the operator copies the new rst-update.sh from the customer console.
#
# Usage:
#   rst-update.sh            show the release notes, ask, install the staged release
#                            (health-gated); without a terminal it does not ask
#   rst-update.sh --yes      the same without asking
#   rst-update.sh --rollback revert to the previous installed version; after an
#                            interrupted update, to the version it was replacing
#   rst-update.sh --prune-old  docker image rm the previous image (manual)
#
# Config (env, with sane defaults):
#   RELEASE_DIR   staged release dir              (default ./release)
#   STATE_DIR     this script's own records       (default .updater next to .env)
#   COMPOSE_FILE  compose file                    (default docker-compose.prod.yml, or
#                                                  docker-compose.sso.yml for an SSO install)
#   ENV_FILE      compose .env (holds the tag)    (default .env)
#   SERVICE       compose service to restart      (default gateway)
#   HEALTH_URL    health endpoint                 (default http://127.0.0.1:8080/healthz)
#   IMAGE_REPO    image repo (tag appended)       (default rst-ai-copilot-for-prometheus-gateway)
#   TAG_VAR       .env key holding the image tag  (default GATEWAY_IMAGE_TAG)
set -euo pipefail

# This installer's capability version. Bump when the install flow gains a step
# (e.g. a data migration) that older scripts can't perform. A staged release
# whose manifest requires a higher min_updater_version is refused (§8).
UPDATER_VERSION="${UPDATER_VERSION:-1}"

RELEASE_DIR="${RELEASE_DIR:-./release}"
COMPOSE_FILE="${COMPOSE_FILE:-}"         # resolved below, once $DOCKER is known
ENV_FILE="${ENV_FILE:-.env}"
SERVICE="${SERVICE:-gateway}"
# Health probe. Default is the CONTAINER's own healthcheck, not an HTTP port:
# docker-compose.prod.yml publishes no ports for the gateway (only Caddy binds
# 80/443), so the previous default of http://127.0.0.1:8080/healthz could never
# connect. Every online update therefore failed its gate and rolled back, and
# the operator read that as "the new release is broken" — the rollback path was
# the only one ever exercised. Set HEALTH_URL to probe over HTTP instead
# (Caddy exposes /healthz without auth, so HEALTH_URL=https://127.0.0.1/healthz
# with CURL='curl -k' works).
HEALTH_URL="${HEALTH_URL:-}"
IMAGE_REPO="${IMAGE_REPO:-rst-ai-copilot-for-prometheus-gateway}"
# Same as PRODUCT_ID in backend/product.py.
APP_ID="rst_prometheus_ai_copilot"
# Release signing keys, public halves. This release accepts both: the old one,
# which is also the license key and signs up to 0.2.8, and its replacement,
# which signs everything after it. RELEASE_PUBKEY and RELEASE_PUBKEY_OLD (PEM
# paths) replace them for tests; sudo drops the caller's environment by default,
# and the gateway can't set root's anyway.
RELEASE_PUBKEY="${RELEASE_PUBKEY:-}"
RELEASE_PUBKEY_OLD="${RELEASE_PUBKEY_OLD:-}"
OLD_KEY_UP_TO="${RST_OLD_KEY_UP_TO:-0.2.8}"  # the old key vouches for nothing newer
EMBEDDED_PUBKEY='-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEArln+yEjxrGyBqW1I9ey3
R811tSA/y7dKxAIH95dV8Zu9BObpHyks09TNPEjyoxmQTwbb9BpQ/A651J/KMSem
EZoiwZe/29hoHl9FYq+Y+zBl96Fm0yJfOeiql2PIXh47CRbd1Q2U3lFWSHOvpbXO
qaQEwgxF8yHxR2/FWaIG2/mBPbeEr65gGlPVRFyMqCM3nlOknr/RqcyXQEZe6/MV
vfO8//5s3N9tvhSsOuO2ECtGZ48fJjKOmSJzCGUZj1RJCmgRwEnYUI2aF6N/6NMh
+jY1ZR//HNPgGp7GjMuaLfMU+gST5sAExulXfOOYNFNHFV9t9ez9LmJZSHM74vFe
3K8kOKbTFrIY9Ko+gzADGJKxVQlOxgRYJsm4MejGl3jAO8qlX9bxjnuHikOBdzZS
MFIa3gfqgNkKWRjrRRvfqeC8/rFjCs+jMZpu4c1AontvkTCpzh2+NnxM80D4v2I0
Rl3kJhkrqa2EY98ntLrQMXL/sVphKVTI7rqUK5zlUcr1AgMBAAE=
-----END PUBLIC KEY-----'
EMBEDDED_PUBKEY_OLD='-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAiU03kOJ0131hcGVTInWP
qPL0fBGi0jnVnAlbxRAkQ6djLTaXqGrFA8+5S4VgYjP9/yC/3cyiaDcgTPE1kPCk
G3f9uXCwkLAkB+9udK4N5XGRPOrI3407G420iiYconuAxB9s2vOwrc/TFcCNBKzF
xnYK6CYszr7fIPWeYqyIa6UMjHhVI+1V+AGR3XynuyPLeRu+TYs0757IVG5J1MWN
wcXbhb1ivDMun3PZbH2H6lGQamsuEAe1CQUzlSyWCM6BFSUMMrMWMiy8FdyQpJ5R
Hovamqo8OxHDTadB2BhWEttu2mojlzS9eQO0c1zEMb+nxK7ilzoTTVJ8pAJd+JZI
k3Dk6CF0f1qAlby0CjlWZpSkvrnL51rq+LxkwknLapRjkcY/k5k2je7oU8d8Yk1J
JKXPMsm1kYz3inmhx+PuKdmUsHu0Cg4GyALwMPesB7jBQecxgR39/ve5b8Vtksql
38KuC/bQMWYtU4CJTze6g9flfbCJB0wT6MZdR/KmNeKHAgMBAAE=
-----END PUBLIC KEY-----'
WORK=""
TAG_VAR="${TAG_VAR:-GATEWAY_IMAGE_TAG}"
# Health-check tuning (ops may relax on slow hosts; tests drive them tight).
HEALTH_INTERVAL="${HEALTH_INTERVAL:-5}"   # seconds between probes
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-120}"   # total budget
HEALTH_STREAK="${HEALTH_STREAK:-3}"       # consecutive 200s required

# Stack files the bundle owns, synced into the install dir (next to .env).
STACK_FILES="docker-compose.prod.yml docker-compose.sso.yml Caddyfile Caddyfile.sso"
# What an operator runs or reads by hand. Replaced once a release is live; not part of a rollback.
TOOL_FILES="deploy.sh scripts/backup.sh scripts/restore.sh .env.example docs/BACKUP.md docs/DEPLOYMENT.md docs/DEPLOYMENT.en.md docs/RELEASE-NOTES.md LICENSE LICENSE-COMMERCIAL.md NOTICE THIRD-PARTY-NOTICES.md"
STACK_DIR="$(dirname "$ENV_FILE")"
STACK_CHANGED=0
CADDY_CHANGED=0

STAGING="$RELEASE_DIR/staging"
# Root's own records. Never in $RELEASE_DIR: the gateway owns that directory, so it
# could plant values for root to act on, or symlinks for root to write through.
STATE_DIR="${STATE_DIR:-$STACK_DIR/.updater}"
INSTALLED="$STATE_DIR/installed.json"    # what we last installed (+ previous)
FAILED="$STATE_DIR/failed.json"
ROLLBACK_ENV="$STATE_DIR/rollback.env"   # the tag the last update replaced
PENDING="$STATE_DIR/pending.json"        # there while an update has begun and not ended
LOCKDIR="$STATE_DIR/.lock"               # mkdir = atomic cross-platform lock
# One record per update for the console: <id>.json (flat strings) and <id>.md (the
# release notes of the version being installed).
PUBLIC_DIR="$STATE_DIR/public"
HISTORY_DIR="$PUBLIC_DIR/history"
HISTORY_KEEP="${HISTORY_KEEP:-10}"
HIST_ID=""                               # set once this run starts changing things
REVERTED=0
LAST_ERROR=""

# Allow tests / non-standard hosts to override the binaries.
DOCKER="${DOCKER:-docker}"
COMPOSE="${COMPOSE:-$DOCKER compose}"
CURL="${CURL:-curl}"
# The running stack; with neither up (say, after a failed start) the one that has a
# container, then the one deploy.sh started last. The wrong file starts an empty stack.
gateway_state() { $DOCKER inspect --format '{{.State.Running}}' "$1" 2>/dev/null || true; }
if [ -z "$COMPOSE_FILE" ]; then
  COMPOSE_FILE=docker-compose.prod.yml
  prod="$(gateway_state rst-ai-copilot-for-prometheus-gateway)"
  sso="$(gateway_state rst-ai-copilot-for-prometheus-sso-gateway)"
  if [ "$prod" != true ]; then
    if [ "$sso" = true ] || { [ -n "$sso" ] && [ -z "$prod" ]; } \
       || { [ "${prod:+x}" = "${sso:+x}" ] && [ "$(cat "$STATE_DIR/stack" 2>/dev/null)" = sso ]; }; then
      COMPOSE_FILE=docker-compose.sso.yml
    fi
  fi
fi

log()  { printf '[rst-update] %s\n' "$*" >&2; }
die()  { LAST_ERROR="$*"; log "ERROR: $*"; exit 1; }

# --- tiny JSON reader (no jq dependency on the host) -----------------------
# Extracts a top-level string/number value for a key from a flat-ish JSON blob.
json_str() { # json_str <file> <key>
  sed -n "s/.*\"$2\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" "$1" | head -1
}

is_version() { [[ "$1" =~ ^[0-9]+(\.[0-9]+)*$ ]]; }

# The version to go back to, in PREV. BAK_OK=0 when the *.bak stack files belong to an
# older version than that.
#
# Updaters up to 0.2.8 kept their records in $RELEASE_DIR; the first rollback after such
# an update still needs them. The gateway can write those copies, so they are only
# believed when they hold a plain version number.
#
# Updaters up to 0.3.0 left no marker when they were interrupted or "compose up" failed:
# .env then names a version that installed.json doesn't, and rollback.env the one it
# replaced. A deploy.sh of that age moved the tag without any record.
PREV="" BAK_OK=1
find_previous() {
  local f="$INSTALLED" r="$ROLLBACK_ENV" running inst="" rec="" has_rec=0
  running="$(env_get_tag)"
  if [ -f "$PENDING" ]; then
    f="$PENDING"; PREV="$(json_str "$f" previous)"
  else
    [ -n "$running" ] && [ -f "$FAILED" ] && [ "$(json_str "$FAILED" reverted_to)" = "$running" ] \
      && die "the update to $(json_str "$FAILED" attempted_version) was already rolled back to $running; nothing was changed. \
To go back further, unpack that version's bundle here and run deploy.sh."
    if [ ! -f "$f" ]; then
      f="$RELEASE_DIR/installed.json"
      [ -f "$r" ] || r="$RELEASE_DIR/rollback.env"
    fi
    if [ -f "$r" ] && [ ! -L "$r" ]; then has_rec=1; rec="$(sed -n "s/^$TAG_VAR=//p" "$r" | tail -1)"; fi
    if [ ! -f "$f" ] || [ -L "$f" ]; then
      [ "$has_rec" = 1 ] && [ "$rec" != "$running" ] || die "nothing to roll back ($INSTALLED missing)"
      f="$r"; PREV="$rec"
    else
      inst="$(json_str "$f" installed_version)"
      if [ -z "$running" ] || [ "$running" = "$inst" ]; then
        grep -q '"previous"' "$f" || die "nothing to roll back: $f names no earlier version"
        PREV="$(json_str "$f" previous)"
      elif [ -n "$rec" ] && [ "$rec" != "$running" ] && ! ver_gt "$inst" "$rec"; then
        f="$r"; PREV="$rec"
      else
        # Moved by a deploy.sh that recorded nothing: the last version known before it.
        ver_gt "$running" "$inst" || die "$f doesn't know the running $running; nothing was changed"
        PREV="$inst"; BAK_OK=0
      fi
    fi
  fi
  [ -z "$PREV" ] || is_version "$PREV" || die "$f names a bad previous version; nothing was changed"
}

# A bundle unpacked by root used to keep the build machine's file owner, so an
# unrelated local account could own scripts that root runs. When root owns this
# install (.env is root's), root owns the vendor files too.
own_vendor_files() {
  [ "$(id -u)" = 0 ] && [ -f "$ENV_FILE" ] && [ "$(stat -c %u "$ENV_FILE")" = 0 ] || return 0
  local f
  chown -h 0:0 "$STACK_DIR"
  for f in $STACK_FILES .env.example deploy.sh deploy scripts docs; do
    if [ -e "$STACK_DIR/$f" ]; then chown -hR 0:0 "$STACK_DIR/$f"; fi
  done
}

lock() {
  mkdir -p "$STATE_DIR" 2>/dev/null && chmod 700 "$STATE_DIR" 2>/dev/null \
    || die "cannot write $STATE_DIR as $(id -un); run with sudo"
  if ! mkdir "$LOCKDIR" 2>/dev/null; then
    [ -d "$LOCKDIR" ] || die "cannot write $STATE_DIR as $(id -un); run with sudo"
    die "another rst-update is running (lock $LOCKDIR held); aborting. If none is (the host lost power \
during an update, say), remove the lock with 'rmdir $LOCKDIR' and run this again."
  fi
  # Before compose runs: docker would create the missing mount source itself.
  mkdir -p "$HISTORY_DIR" 2>/dev/null && chmod 755 "$PUBLIC_DIR" "$HISTORY_DIR" 2>/dev/null || true
  trap 'finish_record $? || true; rmdir "$LOCKDIR" 2>/dev/null || true; [ -z "$WORK" ] || rm -rf "$WORK"' EXIT
}

# --- .env tag helpers: upsert a single key, reboot-safe --------------------
env_get_tag() {
  [ -f "$ENV_FILE" ] || { echo ""; return; }
  sed -n "s/^$TAG_VAR=\(.*\)$/\1/p" "$ENV_FILE" | tail -1
}
env_set_tag() { # env_set_tag <tag>
  touch "$ENV_FILE"
  if grep -q "^$TAG_VAR=" "$ENV_FILE"; then
    # The value goes through the environment, never into the program text.
    # Write in place (not mv): this runs under sudo, and a mv would leave .env
    # root-owned with the operator's own `docker compose` unable to read it.
    local tmp; tmp="$(mktemp)"
    TAG_VALUE="$1" awk -v k="$TAG_VAR=" 'index($0, k) == 1 { print k ENVIRON["TAG_VALUE"]; next } { print }' "$ENV_FILE" > "$tmp"
    cat "$tmp" > "$ENV_FILE" && rm -f "$tmp"
  else
    printf '%s=%s\n' "$TAG_VAR" "$1" >> "$ENV_FILE"
  fi
}

# COMPOSE_FILE follows docker's own convention: several files joined with ':'
# (an overlay on top of docker-compose.prod.yml, e.g. the network-lab demo overlay).
# A single -f "$COMPOSE_FILE" would hand compose the literal "a.yml:b.yml".
compose_files() {
  local IFS=':' f
  for f in $COMPOSE_FILE; do printf -- '-f\n%s\n' "$f"; done
}
compose_cmd() {
  local -a args=()
  while IFS= read -r line; do args+=("$line"); done < <(compose_files)
  $COMPOSE "${args[@]}" --env-file "$ENV_FILE" "$@"
}

compose_up() { compose_cmd up -d "$SERVICE"; }

container_healthy() {
  # The gateway image declares a HEALTHCHECK, so docker already knows. This
  # needs no published port, which is what makes it the right default here.
  local st
  st="$(compose_cmd ps -q "$SERVICE" 2>/dev/null \
        | head -1 | xargs -r $DOCKER inspect --format '{{.State.Health.Status}}' 2>/dev/null)"
  if [ -z "$st" ]; then
    # No healthcheck defined (older image): fall back to "running".
    st="$(compose_cmd ps -q "$SERVICE" 2>/dev/null \
          | head -1 | xargs -r $DOCKER inspect --format '{{.State.Status}}' 2>/dev/null)"
    [ "$st" = "running" ] && return 0 || return 1
  fi
  [ "$st" = "healthy" ] && return 0 || return 1
}

health_ok() {
  # HEALTH_STREAK consecutive successes, HEALTH_INTERVAL apart, within
  # HEALTH_TIMEOUT. Probes the container's own health unless HEALTH_URL is set.
  local deadline=$((SECONDS + HEALTH_TIMEOUT)) streak=0 code
  while [ "$SECONDS" -le "$deadline" ]; do
    if [ -z "$HEALTH_URL" ]; then
      code=$(container_healthy && echo 200 || echo 000)
    else
      code="$($CURL -fsS -o /dev/null -w '%{http_code}' "$HEALTH_URL" 2>/dev/null || echo 000)"
    fi
    if [ "$code" = "200" ]; then
      streak=$((streak + 1))
      [ "$streak" -ge "$HEALTH_STREAK" ] && return 0
    else
      streak=0
    fi
    sleep "$HEALTH_INTERVAL"
  done
  return 1
}

now_iso() { date -u +%Y-%m-%dT%H:%M:%SZ; }

ver_gt() { # ver_gt <a> <b> — true if a > b, compared numerically per dot part (1.2.10 > 1.2.9)
  awk -v a="$1" -v b="$2" 'BEGIN {
    n = split(a, x, "."); m = split(b, y, "."); if (m > n) n = m
    for (i = 1; i <= n; i++) { if (x[i] + 0 > y[i] + 0) exit 0; if (x[i] + 0 < y[i] + 0) exit 1 }
    exit 1 }'
}

write_json() { # write_json <file> <k=v>...  (values are quoted strings)
  local f="$1"; shift
  { printf '{'; local first=1 kv
    for kv in "$@"; do
      [ "$first" = 1 ] || printf ','
      first=0
      printf '"%s":"%s"' "${kv%%=*}" "${kv#*=}"
    done
    printf '}\n'
  } > "$f.tmp" && mv -f "$f.tmp" "$f"
}

# --- release notes and update history ---------------------------------------
show_notes() { # <from> <to> <RELEASE-NOTES.md> — every version after <from> up to <to>
  local lang=en before='Before you upgrade' none='Release notes are not available.' head="Update from ${1:-?} to $2"
  case "${LC_ALL:-${LANG:-}}" in
    zh*) lang=zh; before='升级前请注意'; none='没有取到更新说明。'; head="从 ${1:-?} 更新到 $2" ;;
  esac
  printf '\n== %s ==\n\n' "$head"
  # Newest first (the file's order), all "before you upgrade" parts together at the top.
  # A version without a Chinese half falls back to English.
  { tr -d '\r' < "$3" 2>/dev/null || true; } | awk -v from="$1" -v to="$2" -v lang="$lang" -v title="$before" -v none="$none" '
    function gt(a, b,   x, y, n, m, i) {
      n = split(a, x, "."); m = split(b, y, "."); if (m > n) n = m
      for (i = 1; i <= n; i++) { if (x[i]+0 > y[i]+0) return 1; if (x[i]+0 < y[i]+0) return 0 }
      return 0
    }
    function flush(   l) {
      if (!on) return
      l = (lang == "zh" && body["zh"] first["zh"] != "") ? "zh" : "en"
      if (first[l] != "") top = top "\n" ver "\n" first[l]
      rest = rest "\n" head "\n" body[l]
      on = 0
    }
    /^## /    { flush(); ver = $2
                if (ver ~ /^[0-9]+(\.[0-9]+)*$/ && (from == "" ? ver == to : gt(ver, from) && !gt(ver, to))) {
                  on = 1; head = $0; l2 = "en"; pre = 0
                  body["en"] = body["zh"] = first["en"] = first["zh"] = ""
                }
                next }
    /^---[ \t]*$/ { flush(); next }
    !on       { next }
    /^<!-- zh -->/ { l2 = "zh"; pre = 0; next }
    /^### /   { pre = ($0 == "### Before you upgrade" || $0 == "### 升级前请注意"); if (pre) next }
    /^[ \t]*$/ { next }
    pre       { first[l2] = first[l2] $0 "\n"; next }
              { body[l2] = body[l2] $0 "\n" }
    END       { flush()
                if (top != "") print "### " title "\n" top
                print (rest != "" ? rest : none) }'
}

json_safe() { printf '%s' "$1" | tr '\n\r\t"\\' "   ''" | tr -d '\000-\037' | cut -c1-400; }

# A run is recorded from the point where it starts changing things: a refusal before
# that is an answer on the terminal, not an update.
begin_record() { # <method> <action> <from> <to> [notes file]
  HIST_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
  REC_METHOD="$1"; REC_ACTION="$2"; REC_FROM="$3"; REC_TO="$4"; REC_STARTED="$(now_iso)"
  [ -s "${5:-}" ] || return 0
  { head -c 524288 -- "$5" > "$HISTORY_DIR/$HIST_ID.md" && chmod 644 "$HISTORY_DIR/$HIST_ID.md"; } 2>/dev/null \
    || log "WARNING: could not keep the release notes for the update history"
}
# Never fails the update: a full disk loses the record, not the installation.
finish_record() { # <exit code> — from the EXIT trap
  local state=succeeded tmp="$HISTORY_DIR/.$HIST_ID.tmp" now v old
  [ -n "$HIST_ID" ] || return 0
  now="${REC_NOW:-$(env_get_tag)}"
  if [ "$1" != 0 ]; then
    state=failed; [ "$REVERTED" = 0 ] || state=rolled_back
    LAST_ERROR="${LAST_ERROR:-interrupted (exit code $1)}"
  fi
  for v in "$REC_FROM" "$now"; do [ -z "$v" ] || is_version "$v" || return 0; done
  # Not recorded: back to the compose default, whose version is unknown here.
  is_version "$REC_TO" && [ "$REC_FROM" != "$REC_TO" ] || { rm -f "$HISTORY_DIR/$HIST_ID.md"; return 0; }
  if write_json "$tmp" "action=$REC_ACTION" "state=$state" "method=$REC_METHOD" \
       "version_from=$REC_FROM" "version_to=$REC_TO" "version_now=$now" \
       "requested_by=$(printf '%s' "${SUDO_USER:-$(id -un)}" | tr -cd 'A-Za-z0-9@._+-' | cut -c1-120)" \
       "started_at=$REC_STARTED" "finished_at=$(now_iso)" "message=$(json_safe "$LAST_ERROR")" 2>/dev/null \
     && chmod 644 "$tmp" && mv -f "$tmp" "$HISTORY_DIR/$HIST_ID.json"; then
    # Ids start with the time, so names sort by age.
    ls -1 "$HISTORY_DIR" | sed -n 's/^\([0-9TZ]*-[0-9]*\)\.json$/\1/p' | sort -r | tail -n +"$((HISTORY_KEEP + 1))" \
      | while IFS= read -r old; do rm -f -- "$HISTORY_DIR/$old.json" "$HISTORY_DIR/$old.md"; done
  else
    rm -f "$tmp" 2>/dev/null
    log "WARNING: could not write the update history"
  fi
  return 0
}

# deploy.sh's half of the history: an upgrade by unpacking a newer bundle, which this
# script didn't run. Best effort, like every record.
do_record() { # <offline|cli> <exit code> <from> <to> <version now> <started_at> <notes file> [message]
  case "$1" in offline|cli) ;; *) die "bad method: $1" ;; esac
  printf '%s' "$2" | grep -Eqx '[0-9]{1,3}' || die "bad exit code: $2"
  is_version "$3" && is_version "$4" && is_version "$5" || die "bad version"
  printf '%s' "$6" | grep -Eqx '[0-9TZ:-]{1,32}' || die "bad start time: $6"
  mkdir -p "$HISTORY_DIR" && chmod 700 "$STATE_DIR" && chmod 755 "$PUBLIC_DIR" "$HISTORY_DIR" || die "cannot write $STATE_DIR"
  begin_record "$1" install "$3" "$4" "$7"
  REC_STARTED="$6"; REC_NOW="$5"; LAST_ERROR="${8:-}"
  finish_record "$2"
}

# deploy.sh again: the tag it switched to and the one it replaced, so that a later
# --rollback goes back one version and not to whatever the last online update left.
do_installed() { # <version> [version it replaced]
  is_version "$1" && { [ -z "${2:-}" ] || is_version "$2"; } || die "bad version"
  mkdir -p "$STATE_DIR" && chmod 700 "$STATE_DIR" || die "cannot write $STATE_DIR"
  if [ ! -f "$PENDING" ] && [ -f "$INSTALLED" ] && [ "$(json_str "$INSTALLED" installed_version)" = "$1" ]; then return 0; fi
  if [ -n "${2:-}" ] && [ "$1" != "$2" ]; then
    write_json "$INSTALLED" "installed_version=$1" "previous=$2" "installed_at=$(now_iso)"
    printf '%s=%s\n' "$TAG_VAR" "$2" > "$ROLLBACK_ENV"
  else
    write_json "$INSTALLED" "installed_version=$1" "installed_at=$(now_iso)"
    rm -f "$ROLLBACK_ENV"
  fi
  # The bundle was unpacked over the stack files: the copies kept are of an older version.
  rm -f "$FAILED" "$PENDING"
  drop_stack_backups
}

signed_by() { # <public key PEM>: does it verify $WORK/sig over $WORK/payload?
  [ -f "$1" ] && openssl dgst -sha256 -sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:-2 \
    -verify "$1" -signature "$WORK/sig" "$WORK/payload" >/dev/null 2>&1
}

verify_staged() { # sets VERSION, MIN_UP and BUNDLE (a private, verified copy)
  local tok="$STAGING/manifest.token" payload_b64 sig_b64 payload sha actual old_key=""
  local unsigned="release signature check FAILED: the staged files were not signed by Reallysec. Nothing was installed."
  [ -f "$tok" ] && [ ! -L "$tok" ] || die "no signed manifest in $STAGING. Download the update again \
from the settings page (gateways before 1.2.12 did not keep it)."
  command -v openssl >/dev/null || die "openssl is required to verify the release"
  WORK="$(mktemp -d "${TMPDIR:-/var/tmp}/rst-update.XXXXXX")"
  if [ -n "$RELEASE_PUBKEY" ]; then
    cp "$RELEASE_PUBKEY" "$WORK/pub.pem"
    if [ -n "$RELEASE_PUBKEY_OLD" ]; then cp "$RELEASE_PUBKEY_OLD" "$WORK/pub-old.pem"; fi
  else
    printf '%s\n' "$EMBEDDED_PUBKEY" > "$WORK/pub.pem"
    printf '%s\n' "$EMBEDDED_PUBKEY_OLD" > "$WORK/pub-old.pem"
  fi

  # Read the token once; every later step uses this copy.
  IFS=. read -r payload_b64 sig_b64 _ < <(tr -d '\r\n' < "$tok"; echo)
  [ -n "$payload_b64" ] && [ -n "$sig_b64" ] || die "staged manifest is malformed"
  printf '%s' "$payload_b64" > "$WORK/payload"
  printf '%s' "$sig_b64" | base64 -d > "$WORK/sig" 2>/dev/null || die "staged manifest is malformed"
  if ! signed_by "$WORK/pub.pem"; then
    signed_by "$WORK/pub-old.pem" || die "$unsigned"
    old_key=1
  fi
  payload="$(base64 -d < "$WORK/payload")" || die "staged manifest is malformed"

  printf '%s' "$payload" | grep -q "\"app_id\":\"$APP_ID\"" || die "staged manifest is for another product"
  VERSION="$(printf '%s' "$payload" | sed -n 's/.*"release_version":"\([^"]*\)".*/\1/p')"
  printf '%s' "$VERSION" | grep -Eq '^[0-9]+(\.[0-9]+)*$' || die "staged manifest has a bad version: '$VERSION'"
  if [ -n "$old_key" ] && ver_gt "$VERSION" "$OLD_KEY_UP_TO"; then die "$unsigned"; fi
  MIN_UP="$(printf '%s' "$payload" | sed -n 's/.*"min_updater_version":\([0-9][0-9]*\).*/\1/p')"
  MIN_UP="${MIN_UP:-0}"
  sha="$(printf '%s' "$payload" | grep -o '{[^{}]*"kind":"bundle"[^{}]*}' \
         | sed -n 's/.*"sha256":"\([0-9a-f]\{64\}\)".*/\1/p' | head -1)"
  [ -n "$sha" ] || die "staged manifest lists no delivery bundle"
  [ -f "$STAGING/$sha" ] && [ ! -L "$STAGING/$sha" ] || die "the delivery bundle is not in $STAGING; download the update again"

  # Hash a copy we own: the gateway could swap the staged file between our
  # check and our read.
  BUNDLE="$WORK/bundle.tar.gz"
  cp "$STAGING/$sha" "$BUNDLE"
  actual="$(sha256sum "$BUNDLE" | cut -d' ' -f1)"
  [ "$actual" = "$sha" ] || die "delivery bundle sha256 mismatch: the staged file is not the signed release. Nothing was installed."
}

# --- stack files: from the verified bundle only ----------------------------
drop_stack_backups() { local f; for f in $STACK_FILES; do rm -f "$STACK_DIR/$f.bak"; done; }
# A .bak left by an older update is two versions back, and rollback must not put it back
# over a file this update leaves unchanged: do_install drops them all first.
sync_stack_files() { # <version> — replace changed vendor files, keep <f>.bak
  local f cur new
  mkdir -p "$WORK/stack" || return 1
  for f in $STACK_FILES; do
    new="$WORK/stack/$f"
    tar -xzOf "$BUNDLE" "RST-AI-Copilot-for-Prometheus-$1/$f" > "$new" 2>/dev/null || continue
    cur="$STACK_DIR/$f"
    if [ -f "$cur" ] && cmp -s "$cur" "$new"; then continue; fi
    # Renamed into place: a run killed here must not leave half a copy to restore.
    if [ -f "$cur" ]; then { cp "$cur" "$cur.bak.tmp" && mv -f "$cur.bak.tmp" "$cur.bak"; } || return 1; fi
    # cat > keeps the file's owner (this runs under sudo; see env_set_tag).
    cat "$new" > "$cur" || return 1
    log "updated $f from the $1 bundle (previous copy kept as $f.bak)"
    STACK_CHANGED=1
    case "$f" in Caddyfile*) CADDY_CHANGED=1 ;; esac
  done
}
# This script, for the NEXT run. Without it a host keeps the updater it was
# installed with forever.
SELF="${RST_UPDATE_SELF:-$(readlink -f "$0" 2>/dev/null || echo "$0")}"
update_self() { # <version> — replace this script with the verified bundle's copy
  local new="$WORK/rst-update.sh"
  [ -f "$SELF" ] || return 0
  tar -xzOf "$BUNDLE" "RST-AI-Copilot-for-Prometheus-$1/deploy/rst-update.sh" > "$new" 2>/dev/null \
    && [ -s "$new" ] || return 0
  cmp -s "$SELF" "$new" && return 0
  # Rename, never rewrite in place: bash is still reading this file by offset,
  # and a new inode leaves that read untouched.
  if cp "$new" "$SELF.new" && chmod --reference="$SELF" "$SELF.new" \
     && { chown --reference="$SELF" "$SELF.new" 2>/dev/null || true; } \
     && mv -f "$SELF.new" "$SELF"; then
    log "updated rst-update.sh from the $1 bundle (takes effect on the next run)"
  else
    rm -f "$SELF.new"
    log "WARNING: could not update rst-update.sh; copy deploy/rst-update.sh from the $1 bundle by hand"
  fi
}
sync_tools() { # <version> — returns 0 when something was replaced
  local f new cur changed=1
  for f in $TOOL_FILES; do
    new="$WORK/tool"; cur="$STACK_DIR/$f"
    tar -xzOf "$BUNDLE" "RST-AI-Copilot-for-Prometheus-$1/$f" > "$new" 2>/dev/null && [ -s "$new" ] || continue
    if [ -f "$cur" ] && cmp -s "$cur" "$new"; then continue; fi
    # Renamed into place: cron may be running backup.sh right now.
    if mkdir -p "$(dirname "$cur")" && cp "$new" "$cur.new" && { case "$f" in *.sh) chmod 755 "$cur.new" ;; *) chmod 644 "$cur.new" ;; esac; } \
       && { [ ! -f "$cur" ] || chown --reference="$cur" "$cur.new" 2>/dev/null || true; } \
       && { case "$f" in *.sh) [ ! -f "$cur" ] || cp -p "$cur" "$cur.bak" ;; esac; } && mv -f "$cur.new" "$cur"; then
      log "updated $f from the $1 bundle"; changed=0
    else
      rm -f "$cur.new"; log "WARNING: could not update $f; copy it from the $1 bundle by hand"
    fi
  done
  return "$changed"
}

restore_stack_files() { # put back what sync_stack_files replaced
  local f
  for f in $STACK_FILES; do
    [ -f "$STACK_DIR/$f.bak" ] || continue
    cat "$STACK_DIR/$f.bak" > "$STACK_DIR/$f" || return 1
  done
  return 0
}

# ---------------------------------------------------------------------------
do_install() {
  lock
  [ ! -f "$PENDING" ] || die "the update to $(json_str "$PENDING" attempted_version) was interrupted. Run 'rst-update.sh --rollback' first, then update again."
  verify_staged
  local version="$VERSION"

  # Only ever move forward: a leftover staged release (already installed, or
  # older than what runs now) must not be installed: that would be a silent
  # downgrade. --rollback is the way back.
  local running; running="$(env_get_tag)"
  [ -n "$running" ] || { [ -f "$INSTALLED" ] && running="$(json_str "$INSTALLED" installed_version)"; }
  # Updaters up to 0.3.0 left deploy.sh and the backup scripts at their old version:
  # running this one again after such an update brings them up to date.
  if [ "$version" = "$running" ] && sync_tools "$version"; then
    own_vendor_files
    log "$version is already installed; its scripts and documents are now up to date"
    return 0
  fi
  if [ -n "$running" ] && ! ver_gt "$version" "$running"; then
    die "the staged release is $version, which is not newer than the running $running. Download the update from the settings page first (use --rollback to go back a version)."
  fi
  if [ "$MIN_UP" -gt "$UPDATER_VERSION" ]; then
    die "staged release $version needs updater >= $MIN_UP (this host has $UPDATER_VERSION). Copy deploy/rst-update.sh from the $version delivery bundle and re-run."
  fi

  tar -xzOf "$BUNDLE" "RST-AI-Copilot-for-Prometheus-$version/docs/RELEASE-NOTES.md" > "$WORK/notes.md" 2>/dev/null || true
  show_notes "$running" "$version" "$WORK/notes.md"
  if [ "$ASSUME_YES" = 0 ] && [ -t 0 ]; then
    local ans=''
    read -r -p "Install $version now? / 现在安装 $version？ [y/N]: " ans || true
    case "$ans" in y|Y|yes|YES|Yes) ;; *) log "nothing was changed"; return 0 ;; esac
  fi
  begin_record cli install "$running" "$version" "$WORK/notes.md"

  # docker load straight from the verified bundle — failure here leaves
  # current/compose untouched (§10).
  log "loading image for release $version ..."
  tar -xzOf "$BUNDLE" "RST-AI-Copilot-for-Prometheus-$version/RST-AI-Copilot-for-Prometheus-images-$version.tar"     | $DOCKER load >/dev/null || die "docker load failed; current install untouched"

  # Record the tag we are replacing so --rollback and the failure path can
  # both restore it. Empty => first install (fall back to the compose default).
  local prev_tag; prev_tag="$(env_get_tag)"
  drop_stack_backups
  printf '%s=%s\n' "$TAG_VAR" "$prev_tag" > "$ROLLBACK_ENV"
  write_json "$PENDING" "attempted_version=$version" "previous=$prev_tag" "started_at=$(now_iso)"

  # From here on every failure goes back by itself; only a killed run needs --rollback.
  local why=""
  if ! sync_stack_files "$version"; then
    why="could not be installed (writing the stack files failed)"
  else
    log "switching $SERVICE to $version and restarting ..."
    if ! env_set_tag "$version"; then why="could not be installed (writing $ENV_FILE failed)"
    elif ! compose_up; then why="could not be started (docker compose up failed)"
    elif ! health_ok; then why="failed health check"
    fi
  fi

  if [ -z "$why" ]; then
    log "health check passed; release $version is live"
    write_json "$INSTALLED" \
      "installed_version=$version" "previous=$prev_tag" "installed_at=$(now_iso)"
    rm -f "$FAILED" "$PENDING"
    if [ "$STACK_CHANGED" = 1 ]; then
      # A changed Caddyfile is a bind-mounted file, invisible to compose's
      # config hash, so caddy needs --force-recreate; doing it first means the
      # plain `up -d` after it finds caddy current and leaves it alone (one
      # restart, not two). `up -d` then applies compose changes to the rest.
      log "applying the updated stack files to the other services ..."
      { [ "$CADDY_CHANGED" = 0 ] || compose_cmd up -d --no-deps --force-recreate caddy; } \
        && compose_cmd up -d \
        || log "WARNING: the gateway is live, but applying the new stack files failed — run 'docker compose up -d --force-recreate' by hand"
    fi
    sync_tools "$version" || true
    update_self "$version"
    own_vendor_files
    log "old image kept (never auto-pruned); use --prune-old to reclaim disk"
    return 0
  fi

  # Failed → revert the tag and the stack files, restart the old image, keep the new
  # one + logs for diagnosis, and exit non-zero (§10).
  log "release $version $why; rolling back to '${prev_tag:-<compose default>}'"
  write_json "$FAILED" \
    "attempted_version=$version" "reverted_to=$prev_tag" "failed_at=$(now_iso)" || true
  if restore_stack_files && env_set_tag "$prev_tag" && compose_up; then
    REVERTED=1
    rm -f "$PENDING"
    die "release $version $why and was rolled back (see $FAILED)"
  fi
  die "release $version $why, and going back to '${prev_tag:-<compose default>}' failed too. Fix the cause \
(docker's message is above), then run 'rst-update.sh --rollback'."
}

do_rollback() {
  lock
  find_previous
  local prev="$PREV"
  log "rolling back to previous='${prev:-<compose default>}' ..."
  local running; running="$(env_get_tag)"
  [ -n "$running" ] || { [ -f "$INSTALLED" ] && running="$(json_str "$INSTALLED" installed_version)"; } || true
  begin_record cli rollback "$running" "$prev"
  # Until this has worked, another --rollback goes to the same version.
  write_json "$PENDING" "attempted_version=$running" "previous=$prev" "started_at=$(now_iso)"
  env_set_tag "$prev"
  if [ "$BAK_OK" = 1 ]; then
    restore_stack_files
  else
    log "WARNING: no copy of the $prev stack files; keeping the current ones"
    drop_stack_backups
  fi
  compose_up || die "compose up failed during rollback"
  if health_ok; then
    # No "previous": the replaced stack files are kept for one version only.
    write_json "$INSTALLED" "installed_version=$prev" "installed_at=$(now_iso)"
    rm -f "$PENDING"
    log "rolled back to '${prev:-<compose default>}'"
    return 0
  fi
  die "rollback to '${prev}' did not pass health check; manual intervention needed"
}

do_prune_old() {
  [ -f "$ROLLBACK_ENV" ] || die "no rollback.env; nothing recorded to prune"
  local old; old="$(sed -n "s/^$TAG_VAR=\(.*\)$/\1/p" "$ROLLBACK_ENV")"
  [ -n "$old" ] || die "rollback.env has no previous tag (was a first install)"
  [ "$old" != "$(env_get_tag)" ] || die "$old is the running version; nothing to prune"
  log "removing old image $IMAGE_REPO:$old ..."
  $DOCKER image rm "$IMAGE_REPO:$old" || die "docker image rm failed"
  log "pruned $IMAGE_REPO:$old"
}

ASSUME_YES=0
case "${1:-install}" in
  --yes)        ASSUME_YES=1; do_install ;;
  install|"")   do_install ;;
  --rollback)   do_rollback ;;
  --prune-old)  do_prune_old ;;
  # For deploy.sh
  --notes)      [ $# -eq 4 ] || die "--notes <from> <to> <file>"; show_notes "$2" "$3" "$4" ;;
  --installed)  shift; [ $# -ge 1 ] || die "--installed is for deploy.sh"; do_installed "$@" ;;
  --record)     shift; [ $# -ge 7 ] || die "--record is for deploy.sh"; do_record "$@" ;;
  -h|--help)    sed -n '4,48p' "$0" ;;
  *)            die "unknown argument: $1 (try --help)" ;;
esac
