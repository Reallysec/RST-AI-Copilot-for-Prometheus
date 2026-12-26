# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Gateway release downloader + staging (P3).

Finds the newest signed release on GitHub (``latest_offer``) and downloads its
artifacts to a staging area, verifying the signed manifest and every artifact
sha256 before anything lands. It does NOT install — that is
``rst-update.sh`` (P4). Installation reads the staged release; this module only
gets a *verified, complete* release onto disk, fail-closed.

Guarantees (design §9/§10/§15):
  * The manifest is RSA-PSS verified (same trust as content packs) before use.
  * ``min_updater_version`` gate: refuse + actionable message if the local
    ``rst-update.sh`` is too old to install this release (§8).
  * Disk space is checked up front (manifest sizes) — never leave a half file.
  * Each artifact streams to ``<sha>.part`` while hashing; a sha256 mismatch
    wipes staging and leaves the current install/pointer untouched (the core
    fail-closed invariant).
  * The staged pointer flips atomically and only after every artifact verified.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from . import content_store, product
from .signed_token import SignedTokenError, verify_token

logger = logging.getLogger("rst.release_store")

APP_ID = product.PRODUCT_ID
APP_VERSION = os.environ.get("APP_VERSION", "1.1.0")
# Capability version of the on-host rst-update.sh installer. A release whose
# manifest requires a newer updater than this is refused (§8).
try:
    UPDATER_VERSION = int(os.environ.get("RST_UPDATER_VERSION", "1"))
except ValueError:
    UPDATER_VERSION = 1
# Refuse to stage unless this much slack remains after the download.
DISK_MARGIN = 256 * 1024 * 1024  # 256 MB
# A 'bundle' artifact is the delivery archive itself (the same file as the public
# Release); its image tar unpacks to roughly 3x the archive, and both sit on
# disk until the archive is dropped.
BUNDLE_DISK_FACTOR = 4
_HEX = set("0123456789abcdef")


class ReleaseError(Exception):
    """Manifest rejected, disk short, updater too old, or artifact mismatch."""


class ManifestVerifyError(ReleaseError):
    """Signature / app_id / sha256 verification failure — an intrusion signal
    (tampering in transit or probing). Reported to the license server (§11)."""


# ── paths ────────────────────────────────────────────────────────────────────

def _release_dir() -> Path:
    raw = os.environ.get("RST_RELEASE_DIR", "").strip()
    return Path(raw) if raw else (Path(__file__).parent.parent / "release")


def _staging_dir() -> Path:
    return _release_dir() / "staging"


def _pointer_file() -> Path:
    return _release_dir() / "current.json"


def _ver_tuple(v: str) -> tuple[int, ...]:
    out: list[int] = []
    for part in str(v or "").split("."):
        digits = ""
        for c in part:
            if c.isdigit():
                digits += c
            else:
                break
        out.append(int(digits) if digits else 0)
    return tuple(out)


def _reset_staging() -> None:
    """Wipe the staging dir wholesale (removes stale .part + partial artifacts).
    Never touches the pointer — the current install stays intact."""
    staging = _staging_dir()
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)


def _write_pointer(payload: dict[str, Any]) -> None:
    pointer = _pointer_file()
    pointer.parent.mkdir(parents=True, exist_ok=True)
    tmp = pointer.with_name(pointer.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, pointer)


# ── verification ─────────────────────────────────────────────────────────────

_RELEASE_VERSION_RE = re.compile(r"[0-9]+(\.[0-9]+)*")
# Releases up to this one are signed with the old key, which is also the license
# key; it vouches for nothing newer (same cap in rst-update.sh and install.sh).
_OLD_KEY_UP_TO = (0, 2, 8)


def _without_old_key(pems: list[bytes]) -> list[bytes]:
    from . import signed_token
    old = signed_token.PRODUCT_PUBLIC_KEY.split()
    return [p for p in pems if p.split() != old]


def verify_manifest(token: str) -> dict[str, Any]:
    """RSA-PSS verify the manifest + envelope checks. Raises ReleaseError."""
    pems = content_store._public_pems()
    if not pems:
        raise ReleaseError("no content public key configured")
    try:
        manifest = verify_token(token.strip(), pems)
    except SignedTokenError as e:
        raise ManifestVerifyError(f"manifest signature/verify failed: {e}")
    if not isinstance(manifest, dict):
        raise ManifestVerifyError("manifest is not an object")
    if manifest.get("app_id") != APP_ID:
        raise ManifestVerifyError(f"manifest app_id mismatch: {manifest.get('app_id')!r}")
    version = manifest.get("release_version")
    if not isinstance(version, str) or not version.strip():
        raise ReleaseError("manifest missing release_version")
    # 版本号会进暂存目录名和宿主机更新脚本，只收纯数字点分（1.2.10）。
    if not _RELEASE_VERSION_RE.fullmatch(version):
        raise ReleaseError(f"manifest has an unsafe release_version: {version!r}")
    if _ver_tuple(version) > _OLD_KEY_UP_TO:
        try:
            verify_token(token.strip(), _without_old_key(pems))
        except SignedTokenError as e:
            raise ManifestVerifyError(f"manifest signature/verify failed: {e}")
    arts = manifest.get("artifacts")
    if not isinstance(arts, list) or not arts:
        raise ReleaseError("manifest missing artifacts")
    for a in arts:
        sha = a.get("sha256") if isinstance(a, dict) else None
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in _HEX for c in sha):
            raise ManifestVerifyError("manifest artifact sha256 must be 64 hex")
    min_up = manifest.get("min_updater_version") or 0
    if isinstance(min_up, int) and min_up > UPDATER_VERSION:
        raise ReleaseError(
            f"this release needs updater version >= {min_up}, but this host has "
            f"{UPDATER_VERSION}. Download the newer rst-update.sh from the customer "
            f"console and re-run before installing."
        )
    return manifest


# ── update check (GitHub Releases) ───────────────────────────────────────────
#
# Every edition updates from the public repository's Releases. Each release
# carries release-manifest.token: the manifest (app, version, bundle sha256 +
# size) signed offline with the release key, whose public half is baked into the
# image. A tag is not offered until that token is uploaded, and nothing is
# installed unless the signature and the bundle's sha256 both check out — so the
# Release host (GitHub now, a mirror later) is never the trust anchor.
#
# Content packs ride the same repository: a prerelease tagged ``content`` (a
# prerelease never becomes releases/latest) carries content-pack.token, replaced
# in place for each new pack. content_store verifies and applies it.

UPDATE_URL = f"https://github.com/reallysec/{product.RELEASE_REPO}/releases"
MANIFEST_ASSET = "release-manifest.token"
CONTENT_TAG = "content"
CONTENT_ASSET = "content-pack.token"


def _update_url() -> str:
    return (os.environ.get("RST_UPDATE_URL", "").strip() or UPDATE_URL).rstrip("/")


def _asset_name(kind: str, version: str) -> str:
    if kind == "bundle":
        return f"{product.APP_SLUG}-{version}.tar.gz"
    raise ReleaseError(f"unsupported release artifact kind {kind!r}")


def latest_offer(fetch_text: Optional[Callable[[str], str]] = None) -> Optional[dict[str, Any]]:
    """The newest signed release if it is newer than this gateway, else None.

    Raises on transport errors and ReleaseError / ManifestVerifyError on a bad or
    unsupported manifest; the caller decides how loud to be."""
    fetch_text = fetch_text or _default_fetch_text
    base = _update_url()
    manifest = verify_manifest(fetch_text(f"{base}/latest/download/{MANIFEST_ASSET}"))
    version = manifest["release_version"]
    if _ver_tuple(version) <= _ver_tuple(APP_VERSION):
        return None
    pinned = f"{base}/download/v{version}"
    return {
        "version": version,
        "release_notes": manifest.get("release_notes"),
        "manifest_url": f"{pinned}/{MANIFEST_ASSET}",
        "artifacts": [
            {"kind": a.get("kind"), "sha256": a["sha256"], "size": a.get("size"),
             "url": f"{pinned}/{_asset_name(a.get('kind'), version)}"}
            for a in manifest["artifacts"]
        ],
    }


def latest_content_token() -> Optional[str]:
    """The content pack token on the ``content`` prerelease, or None when there
    is none yet (404). Unverified — content_store.apply checks it. Raises on
    transport errors."""
    import httpx
    r = httpx.get(f"{_update_url()}/download/{CONTENT_TAG}/{CONTENT_ASSET}",
                  timeout=30, follow_redirects=True)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.text.strip() or None


# ── download + stage ─────────────────────────────────────────────────────────

def _default_fetch_text(url: str) -> str:
    # httpx, not requests: requests is not in the shipped image (requirements.lock
    # has httpx only), so every customer that reached this point got
    # "No module named 'requests'" and online update never worked from a
    # delivered bundle.
    import httpx
    r = httpx.get(url, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.text


def _default_download_to(url: str, dest: Path) -> str:
    """Stream url -> dest while hashing; return the sha256 hex actually written."""
    import httpx
    h = hashlib.sha256()
    with httpx.stream("GET", url, timeout=300, follow_redirects=True) as r:
        r.raise_for_status()
        with open(dest, "wb") as fh:
            for chunk in r.iter_bytes(chunk_size=1024 * 1024):
                if chunk:
                    fh.write(chunk)
                    h.update(chunk)
    return h.hexdigest()


def download_and_stage(
    release: dict[str, Any],
    *,
    fetch_text: Optional[Callable[[str], str]] = None,
    download_to: Optional[Callable[[str, Path], str]] = None,
    on_verify_failed: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Fetch + verify the manifest, then download + verify every artifact into a
    fresh staging dir. Returns status(). Raises ReleaseError fail-closed.

    ``on_verify_failed(reason)`` is invoked on a signature/sha verification
    failure (ManifestVerifyError) so the caller can report it to the license
    server (§11). Its own exceptions are swallowed — reporting must not mask
    the original failure."""
    fetch_text = fetch_text or _default_fetch_text
    download_to = download_to or _default_download_to
    try:
        return _download_and_stage(release, fetch_text, download_to)
    except ManifestVerifyError as exc:
        if on_verify_failed is not None:
            try:
                on_verify_failed(str(exc))
            except Exception as e:  # noqa: BLE001
                logger.warning("verify-failed report hook errored: %s", e)
        raise


def _download_and_stage(release, fetch_text, download_to) -> dict[str, Any]:
    if not isinstance(release, dict) or not release.get("manifest_url"):
        raise ReleaseError("release payload missing manifest_url")

    # 1. manifest: fetch + verify signature/envelope/updater gate.
    token = fetch_text(release["manifest_url"]).strip()
    manifest = verify_manifest(token)
    version = manifest["release_version"]
    if _ver_tuple(version) <= _ver_tuple(APP_VERSION):
        raise ReleaseError(f"release {version} is not newer than running {APP_VERSION}")
    signed_shas = {a["sha256"] for a in manifest["artifacts"]}

    # 2. disk check up front — never start if we can't finish.
    need = sum(int(a.get("size") or 0) * (BUNDLE_DISK_FACTOR if a.get("kind") == "bundle" else 1)
               for a in manifest["artifacts"])
    _release_dir().mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(_release_dir()).free
    if free < need + DISK_MARGIN:
        raise ReleaseError(
            f"insufficient disk: need ~{need} bytes + margin, {free} free")

    # 3. fresh staging, then download each artifact the heartbeat advertised.
    _reset_staging()
    staged: list[dict[str, Any]] = []
    # Smallest first: links expire, and a slow multi-hundred-MB image fetched
    # first can outlast the links of the small files queued behind it.
    for a in sorted(release.get("artifacts") or [], key=lambda a: int(a.get("size") or 0)):
        sha = a.get("sha256")
        if sha not in signed_shas:
            # Server-provided metadata lied about which artifacts exist — the
            # signed manifest is the authority. Abort fail-closed.
            _reset_staging()
            raise ManifestVerifyError(f"artifact {sha} not present in the signed manifest")
        part = _staging_dir() / f"{sha}.part"
        got = download_to(a["url"], part)
        if got != sha:
            _reset_staging()  # wipe partial; pointer/current untouched
            raise ManifestVerifyError(f"sha256 mismatch for {a.get('kind')} artifact")
        os.replace(part, _staging_dir() / sha)
        if a.get("kind") == "bundle":
            # rst-update.sh installs 'image' (+ optional 'updater') artifacts; the
            # bundle's sha256 was just checked against the signed manifest, so
            # what it contains is covered by the same signature.
            staged.extend(_unpack_bundle(_staging_dir() / sha, version))
            staged.append({"kind": "bundle", "sha256": sha, "size": a.get("size")})
        else:
            staged.append({"kind": a.get("kind"), "sha256": sha, "size": a.get("size")})

    # rst-update.sh re-verifies this token and the bundle on the host itself —
    # it doesn't take this gateway's word for anything it staged.
    (_staging_dir() / "manifest.token").write_text(token + "\n", encoding="utf-8")

    # 4. flip the staged pointer atomically — only after everything verified.
    #    The pointer is what rst-update.sh (P4) reads to install; it records the
    #    verified manifest so the installer needn't re-fetch.
    _write_pointer({
        "staged_version": version,
        "manifest": manifest,
        "artifacts": staged,
        "min_updater_version": manifest.get("min_updater_version") or 0,
        "staged_at": datetime.now(timezone.utc).isoformat(),
    })
    logger.info("release_staged", extra={"version": version, "artifacts": len(staged)})
    return status()


def _unpack_bundle(bundle: Path, version: str) -> list[dict[str, Any]]:
    """Copy the image tar and rst-update.sh out of a verified delivery bundle into
    staging as sha256-named 'image' / 'updater' artifacts. The bundle stays:
    rst-update.sh from 1.2.12 installs from it after checking it on the host;
    the unpacked image is for older host scripts.

    Members are matched by name and streamed to our own file names — nothing is
    extracted by the archive's paths, so a crafted member name can't escape."""
    wanted = {
        f"{product.APP_SLUG}-images-{version}.tar": "image",
        "deploy/rst-update.sh": "updater",
    }
    out: list[dict[str, Any]] = []
    try:
        with tarfile.open(bundle, mode="r:gz") as tar:
            for member in tar:
                # Bundle layout: <APP_SLUG>-<version>/<path>
                rel = member.name.split("/", 1)[1] if "/" in member.name else member.name
                kind = wanted.get(rel)
                if kind is None or not member.isfile():
                    continue
                src = tar.extractfile(member)
                if src is None:
                    continue
                part = _staging_dir() / f"{kind}.part"
                h = hashlib.sha256()
                with src, open(part, "wb") as fh:
                    for chunk in iter(lambda: src.read(1024 * 1024), b""):
                        fh.write(chunk)
                        h.update(chunk)
                sha = h.hexdigest()
                os.replace(part, _staging_dir() / sha)
                out.append({"kind": kind, "sha256": sha, "size": member.size})
    except (tarfile.TarError, OSError) as e:
        _reset_staging()
        raise ReleaseError(f"release bundle could not be unpacked: {e}")
    if not any(a["kind"] == "image" for a in out):
        _reset_staging()
        raise ReleaseError(f"release bundle has no image tar for {version}")
    return out


# ── status ───────────────────────────────────────────────────────────────────

def _sweep_parts() -> None:
    staging = _staging_dir()
    if not staging.exists():
        return
    for p in staging.glob("*.part"):
        try:
            p.unlink()
        except OSError:
            pass


def staged_manifest() -> Optional[dict[str, Any]]:
    """The manifest of the release waiting to be installed, or None. It was verified
    before it was stored; the host verifies it again before installing."""
    if not status()["staged_version"]:
        return None
    try:
        manifest = json.loads(_pointer_file().read_text(encoding="utf-8")).get("manifest")
    except (OSError, ValueError, AttributeError):
        return None
    ok = isinstance(manifest, dict) and _RELEASE_VERSION_RE.fullmatch(str(manifest.get("release_version")))
    return manifest if ok else None


def status() -> dict[str, Any]:
    """Current staged-release state for the admin UI. Sweeps orphan .part files
    (e.g. a download interrupted by a restart) as a side effect."""
    _sweep_parts()
    out: dict[str, Any] = {
        "product_id": APP_ID,
        "app_name": product.APP_NAME,
        "update_url": _update_url(),
        "running_version": APP_VERSION,
        "updater_version": UPDATER_VERSION,
        "staged_version": None,
        "artifacts": [],
        "staged_at": None,
    }
    try:
        ptr = json.loads(_pointer_file().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return out
    if _ver_tuple(ptr.get("staged_version") or "") <= _ver_tuple(APP_VERSION):
        # Already installed (or older than what runs now). Left in place it shows
        # as "staged 1.2.6" on a 1.2.9 gateway, and rst-update.sh would happily
        # install it — a downgrade. Drop it.
        _pointer_file().unlink(missing_ok=True)
        shutil.rmtree(_staging_dir(), ignore_errors=True)
        return out
    out["staged_version"] = ptr.get("staged_version")
    out["artifacts"] = ptr.get("artifacts") or []
    out["staged_at"] = ptr.get("staged_at")
    out["min_updater_version"] = ptr.get("min_updater_version")
    return out
