#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# Tests for install.sh's download sources and release-signature checks (--download-only;
# no docker, no network). The China mirror and a fake GitHub are local file:// trees,
# signed with a throwaway key; real GitHub is made unreachable through a dead proxy, so
# the automatic fallback is exercised without touching the internet.
# Run: bash scripts/test_install.sh
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/install.sh"
PASS=0; FAIL=0
ok()  { echo "PASS: $1"; PASS=$((PASS+1)); }
bad() { echo "FAIL: $1"; FAIL=$((FAIL+1)); }

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT

# The embedded release keys must be the gateway's (0.1.0 shipped the ported product's key):
# EMBEDDED_PUBKEY is signed_token.RELEASE_PUBLIC_KEY, EMBEDDED_PUBKEY_OLD the license key.
pem_after() { sed -n "/^$2/,/-----END PUBLIC KEY-----/p" "$HERE/../$1" | tr -d "\r" | sed "s/^$2//; s/'\$//"; }
# tr: a Windows checkout may give the .pem CRLF line endings.
for f in scripts/install.sh deploy/rst-update.sh; do
  pem_after "$f" "EMBEDDED_PUBKEY_OLD='" | diff -q - <(tr -d '\r' < "$HERE/../app/keys/license_public.pem") >/dev/null \
    || { echo "FAIL: $f embeds an old key other than app/keys/license_public.pem" >&2; exit 1; }
  new="$(pem_after "$f" "EMBEDDED_PUBKEY='")"
  [ -n "$new" ] && [ "$new" = "$(pem_after app/backend/signed_token.py 'RELEASE_PUBLIC_KEY = b"""')" ] \
    || { echo "FAIL: $f embeds a release key other than signed_token.RELEASE_PUBLIC_KEY" >&2; exit 1; }
done
url() { local r; r="$(cd "$1" && (pwd -W 2>/dev/null || pwd))"; echo "file:///${r#/}"; }  # Git Bash curl wants D:/...

# Throwaway release key (and a second one for forgeries); install.sh trusts $RELEASE_PUBKEY.
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$T/key.pem" 2>/dev/null
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$T/evil.pem" 2>/dev/null
openssl pkey -in "$T/key.pem" -pubout -out "$T/pub.pem"
export RELEASE_PUBKEY="$T/pub.pem"
# The fixtures use small version numbers; only the pre-rename test below sits before the cutoff.
export RST_LEGACY_STEM_BEFORE=1.0.0

# The key releases were signed with before the split; trusted only up to RST_OLD_KEY_UP_TO.
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$T/old.pem" 2>/dev/null
openssl pkey -in "$T/old.pem" -pubout -out "$T/old-pub.pem"
export RELEASE_PUBKEY_OLD="$T/old-pub.pem" RST_OLD_KEY_UP_TO=1.2.9

# token <manifest version> <bundle sha256> [key] -> release-manifest.token on stdout
token() {
  local p
  p="$(printf '{"app_id":"rst_prometheus_ai_copilot","artifacts":[{"kind":"bundle","sha256":"%s","size":1}],"created_at":"","min_updater_version":1,"min_upgrade_from":"","release_version":"%s"}' \
    "$2" "$1" | base64 | tr -d '\n')"
  printf '%s.%s\n' "$p" "$(printf '%s' "$p" | openssl dgst -sha256 -sigopt rsa_padding_mode:pss \
    -sigopt rsa_pss_saltlen:-1 -sign "${3:-$T/key.pem}" | base64 | tr -d '\n')"
}
# mk <dir> <version> [token: signed (default) | old | none | evil | v=<other version>]
mk() {
  local d="$1" v="$2" a="RST-AI-Copilot-for-Prometheus-$2.tar.gz" sha
  mkdir -p "$d"; echo "bundle $v" > "$d/$a"
  (cd "$d" && sha256sum "$a" > "$a.sha256")
  sha="$(sha256sum "$d/$a" | cut -d' ' -f1)"
  case "${3:-signed}" in
    signed) token "$v" "$sha" > "$d/release-manifest.token" ;;
    old)    token "$v" "$sha" "$T/old.pem" > "$d/release-manifest.token" ;;
    evil)   token "$v" "$sha" "$T/evil.pem" > "$d/release-manifest.token" ;;
    v=*)    token "${3#v=}" "$sha" > "$d/release-manifest.token" ;;
    none)   ;;
  esac
}

# Fake COS layout: rst-ai-copilot-for-prometheus/<version>/<file> + latest/VERSION
C="$T/cos/rst-ai-copilot-for-prometheus"
mk "$C/1.0.0" 1.0.0; mk "$C/1.0.1" 1.0.1
mk "$C/2.0.0" 2.0.0 evil; mk "$C/2.1.0" 2.1.0 v=2.0.0; mk "$C/2.2.0" 2.2.0 none
mkdir -p "$C/latest"; echo 1.0.1 > "$C/latest/VERSION"
mk "$C/1.2.9" 1.2.9 old; mk "$C/1.2.10" 1.2.10 old
COS="$(url "$T/cos")"
# Fake GitHub: releases/download/v<version>/<file> + the releases API listing.
G="$T/gh/download"
mk "$G/v1.0.0" 1.0.0; mk "$G/v1.0.1" 1.0.1; mk "$G/v1.0.2" 1.0.2 none
mkdir -p "$G/v2.2.0"; token 2.2.0 "$(sha256sum "$C/2.2.0/RST-AI-Copilot-for-Prometheus-2.2.0.tar.gz" | cut -d' ' -f1)" \
  > "$G/v2.2.0/release-manifest.token"   # the mirror lacks this token; GitHub has it
printf '[{"tag_name": "v1.0.2"}, {"tag_name": "v1.0.1"}, {"tag_name": "v1.0.0"}]' > "$T/gh/api.json"
GH=(env RST_GITHUB_BASE="$(url "$T/gh")" RST_GITHUB_API="$(url "$T/gh")/api.json")
DEAD=(env https_proxy=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9)

run() {  # workdir, args... -> output in $out, status in $rc
  local w="$1"; shift; mkdir -p "$w"
  out="$(cd "$w" && "$@" 2>&1)"; rc=$?
}
none_in() { ! ls "$1"/*.tar.gz >/dev/null 2>&1; }

run "$T/w1" env RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --download-only
[ "$rc" = 0 ] && [ -f "$T/w1/RST-AI-Copilot-for-Prometheus-1.0.1.tar.gz" ] && echo "$out" | grep -q 'signed manifest OK' \
  && ok "--mirror cn downloads latest/VERSION from the mirror, signature verified" || bad "--mirror cn ($out)"

run "$T/w2" env RST_COS_BASE="$COS" RST_MIRROR=cn bash "$SCRIPT" --version v1.0.0 --download-only
[ "$rc" = 0 ] && [ -f "$T/w2/RST-AI-Copilot-for-Prometheus-1.0.0.tar.gz" ] \
  && ok "RST_MIRROR=cn + --version picks that version" || bad "--version via mirror ($out)"

run "$T/w3" "${DEAD[@]}" RST_COS_BASE="$COS" bash "$SCRIPT" --download-only
[ "$rc" = 0 ] && [ -f "$T/w3/RST-AI-Copilot-for-Prometheus-1.0.1.tar.gz" ] && echo "$out" | grep -q 'download from github failed' \
  && ok "GitHub unreachable -> falls back to the mirror" || bad "fallback ($out)"

run "$T/w4" "${DEAD[@]}" RST_COS_BASE="$COS" bash "$SCRIPT" --mirror github --download-only
[ "$rc" != 0 ] && none_in "$T/w4" \
  && ok "--mirror github never uses the mirror" || bad "--mirror github ($out)"

run "$T/w5" "${DEAD[@]}" env -u RST_COS_BASE bash "$SCRIPT" --download-only
[ "$rc" != 0 ] && echo "$out" | grep -q 'China mirror not configured' \
  && ok "placeholder mirror is skipped with a message" || bad "placeholder ($out)"

run "$T/w7" bash "$SCRIPT" --mirror nope --download-only
[ "$rc" != 0 ] && echo "$out" | grep -q 'must be github or cn' \
  && ok "rejects an unknown --mirror" || bad "bad --mirror ($out)"

run "$T/s1" "${GH[@]}" bash "$SCRIPT" --mirror github --version 1.0.0 --download-only
[ "$rc" = 0 ] && [ -f "$T/s1/RST-AI-Copilot-for-Prometheus-1.0.0.tar.gz" ] && echo "$out" | grep -q 'matches the signed release' \
  && ok "GitHub: valid signed release installs" || bad "valid github ($out)"

run "$T/s2" env RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --version 2.0.0 --download-only
[ "$rc" != 0 ] && none_in "$T/s2" && echo "$out" | grep -q 'signature check FAILED' \
  && ok "forged signature is refused, no archive left" || bad "forged signature ($out)"

run "$T/k1" env RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --version 1.2.9 --download-only
[ "$rc" = 0 ] && [ -f "$T/k1/RST-AI-Copilot-for-Prometheus-1.2.9.tar.gz" ] \
  && ok "old key: still accepted for the last release it signed" || bad "old key, last release ($out)"

run "$T/k2" env RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --version 1.2.10 --download-only
[ "$rc" != 0 ] && none_in "$T/k2" && echo "$out" | grep -q 'signature check FAILED' \
  && ok "old key: refused for any newer release" || bad "old key, newer release ($out)"

run "$T/s3" env RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --version 2.1.0 --download-only
[ "$rc" != 0 ] && none_in "$T/s3" && echo "$out" | grep -q 'another version' \
  && ok "validly signed token for another version is refused" || bad "wrong version ($out)"

run "$T/s4" "${GH[@]}" bash "$SCRIPT" --mirror github --download-only
[ "$rc" = 0 ] && [ -f "$T/s4/RST-AI-Copilot-for-Prometheus-1.0.1.tar.gz" ] \
  && echo "$out" | grep -q '1.0.2 is not signed yet' && echo "$out" | grep -q 'installing 1.0.1' \
  && ok "newest release unsigned -> installs the previous signed one, says why" || bad "unsigned newest ($out)"

run "$T/s5" "${GH[@]}" bash "$SCRIPT" --mirror github --version 1.0.2 --download-only
[ "$rc" != 0 ] && none_in "$T/s5" && echo "$out" | grep -q 'never installed unsigned' \
  && ok "pinned version without a token fails, no fallback" || bad "pinned unsigned ($out)"

run "$T/s6" "${GH[@]}" RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --version 2.2.0 --download-only
[ "$rc" = 0 ] && [ -f "$T/s6/RST-AI-Copilot-for-Prometheus-2.2.0.tar.gz" ] && echo "$out" | grep -q 'using the one on GitHub' \
  && ok "mirror without a token -> verifies with GitHub's token, archive from the mirror" || bad "cn token fallback ($out)"

# A release from before the rename (here: before the 1.0.0 cutoff): new archive name, old top directory.
mk "$G/v0.9.0" 0.9.0
run "$T/s7" "${GH[@]}" bash "$SCRIPT" --mirror github --version 0.9.0 --download-only
[ "$rc" = 0 ] && [ -f "$T/s7/RST-AI-Copilot-for-Prometheus-0.9.0.tar.gz" ] && echo "$out" | grep -q 'matches the signed release' \
  && echo "$out" | grep -q 'cd RST-Prometheus-AI-Copilot-0.9.0 ' \
  && ok "pre-rename version: archive downloaded and verified, old top directory named" || bad "pre-rename release ($out)"

# Last: tampers with the mirror's 1.0.1 archive (its token stays valid).
echo tampered >> "$C/1.0.1/RST-AI-Copilot-for-Prometheus-1.0.1.tar.gz"
(cd "$C/1.0.1" && sha256sum RST-AI-Copilot-for-Prometheus-1.0.1.tar.gz > RST-AI-Copilot-for-Prometheus-1.0.1.tar.gz.sha256)
run "$T/w6" "${DEAD[@]}" RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --download-only
[ "$rc" != 0 ] && ! [ -f "$T/w6/RST-AI-Copilot-for-Prometheus-1.0.1.tar.gz" ] && echo "$out" | grep -q 'not the signed release' \
  && ok "archive not matching the signed sha256 is refused and deleted (even with a matching .sha256)" || bad "sha mismatch ($out)"

echo "---"; echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" = 0 ]
