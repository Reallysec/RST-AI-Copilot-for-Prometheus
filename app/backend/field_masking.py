# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Field masking — redact sensitive values before sending to LLM.

Three modes (all available on every deployment; the operator picks one):
  cloud      Strong redaction. For Cloud LLM (OpenAI / Volcengine via internet).
             IPs → /16, emails → ***@domain, auth/cookies/secrets → REDACTED,
             JWT/long hex tokens → REDACTED, phones → REDACTED.
  private    Moderate redaction. For self-hosted LLM (Ollama / vLLM / on-prem).
             IPs → /24, partial email mask (preserve first/last char),
             secrets/auth still REDACTED, hex tokens still REDACTED.

Known gap — usernames in free text are NOT masked. `_mask_by_content` scans
unstructured fields (`message`, `request`, ...) for IPs / emails / secrets, but
not for account names: SSH, sudo and auditd logs write the subject into the
message body, and masking it there would break agentic investigation, which
pivots on the real account name to find the follow-on activity. So the UI can
show `s***p` while the full account name still reaches a cloud LLM through
`message`. Deployments that cannot accept that must run `airgapped`.
  airgapped  No redaction. For fully air-gapped deployment with on-prem LLM.

Mode selection:
  1. RST_MASKING_MODE (set from the settings UI or .env), if valid
  2. default: cloud (safest)

Masking used to be license-gated (cloud on trial, private on standard,
airgapped on enterprise). It is not any more: masking is how a customer
protects its *own* data before it leaves the cluster, and charging a tier to
be *more* careful never made sense — a customer who bypassed the gate to run
airgapped was only protecting itself. All three modes are free.
"""

import ipaddress
import os
import re
from copy import deepcopy
from typing import Any, Callable, Iterable, Iterator


MODE_CLOUD = "cloud"
MODE_PRIVATE = "private"
MODE_AIRGAPPED = "airgapped"
_VALID_MODES = (MODE_CLOUD, MODE_PRIVATE, MODE_AIRGAPPED)

# Field-name patterns: match a dotted path's last segment(s) to a category.
#
# Boundary token `_B` accepts dot OR underscore so snake_case fields like
# `auth_token`, `user_password`, `customer_credit_card` are caught alongside
# the dotted counterparts (`user.email`, `client.ip`). Previously only `.` was
# accepted, which let snake_case secret/PII fields pass through unmasked.
_B = r"(?:^|[._])"
_FIELD_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(_B + r"(?:client|source|destination|host|server)\.?ip$", re.I), "ip"),
    (re.compile(_B + r"(?:src_?ip|dst_?ip|remote_?addr)$", re.I), "ip"),
    (re.compile(_B + r"ip(?:_address)?$", re.I), "ip"),
    (re.compile(_B + r"(?:user\.email|email|mail|from|to|cc|bcc|sender|recipient)$", re.I), "email"),
    (re.compile(_B + r"(?:user\.?name|username|user|login|account|owner)$", re.I), "user"),
    (re.compile(_B + r"authorization$", re.I), "auth"),
    (re.compile(_B + r"cookie$", re.I), "cookie"),
    (re.compile(
        _B + r"(?:password|passwd|pwd|secret|api_?key|token|access_?token|refresh_?token|"
        r"bearer_?token|id_?token|csrf_?token|session_?id|client_?secret|private_?key)$",
        re.I,
    ), "secret"),
    (re.compile(_B + r"(?:phone|mobile|tel|cellphone)$", re.I), "phone"),
    (re.compile(_B + r"(?:credit_?card|card_?number|ccn|iban|swift)$", re.I), "card"),
    (re.compile(
        _B + r"(?:id_?card|ssn|national_?id|passport|driver_?license|drivers_?license|"
        r"tax_?id|vat_?(?:number|id)|身份证|护照|驾照)$",
        re.I,
    ), "national_id"),
]

# Value-pattern based detection (for unstructured fields like message, request).
#
# `saas_key` covers common provider key prefixes that previously slipped through
# free-text fields: Stripe (sk_live/sk_test, pk_*), AWS access-key (AKIA*),
# GitHub tokens (ghp_/gho_/ghs_/ghu_/ghr_), GitLab PAT (glpat-), Google API
# (AIza...), Slack (xox?-...). 16+ chars body to avoid over-matching.
_VALUE_PATTERNS = {
    # re.A throughout: a Chinese character is a word character to a Unicode \b, so
    # "10.1.2.3的CPU" would have no boundary after the address and go out unmasked.
    "ipv4": re.compile(r"(?<![A-Za-z0-9])(?:\d{1,3}\.){3}\d{1,3}(?![A-Za-z0-9])"),
    # IPv6 (full, compressed `::`, and embedded-IPv4 forms). Deliberately loose —
    # the substitution callback re-validates every hit with `ipaddress` and leaves
    # non-IPv6 text (e.g. a "12:00:00" timestamp) untouched, so over-matching here
    # cannot corrupt the doc.
    "ipv6": re.compile(
        r"(?<![0-9:])(?<![A-Fa-f](?=[A-Fa-f:]))(?<![G-Zg-z](?=:))(?:"  # "ipfe80::1", not "std::add"
        r"(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}"            # full 8-hextet
        r"|(?:[0-9A-Fa-f]{1,4}:){1,7}:"                        # trailing ::
        r"|(?:[0-9A-Fa-f]{1,4}:){1,6}:[0-9A-Fa-f]{1,4}"       # x::x
        r"|(?:[0-9A-Fa-f]{1,4}:){1,5}(?::[0-9A-Fa-f]{1,4}){1,2}"
        r"|(?:[0-9A-Fa-f]{1,4}:){1,4}(?::[0-9A-Fa-f]{1,4}){1,3}"
        r"|(?:[0-9A-Fa-f]{1,4}:){1,3}(?::[0-9A-Fa-f]{1,4}){1,4}"
        r"|(?:[0-9A-Fa-f]{1,4}:){1,2}(?::[0-9A-Fa-f]{1,4}){1,5}"
        r"|[0-9A-Fa-f]{1,4}:(?::[0-9A-Fa-f]{1,4}){1,6}"       # x::...
        r"|:(?:(?::[0-9A-Fa-f]{1,4}){1,7}|:)"                  # leading ::
        r")(?![0-9A-Za-z]|:[0-9A-Fa-f:]|\.\d)"  # may end a sentence
    ),
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", re.A),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b", re.A),
    # Long hex blobs. NOTE: file hashes (MD5=32, SHA1=40, SHA256=64) are critical
    # IOCs for SOC investigation and must NOT be redacted — the substitution
    # callback (`_redact_long_hex`) passes those standard lengths through and only
    # redacts other-length hex, which is far more likely a raw key/token.
    "long_hex": re.compile(r"\b[a-fA-F0-9]{32,}\b", re.A),
    "auth_header": re.compile(r"(?i)(\bauthorization[\"']?\s*[:=]\s*[\"']?)?\b(bearer|basic)\s+([A-Za-z0-9+/=._~-]{8,})", re.A),
    "cn_phone": re.compile(r"(?<![A-Za-z0-9])(?:\+86)?1[3-9]\d{9}(?![A-Za-z0-9])"),
    "saas_key": re.compile(
        r"\b(?:"
        r"sk[_-](?:live|test)[_-][A-Za-z0-9]{8,}"          # Stripe live/test secret keys
        r"|pk[_-](?:live|test)[_-][A-Za-z0-9]{8,}"         # Stripe publishable
        r"|sk-[A-Za-z0-9_-]{16,}"                          # OpenAI / Anthropic / Stripe rest-key
        r"|AKIA[0-9A-Z]{16}"                               # AWS access-key ID
        r"|ASIA[0-9A-Z]{16}"                               # AWS session token id
        r"|ghp_[A-Za-z0-9]{20,}"                           # GitHub PAT
        r"|gho_[A-Za-z0-9]{20,}"
        r"|ghs_[A-Za-z0-9]{20,}"
        r"|ghu_[A-Za-z0-9]{20,}"
        r"|ghr_[A-Za-z0-9]{20,}"
        r"|glpat-[A-Za-z0-9_-]{20,}"                       # GitLab PAT
        r"|AIza[0-9A-Za-z_-]{20,}"                         # Google API key
        r"|xox[abprs]-[A-Za-z0-9-]{10,}"                   # Slack token
        r")\b", re.A
    ),
}

# Field-name context hints used to disambiguate a *standard-length* (32/40/64)
# hex value. A bare hex blob of these lengths is ambiguous: it is either a file
# hash (MD5/SHA1/SHA256 — a valuable IOC we must keep) or a raw key/HMAC of the
# same byte-length (16/20/32-byte key hex-encoded — a secret we must redact
# before it reaches the cloud LLM). The substitution callback only sees the
# matched substring, so we plumb the field path through and consult these hints.
_HEX_KEYISH = re.compile(
    r"(?:key|secret|token|password|passwd|pwd|sign|signature|hmac|"
    r"credential|cred|authorization|bearer|nonce|salt|cipher|priv)",
    re.I,
)
_HEX_HASHISH = re.compile(
    r"(?:hash|md5|sha\d*|checksum|digest|fingerprint|etag|imphash|ssdeep|crc)",
    re.I,
)

# Field categories hard-redacted regardless of value type — these can
# legitimately hold a NUMERIC value (ID-card / bank-card / phone stored as int),
# which would otherwise slip past the string-only masking path below.
_NUMERIC_REDACT_CATEGORIES = ("auth", "cookie", "secret", "card", "national_id", "phone")


def current_mode() -> str:
    """Resolve the current masking mode."""
    override = os.environ.get("RST_MASKING_MODE", "").strip().lower()
    if override in _VALID_MODES:
        return override
    return MODE_CLOUD


def available_modes() -> list[str]:
    """Modes the operator may switch among — all of them, on every tier."""
    return [MODE_CLOUD, MODE_PRIVATE, MODE_AIRGAPPED]


def mask_doc(doc: Any, mode: str | None = None) -> Any:
    """Return a deep-copied doc with sensitive values masked per mode."""
    if mode is None:
        mode = current_mode()
    if mode == MODE_AIRGAPPED:
        return doc
    if not isinstance(doc, dict):
        return doc
    out = deepcopy(doc)
    _walk(out, prefix="", mode=mode)
    return out


def mask_text(text: Any, mode: str | None = None) -> Any:
    """Mask a free-text blob leaving the product (a report, a chat card).

    mask_doc keys off field names, which free text does not have, so this runs
    the content-pattern half of the same policy: SaaS keys, JWTs, auth headers,
    long hex secrets, emails, and — in cloud/private — IPs and phone numbers.

    Airgapped passes through, matching mask_doc and mask_alert_for_egress. That
    is the existing product stance for on-prem deployments, not a judgement that
    a third-party destination is safe in that mode.
    """
    if not isinstance(text, str) or not text:
        return text
    if mode is None:
        mode = current_mode()
    if mode == MODE_AIRGAPPED:
        return text
    return _mask_by_content(text, mode)


# ── Aggregation masking ─────────────────────────────────────────────────────
# ES aggregation RESPONSES carry raw field values as bucket `key`s, but the
# response alone doesn't say which field a key came from — that's in the REQUEST
# aggs spec. mask_aggregations walks both in parallel: it reads each bucket
# agg's source `field` from the spec and reuses the exact per-field mask_doc
# policy on the key, so counts/metrics survive while identifying values get
# masked. Without a known field, keys are masked defensively.

# Bucket aggs whose `key` IS a raw field value (must be masked).
_VALUE_BUCKET_AGGS = (
    "terms", "significant_terms", "significant_text", "rare_terms", "multi_terms",
)
# Aggs whose bucket keys are structural / numeric / operator-chosen labels
# (time, ranges, named filters) — not identifying, pass through.
_SAFE_KEY_AGGS = (
    "date_histogram", "histogram", "auto_date_histogram", "variable_width_histogram",
    "date_range", "range", "ip_range", "filters", "filter", "global", "nested",
    "reverse_nested", "sampler", "diversified_sampler", "geo_distance", "geohash_grid",
)

_AGG_KEY_MASK = "[AGG_KEY_MASKED]"


def mask_aggregations(
    resp_aggs: Any, req_aggs: Any, mode: str | None = None
) -> Any:
    """Mask an ES aggregation response using the request aggs spec for field
    provenance. `resp_aggs` = response `aggregations` dict; `req_aggs` = the
    request `aggs` dict. Returns a new masked structure (input untouched)."""
    if mode is None:
        mode = current_mode()
    if mode == MODE_AIRGAPPED or not isinstance(resp_aggs, dict):
        return resp_aggs
    return _mask_aggs_level(resp_aggs, req_aggs if isinstance(req_aggs, dict) else {}, mode)


def _mask_aggs_level(resp: dict, req: dict, mode: str) -> dict:
    out: dict[str, Any] = {}
    for name, body in resp.items():
        spec = req.get(name) if isinstance(req.get(name), dict) else {}
        out[name] = _mask_one_agg(body, spec, mode)
    return out


def _agg_source_field(spec: dict) -> str | None:
    for t in _VALUE_BUCKET_AGGS:
        sub = spec.get(t)
        if isinstance(sub, dict) and isinstance(sub.get("field"), str):
            return sub["field"]
    return None


def _agg_has_safe_keys(spec: dict) -> bool:
    return any(t in spec for t in _SAFE_KEY_AGGS)


def _sub_specs(spec: dict) -> dict:
    sub = spec.get("aggs") or spec.get("aggregations")
    return sub if isinstance(sub, dict) else {}


def _mask_one_agg(body: Any, spec: dict, mode: str) -> Any:
    if not isinstance(body, dict):
        return body
    out = dict(body)

    # top_hits — buckets of full documents; mask each _source.
    hits = out.get("hits")
    if isinstance(hits, dict) and isinstance(hits.get("hits"), list):
        out["hits"] = {
            **hits,
            "hits": [
                {**h, "_source": mask_doc(h.get("_source", {}), mode=mode)}
                if isinstance(h, dict) else h
                for h in hits["hits"]
            ],
        }
        return out

    if "buckets" in out:
        field = _agg_source_field(spec)
        safe = _agg_has_safe_keys(spec)
        out["buckets"] = _mask_buckets(out["buckets"], field, safe, _sub_specs(spec), mode)
        return out

    # Metric agg (value / values / stats) — numeric, pass through.
    return out


def _mask_buckets(buckets: Any, field: str | None, safe: bool, sub: dict, mode: str) -> Any:
    def _fix(b: Any) -> Any:
        if not isinstance(b, dict):
            return b
        nb = dict(b)
        if not safe:
            if "key" in nb:
                nb["key"] = _mask_agg_key(field, nb["key"], mode)
            if "key_as_string" in nb:
                nb["key_as_string"] = _mask_agg_key(field, nb["key_as_string"], mode)
        # Recurse named sub-aggregations present on the bucket.
        for k, v in list(nb.items()):
            if k in sub and isinstance(v, dict):
                nb[k] = _mask_one_agg(v, sub[k], mode)
        return nb

    if isinstance(buckets, list):
        return [_fix(b) for b in buckets]
    if isinstance(buckets, dict):  # keyed buckets (filters keyed=true, ranges)
        return {k: _fix(v) for k, v in buckets.items()}
    return buckets


def _mask_agg_key(field: str | None, key: Any, mode: str) -> Any:
    # Numbers/bools are never identifying on their own — pass through.
    if key is None or isinstance(key, (bool, int, float)):
        return key
    if field is None:
        # Unknown provenance for a string key → cannot apply a field policy;
        # redact rather than risk leaking a raw value.
        return _AGG_KEY_MASK
    masked = mask_doc({field: key}, mode=mode)
    return masked.get(field, _AGG_KEY_MASK) if isinstance(masked, dict) else _AGG_KEY_MASK


def _walk(node: Any, prefix: str, mode: str) -> None:
    if isinstance(node, dict):
        for key in list(node.keys()):
            path = f"{prefix}.{key}" if prefix else key
            v = node[key]
            if isinstance(v, dict):
                _walk(v, path, mode)
            elif isinstance(v, list):
                node[key] = [_mask_in_list(path, item, mode) for item in v]
            else:
                node[key] = _mask_value(path, v, mode)


def _mask_in_list(path: str, item: Any, mode: str) -> Any:
    if isinstance(item, dict):
        _walk(item, path, mode)
        return item
    return _mask_value(path, item, mode)


def _mask_value(path: str, value: Any, mode: str) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if not isinstance(value, str):
        # int / float — a number can still be an ID-card / bank-card / phone /
        # secret value. The string-mask helpers below assume str input, so for
        # non-strings we apply only the hard-redact categories.
        for pattern, category in _FIELD_PATTERNS:
            if category in _NUMERIC_REDACT_CATEGORIES and pattern.search(path):
                return "[REDACTED]"
        return value

    # 1) Field-name driven (more deterministic than content sniffing)
    for pattern, category in _FIELD_PATTERNS:
        if pattern.search(path):
            return _mask_by_category(category, value, mode)

    # 2) Value-pattern driven (catches sensitive content in free-form fields).
    #    `path` is forwarded so the long-hex callback can use field-name context
    #    to tell a file-hash IOC apart from a same-length raw key/HMAC.
    return _mask_by_content(value, mode, path)


def _mask_by_category(category: str, value: str, mode: str) -> str:
    if category == "ip":
        return _mask_ip(value, mode)
    if category == "email":
        return _mask_email(value, mode)
    if category == "user":
        return _mask_user(value, mode)
    if category in ("auth", "cookie", "secret", "card", "national_id"):
        return "[REDACTED]"
    if category == "phone":
        return _mask_phone(value, mode)
    return value


def _mask_by_content(value: str, mode: str, path: str = "") -> str:
    out = value
    # SaaS keys first — they have specific prefixes and would otherwise survive
    # under long_hex (e.g. AKIA0123456789ABCDEF is alpha+digits but not 32 hex).
    out = _VALUE_PATTERNS["saas_key"].sub("[KEY_REDACTED]", out)
    out = _VALUE_PATTERNS["jwt"].sub("[JWT_REDACTED]", out)
    out = _VALUE_PATTERNS["auth_header"].sub(
        lambda m: "[AUTH_REDACTED]" if _is_auth(m) else m.group(0), out)
    out = _VALUE_PATTERNS["long_hex"].sub(lambda m: _redact_long_hex(m, path), out)
    out = _VALUE_PATTERNS["email"].sub(lambda m: _mask_email(m.group(0), mode), out)
    # Mask free-text IPs/phones in both cloud AND private mode, at the mode's own
    # granularity (cloud → /16, private → /24) — this mirrors the field-name-driven
    # path so an IP embedded in a `message` field can't leak past the masker the way
    # a `source.ip` field can't. Airgapped (fully on-prem, trusted LLM) passes through.
    if mode in (MODE_CLOUD, MODE_PRIVATE):
        out = _VALUE_PATTERNS["ipv4"].sub(lambda m: _mask_ip(m.group(0), mode), out)
        out = _VALUE_PATTERNS["ipv6"].sub(lambda m: _mask_ip(m.group(0), mode), out)
        out = _VALUE_PATTERNS["cn_phone"].sub(
            lambda m: "[PHONE_REDACTED]" if _is_phone(m) else m.group(0), out)
    return out


def _is_auth(m: re.Match) -> bool:
    """A credential, not the words "basic information" / "bearer configuration"."""
    header, scheme, token = m.groups()
    if header:
        return True
    token = token.rstrip(".=")
    if scheme.lower() == "bearer":
        return len(token) >= 16
    try:  # Basic is base64 of "user:password", often copied without its padding
        text = base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_" if re.search("[-_]", token) else None,
                                validate=True).decode()
    except ValueError:
        return False
    return ":" in text and text.isprintable()


# An 11-digit number that is compared, calculated with or followed by a unit is a
# threshold ("超过 15000000000 bps"), not a phone number.
_AMOUNT_BEFORE = re.compile(
    r"(?:[<>]=?|[=!]=|\*|\s[-+/]\s|超过?|超出|大于|小于|高于|低于|多于|少于|达到|等于"
    r"|\b(?:above|below|over|under|than|exceed(?:s|ing)?|reach(?:es)?|least|most))\s*$", re.I)
_AMOUNT_AFTER = re.compile(
    r"\s*(?:[*<>]|\s[-+/]\s|[=!]=|(?:[kmgt]?bps|[kmgt]?b/s|bits?|bytes?|pps|octets|packets|seconds|ms)\b"
    r"|字节|比特|包|秒|毫秒|%)", re.I)


def _is_phone(m: re.Match) -> bool:
    s = m.string
    return not (_AMOUNT_BEFORE.search(s[max(0, m.start() - 24):m.start()]) or _AMOUNT_AFTER.match(s, m.end()))


def _redact_long_hex(m: re.Match, path: str = "") -> str:
    """Redact long hex blobs — keep standard file-hash lengths *only* when the
    context does not look like a secret.

    MD5 (32), SHA1 (40) and SHA256 (64) hex digests are file-hash IOCs the SOC
    analyst needs in the LLM context, so those lengths used to be passed through
    unconditionally. But many real secrets are *exactly* those lengths too — a
    16/20/32-byte key hex-encoded, an HMAC, some API tokens — and they were
    leaking to the cloud LLM verbatim.

    Resolution (field-name driven, since the callback otherwise only sees the
    matched substring):
      * Non-standard length      → redact (already implausible as a file hash).
      * Standard length, field name looks key/secret/HMAC-ish (and not also
        hash-ish, e.g. `key_hash`) → redact: treat as a same-length raw secret.
      * Standard length otherwise (explicit hash field, or a generic/free-text
        field such as `message` where we cannot tell) → keep as an IOC.

    Note we deliberately do NOT redact every standard-length hex in free text:
    that would erase the bulk of legitimate hash IOCs. The plugged gap is the
    secret-named field (`signature`, `hmac`, `nonce`, `credential`, ... — those
    not already caught by `_FIELD_PATTERNS`) that happens to be 32/40/64 hex."""
    h = m.group(0)
    if len(h) in (32, 40, 64):
        if _HEX_KEYISH.search(path) and not _HEX_HASHISH.search(path):
            return "[HEX_REDACTED]"
        return h
    return "[HEX_REDACTED]"


def _mask_ip(ip: str, mode: str) -> str:
    # IPv6 (contains a colon) was previously returned verbatim because the
    # split(".") guard below only understood dotted IPv4 — so v6 client/source
    # addresses reached the cloud LLM unmasked. Route them through the v6 masker.
    if ":" in ip:
        return _mask_ipv6(ip, mode)
    parts = ip.split(".")
    if len(parts) != 4 or not all(p.isdigit() for p in parts):
        return ip
    if mode == MODE_CLOUD:
        return f"{parts[0]}.{parts[1]}.x.x"
    if mode == MODE_PRIVATE:
        return f"{parts[0]}.{parts[1]}.{parts[2]}.x"
    return ip


def _mask_ipv6(ip: str, mode: str) -> str:
    """Mask an IPv6 address at the same granularity as IPv4.

    Cloud keeps the first 2 hextets (≈ /32); private, the lighter tier, keeps
    the routing prefix (first 4 hextets ≈ /64) and drops only the host portion.
    Anything that isn't a valid IPv6 literal (e.g. a "12:00" time slipping through the value regex) is
    returned untouched."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if not isinstance(addr, ipaddress.IPv6Address):
        return ip
    groups = addr.exploded.split(":")  # always 8 hextets
    if mode == MODE_CLOUD:
        return ":".join(groups[:2]) + "::x"
    if mode == MODE_PRIVATE:
        return ":".join(groups[:4]) + "::x"
    return ip


def _mask_email(email: str, mode: str) -> str:
    if "@" not in email:
        return email
    local, domain = email.rsplit("@", 1)
    if mode == MODE_CLOUD:
        return f"***@{domain}"
    if mode == MODE_PRIVATE:
        if len(local) <= 2:
            return f"{local[0]}*@{domain}"
        return f"{local[0]}***{local[-1]}@{domain}"
    return email


def _mask_user(value: str, mode: str) -> str:
    if not value:
        return value
    if mode == MODE_CLOUD:
        if len(value) <= 2:
            return value[0] + "*"
        return value[0] + "***" + value[-1]
    if mode == MODE_PRIVATE:
        if len(value) <= 4:
            return value
        return value[:2] + "***" + value[-1]
    return value


def _mask_phone(value: str, mode: str) -> str:
    if mode == MODE_AIRGAPPED:
        return value
    # cloud AND private both hard-redact — matches numeric phones
    # (_NUMERIC_REDACT_CATEGORIES) and free-text cn_phone, and the module
    # contract ("phones → REDACTED"). The old partial mask (value[:3]+"****"+
    # value[-4:]) leaked 7 of an 11-digit number to the cloud LLM.
    return "[PHONE_REDACTED]"


# ── Prometheus metric labels ────────────────────────────────────────────────
#
# Labels are where device identity lives: `instance` / `device` / `sysName`
# carry the hostname or management IP, `ifAlias` routinely names the peer
# ("uplink-to-core-01"), alert annotations repeat both. Before a series or an
# alert goes to the model:
#   * IPs (any label, any position)      → /16 (cloud) or /24 (private), as above
#   * hostnames in host-ish labels       → a stable alias `host-<6 hex>`, and every
#                                          other occurrence of that name in any
#                                          label/text is replaced with the alias
#   * user-ish labels                    → _mask_user
# Hostname aliases are reversible inside one LabelMasker (the gateway keeps the
# map, the model never sees it): the model can name `host-3fa2c1` in a PromQL
# selector or in its conclusion, and `resolve` / `unmask` put the real name back
# before the query runs or the text reaches the operator. Masked IPs are not
# reversible (many real IPs share one mask) — same stance as mask_doc.
#
# A question ("CPU of 10.1.2.3") is different: the model has to write a selector
# for that very address, and the query must run. A `reversible` masker therefore
# replaces everything it hides with numbered placeholders (`maskedip-1`,
# `maskeduser-1`, ...) that resolve() can put back. They say even less than a /16.
# A network ("10.1.2.0/24") becomes `maskednet-1`, which turns into a regex for its
# addresses inside an expression. In PromQL only quoted strings are masked, and a
# name written as a regex (`sw1\\.corp`) keeps its spelling: `host-3fa2c1~1` is the
# same device as `host-3fa2c1`, spelled the way it was.
#
# Whatever happens, an expression the model wrote with a marker left in it is not run:
# see LabelMasker.leftover().

import base64  # noqa: E402
import hashlib  # noqa: E402

_HOST_LABELS = frozenset({
    "instance", "device", "host", "hostname", "sysname", "target", "node",
    "exported_instance", "server", "nodename", "__address__",
    # the far end of a link (LLDP / CDP)
    "lldpremsysname", "cdpcachedeviceid", "neighbor", "neighbour", "peer_name", "remote_host",
})
# `instance="core-01"` inside an expression or an error message; also 'x', `x` and
# the \"x\" of an expression quoted inside JSON. Groups: before, name, quote, value.
_LABEL_PAIR = re.compile(r"""(?<![A-Za-z0-9_])(([A-Za-z_][A-Za-z0-9_]*)\s*(?:=~|!~|!=|=)\s*(\\?["'`]))((?:(?!\3)[^\\]|\\.)*?)\3""")
_REGEX_ENDS = re.compile(r"^[\^(]*(?:\.[*+])?|:?(?:\.[*+])?[)$]*$")
_NAME_START = re.compile(r"(?<![A-Za-z0-9])(?=\S)|(?=[^\x00-\x7f\s])")
_KINDS = ("ip", "net", "user", "phone", "mail", "key")
_ALIAS = re.compile(rf"(?:host-[0-9a-f]{{6}}|masked(?:{'|'.join(_KINDS)})-\d+)(?:~\d+)?", re.I)
# How a model writes "any port" after an address.
_PORT_TAIL = r":(?:\.[*+]|\\{1,2}d[+*]|\[0-9\][+*])"
_NET_ALIAS = re.compile(rf"(maskednet-\d+)({_PORT_TAIL}|\.\+)?", re.I)
_ALIAS_STARTS = ("host-", *(f"masked{k}-" for k in _KINDS))
_ALIAS_PART = re.compile(rf"host-[0-9a-f]{{0,6}}|(?:host-[0-9a-f]{{6}}|masked(?:{'|'.join(_KINDS)})-\d+)~\d*"
                         rf"|masked(?:{'|'.join(_KINDS)})-\d*")

# The strings (and comments) of a PromQL expression, also one cut short.
_STRINGS = re.compile(r""""(?:[^"\\]|\\.)*(?:"|\\?$)|'(?:[^'\\]|\\.)*(?:'|\\?$)|`[^`]*(?:`|$)|#[^\n]*""", re.S)
# A dot as text or as a regex: `.`, `\.`, `\\.` (inside a PromQL string), `[.]`.
_DOT = r"(?:\\{0,4}\.|\[\.\])"
_ESCAPED = re.compile(r"\\{1,4}([.()-])|\[(\.)\]")  # what a name may contain and a regex escapes
# A whole run of dotted numbers: an address, or one inside "10001.10.1.2.3" or an OID.
_IP_RUN = re.compile(rf"(?<!\d)(\b[vVrR])?(\d+(?:{_DOT}\d+){{3,}})(?:/(\d{{1,2}})(?![\w.]))?")
_OID = re.compile(r"1\.3\.6\.1\.|1\.0\.8802\.|1\.2\.840\.|(?:0\.[09]|2\.(?:5|16|23))\.(?=(?:\d+\.){5})")
# Tables indexed by address (IP, TCP, UDP, OSPF, BGP, LLDP management address), up to the index.
_OID_TABLE = re.compile(r"(?:1\.3\.6\.1\.2\.1\.(?:4|6|7|14|15)|1\.0\.8802\.1\.1\.2\.1\.4)\.\d+\.\d+\.\d+\.")
# "10.1.2.x", "10.1.2.*", "10.1.2 网段"
_NET_WORDS = re.compile(r"(?<![A-Za-z0-9_.])(\d{1,3}\.\d{1,3}\.\d{1,3})(?:\.(?:[xX]{1,3}(?![A-Za-z0-9_])|\*(?!\d))|(?=\s*(?:网段|段|subnet\b)))")
# Three octets of an address in a regex: `10\.1\.2\..*`, and what a network turned into.
_IP_START = re.compile(rf"(?<![\d.])(?:\d{{1,3}}{_DOT}){{2}}(?:\d{{1,3}}|\([\d|\[\]-]+\)){_DOT}(?!\d)")

# What masking leaves behind for good. The first two are unmistakable; the others can
# also be somebody's own text ("net 10.1.2.x"), so LabelMasker.leftover() knows better.
_MARKER = re.compile(rf"\[(?:(?:KEY|JWT|AUTH|HEX|PHONE)_)?REDACTED\]|\bmasked(?:{'|'.join(_KINDS)})-\d+")
_LOOKS_MASKED = re.compile(_MARKER.pattern + r"|(?<![\d.])\d{1,3}\.\d{1,3}\.(?:x|\d{1,3})\.x\b"
                           r"|\b[0-9a-f]{1,4}::x\b|\*{3}@[A-Za-z0-9.-]+")

# What looks like a device name in free text, for names neither the inventory nor
# Prometheus knows: letters, a hyphen and a digit ("core-01", "sw-bj-3"), or a
# domain name whose first label has a digit or a hyphen ("sw1.corp.example").
_HOST_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])(?:[A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?!-)"
    r"|(?![A-Za-z]{2,4}-\d+/\d)[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+)(?![A-Za-z0-9_])")  # not xe-0/0/1
# First words of hyphenated terms that are not devices: interfaces, protocols,
# hardware parts, modules, relative times.
_NOT_HOST = frozenset("""
    top last past now next first non pre day week month level layer sev phase p95 p99
    eth ethernet ge xge gigabitethernet ten twenty twentyfive forty hundred fourhundred m port bridge route
    vlan vlanif loopback lo tunnel lag ae null serial pos aggregateport uplink downlink peer link
    bgp ospf ospfv3 isis rip as asn vrf vrid vxlan evpn mpls lldp stp mstp hsrp vrrp ipv4 ipv6 ip mac
    snmp snmpv1 snmpv2 snmpv2c snmpv3 blackbox http https icmp tcp udp ssh dns ntp smtp tls
    rfc iso ieee iec cve aes sha md utf base wi cat sfp qsfp qsfp28 qsfp56 osfp xfp cfp cfp2
    mpu lpu sfu spu cmu fan psu pwr power slot card module chassis cpu mem ram disk gpu
""".split())
# Vendor names, which LLDP also reports as the name of a device nobody configured.
_VENDOR_WORDS = frozenset("""
    huawei h3c hpe cisco ruijie juniper fortinet sangfor zte maipu arista paloalto hillstone checkpoint generic
""".split())
_USER_LABELS = frozenset({"user", "username", "user_name", "login", "account", "owner"})
_IP_PORT = re.compile(r"^\[?([0-9A-Fa-f:.]+?)\]?(:\d{1,5})?$")
_URL_HOST = re.compile(r"^([a-z][a-z0-9+.-]*://)([^/:]+)(.*)$", re.I)


def masking_marker(expr: str) -> str | None:
    """A masking marker in an expression ("[PHONE_REDACTED]", an unresolved "maskedip-3"),
    if any: only what nobody writes themselves, since this also judges typed queries."""
    m = _MARKER.search(re.sub(r"\\+(?=[\[\]])", "", expr))
    return m.group(0) if m else None


def _plain(s: str) -> str:
    """`sw1\\.corp` → `sw1.corp`"""
    return _ESCAPED.sub(lambda m: m.group(1) or m.group(2), s) if "\\" in s or "[.]" in s else s


def _net_regex(net: ipaddress.IPv4Network) -> str:
    """RE2 for the addresses of `net`: 10.1.4.0/23 → 10[.]1[.]([4-5])[.][0-9]+"""
    parts = []
    for i, octet in enumerate(net.network_address.packed):
        free = 8 - min(8, max(0, net.prefixlen - 8 * i))
        if free == 8:
            parts.append("[0-9]+")
        elif not free:
            parts.append(str(octet))
        else:  # by tens, so that a /25 stays short: [0-9]|1[0-9]|...|12[0-7]
            tens: dict[int, list[int]] = {}
            for n in range(octet, octet + 2 ** free):
                tens.setdefault(n // 10, []).append(n % 10)
            parts.append("(" + "|".join(f"{t or ''}[{d[0]}-{d[-1]}]" for t, d in tens.items()) + ")")
    return "[.]".join(parts)


def _alnum(c: str) -> bool:
    return c.isascii() and c.isalnum()


def _any_case(name: str) -> bool:
    """Matched whatever its case: people type CORE-01 for core-01. Not a name that is
    also a plain word ("Core"), which text uses in its own right."""
    return bool(re.search(r"[\d-]", name))


def _is_ip(s: str) -> bool:
    if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", s):  # ipaddress refuses 010.001.002.003
        return all(int(p) < 256 for p in s.split("."))
    try:
        ipaddress.ip_address(s)
        return True
    except ValueError:
        return False


def _short_name(host: str) -> str | None:
    """`agg-05` for `agg-05.corp.example`. None when there is no domain, or when the
    first label looks like an ordinary word ("switch.corp") that text may well contain."""
    short, dot, _ = host.partition(".")
    return short if dot and len(short) >= 4 and re.search(r"[A-Za-z]", short) and re.search(r"[\d-]", short) else None


class LabelMasker:
    """Masks label sets / free text for the model and reverses hostname aliases."""

    def __init__(self, mode: str | None = None, inventory: Iterable[str] = (), *,
                 reversible: bool = False, not_hosts: Iterable[str] = (),
                 metrics: Iterable[str] = ()) -> None:
        """`inventory`: device names to look for in free text as well (an interface
        description names its peer, which no host-ish label of the series carries).
        `reversible`: IPs and user names get placeholders resolve() can undo — for
        questions, whose answer must select that very address or user.
        `not_hosts`: values that look like a device name but are not (models, sites).
        `metrics`: metric names, which free text may mention (`prometheus_tsdb_head_series`
        does not name the device "prometheus")."""
        self.mode = mode or current_mode()
        self.reversible = reversible
        self._not_hosts = {v.lower() for v in not_hosts} | _VENDOR_WORDS
        self._metrics = frozenset(metrics)
        self._own: set[str] = set()           # marker-like text the input itself had
        self._cut: set[str] = set()           # masked user names, not reversible
        self._names: dict[str, str] = {}      # hostname to look for → the same
        self._fold: dict[str, str] = {}       # lower-cased hostname → hostname
        self._lengths: dict[str, list[int]] = {}  # first character → lengths of such names, longest first
        self._alias_of: dict[str, str] = {}   # hostname seen → alias
        self._real_of: dict[str, str] = {}    # placeholder → real value
        self._regex_of: dict[str, str] = {}   # placeholder of a network → regex
        self._net_text: dict[str, str] = {}   # the same → regex for the network as typed
        self._numbered: dict[str, str] = {}   # "kind:value" → placeholder
        self._spelled: dict[tuple[str, str], str] = {}  # (placeholder, spelling) → placeholder
        for n in inventory:
            if n:
                self._learn_name(self._host_part(n))

    @property
    def active(self) -> bool:
        return self.mode != MODE_AIRGAPPED

    # -- learning ---------------------------------------------------------
    def _alias(self, name: str) -> str:
        a = self._alias_of.get(name)
        if a is None:
            salt = name
            while a is None or a in self._real_of:  # 24 bits: thousands of names do collide
                a = "host-" + hashlib.sha1(salt.encode("utf-8")).hexdigest()[:6]
                salt += "\0"
            self._alias_of[name] = a
            self._real_of[a] = name
        return a

    def _spelling(self, alias: str, real: str | None, text: str) -> str:
        """`alias` when `text` is just `real`; else `alias~N`, which comes back as `text`."""
        if text == real:
            return alias
        a = self._spelled.get((alias, text))
        if a is None:
            a = self._spelled[alias, text] = f"{alias}~{len(self._spelled) + 1}"
            self._real_of[a] = text
        return a

    def _placeholder(self, kind: str, value: str) -> str:
        """Numbered, reversible stand-in for an IP, a user name, ..."""
        value = self.resolve(value)  # `core-01@corp.example` has its name replaced already
        key = f"{kind}:{value}"
        a = self._numbered.get(key)
        if a is None:
            a = self._numbered[key] = f"{kind}-{len(self._numbered) + 1}"
            self._real_of[a] = value
        return a

    def _hide(self, kind: str, value: str, otherwise: str) -> str:
        return self._placeholder(kind, value) if self.reversible else otherwise

    def _ip(self, ip: str) -> str:
        return self._hide("maskedip", ip, _mask_ip(ip, self.mode))

    def _user(self, user: str) -> str:
        out = self._hide("maskeduser", user, _mask_user(user, self.mode))
        if not self.reversible and out != user:
            self._cut.add(out)
        return out

    def learn(self, labels: dict[str, Any]) -> None:
        """Register the hostnames carried by host-ish labels, so their other
        occurrences (ifAlias "uplink-to-core-01") get the same alias."""
        if not self.active or not isinstance(labels, dict):
            return
        for k, v in labels.items():
            if k.lower() in _HOST_LABELS and isinstance(v, str) and v:
                host = self._host_part(v)
                self._learn_name(host)

    def _learn_name(self, host: str, *, fold: bool = True) -> None:
        if not host or _is_ip(host) or host.lower() in self._not_hosts:
            return
        # Descriptions use the short name ("to-agg-05" for agg-05.corp.example).
        for name in (host, _short_name(host)):
            if name and name not in self._names:
                self._names[name] = name
                if fold and _any_case(name):
                    self._fold.setdefault(name.lower(), name)
                lengths = self._lengths.setdefault(name[0].lower(), [])
                if len(name) not in lengths:
                    lengths.append(len(name))
                    lengths.sort(reverse=True)

    def learn_deep(self, *objs: Any) -> None:
        """Register every hostname found anywhere in `objs`: host-ish keys at any
        depth and label matchers inside strings. (Inventory names are always known.)"""
        if not self.active:
            return
        texts: list[str] = []

        def walk(o: Any) -> None:
            if isinstance(o, dict):
                self.learn(o)
                for v in o.values():
                    walk(v)
            elif isinstance(o, (list, tuple)):
                for v in o:
                    walk(v)
            elif isinstance(o, str):
                texts.append(o)

        walk(list(objs))
        blob = "\n".join(texts)
        for _, key, _, value in _LABEL_PAIR.findall(blob):
            # A regex matcher (`core-.*|agg-01`) is not one name; take the plain ones,
            # and what is left of `core-01.*` without the wildcard.
            for name in value.split("|"):
                bare = _plain(_REGEX_ENDS.sub("", name)).rstrip(".")
                if re.fullmatch(r"[\w.:-]+", bare) and (
                        bare == value or re.search(r"[^\W\d]", bare) and (bare == name or re.search(r"\d", bare))):
                    self.learn({key: bare})

    def learn_text(self, *texts: Any) -> None:
        """learn_deep plus whatever looks like a device name in prose — for text a
        person wrote (a question, a correction, a knowledge-base article)."""
        if not self.active:
            return
        texts = tuple(x for x in texts if isinstance(x, str) and x)
        self.learn_deep(*texts)
        for text in texts:
            for token in _HOST_TOKEN.findall(_plain(text)):
                # A description names its peer: "uplink-to-core-01" → core-01.
                name = re.split(r"(?i)(?:^|-)to-", token)[-1]
                # With a known name inside ("core-01-rack") that part is masked; a domain
                # after it ("core-01.corp.example") has to go as well.
                if self._looks_like_host(name) and ("." in name or not self._finds_name(name)):
                    self._learn_name(name, fold=False)  # only a guess: another case is another name

    def learn_expr(self, *exprs: Any) -> None:
        """learn_text for PromQL and Prometheus errors: only quoted strings can name a
        device there (`ifMtu-9000` outside them is arithmetic)."""
        exprs = tuple(x for x in exprs if isinstance(x, str) and x)
        self.learn_deep(*exprs)
        self.learn_text(*(part for x in exprs for part in _STRINGS.findall(x)))

    def _looks_like_host(self, token: str) -> bool:
        first = re.split(r"[.-]", token, maxsplit=1)[0].lower()
        if token.lower() in self._not_hosts or first in _NOT_HOST or _ALIAS.fullmatch(token):
            return False
        label, dot, _ = token.partition(".")
        return bool(re.search(r"[\d-]", label)) if dot else "-" in token and bool(re.search(r"\d", token))

    @staticmethod
    def _host_part(v: str) -> str:
        m = _URL_HOST.match(v)
        if m:
            return m.group(2)
        m = _IP_PORT.match(v)
        if m and _is_ip(m.group(1)):
            return m.group(1)
        return v.rsplit(":", 1)[0] if re.search(r":\d{1,5}$", v) else v

    # -- masking ----------------------------------------------------------
    def _known(self, text: str) -> str | None:
        return self._names.get(text) or self._fold.get(text.lower())

    def _name_at(self, s: str, i: int, escapes: bool) -> tuple[int, str] | None:
        """(end, hostname) of the longest known name that starts at `i`."""
        def ends(end: int) -> bool:  # not in the middle of a word or number
            return end == len(s) or not (_alnum(s[end]) and _alnum(s[end - 1]))

        lengths = self._lengths.get(s[i].lower())
        if not lengths:
            return None
        text, back = s[i:i + lengths[0]], range(i, len(s) + 1)
        if escapes:  # compare the unescaped text, with a way back to `s`
            back, plain = [i], []
            while len(plain) < lengths[0] and back[-1] < len(s):
                m = _ESCAPED.match(s, back[-1])
                plain.append(_plain(m.group(0)) if m else s[back[-1]])
                back.append(m.end() if m else back[-1] + 1)
            text = "".join(plain)
        for n in lengths:
            if n <= len(text) and ends(back[n]) and (real := self._known(text[:n])):
                return back[n], real
        return None

    def _in_metric(self, s: str, i: int, end: int) -> bool:
        """The name is part of a metric name in free text."""
        start, stop = i, end
        while start and (_alnum(s[start - 1]) or s[start - 1] in "_:"):
            start -= 1
        while stop < len(s) and (_alnum(s[stop]) or s[stop] in "_:"):
            stop += 1
        word = s[start:stop].rstrip(":")
        if word == s[i:end] and s[stop:stop + 1] != "{":
            return False  # the device itself
        if self._metrics:
            return word in self._metrics
        return re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z][a-z0-9]*)+", word) is not None and not _any_case(s[i:end])

    def _name_hits(self, s: str, where: str) -> Iterator[tuple[int, int, str]]:
        # Looks names up instead of matching one big regex: a knowledge-base upload can
        # bring thousands of them, and each would mean compiling that regex again.
        if not self._names:
            return
        escapes, done = "\\" in s or "[.]" in s, 0
        for m in _NAME_START.finditer(s):
            i = m.start()
            if i < done:
                continue
            a = _ALIAS.match(s, i)
            if a and a.group(0).lower() in self._real_of:
                done = a.end()
            elif hit := self._name_at(s, i, escapes):
                end, real = hit
                if where == "text" and self._in_metric(s, i, end):
                    continue
                # Outside the quotes of an expression only `core-01` can be nothing else.
                if where == "code" and not re.search(r"[.-]", s[i:end]):
                    continue
                done = end
                yield i, end, real

    def _finds_name(self, s: str) -> bool:
        return next(self._name_hits(s, "value"), None) is not None

    def _replace_names(self, s: str, where: str) -> str:
        """`where`: free "text", a label "value" or quoted string, or the "code" of an
        expression. In text a name on its own comes back as the inventory spells it, since
        the query needs that; elsewhere, or in a longer word ("to-CORE-01"), as typed."""
        out, last = [], 0
        for i, end, real in self._name_hits(s, where):
            text = s[i:end]
            keep = (where != "text" or _ESCAPED.search(text)
                    or s[max(0, i - 1):i] in ("-", "_") or s[end:end + 1] in ("-", "_"))
            out += [s[last:i], self._spelling(self._alias(real), real, text if keep else real)]
            last = end
        return "".join([*out, s[last:]]) if out else s

    def _replace_ips(self, s: str, where: str) -> str:
        shown = 16 if self.mode == MODE_CLOUD else 24  # what the level lets the model see

        def net(text: str, cidr: str) -> str:
            n = ipaddress.ip_network(cidr)
            if n.prefixlen <= shown:
                return text
            a = self._placeholder("maskednet", text)
            self._regex_of[a] = _net_regex(n)
            if not text[-1].isdigit() or "/" in text:  # a label may hold the network itself
                self._net_text[a] = text.replace(".", "[.]").replace("*", "[*]")
            return a

        def whole(m: re.Match) -> str:
            version, text, bits = m.groups()
            v, tail = version or "", f"/{bits}" if bits else ""
            dots = [*re.finditer(_DOT, text)]
            if len(dots) > 3:
                first = 0
                if _OID.match(_plain(text)):
                    if not (table := _OID_TABLE.match(_plain(text))):
                        return m.group(0)
                    first = table.group(0).count(".")
                # Port, item number or SNMP index around it: hide from the end whatever is an address.
                starts, ends = [0, *(d.end() for d in dots)], [*(d.start() for d in dots), len(text)]
                i = len(starts)
                while i - first >= 4:
                    a, b = starts[i - 4], ends[i - 1]
                    if _is_ip(_plain(text[a:b])):
                        text = text[:a] + hide(text[a:b]) + text[b:]
                        i -= 4
                    else:
                        i -= 1
                return v + text + tail
            if version or not _is_ip(_plain(text)):
                return m.group(0)
            if self.reversible and where == "text" and bits and int(bits) < 32:
                try:
                    return net(m.group(0), m.group(0))
                except ValueError:  # 10.1.2.3/24 is an address with its mask
                    pass
            # `10.1.2.3.*` as somebody wrote it; resolve_expr() is stricter with the model's.
            return hide(text, where != "text" and re.match(r"\.[*+]", m.string[m.end():m.end() + 2]) is not None) + tail

        def hide(text: str, as_typed: bool = False) -> str:
            ip = _plain(text)
            a = self._ip(ip)
            return self._spelling(a, None if as_typed else ip, text) if self.reversible else a

        def sub(pattern: re.Pattern, repl: Callable[[re.Match], str], s: str) -> str:
            # Between the placeholders: the digits of `host-419901` are not part of a number.
            out, last = [], 0
            for a in _ALIAS.finditer(s):
                if a.group(0).lower() in self._real_of:
                    out += [pattern.sub(repl, s[last:a.start()]), a.group(0)]
                    last = a.end()
            return "".join([*out, pattern.sub(repl, s[last:])])

        s = sub(_IP_RUN, whole, s)
        if not self.reversible:
            return s
        if where == "text":
            s = sub(_NET_WORDS, lambda m: net(m.group(0), m.group(1) + ".0/24")
                    if _is_ip(m.group(1) + ".0") else m.group(0), s)
        elif self.mode == MODE_CLOUD:
            s = sub(_IP_START, lambda m: self._placeholder("maskedip", m.group(0)), s)
        return sub(_VALUE_PATTERNS["ipv6"], lambda m: self._ip(m.group(0)) if _is_ip(m.group(0)) else m.group(0), s)

    def _mask_content(self, s: str) -> str:
        """_mask_by_content; for a question, with placeholders instead of markers."""
        if not self.reversible:
            return _mask_by_content(s, self.mode)

        def hide(kind: str, secret: Callable[[re.Match], bool] = lambda m: True) -> Callable[[re.Match], str]:
            return lambda m: self._placeholder(kind, m.group(0)) if secret(m) else m.group(0)

        for pattern, repl in (
                ("saas_key", hide("maskedkey")), ("jwt", hide("maskedkey")), ("auth_header", hide("maskedkey", _is_auth)),
                ("long_hex", hide("maskedkey", lambda m: _redact_long_hex(m) != m.group(0))),
                ("email", hide("maskedmail")), ("cn_phone", hide("maskedphone", _is_phone))):
            s = _VALUE_PATTERNS[pattern].sub(repl, s)
        return s

    def _mask_user_pairs(self, s: str) -> str:
        """`user="alice"` in an expression, the counterpart of the user-ish labels."""
        def repl(m: re.Match) -> str:
            before, name, quote, value = m.groups()
            if name.lower() not in _USER_LABELS or not re.search(r"\w", value) or _ALIAS.fullmatch(value):
                return m.group(0)
            return before + self._user(value) + quote
        return _LABEL_PAIR.sub(repl, s)

    def _mask(self, s: str, where: str) -> str:
        return self._mask_content(self._replace_ips(self._replace_names(s, where), where))

    def _note_own(self, s: str) -> None:
        self._own.update(m.group(0) for m in _LOOKS_MASKED.finditer(_plain(s)))

    def mask_text(self, s: Any) -> Any:
        """Free text. A `label="value"` in it is masked as what it is."""
        if not self.active or not isinstance(s, str) or not s:
            return s
        self._note_own(s)
        s = self._mask_user_pairs(s)
        out, last = [], 0
        for m in _LABEL_PAIR.finditer(s):
            out += [self._mask(s[last:m.start(4)], "text"), self._mask(m.group(4), "value")]
            last = m.end(4)
        return "".join([*out, self._mask(s[last:], "text")])

    def mask_expr(self, s: Any) -> Any:
        """mask_text for PromQL: the numbers, metrics and labels outside its quoted strings
        stay as they are, and every string comes back exactly as it was spelled."""
        if not self.active or not isinstance(s, str) or not s:
            return s
        self._note_own(s)
        s = self._mask_user_pairs(s)
        out, last = [], 0

        def code(part: str) -> str:  # an address or `core-01` here is a missing quote
            return self._replace_ips(self._replace_names(part, "code"), "code")

        for m in _STRINGS.finditer(s):
            out += [code(s[last:m.start()]), self._mask(m.group(0), "value")]
            last = m.end()
        return "".join([*out, code(s[last:])])

    def leftover(self, expr: str) -> str | None:
        """What masking left in a query the model wrote and cannot be put back ("10.1.x.x"),
        if anything: that query must not run, it asks something else. The same characters
        in the question or in a real label value are not masking's."""
        plain = _plain(expr)
        for m in _LOOKS_MASKED.finditer(re.sub(r"\\+(?=[\[\]*])", "", plain)):
            if m.group(0) not in self._own:
                return m.group(0)
        return next((u for u in self._cut if re.search(rf"[\"'`|(]{re.escape(u)}[\"'`|)]", plain)), None)

    def _mask_host_value(self, v: str) -> str:
        m = _URL_HOST.match(v)
        if m:
            return m.group(1) + self._mask_host_value(m.group(2)) + self._mask(m.group(3), "value")
        m = _IP_PORT.match(v)
        if m and _is_ip(m.group(1)):
            return self._ip(m.group(1)) + (m.group(2) or "")
        port = ""
        pm = re.search(r":\d{1,5}$", v)
        if pm:
            v, port = v[: pm.start()], pm.group(0)
        return (v if v.lower() in self._not_hosts else self._alias(v)) + port

    def mask_labels(self, labels: dict[str, Any]) -> dict[str, Any]:
        if not self.active or not isinstance(labels, dict):
            return labels
        self.learn(labels)
        out: dict[str, Any] = {}
        for k, v in labels.items():
            if not isinstance(v, str) or not v:
                out[k] = v
            elif k.lower() in _HOST_LABELS:
                out[k] = self._mask_host_value(v)
            elif k.lower() in _USER_LABELS:
                out[k] = self._user(v)
            elif k == "expr":
                out[k] = self.mask_expr(v)
            elif k == "__name__":
                out[k] = v
            elif k in ("question", "explanation"):  # of an earlier turn
                out[k] = self.mask_text(v)
            else:
                self._note_own(v)
                out[k] = self._mask(self._mask_user_pairs(v), "value")
        return out

    def mask_obj(self, obj: Any) -> Any:
        """Deep-mask a structure: dicts are treated as label sets, strings as text."""
        if not self.active:
            return obj
        if isinstance(obj, dict):
            flat = self.mask_labels({k: v for k, v in obj.items() if not isinstance(v, (dict, list))})
            return {k: (self.mask_obj(v) if isinstance(v, (dict, list)) else flat[k]) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.mask_obj(x) for x in obj]
        return self.mask_text(obj)

    # -- reversing ----------------------------------------------------------
    def resolve(self, s: str) -> str:
        """Placeholder → real value, in text for the operator."""
        if not self._real_of or not isinstance(s, str):
            return s

        def real(m: re.Match) -> str:
            a, tilde, n = m.group(0).lower().partition("~")
            whole = self._real_of.get(a + tilde + n)
            return whole or (self._real_of[a] + tilde + n if a in self._real_of else m.group(0))
        return _ALIAS.sub(real, s)

    def resolve_expr(self, s: str) -> str:
        """resolve() for PromQL the model wrote. A network becomes the regex of its
        addresses, with or without a port, whatever the model put after it."""
        def value(m: re.Match) -> str:
            before, _, quote, text = m.groups()
            nets = any(a.group(0).lower() in self._regex_of for a in _ALIAS.finditer(text))
            if nets and "~" not in before:  # an address range cannot equal anything
                before = before.replace("!=", "!~") if "!=" in before else before.replace("=", "=~")
            if "~" not in before:
                return m.group(0)
            # \b: `maskednet-1.*` for 10.1.2.8/30 must not match 10.1.2.80.
            b = {"`": "\\", "\"": "\\\\", "'": "\\\\"}.get(quote, "\\" * 4) + "b"

            def net(a: re.Match) -> str:
                name = a.group(1).lower()
                if name not in self._regex_of:
                    return a.group(0)
                typed = f"|{self._net_text[name]}" if name in self._net_text else ""
                return f"(?:{b}{self._regex_of[name]}{b}(:.*)?{typed})" + (".*" if a.group(2) == ".+" else "")

            if nets:
                text = _NET_ALIAS.sub(net, re.sub(rf"\)(?:{_PORT_TAIL})", ")(:.*)?", text))
            text = re.sub(r"(?i)(maskedip-\d+)(?=\.[*+])", lambda a: a.group(0) + (
                b if _is_ip(ip := self._real_of.get(a.group(0).lower(), "")) and "." in ip else ""), text)
            return before + text + quote
        if self._real_of and isinstance(s, str):
            s = _LABEL_PAIR.sub(value, s)
        return self.resolve(s)

    def note(self) -> str:
        """One line telling the model what the placeholders are; empty when there are none."""
        if not self._real_of:
            return ""
        kinds = "`host-` 加 6 位字符是设备名，`maskedip-` / `maskeduser-` / `maskedphone-` / `maskedmail-` / `maskedkey-`" \
                " 加数字是 IP 地址 / 用户名 / 电话 / 邮箱 / 密钥"
        text = (f"说明：以下是脱敏占位符，各代表一个真实存在的值：{kinds}（末尾带 `~数字` 的是同一个值的正则写法）。"
                "写标签条件、解释时原样照抄，不要拆开、改写或猜测原值。")
        if self._regex_of:
            text += (f"{'、'.join(f'`{a}`' for a in self._regex_of)} 代表一个网段，执行时会换成匹配该网段地址的正则，"
                     "只能用在 `=~` 里，例如 `instance=~\"maskednet-1.*\"`。")
        return text

    def unmask(self, obj: Any) -> Any:
        """Put real hostnames back into model output before it reaches the operator."""
        if isinstance(obj, str):
            return self.resolve_expr(obj)
        if isinstance(obj, dict):
            return {k: self.unmask(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.unmask(v) for v in obj]
        return obj


class AliasStream:
    """LabelMasker.resolve for text arriving in pieces: a placeholder cut in two by the
    stream is held back until the rest of it is there."""

    def __init__(self, masker: LabelMasker) -> None:
        self._masker = masker
        self._held = ""

    def feed(self, text: str) -> str:
        buf = self._held + text
        cut = len(buf)
        if self._masker._real_of:
            cut = next((i for i in range(max(0, len(buf) - 32), len(buf)) if self._may_grow(buf[i:].lower())), cut)
        self._held = buf[cut:]
        return self._masker.resolve(buf[:cut])

    def flush(self) -> str:
        out, self._held = self._masker.resolve(self._held), ""
        return out

    @staticmethod
    def _may_grow(tail: str) -> bool:
        return (any(s.startswith(tail) for s in _ALIAS_STARTS)
                or _ALIAS_PART.fullmatch(tail) is not None)
