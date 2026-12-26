# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""What the core knows about the license: edition, entitlements, status — and the
update check, which every edition runs.

Activation, heartbeat and verification are in ``ee/licensing.py``; the functions
here forward to it. The open source build has no ``ee/``: no license, no license
server, and every Enterprise feature answers False.
"""

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any, Optional

from . import feature_unlock

logger = logging.getLogger("rst.license_state")

APP_VERSION = os.environ.get("APP_VERSION", "1.1.0")

# The statuses the core itself looks at; the full set is in ee/licensing.py.
STATUS_UNACTIVATED = "unactivated"
STATUS_VALID = "valid"
STATUS_EXPIRING = "expiring"
STATUS_GRACE = "grace"

# ── license (ee/licensing.py) ────────────────────────────────────────────────


def _licensing():
    return feature_unlock.load_ee("licensing")


async def initial_load() -> None:
    """Called from FastAPI lifespan startup."""
    if (ee := _licensing()) is not None:
        await ee.initial_load()


def get_state() -> dict[str, Any]:
    ee = _licensing()
    return ee.get_state() if ee is not None else {"status": STATUS_UNACTIVATED, "features": []}


def premium_entitled(feature: str) -> bool:
    """May this install use an Enterprise feature?"""
    ee = _licensing()
    return ee is not None and ee.premium_entitled(feature)


def edition() -> str:
    """community / trial / enterprise — what the UI calls the install.
    "community" is the open source edition."""
    ee = _licensing()
    return ee.edition() if ee is not None else "community"


def get_license_id() -> Optional[str]:
    """The license_id of the currently-loaded license, or None when unactivated."""
    ee = _licensing()
    return ee.get_license_id() if ee is not None else None


def is_offline() -> bool:
    """True when this install was activated with an air-gapped offline token."""
    ee = _licensing()
    return ee is not None and ee.is_offline()


async def perform_heartbeat() -> bool:
    """One license heartbeat; False when there is no license to report."""
    ee = _licensing()
    return ee is not None and await ee.perform_heartbeat()


def report_release_verify_failed(reason: str, version: Optional[str] = None) -> None:
    """Tell the license server about a forged release or content pack. Licensed
    installs only; the open source build reports nothing to anyone."""
    if (ee := _licensing()) is not None:
        ee.report_release_verify_failed(reason, version)


# ── update check (every edition) ─────────────────────────────────────────────

# Newest release found on GitHub (P3). Download/staging is operator-triggered
# (not automatic), so we just stash the offer and let /api/admin/release/download
# act on it. None = up to date (or not checked yet).
_available_release: Optional[dict] = None
# When the update check last got an answer, and when it last tried (monotonic
# seconds; throttles the heartbeat loop, which ticks every 5 minutes while
# unactivated).
_release_checked_at: Optional[str] = None
_release_attempted: Optional[float] = None


def _stash_available_release(release: Optional[dict]) -> None:
    global _available_release
    _available_release = release


def get_available_release() -> Optional[dict]:
    """The newer release found by the last update check, or None."""
    return _available_release


def release_checked() -> bool:
    """Whether the update source has answered at least once."""
    return _release_checked_at is not None


def release_checked_at() -> Optional[str]:
    """When the update source last answered (ISO time), or None."""
    return _release_checked_at


def update_check_enabled() -> bool:
    """RST_UPDATE_CHECK=0 turns every update and content-pack request off."""
    return os.environ.get("RST_UPDATE_CHECK", "").strip().lower() not in ("0", "false", "off", "no")


async def check_for_update(max_age_seconds: Optional[float] = None) -> Optional[dict]:
    """Ask GitHub for the newest signed release (release_store.latest_offer) and
    the current content pack (release_store.latest_content_token).

    Same path for every edition — open source and Enterprise update
    from the public Releases; the license server is not involved. Offline-
    activated installs never phone out, nor does RST_UPDATE_CHECK=0. Failures
    (air-gapped host, GitHub down,
    a tag not signed yet) are quiet and keep the last offer: the check runs daily
    and again when the operator clicks "download"."""
    global _release_checked_at, _release_attempted
    import time
    from . import release_store

    if is_offline() or not update_check_enabled():
        return _available_release
    now = time.monotonic()
    if (max_age_seconds is not None and _release_attempted is not None
            and now - _release_attempted < max_age_seconds):
        return _available_release
    _release_attempted = now
    try:
        offer = await asyncio.to_thread(release_store.latest_offer)
    except release_store.ManifestVerifyError as e:
        # A manifest that fails its signature is an intrusion signal, not noise.
        logger.warning("update_manifest_rejected", extra={"error": str(e)})
        await asyncio.to_thread(report_release_verify_failed, str(e))
    except Exception as e:  # noqa: BLE001 — an update check must never surface as an error
        logger.info("update_check_failed", extra={"error": f"{type(e).__name__}: {e}"})
    else:
        _stash_available_release(offer)
        _release_checked_at = datetime.now(timezone.utc).isoformat()
    await _check_content_pack()
    return _available_release


async def _check_content_pack() -> None:
    """Apply the content pack on GitHub if it is newer than the active one.
    No pack yet (404) / network error / not newer → nothing happens."""
    from . import content_store, release_store

    try:
        token = await asyncio.to_thread(release_store.latest_content_token)
    except Exception as e:  # noqa: BLE001 — same as the release check: quiet
        logger.info("content_check_failed", extra={"error": f"{type(e).__name__}: {e}"})
        return
    if not token:
        return
    try:
        pack = content_store.verify_pack_token(token)
        active = content_store.active_version()
        if active and content_store._version_key(pack["pack_version"]) <= content_store._version_key(active):
            return  # already active (or an offline import got ahead of GitHub)
        if not content_store.auto_apply_enabled():
            content_store.stage(token)  # admin activates it via /api/admin/content/rollback/{v}
            return
        content_store.apply(token, actor=None, source="github")
    except content_store.PackSignatureError as e:
        # Same intrusion signal as a forged release manifest.
        logger.warning("content_pack_rejected", extra={"error": str(e)})
        await asyncio.to_thread(report_release_verify_failed, f"content pack: {e}")
    except content_store.SignedTokenError as e:
        # Policy refusal (needs a newer gateway, ...): keep the current pack.
        logger.info("content_pack_not_applied", extra={"error": str(e)})
    except Exception as e:  # noqa: BLE001 — e.g. disk write; keep the current pack
        logger.warning("content_pack_apply_failed", extra={"error": f"{type(e).__name__}: {e}"})


async def refresh_release_offer() -> Optional[dict]:
    """Check for an update now (the operator clicked "download")."""
    return await check_for_update()
