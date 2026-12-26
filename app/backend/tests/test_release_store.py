# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""P3 — gateway release downloader + staging.

Mints REAL RSA-PSS manifests with an ephemeral key and drives the actual
download/verify/stage path with injected fake fetchers. Focus: the fail-closed
invariant (a bad artifact never touches the current pointer), the disk guard,
and the updater-version gate.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
import types
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

_APP = Path(__file__).resolve().parent.parent.parent  # .../app
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import release_store  # noqa: E402

IMG = b"IMAGE-TARBALL-BYTES-v2"
UPD = b"UPDATER-SCRIPT-BYTES-v2"
IMG_SHA = hashlib.sha256(IMG).hexdigest()
UPD_SHA = hashlib.sha256(UPD).hexdigest()


def _sign(priv, manifest: dict) -> str:
    pj = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    pb = base64.b64encode(pj.encode()).decode()
    sig = priv.sign(pb.encode(), padding.PSS(mgf=padding.MGF1(hashes.SHA256()),
                    salt_length=padding.PSS.MAX_LENGTH), hashes.SHA256())
    return pb + "." + base64.b64encode(sig).decode()


def _manifest(version="2.0.0", min_updater=0, app_id="rst_prometheus_ai_copilot"):
    return {
        "app_id": app_id, "release_version": version,
        "min_updater_version": min_updater, "created_at": "2026-07-11T00:00:00Z",
        "artifacts": [
            {"kind": "image", "sha256": IMG_SHA, "size": len(IMG)},
            {"kind": "updater", "sha256": UPD_SHA, "size": len(UPD)},
        ],
    }


def _release(token, corrupt=False):
    """The heartbeat 'release' payload with per-artifact download URLs."""
    return {
        "version": "2.0.0", "manifest_url": "M://manifest",
        "artifacts": [
            {"kind": "image", "sha256": IMG_SHA, "size": len(IMG), "url": "A://img"},
            {"kind": "updater", "sha256": UPD_SHA, "size": len(UPD),
             "url": "A://upd" + ("-bad" if corrupt else "")},
        ],
    }


@pytest.fixture
def priv(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = tmp_path / "content_pub.pem"
    pub.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setenv("RST_CONTENT_PUBLIC_KEY_PATH", str(pub))
    monkeypatch.delenv("RST_CONTENT_PUBLIC_KEY", raising=False)
    monkeypatch.setenv("RST_RELEASE_DIR", str(tmp_path / "release"))
    monkeypatch.setattr(release_store, "APP_VERSION", "1.1.0")
    monkeypatch.setattr(release_store, "UPDATER_VERSION", 1)
    return key


def _fetchers(token, url_bytes):
    def fetch_text(url):
        assert url == "M://manifest"
        return token
    def download_to(url, dest):
        data = url_bytes[url]
        dest.write_bytes(data)
        return hashlib.sha256(data).hexdigest()
    return fetch_text, download_to


def test_happy_stage(priv):
    token = _sign(priv, _manifest())
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd": UPD})
    st = release_store.download_and_stage(_release(token), fetch_text=ft, download_to=dt)
    assert st["staged_version"] == "2.0.0"
    assert {a["sha256"] for a in st["artifacts"]} == {IMG_SHA, UPD_SHA}
    staging = release_store._staging_dir()
    assert (staging / IMG_SHA).read_bytes() == IMG
    assert not list(staging.glob("*.part"))  # nothing left partial


def test_small_artifacts_download_before_the_image(priv):
    # Download links expire. The image is hundreds of MB, so fetching it first let
    # a slow link run out the clock on the small files queued behind it.
    token = _sign(priv, _manifest())
    rel = _release(token)
    rel["artifacts"][0]["size"] = 332_206_765   # image, as offered in production
    rel["artifacts"][1]["size"] = 12_533        # updater
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd": UPD})
    order = []

    def recording(url, dest):
        order.append(url)
        return dt(url, dest)

    release_store.download_and_stage(rel, fetch_text=ft, download_to=recording)
    assert order == ["A://upd", "A://img"]


def test_sha_mismatch_is_fail_closed(priv):
    """Core invariant: a corrupted artifact wipes staging and leaves the
    current pointer untouched."""
    token = _sign(priv, _manifest())
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd-bad": b"CORRUPTED"})
    with pytest.raises(release_store.ReleaseError):
        release_store.download_and_stage(_release(token, corrupt=True),
                                         fetch_text=ft, download_to=dt)
    assert not release_store._pointer_file().exists()      # current untouched
    assert not list(release_store._staging_dir().iterdir())  # staging wiped


def test_mismatch_preserves_prior_staged(priv):
    """A failed v-next must not clobber an already-staged good release."""
    token = _sign(priv, _manifest())
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd": UPD})
    release_store.download_and_stage(_release(token), fetch_text=ft, download_to=dt)
    assert release_store.status()["staged_version"] == "2.0.0"
    # now a corrupt attempt
    ft2, dt2 = _fetchers(token, {"A://img": IMG, "A://upd-bad": b"XXX"})
    with pytest.raises(release_store.ReleaseError):
        release_store.download_and_stage(_release(token, corrupt=True),
                                         fetch_text=ft2, download_to=dt2)
    assert release_store.status()["staged_version"] == "2.0.0"  # unchanged


def test_disk_insufficient_refused(priv, monkeypatch):
    token = _sign(priv, _manifest())
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd": UPD})
    monkeypatch.setattr(release_store.shutil, "disk_usage",
                        lambda p: types.SimpleNamespace(total=1, used=1, free=10))
    with pytest.raises(release_store.ReleaseError, match="insufficient disk"):
        release_store.download_and_stage(_release(token), fetch_text=ft, download_to=dt)
    assert not release_store._pointer_file().exists()


def test_updater_too_old_refused(priv):
    token = _sign(priv, _manifest(min_updater=99))
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd": UPD})
    with pytest.raises(release_store.ReleaseError, match="updater version"):
        release_store.download_and_stage(_release(token), fetch_text=ft, download_to=dt)


def test_not_newer_refused(priv):
    token = _sign(priv, _manifest(version="1.0.0"))
    rel = _release(token); rel["version"] = "1.0.0"
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd": UPD})
    with pytest.raises(release_store.ReleaseError, match="not newer"):
        release_store.download_and_stage(rel, fetch_text=ft, download_to=dt)


@pytest.mark.parametrize("version", ["../2.0.0", "2.0.0/x", "2.0.0;rm", "v2.0.0", "2..0"])
def test_unsafe_release_version_refused(priv, version):
    # release_version reaches staging paths and the host updater — digits and dots only.
    with pytest.raises(release_store.ReleaseError, match="unsafe release_version"):
        release_store.verify_manifest(_sign(priv, _manifest(version=version)))


def test_old_key_signs_nothing_after_0_2_8(monkeypatch):
    from backend import content_store, signed_token
    old, new = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
    old_pem, new_pem = (k.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo) for k in (old, new))
    monkeypatch.setattr(signed_token, "PRODUCT_PUBLIC_KEY", old_pem)
    monkeypatch.setattr(content_store, "_public_pems", lambda: [new_pem, old_pem])
    for key, version in ((old, "0.2.8"), (new, "0.2.8"), (new, "0.2.9")):
        assert release_store.verify_manifest(_sign(key, _manifest(version=version)))
    for version in ("0.2.8.1", "0.2.9", "1.0.0"):
        with pytest.raises(release_store.ManifestVerifyError, match="signature"):
            release_store.verify_manifest(_sign(old, _manifest(version=version)))


def test_wrong_app_refused(priv):
    token = _sign(priv, _manifest(app_id="other_app"))
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd": UPD})
    with pytest.raises(release_store.ReleaseError, match="app_id"):
        release_store.download_and_stage(_release(token), fetch_text=ft, download_to=dt)


def test_on_verify_failed_fires_on_sha_mismatch(priv):
    token = _sign(priv, _manifest())
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd-bad": b"CORRUPTED"})
    reported = []
    with pytest.raises(release_store.ManifestVerifyError):
        release_store.download_and_stage(
            _release(token, corrupt=True), fetch_text=ft, download_to=dt,
            on_verify_failed=lambda r: reported.append(r))
    assert len(reported) == 1 and "sha256 mismatch" in reported[0]


def test_on_verify_failed_not_fired_on_policy_error(priv):
    # updater-too-old is a policy refusal, NOT an intrusion signal → no report
    token = _sign(priv, _manifest(min_updater=99))
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd": UPD})
    reported = []
    with pytest.raises(release_store.ReleaseError):
        release_store.download_and_stage(
            _release(token), fetch_text=ft, download_to=dt,
            on_verify_failed=lambda r: reported.append(r))
    assert reported == []


def test_forged_manifest_rejected(priv, tmp_path):
    """A manifest signed by a different key must not verify."""
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = _sign(other, _manifest())
    ft, dt = _fetchers(token, {"A://img": IMG, "A://upd": UPD})
    with pytest.raises(release_store.ReleaseError):
        release_store.download_and_stage(_release(token), fetch_text=ft, download_to=dt)


# ── 'bundle' artifact: the delivery archive itself (the public Release file) ──

def _bundle_bytes(version="2.0.0", with_image=True, evil=False) -> bytes:
    import io
    import tarfile
    buf = io.BytesIO()
    root = f"RST-AI-Copilot-for-Prometheus-{version}"
    files = {f"{root}/deploy/rst-update.sh": UPD, f"{root}/docker-compose.prod.yml": b"compose"}
    if with_image:
        files[f"{root}/RST-AI-Copilot-for-Prometheus-images-{version}.tar"] = IMG
    if evil:
        files["../../escape.txt"] = b"nope"
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _bundle_release(data: bytes):
    sha = hashlib.sha256(data).hexdigest()
    manifest = {
        "app_id": "rst_prometheus_ai_copilot", "release_version": "2.0.0",
        "min_updater_version": 0, "created_at": "2026-09-30T00:00:00Z",
        "artifacts": [{"kind": "bundle", "sha256": sha, "size": len(data)}],
    }
    release = {"version": "2.0.0", "manifest_url": "M://manifest",
               "artifacts": [{"kind": "bundle", "sha256": sha, "size": len(data), "url": "A://bundle"}]}
    return manifest, release, sha


def test_bundle_unpacks_to_image_and_updater(priv):
    data = _bundle_bytes()
    manifest, release, bundle_sha = _bundle_release(data)
    token = _sign(priv, manifest)
    ft, dt = _fetchers(token, {"A://bundle": data})
    st = release_store.download_and_stage(release, fetch_text=ft, download_to=dt)
    # rst-update.sh looks for kind 'image' (and 'updater') in the pointer.
    assert {(a["kind"], a["sha256"]) for a in st["artifacts"]} == {
        ("image", IMG_SHA), ("updater", UPD_SHA), ("bundle", bundle_sha)}
    staging = release_store._staging_dir()
    assert (staging / IMG_SHA).read_bytes() == IMG
    # The host script verifies these two itself before installing.
    assert (staging / bundle_sha).read_bytes() == data
    assert (staging / "manifest.token").read_text().strip() == token
    assert not list(staging.glob("*.part"))


def test_bundle_without_image_is_refused(priv):
    data = _bundle_bytes(with_image=False)
    manifest, release, _ = _bundle_release(data)
    ft, dt = _fetchers(_sign(priv, manifest), {"A://bundle": data})
    with pytest.raises(release_store.ReleaseError, match="no image tar"):
        release_store.download_and_stage(release, fetch_text=ft, download_to=dt)
    assert not release_store._pointer_file().exists()


def test_bundle_member_paths_never_escape_staging(priv, tmp_path):
    data = _bundle_bytes(evil=True)
    manifest, release, _ = _bundle_release(data)
    ft, dt = _fetchers(_sign(priv, manifest), {"A://bundle": data})
    release_store.download_and_stage(release, fetch_text=ft, download_to=dt)
    assert not any(p.name == "escape.txt" for p in tmp_path.rglob("*"))


def test_bundle_disk_check_counts_the_unpacked_size(priv, monkeypatch):
    data = _bundle_bytes()
    manifest, release, _ = _bundle_release(data)
    ft, dt = _fetchers(_sign(priv, manifest), {"A://bundle": data})
    free = release_store.DISK_MARGIN + len(data) * 2  # enough for the archive, not the unpack
    monkeypatch.setattr(release_store.shutil, "disk_usage", lambda p: type("U", (), {"free": free})())
    with pytest.raises(release_store.ReleaseError, match="insufficient disk"):
        release_store.download_and_stage(release, fetch_text=ft, download_to=dt)


# ── latest_offer: the signed manifest on GitHub Releases ──

def _bundle_manifest(version="2.0.0", sha="a" * 64, size=123):
    return {
        "app_id": "rst_prometheus_ai_copilot", "release_version": version,
        "min_updater_version": 1, "created_at": "",
        "artifacts": [{"kind": "bundle", "sha256": sha, "size": size}],
    }


def test_latest_offer_points_at_the_pinned_release(priv, monkeypatch):
    monkeypatch.setenv("RST_UPDATE_URL", "https://gh.example/o/r/releases/")
    seen = []

    def fetch(url):
        seen.append(url)
        return _sign(priv, _bundle_manifest())

    offer = release_store.latest_offer(fetch)
    assert seen == ["https://gh.example/o/r/releases/latest/download/release-manifest.token"]
    assert offer["version"] == "2.0.0"
    # Pinned to the version it verified, not "latest" (which can move under us).
    assert offer["manifest_url"] == "https://gh.example/o/r/releases/download/v2.0.0/release-manifest.token"
    assert offer["artifacts"] == [{
        "kind": "bundle", "sha256": "a" * 64, "size": 123,
        "url": "https://gh.example/o/r/releases/download/v2.0.0/RST-AI-Copilot-for-Prometheus-2.0.0.tar.gz",
    }]


def test_latest_offer_none_when_not_newer(priv):
    token = _sign(priv, _bundle_manifest(version="1.1.0"))  # == running APP_VERSION
    assert release_store.latest_offer(lambda url: token) is None


def test_latest_offer_rejects_a_forged_manifest(priv):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = _sign(other, _bundle_manifest())
    with pytest.raises(release_store.ManifestVerifyError):
        release_store.latest_offer(lambda url: token)


def test_offer_feeds_download_and_stage(priv):
    data = _bundle_bytes()
    sha = hashlib.sha256(data).hexdigest()
    token = _sign(priv, _bundle_manifest(sha=sha, size=len(data)))
    offer = release_store.latest_offer(lambda url: token)
    by_url = {offer["manifest_url"]: token}
    st = release_store.download_and_stage(
        offer,
        fetch_text=lambda url: by_url[url],
        download_to=lambda url, dest: (dest.write_bytes(data), hashlib.sha256(data).hexdigest())[1],
    )
    assert {a["kind"] for a in st["artifacts"]} == {"image", "updater", "bundle"}


@pytest.mark.parametrize("staged", ["1.0.0", "1.1.0"])  # older / same as running 1.1.0
def test_status_drops_a_stale_staged_release(priv, staged):
    release_store._reset_staging()
    (release_store._staging_dir() / IMG_SHA).write_bytes(IMG)
    release_store._write_pointer({"staged_version": staged, "artifacts": []})
    st = release_store.status()
    assert st["staged_version"] is None
    assert not release_store._pointer_file().exists()
    assert not release_store._staging_dir().exists()


def test_status_keeps_a_newer_staged_release(priv):
    release_store._write_pointer({"staged_version": "1.1.10", "artifacts": []})
    assert release_store.status()["staged_version"] == "1.1.10"
    assert release_store._pointer_file().exists()
