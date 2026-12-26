#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# Tests for rst-update.sh using stub docker/compose/curl (no real containers).
# Releases are real: a delivery bundle signed with a throwaway RSA key, so the
# host-side signature + sha256 checks run for real (needs openssl).
# Covers §15: health-fail rollback, --rollback, updater gate, concurrency lock,
# happy install, version gate, and refusing anything the gateway staged that
# isn't the signed release. Run: bash deploy/test_rst_update.sh
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/rst-update.sh"
PASS=0; FAIL=0
ok()   { echo "PASS: $1"; PASS=$((PASS+1)); }
bad()  { echo "FAIL: $1"; FAIL=$((FAIL+1)); }

KEYS="$(mktemp -d)"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$KEYS/priv.pem" 2>/dev/null
openssl pkey -in "$KEYS/priv.pem" -pubout -out "$KEYS/pub.pem"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$KEYS/other.pem" 2>/dev/null
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$KEYS/old.pem" 2>/dev/null
openssl pkey -in "$KEYS/old.pem" -pubout -out "$KEYS/old-pub.pem"

make_env() { # sets up a fresh sandbox, echoes its dir
  local d; d="$(mktemp -d)"
  mkdir -p "$d/bin" "$d/release/staging"
  # --- stub binaries ---
  cat > "$d/bin/stub_docker" <<EOF
#!/usr/bin/env bash
case "\$1" in
  load) cat > "$d/loaded"; echo "Loaded image: rst-ai-copilot-for-prometheus-gateway:test" ;;
  # The default health probe asks docker for the container's health, since the
  # gateway publishes no port. Answer from the same health_state the curl stub
  # uses, so a test can drive either probe path identically.
  # Containers the test declares: ctr/<name> holds true (running) or false (stopped).
  inspect) case "\$*" in *State.Running*) cat "$d/ctr/\${!#}" 2>/dev/null; exit \$? ;; esac
    [ "\$(cat "$d/health_state" 2>/dev/null)" = "200" ] && echo healthy || echo starting ;;
  image) exit 0 ;;   # image rm
  *) exit 0 ;;
esac
EOF
  cat > "$d/bin/stub_compose" <<EOF
#!/usr/bin/env bash
# \`ps -q\` must yield a container id: the default health probe resolves the
# container through compose and then asks docker for its health.
for a in "\$@"; do [ "\$a" = "ps" ] && { echo "deadbeefcafe"; exit 0; }; done
# record the tag that compose would run with (read from the --env-file)
ef=""; for a in "\$@"; do [ "\$prev" = "--env-file" ] && ef="\$a"; prev="\$a"; done
tag="\$(sed -n 's/^GATEWAY_IMAGE_TAG=//p' "\$ef" 2>/dev/null | tail -1)"
echo "up tag=\${tag:-<default>} args=\$*" >> "$d/compose.calls"
[ "\$tag" != "\$(cat "$d/kill_at" 2>/dev/null)" ] || kill -9 \$PPID   # power loss, in effect
[ "\$tag" != "\$(cat "$d/up_fails_at" 2>/dev/null)" ]
EOF
  cat > "$d/bin/stub_curl" <<EOF
#!/usr/bin/env bash
cat "$d/health_state" 2>/dev/null || echo 000
EOF
  chmod +x "$d/bin"/*
  echo "200" > "$d/health_state"
  : > "$d/compose.yml"
  echo "$d"
}

# stage <dir> <version> [min_updater] [signing key] — what the gateway stages:
# the delivery bundle as staging/<sha> plus the signed manifest.token.
stage() {
  local d="$1" v="$2" min="${3:-0}" key="${4:-$KEYS/priv.pem}" w sha size payload sig
  w="$(mktemp -d)"
  mkdir -p "$w/RST-AI-Copilot-for-Prometheus-$v"
  echo "image-$v" > "$w/RST-AI-Copilot-for-Prometheus-$v/RST-AI-Copilot-for-Prometheus-images-$v.tar"
  # The vendor-owned stack files a real bundle carries (Caddyfile.sso left out
  # on purpose: a missing member must be skipped, not fatal).
  echo "compose-$v" > "$w/RST-AI-Copilot-for-Prometheus-$v/docker-compose.prod.yml"
  echo "sso-$v" > "$w/RST-AI-Copilot-for-Prometheus-$v/docker-compose.sso.yml"
  echo "caddy-$v" > "$w/RST-AI-Copilot-for-Prometheus-$v/Caddyfile"
  mkdir -p "$w/RST-AI-Copilot-for-Prometheus-$v/deploy"
  echo "updater-$v" > "$w/RST-AI-Copilot-for-Prometheus-$v/deploy/rst-update.sh"
  mkdir -p "$w/RST-AI-Copilot-for-Prometheus-$v/docs"
  if [ -n "${TOOLS:-}" ]; then   # a real bundle always has these
    mkdir -p "$w/RST-AI-Copilot-for-Prometheus-$v/scripts"
    echo "deploy-$v" > "$w/RST-AI-Copilot-for-Prometheus-$v/deploy.sh"; echo "backup-$v" > "$w/RST-AI-Copilot-for-Prometheus-$v/scripts/backup.sh"
  fi
  printf '## %s — 2027-01-01\n\n### Before you upgrade\n- back up %s\n\n### New\n- feature %s\n\n<!-- zh -->\n\n### 升级前请注意\n- 先备份 %s\n\n## 1.1.5 — 2026-12-30\n\n### Before you upgrade\n- check 1.1.5\n\n## 1.1.0 — 2026-12-29\n\n- old\n' "$v" "$v" "$v" "$v" \
    > "$w/RST-AI-Copilot-for-Prometheus-$v/docs/RELEASE-NOTES.md"
  tar -czf "$w/b.tar.gz" -C "$w" "RST-AI-Copilot-for-Prometheus-$v"
  sha="$(sha256sum "$w/b.tar.gz" | cut -d' ' -f1)"
  size="$(wc -c < "$w/b.tar.gz" | tr -d ' ')"
  cp "$w/b.tar.gz" "$d/release/staging/$sha"
  payload="$(printf '{"app_id":"rst_prometheus_ai_copilot","artifacts":[{"kind":"bundle","sha256":"%s","size":%s}],"min_updater_version":%s,"release_notes":%s,"release_version":"%s"}' \
    "$sha" "$size" "$min" "${RELEASE_NOTES_JSON:-[]}" "$v" | base64 | tr -d '\n')"
  sig="$(printf '%s' "$payload" | openssl dgst -sha256 -sigopt rsa_padding_mode:pss \
    -sigopt rsa_pss_saltlen:-1 -sign "$key" | base64 | tr -d '\n')"
  printf '%s.%s\n' "$payload" "$sig" > "$d/release/staging/manifest.token"
  echo "$sha"
}

run() { # run <dir> [args...] ; exports config + returns exit code
  local d="$1"; shift
  DOCKER="$d/bin/stub_docker" COMPOSE="$d/bin/stub_compose" CURL="$d/bin/stub_curl" \
  RELEASE_DIR="$d/release" ENV_FILE="$d/.env" COMPOSE_FILE="${CF-$d/compose.yml}" \
  RELEASE_PUBKEY="$KEYS/pub.pem" TMPDIR="$d" RST_UPDATE_SELF="$d/rst-update.sh" \
  HEALTH_INTERVAL=0 HEALTH_TIMEOUT=2 HEALTH_STREAK=2 UPDATER_VERSION=1 \
  ${WRAP:-bash} "$SCRIPT" "$@" < "${STDIN:-/dev/null}"   # no terminal: it must not ask
}

# refused <dir> <name> — exited non-zero with nothing loaded or restarted
refused() {
  [ ! -f "$1/compose.calls" ] && [ ! -f "$1/loaded" ] && grep -q 'GATEWAY_IMAGE_TAG=1.1.0' "$1/.env" \
    && ok "$2" || bad "$2: side effects leaked"
}

# --- 1. happy install ------------------------------------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null
if run "$d" >/dev/null 2>&1; then
  grep -q 'GATEWAY_IMAGE_TAG=1.2.0' "$d/.env" && grep -q '"installed_version":"1.2.0"' "$d/.updater/installed.json" \
    && grep -q 'image-1.2.0' "$d/loaded" \
    && ok "happy install: image from the bundle, tag switched, installed.json" || bad "happy install: state wrong"
else
  bad "happy install: exited non-zero"
fi

# --- 2. health failure rolls back ------------------------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null
echo "500" > "$d/health_state"     # never healthy
if run "$d" >/dev/null 2>&1; then
  bad "health fail: should have exited non-zero"
else
  grep -q 'GATEWAY_IMAGE_TAG=1.1.0' "$d/.env" && [ -f "$d/.updater/failed.json" ] \
    && tail -1 "$d/compose.calls" | grep -q 'tag=1.1.0' \
    && ok "health fail: reverted tag + failed.json + restarted old" || bad "health fail: rollback state wrong"
fi

# --- 3. --rollback ---------------------------------------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null
run "$d" >/dev/null 2>&1   # install 1.2.0 (prev=1.1.0)
if run "$d" --rollback >/dev/null 2>&1; then
  grep -q 'GATEWAY_IMAGE_TAG=1.1.0' "$d/.env" && ok "--rollback: back to previous 1.1.0" || bad "--rollback: tag wrong"
else
  bad "--rollback: exited non-zero"
fi

# --- 4. updater too old refused --------------------------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 2.0.0 99 >/dev/null   # needs updater 99
run "$d" >/dev/null 2>&1 && bad "updater gate: should refuse" || refused "$d" "updater gate: refused, nothing touched"

# --- 5. concurrency lock ---------------------------------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null
mkdir -p "$d/.updater/.lock"    # simulate another instance holding the lock
run "$d" >/dev/null 2>&1 && bad "lock: second instance should abort" || ok "lock: second instance blocked by held lock"

# --- 5b. releases up to 0.2.8 are signed with the old key -------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 0 "$KEYS/old.pem" >/dev/null
out="$(RST_OLD_KEY_UP_TO=1.2.0 RELEASE_PUBKEY_OLD="$KEYS/old-pub.pem" run "$d" 2>&1)" && grep -q 'GATEWAY_IMAGE_TAG=1.2.0' "$d/.env" \
  && ok "old release key: accepted next to the new one" || bad "old release key: $out"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 0 "$KEYS/old.pem" >/dev/null
out="$(RST_OLD_KEY_UP_TO=0.2.8 RELEASE_PUBKEY_OLD="$KEYS/old-pub.pem" run "$d" 2>&1)" && bad "old key on a newer release: should refuse" || {
  grep -q 'signature check FAILED' <<<"$out" && refused "$d" "old key on a newer release: refused" || bad "old key on a newer release: wrong error"; }

# --- 6. what a compromised gateway could stage is refused -------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 0 "$KEYS/other.pem" >/dev/null       # signed by someone else
out="$(RELEASE_PUBKEY_OLD="$KEYS/old-pub.pem" run "$d" 2>&1)" && bad "forged manifest: should refuse" || {
  grep -q 'signature check FAILED' <<<"$out" && refused "$d" "forged manifest: refused" || bad "forged manifest: wrong error"; }

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
sha="$(stage "$d" 1.2.0)"; echo "evil" >> "$d/release/staging/$sha"   # bundle swapped
out="$(run "$d" 2>&1)" && bad "tampered bundle: should refuse" || {
  grep -q 'sha256 mismatch' <<<"$out" && refused "$d" "tampered bundle: refused" || bad "tampered bundle: wrong error"; }

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null; rm "$d/release/staging/manifest.token"
run "$d" >/dev/null 2>&1 && bad "no manifest: should refuse" || refused "$d" "no signed manifest: refused"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" "1.2.0|e" >/dev/null                     # signed, but not a version
run "$d" >/dev/null 2>&1 && bad "bad version: should refuse" || refused "$d" "bad version string: refused"

# --- 7. staged release older than running is refused (the same version: 19) ---
for staged in 1.2.6; do
  d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.2.9\n' > "$d/.env"
  stage "$d" "$staged" >/dev/null
  if out="$(run "$d" 2>&1)"; then
    bad "version gate: staged $staged on 1.2.9 should be refused"
  else
    [ ! -f "$d/compose.calls" ] && grep -q 'GATEWAY_IMAGE_TAG=1.2.9' "$d/.env" \
      && grep -q "staged release is $staged, which is not newer than the running 1.2.9" <<<"$out" \
      && ok "version gate: staged $staged on 1.2.9 refused, nothing touched" \
      || bad "version gate: staged $staged side effects / message wrong"
  fi
done

# --- 8. 1.2.9 -> 1.2.10 installs (numeric, not string, comparison) ---------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.2.9\n' > "$d/.env"
stage "$d" 1.2.10 >/dev/null
if run "$d" >/dev/null 2>&1 && grep -q 'GATEWAY_IMAGE_TAG=1.2.10' "$d/.env"; then
  ok "version gate: 1.2.9 -> 1.2.10 installs"
else
  bad "version gate: 1.2.9 -> 1.2.10 should install"
fi

# --- 9. no tag in .env: running version comes from installed.json ----------
d="$(make_env)"; : > "$d/.env"
mkdir -p "$d/.updater"; echo '{"installed_version":"1.2.9","previous":"1.2.8"}' > "$d/.updater/installed.json"
stage "$d" 1.2.6 >/dev/null
if run "$d" >/dev/null 2>&1; then
  bad "version gate: installed.json fallback should refuse 1.2.6"
else
  [ ! -f "$d/compose.calls" ] && ok "version gate: falls back to installed.json" \
    || bad "version gate: installed.json fallback side effects"
fi

# --- 10. stack files come from the verified bundle; .bak + rollback --------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
echo "compose-1.1.0" > "$d/docker-compose.prod.yml"; echo "caddy-1.1.0" > "$d/Caddyfile"
stage "$d" 1.2.0 >/dev/null
if run "$d" >/dev/null 2>&1; then
  [ "$(cat "$d/docker-compose.prod.yml")" = "compose-1.2.0" ] && [ "$(cat "$d/Caddyfile")" = "caddy-1.2.0" ] \
    && [ "$(cat "$d/docker-compose.prod.yml.bak")" = "compose-1.1.0" ] \
    && [ "$(cat "$d/docker-compose.sso.yml")" = "sso-1.2.0" ] && [ ! -f "$d/Caddyfile.sso" ] \
    && ok "stack sync: compose + Caddyfile replaced from the bundle, old copy kept as .bak" \
    || bad "stack sync: files wrong"
  [ "$(grep -c 'force-recreate caddy' "$d/compose.calls")" = 1 ] \
    && ok "stack sync: changed Caddyfile restarts caddy exactly once" \
    || bad "stack sync: caddy force-recreated $(grep -c 'force-recreate caddy' "$d/compose.calls") times"
  run "$d" --rollback >/dev/null 2>&1 \
    && [ "$(cat "$d/docker-compose.prod.yml")" = "compose-1.1.0" ] && [ "$(cat "$d/Caddyfile")" = "caddy-1.1.0" ] \
    && ok "stack sync: --rollback restores the .bak copies" || bad "stack sync: --rollback left new files"
else
  bad "stack sync: install exited non-zero"
fi

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
echo "compose-1.1.0" > "$d/docker-compose.prod.yml"
stage "$d" 1.2.0 >/dev/null; echo "500" > "$d/health_state"
run "$d" >/dev/null 2>&1 && bad "stack sync: health fail should exit non-zero" || {
  [ "$(cat "$d/docker-compose.prod.yml")" = "compose-1.1.0" ] \
    && ok "stack sync: health failure puts the old compose back" || bad "stack sync: health failure kept the new compose"; }

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
echo "compose-1.2.0" > "$d/docker-compose.prod.yml"   # already identical
echo "caddy-1.2.0" > "$d/Caddyfile"                    # already identical
echo "caddy-0.9" > "$d/Caddyfile.bak"                  # stale, from an older update
stage "$d" 1.2.0 >/dev/null
run "$d" >/dev/null 2>&1 && [ ! -f "$d/docker-compose.prod.yml.bak" ] \
  && ok "stack sync: identical file is left alone (no .bak)" || bad "stack sync: identical file was rewritten"
grep -q 'force-recreate' "$d/compose.calls" \
  && bad "stack sync: caddy recreated though no Caddyfile changed" \
  || ok "stack sync: unchanged Caddyfile leaves caddy alone"
run "$d" --rollback >/dev/null 2>&1
[ "$(cat "$d/Caddyfile")" = "caddy-1.2.0" ] \
  && ok "stack sync: a stale .bak from an older update is not restored" \
  || bad "stack sync: rollback restored a stale .bak ($(cat "$d/Caddyfile"))"

# --- 11. the updater replaces itself from the verified bundle ---------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
echo "updater-1.1.0" > "$d/rst-update.sh"; chmod 750 "$d/rst-update.sh"
mode="$(stat -c %a "$d/rst-update.sh")"   # 750 on Linux; Windows checkouts can't hold it
stage "$d" 1.2.0 >/dev/null
run "$d" >/dev/null 2>&1 && [ "$(cat "$d/rst-update.sh")" = "updater-1.2.0" ] \
  && [ "$(stat -c %a "$d/rst-update.sh")" = "$mode" ] && [ ! -e "$d/rst-update.sh.new" ] \
  && ok "self-update: host copy replaced from the bundle, mode kept" \
  || bad "self-update: host copy is '$(cat "$d/rst-update.sh")'"

# The real case: the running script is the one replaced. It must finish its
# own run (bash keeps reading the old inode) and leave the new copy behind.
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
cp "$SCRIPT" "$d/rst-update.sh"
stage "$d" 1.2.0 >/dev/null
out="$(SCRIPT="$d/rst-update.sh" run "$d" 2>&1)" \
  && grep -q 'old image kept' <<<"$out" && [ "$(cat "$d/rst-update.sh")" = "updater-1.2.0" ] \
  && ok "self-update: the running script finishes its run after replacing itself" \
  || bad "self-update: run broke after replacing itself: $(tail -2 <<<"$out")"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
echo "updater-1.1.0" > "$d/rst-update.sh"
stage "$d" 1.2.0 >/dev/null; echo "500" > "$d/health_state"
run "$d" >/dev/null 2>&1; [ "$(cat "$d/rst-update.sh")" = "updater-1.1.0" ] \
  && ok "self-update: a failed install keeps the old updater" \
  || bad "self-update: failed install replaced the updater"

# --- 12. a compromised gateway owns release/: nothing in it may steer root ---
d="$(make_env)"; printf 'KEEP=a|b&c\\1\nGATEWAY_IMAGE_TAG=1.2.0\n' > "$d/.env"
echo "{\"installed_version\":\"1.2.0\",\"previous\":\"1.1.0|;e touch $d/pwned #\"}" > "$d/release/installed.json"
run "$d" --rollback >/dev/null 2>&1 && bad "hostile previous version: should be refused" || {
  [ ! -e "$d/pwned" ] && [ ! -f "$d/compose.calls" ] && grep -qx 'GATEWAY_IMAGE_TAG=1.2.0' "$d/.env" \
    && ok "hostile previous version is refused, nothing runs" || bad "hostile previous version had an effect"; }

d="$(make_env)"; printf 'KEEP=a|b&c\\1\nGATEWAY_IMAGE_TAG=1.2.0\n' > "$d/.env"
echo '{"installed_version":"1.2.0","previous":"1.1.0"}' > "$d/release/installed.json"
run "$d" --rollback >/dev/null 2>&1 && grep -qx 'GATEWAY_IMAGE_TAG=1.1.0' "$d/.env" && grep -qxF 'KEEP=a|b&c\1' "$d/.env" \
  && ok "rollback right after an update by a 0.2.8 updater still works" || bad "rollback from the old location failed"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"; echo precious > "$d/victim"
for f in rollback.env installed.json failed.json; do ln -s "$d/victim" "$d/release/$f"; done
mkdir "$d/release/.lock"
stage "$d" 1.2.0 >/dev/null
if run "$d" >/dev/null 2>&1 && [ "$(cat "$d/victim")" = precious ]; then
  ok "planted links and a planted lock in release/ are ignored"
else
  bad "planted files in release/ interfered (victim: $(cat "$d/victim"))"
fi
if [ -L "$d/release/rollback.env" ]; then
  d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
  sha="$(stage "$d" 1.2.0)"; mv "$d/release/staging/$sha" "$d/elsewhere"; ln -s "$d/elsewhere" "$d/release/staging/$sha"
  run "$d" >/dev/null 2>&1 && bad "symlinked bundle: should be refused" || refused "$d" "symlinked bundle is refused"
fi

# --- 13. release notes before, one record after, for the console ------------
hrec() { ls -1 "$1/.updater/public/history/"*.json 2>/dev/null | sort | tail -1; }   # newest record
hv() { sed -n "s/.*\"$2\":\"\([^\"]*\)\".*/\1/p" "$(hrec "$1")" 2>/dev/null; }
hcount() { ls -1 "$1/.updater/public/history/"*.json 2>/dev/null | wc -l | tr -d ' '; }

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"; stage "$d" 1.2.0 >/dev/null
out="$(LC_ALL=C.UTF-8 run "$d" 2>/dev/null)"
[ "$(grep -E '^(### |- |## )' <<<"$out" | tr '\n' '|')" = "### Before you upgrade|- back up 1.2.0|- check 1.1.5|## 1.2.0 — 2027-01-01|### New|- feature 1.2.0|## 1.1.5 — 2026-12-30|" ] \
  && ok "notes: every version in between, 'before you upgrade' together on top" || bad "notes: $out"
[ "$(hcount "$d")" = 1 ] && [ "$(hv "$d" state)" = succeeded ] && [ "$(hv "$d" method)" = cli ] \
  && [ "$(hv "$d" version_from)" = 1.1.0 ] && [ "$(hv "$d" version_to)" = 1.2.0 ] && [ "$(hv "$d" version_now)" = 1.2.0 ] \
  && [ -n "$(hv "$d" requested_by)" ] && [ -z "$(hv "$d" message)" ] && grep -q '^## 1.2.0' "$(hrec "$d" | sed 's/json$/md/')" \
  && ok "history: an update is recorded, with the bundle's notes" || bad "history: update: $(cat "$(hrec "$d")" 2>/dev/null)"
if [ "$(uname -s)" = Linux ]; then
  [ "$(stat -c %a "$d/.updater") $(stat -c %a "$d/.updater/public/history") $(stat -c %a "$(hrec "$d")")" = "700 755 644" ] \
    && ok "history: readable for the gateway, the rest of .updater is not" || bad "history: modes"
fi
sleep 1; run "$d" --rollback >/dev/null 2>&1
[ "$(hcount "$d")" = 2 ] && [ "$(hv "$d" action)" = rollback ] && [ "$(hv "$d" version_from)" = 1.2.0 ] \
  && [ "$(hv "$d" version_to)" = 1.1.0 ] && ok "history: --rollback is recorded" || bad "history: rollback: $(cat "$(hrec "$d")")"
stage "$d" 1.0.0 >/dev/null; run "$d" >/dev/null 2>&1
[ "$(hcount "$d")" = 2 ] && ok "history: a refusal adds nothing" || bad "history: count $(hcount "$d")"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null; echo 500 > "$d/health_state"; run "$d" >/dev/null 2>&1; rc=$?
[ "$rc" = 1 ] && [ "$(hv "$d" state)" = rolled_back ] && [ "$(hv "$d" version_now)" = 1.1.0 ] && grep -q 'health check' <<<"$(hv "$d" message)" \
  && ok "history: failed health check: rolled_back, reason, version still 1.1.0" || bad "history: failed ($rc): $(cat "$(hrec "$d")")"

# .env without a tag: the version comes from installed.json
d="$(make_env)"; : > "$d/.env"; mkdir -p "$d/.updater"; echo '{"installed_version":"1.1.0","previous":""}' > "$d/.updater/installed.json"
stage "$d" 1.2.0 >/dev/null; run "$d" >/dev/null 2>&1
[ "$(hv "$d" version_from)" = 1.1.0 ] && [ "$(hv "$d" version_to)" = 1.2.0 ] \
  && ok "history: without a tag in .env, the old version comes from installed.json" || bad "history: no tag: $(cat "$(hrec "$d")" 2>/dev/null)"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.3.0\n' > "$d/.env"; echo '## 1.3.0' > "$d/n.md"
for i in 1 2 3 4; do
  HISTORY_KEEP=3 run "$d" --record offline 0 1.2.0 1.3.0 1.3.0 2026-12-24T00:00:00Z "$d/n.md" >/dev/null 2>&1
done
[ "$(hcount "$d")" = 3 ] && [ "$(ls "$d/.updater/public/history/"*.md | wc -l | tr -d ' ')" = 3 ] && [ "$(hv "$d" method)" = offline ] \
  && ok "history: --record writes offline updates, only HISTORY_KEEP stay" || bad "history: --record count $(hcount "$d")"
run "$d" --record offline 0 '1.2.0"x' 1.3.0 1.3.0 2026-12-24T00:00:00Z "$d/n.md" >/dev/null 2>&1
run "$d" --record 'x;y' 0 1.2.0 1.3.0 1.3.0 2026-12-24T00:00:00Z "$d/n.md" >/dev/null 2>&1
[ "$(hcount "$d")" = 3 ] && ok "history: --record refuses bad values" || bad "history: bad values written"

# On a terminal it asks first (util-linux script gives it one).
if script -qec true /dev/null >/dev/null 2>&1; then
  tty() { local d="$1"; shift; printf '%s\n' "$1" > "$d/answer"; shift
    printf '#!/bin/sh\nexec script -qec "bash $*" /dev/null\n' > "$d/tty"; chmod +x "$d/tty"
    WRAP="$d/tty" STDIN="$d/answer" run "$d" "$@" >/dev/null 2>&1; }
  d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"; stage "$d" 1.2.0 >/dev/null
  tty "$d" n; refused "$d" "confirmation: 'n' changes nothing"
  [ "$(hcount "$d")" = 0 ] || bad "confirmation: 'n' was recorded"
  tty "$d" y; grep -q 'GATEWAY_IMAGE_TAG=1.2.0' "$d/.env" && ok "confirmation: 'y' installs" || bad "confirmation: 'y'"
  d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"; stage "$d" 1.2.0 >/dev/null
  tty "$d" n --yes; grep -q 'GATEWAY_IMAGE_TAG=1.2.0' "$d/.env" && ok "--yes installs without asking" || bad "--yes"
fi

# --- 14. a manifest full of notes changes nothing for the installer ----------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
RELEASE_NOTES_JSON="$(awk 'BEGIN { printf "[{\"notes_en\":\"say \\\"release_version\\\":\\\"9.9.9\\\" {\\\"kind\\\":\\\"bundle\\\"}\",\"version\":\"1.2.0\"}";
  for (i = 0; i < 420; i++) printf ",{\"notes_en\":\"line one\\nline two of some length, to fill the token up to its limit\",\"version\":\"1.1.%d\"}", i; printf "]" }')" \
  stage "$d" 1.2.0 >/dev/null
size="$(wc -c < "$d/release/staging/manifest.token" | tr -d ' ')"
run "$d" >/dev/null 2>&1 && grep -q 'GATEWAY_IMAGE_TAG=1.2.0' "$d/.env" && [ "$size" -gt 50000 ] && [ "$size" -lt 60000 ] \
  && ok "manifest with $size bytes of notes installs" || bad "manifest with notes: size=$size $(cat "$d/.env")"

# --- 15. a failed "compose up" is reverted like a failed health check --------
# state <dir> <installed_version> <previous> <rollback tag> [dir of the records] — what updaters
# up to 0.3.0 leave behind (they never removed rollback.env and wrote no other marker)
state() { local s="${5:-$1/.updater}"; mkdir -p "$s"
  [ -z "$2" ] || printf '{"installed_version":"%s","previous":"%s","installed_at":"2026-12-01T00:00:00Z"}\n' "$2" "$3" > "$s/installed.json"
  printf 'GATEWAY_IMAGE_TAG=%s\n' "$4" > "$s/rollback.env"; }
tag_is() { [ "$(sed -n 's/^GATEWAY_IMAGE_TAG=//p' "$1/.env")" = "$2" ]; }

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"; echo compose-1.1.0 > "$d/docker-compose.prod.yml"
stage "$d" 1.2.0 >/dev/null; run "$d" >/dev/null 2>&1; rm -f "$d"/release/staging/*
stage "$d" 1.3.0 >/dev/null; echo 1.3.0 > "$d/up_fails_at"; sleep 1
out="$(run "$d" 2>&1)" && bad "up fails: should exit non-zero"
tag_is "$d" 1.2.0 && [ "$(cat "$d/docker-compose.prod.yml")" = compose-1.2.0 ] && tail -1 "$d/compose.calls" | grep -q 'tag=1.2.0' \
  && [ "$(hv "$d" state)" = rolled_back ] && [ "$(hv "$d" version_now)" = 1.2.0 ] && grep -q 'compose up' <<<"$(hv "$d" message)" \
  && ok "up fails: tag, stack files and container go back by themselves" || bad "up fails: $(cat "$d/.env") $(cat "$d/docker-compose.prod.yml") $out"
out="$(run "$d" --rollback 2>&1)" && bad "--rollback after an automatic one: should refuse" || {
  tag_is "$d" 1.2.0 && grep -q 'already rolled back' <<<"$out" \
    && ok "--rollback after an automatic one doesn't go a version too far" || bad "--rollback after an automatic one: $(cat "$d/.env") $out"; }

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null; echo 1.2.0 > "$d/up_fails_at"; run "$d" >/dev/null 2>&1
tag_is "$d" 1.1.0 && ok "up fails on the first online update: back to 1.1.0" || bad "first update, up fails: $(cat "$d/.env")"

# --- 16. --rollback after an interrupted update uses the tag recorded for it --
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"; echo compose-1.1.0 > "$d/docker-compose.prod.yml"
stage "$d" 1.2.0 >/dev/null; run "$d" >/dev/null 2>&1; rm -f "$d"/release/staging/*
stage "$d" 1.3.0 >/dev/null; echo 1.3.0 > "$d/kill_at"; run "$d" >/dev/null 2>&1; rm "$d/kill_at"
tag_is "$d" 1.3.0 || bad "kill: the update wasn't interrupted where intended"
out="$(run "$d" --rollback 2>&1)"; grep -q "rmdir" <<<"$out" && ok "lock left by a killed run: the message says how to remove it" || bad "stale lock message"
rmdir "$d/.updater/.lock"; run "$d" --rollback >/dev/null 2>&1
tag_is "$d" 1.2.0 && [ "$(cat "$d/docker-compose.prod.yml")" = compose-1.2.0 ] \
  && ok "--rollback after a killed update: the version it replaced, with its stack files" || bad "killed: $(cat "$d/.env") $(cat "$d/docker-compose.prod.yml")"
run "$d" --rollback >/dev/null 2>&1; tag_is "$d" 1.2.0 && ok "--rollback twice stays there" || bad "--rollback twice: $(cat "$d/.env")"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.3.0\n' > "$d/.env"; state "$d" 1.2.0 1.1.0 1.2.0
echo compose-1.3.0 > "$d/docker-compose.prod.yml"; echo compose-1.2.0 > "$d/docker-compose.prod.yml.bak"
run "$d" --rollback >/dev/null 2>&1; tag_is "$d" 1.2.0 && [ "$(cat "$d/docker-compose.prod.yml")" = compose-1.2.0 ] \
  && ok "records of a 0.3.0 updater, up failed: back to the replaced version" || bad "0.3.0 records: $(cat "$d/.env")"
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.2.0\n' > "$d/.env"; state "$d" "" "" 1.1.0
run "$d" --rollback >/dev/null 2>&1; tag_is "$d" 1.1.0 && ok "the same on the first online update" || bad "0.3.0 records, first update: $(cat "$d/.env")"
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.2.0\n' > "$d/.env"; state "$d" "" "" 1.1.0 "$d/release"
run "$d" --rollback >/dev/null 2>&1; tag_is "$d" 1.1.0 && ok "the same with a 0.2.8 updater's records in release/" || bad "0.2.8 records: $(cat "$d/.env")"
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.2.0\n' > "$d/.env"; state "$d" "" "" "1.1.0|;x" "$d/release"
run "$d" --rollback >/dev/null 2>&1; tag_is "$d" 1.2.0 && [ ! -f "$d/compose.calls" ] && ok "a hostile recorded tag is refused" || bad "hostile tag: $(cat "$d/.env")"

# --- 17. a bundle installed by deploy.sh counts too --------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"; echo compose-1.1.0 > "$d/docker-compose.prod.yml"
stage "$d" 1.2.0 >/dev/null; run "$d" >/dev/null 2>&1
printf 'GATEWAY_IMAGE_TAG=1.3.0\n' > "$d/.env"; echo compose-1.3.0 > "$d/docker-compose.prod.yml"   # what deploy.sh does
cp -r "$d" "$d.old"; cp -r "$d" "$d.after"
run "$d" --installed 1.3.0 1.2.0 >/dev/null 2>&1
grep -q '"installed_version":"1.3.0","previous":"1.2.0"' "$d/.updater/installed.json" && run "$d" --rollback >/dev/null 2>&1
tag_is "$d" 1.2.0 && [ "$(cat "$d/docker-compose.prod.yml")" = compose-1.3.0 ] \
  && ok "--rollback after an offline upgrade: one version back, no older stack files" || bad "offline: $(cat "$d/.env") $(cat "$d/docker-compose.prod.yml")"
run "$d.old" --rollback >/dev/null 2>&1; tag_is "$d.old" 1.2.0 && [ "$(cat "$d.old/docker-compose.prod.yml")" = compose-1.3.0 ] \
  && ok "the same when an older deploy.sh recorded nothing" || bad "offline, no record: $(cat "$d.old/.env")"
# Offline upgrade by an older deploy.sh, then an online one whose "up" failed.
printf 'GATEWAY_IMAGE_TAG=1.4.0\n' > "$d.after/.env"; state "$d.after" 1.2.0 1.1.0 1.3.0
run "$d.after" --rollback >/dev/null 2>&1; tag_is "$d.after" 1.3.0 \
  && ok "offline upgrade, then a failed online one: back to the offline version" || bad "offline + failed online: $(cat "$d.after/.env")"
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.3.0\n' > "$d/.env"; run "$d" --installed 1.3.0 >/dev/null 2>&1
out="$(run "$d" --rollback 2>&1)" && bad "rollback on a new install: should refuse" || {
  tag_is "$d" 1.3.0 && grep -q 'nothing to roll back' <<<"$out" && ok "--rollback on a new install: nothing to roll back" || bad "new install rollback: $out"; }

# --- 18. the stack is found even when its gateway is down --------------------
picks() { # <expected file> <name> — with $d prepared
  : > "$d/compose.calls"; printf 'GATEWAY_IMAGE_TAG=1.2.0\n' > "$d/.env"; state "$d" 1.2.0 1.1.0 1.1.0
  CF='' run "$d" --rollback >/dev/null 2>&1
  grep -q -- "-f $1 " "$d/compose.calls" && ok "$2" || bad "$2: $(cat "$d/compose.calls")"; }
N=rst-ai-copilot-for-prometheus
d="$(make_env)"; mkdir "$d/ctr"; echo false > "$d/ctr/$N-sso-gateway"; picks docker-compose.sso.yml "stack: a stopped SSO gateway is still SSO"
echo false > "$d/ctr/$N-gateway"; picks docker-compose.prod.yml "stack: both stopped, nothing recorded: built-in login"
echo sso > "$d/.updater/stack"; picks docker-compose.sso.yml "stack: both stopped: the one deploy.sh started last"
echo true > "$d/ctr/$N-gateway"; picks docker-compose.prod.yml "stack: the running one wins"

# --- 19. what the operator runs by hand is updated as well --------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"; mkdir -p "$d/scripts"; echo deploy-1.1.0 > "$d/deploy.sh"; echo backup-1.1.0 > "$d/scripts/backup.sh"
TOOLS=1 stage "$d" 1.2.0 >/dev/null; run "$d" >/dev/null 2>&1
[ "$(cat "$d/deploy.sh" "$d/scripts/backup.sh" "$d/deploy.sh.bak" | tr '\n' ' ')" = "deploy-1.2.0 backup-1.2.0 deploy-1.1.0 " ] && [ -x "$d/deploy.sh" ] \
  && ok "an update brings deploy.sh and the backup scripts along" || bad "tools: $(cat "$d/deploy.sh" "$d/scripts/backup.sh")"
# An updater up to 0.3.0 left them behind; running the new one again catches up, without a restart.
echo deploy-1.1.0 > "$d/deploy.sh"; : > "$d/compose.calls"
run "$d" >/dev/null 2>&1 && [ "$(cat "$d/deploy.sh")" = deploy-1.2.0 ] && [ ! -s "$d/compose.calls" ] && tag_is "$d" 1.2.0 \
  && ok "the installed release run again: only the scripts are refreshed" || bad "tools catch-up: $(cat "$d/deploy.sh")"
run "$d" >/dev/null 2>&1 && bad "nothing left to do: should refuse as before" || ok "once they are current, it refuses as before"
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"; echo deploy-1.1.0 > "$d/deploy.sh"; TOOLS=1 stage "$d" 1.2.0 >/dev/null; echo 500 > "$d/health_state"
run "$d" >/dev/null 2>&1; [ "$(cat "$d/deploy.sh")" = deploy-1.1.0 ] && ok "a failed update leaves them alone" || bad "failed update replaced deploy.sh"

rm -rf "$KEYS"
echo "-----"
echo "rst-update.sh: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
