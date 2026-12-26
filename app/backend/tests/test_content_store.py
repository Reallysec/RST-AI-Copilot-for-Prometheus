# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Tests for signed content packs (online prompt delivery).

Mints REAL RSA-PSS packs with an ephemeral keypair (no license server / ES
needed) and runs them through the actual content_store verify/apply/rollback —
the security-critical path: signature, tamper-reject, wrong-app, min-app gate,
anti-rollback, and the embedded-defaults floor.
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

_APP = Path(__file__).resolve().parent.parent.parent  # .../app
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import content_store  # noqa: E402
from backend.signed_token import SignedTokenError  # noqa: E402


def _sign(priv, pack: dict) -> str:
    payload_json = json.dumps(pack, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    payload_b64 = base64.b64encode(payload_json.encode("utf-8")).decode("ascii")
    sig = priv.sign(
        payload_b64.encode("ascii"),
        padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.MAX_LENGTH),
        hashes.SHA256(),
    )
    return payload_b64 + "." + base64.b64encode(sig).decode("ascii")


def _pack(version="2026-07-01.1", body="OVERRIDE", app_id="rst_prometheus_ai_copilot", min_app="1.1.0"):
    return {
        "app_id": app_id,
        "pack_version": version,
        "min_app_version": min_app,
        "created_at": "2026-07-01T00:00:00Z",
        "assets": {"prompt.nl2dsl.system": {"kind": "prompt", "body": body}},
    }


@pytest.fixture
def priv(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = tmp_path / "content_pub.pem"
    pub.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    monkeypatch.setenv("RST_CONTENT_PUBLIC_KEY_PATH", str(pub))
    monkeypatch.setenv("RST_LICENSE_PUBLIC_KEY_PATH", str(pub))  # fallback = our key too
    monkeypatch.delenv("RST_CONTENT_PUBLIC_KEY", raising=False)
    monkeypatch.setenv("RST_CONTENT_DIR", str(tmp_path / "content"))
    content_store.reload()
    return key


def test_defaults_floor_when_no_pack(priv):
    assert content_store.active_version() is None
    assert content_store.get("prompt.nl2dsl.system", "DEFAULT") == "DEFAULT"


def test_apply_signed_pack_overrides(priv):
    st = content_store.apply(_sign(priv, _pack(body="HELLO")), actor="t")
    assert st["active_version"] == "2026-07-01.1"
    assert content_store.get("prompt.nl2dsl.system", "DEFAULT") == "HELLO"
    assert content_store.get("prompt.unknown", "DEFAULT") == "DEFAULT"  # missing asset → default


def test_tampered_pack_rejected(priv):
    token = _sign(priv, _pack())
    tampered = token[:-4] + ("AAAA" if token[-4:] != "AAAA" else "BBBB")
    with pytest.raises(SignedTokenError):
        content_store.verify_pack_token(tampered)


def test_unsigned_garbage_rejected(priv):
    with pytest.raises(SignedTokenError):
        content_store.verify_pack_token("not-a-token")


def test_wrong_app_rejected(priv):
    with pytest.raises(SignedTokenError):
        content_store.verify_pack_token(_sign(priv, _pack(app_id="other_app")))


def test_min_app_version_gate(priv):
    with pytest.raises(SignedTokenError):
        content_store.verify_pack_token(_sign(priv, _pack(min_app="99.0.0")))


@pytest.mark.parametrize("version", ["../../etc/x", "a/b", "2026..07", ".hidden", "v 1", "x\\y"])
def test_unsafe_pack_version_rejected(priv, version):
    # pack_version becomes a file name — a signed-but-sloppy value must not escape packs/.
    with pytest.raises(SignedTokenError, match="unsafe pack_version"):
        content_store.verify_pack_token(_sign(priv, _pack(version=version)))


def test_anti_rollback(priv):
    content_store.apply(_sign(priv, _pack(version="2026-07-02.1")), actor="t")
    with pytest.raises(SignedTokenError):
        content_store.apply(_sign(priv, _pack(version="2026-07-01.1")), actor="t")


def test_rollback_to_archived(priv):
    content_store.apply(_sign(priv, _pack(version="2026-07-01.1", body="V1")), actor="t")
    content_store.apply(_sign(priv, _pack(version="2026-07-02.1", body="V2")), actor="t")
    assert content_store.get("prompt.nl2dsl.system", "D") == "V2"
    content_store.rollback("2026-07-01.1", actor="t")
    assert content_store.active_version() == "2026-07-01.1"
    assert content_store.get("prompt.nl2dsl.system", "D") == "V1"


def test_compiled_build_accepts_the_old_and_the_new_release_key(priv, monkeypatch):
    """Transition release: updates are signed with the product key up to 0.2.8 and
    with the separate release key after it."""
    from backend import signed_token as st
    pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    monkeypatch.setattr(st, "KEY_OVERRIDE_ALLOWED", False)
    assert st.RELEASE_PUBLIC_KEY != st.PRODUCT_PUBLIC_KEY
    with pytest.raises(SignedTokenError):
        content_store.verify_pack_token(_sign(priv, _pack()))
    for name in ("RELEASE_PUBLIC_KEY", "PRODUCT_PUBLIC_KEY"):
        with monkeypatch.context() as m:
            m.setattr(st, name, pem)
            assert content_store.verify_pack_token(_sign(priv, _pack()))["pack_version"]


def test_compiled_modules_accept_translated_text():
    """output_lang.t() returns a str subclass; Cython's default annotation typing
    refuses it wherever a compiled function says ``str``."""
    from pathlib import Path

    src = (Path(content_store.__file__).parent / "_cython_build.py").read_text(encoding="utf-8")
    assert '"annotation_typing": False' in src


def test_release_build_trusts_only_the_embedded_keys(monkeypatch, tmp_path):
    """A compiled build must ignore env/PEM overrides for content packs and
    release manifests, or a customer could sign their own (QRadar 7b36315)."""
    import ast
    from pathlib import Path

    from backend import signed_token as st

    rogue = tmp_path / "rogue.pem"
    rogue.write_text("-----BEGIN PUBLIC KEY-----\nrogue\n-----END PUBLIC KEY-----\n")
    monkeypatch.setenv("RST_CONTENT_PUBLIC_KEY", rogue.read_text())
    monkeypatch.setenv("RST_CONTENT_PUBLIC_KEY_PATH", str(rogue))
    monkeypatch.setattr(st, "KEY_OVERRIDE_ALLOWED", False)
    assert content_store._public_pems() == [st.RELEASE_PUBLIC_KEY, st.PRODUCT_PUBLIC_KEY]
    monkeypatch.setattr(st, "KEY_OVERRIDE_ALLOWED", True)
    assert rogue.read_bytes() in content_store._public_pems()

    # The switch follows the module file, so the module must be in the compiled set.
    # Parsed, not imported: the build script needs Cython/setuptools.
    src = (Path(st.__file__).parent / "_cython_build.py").read_text(encoding="utf-8")
    targets = next([e.value for e in n.value.elts if isinstance(e, ast.Constant)] for n in ast.parse(src).body
                   if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TARGETS")
    assert {"signed_token.py", "content_store.py", "release_store.py", "license_state.py"} <= set(targets)


@pytest.mark.parametrize("token", ["", "abc", "a.b.c", "é.AAAA", "AAAA.é"])
def test_a_malformed_token_is_refused(token):
    from backend import signed_token as st

    with pytest.raises(SignedTokenError):
        st.verify_token(token, [st.RELEASE_PUBLIC_KEY])
