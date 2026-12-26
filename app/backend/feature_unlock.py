# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The Enterprise gate, and the loader for the AI engines' cores.

The engines (triage, investigation, rule generation, platform check-up) are in
the open source edition: their cores in ``premium/`` load unconditionally. The
Enterprise modules in ``ee/`` are reached only through ``load_ee``.
"""
from __future__ import annotations

import importlib
import importlib.util
from types import ModuleType

# engine -> module under backend.premium
_ENGINES = {
    "alert_rule_copilot": "detection_rule_core",
    "alert_triage": "alert_triage_core",
    "alert_investigation": "alert_investigation_core",
    "platform_selfcheck": "platform_ops_core",
}


def _find_ee() -> bool:
    # origin is None for a namespace package, i.e. a leftover directory with no
    # __init__ (an ``ee/__pycache__`` after the sources were removed).
    spec = importlib.util.find_spec(f"{__package__}.ee")
    return spec is not None and spec.origin is not None


# The open source build ships without ``ee/``. Settled once per process: the
# entitlement check reads it on every request.
EE_INSTALLED = _find_ee()


def load_ee(module: str) -> ModuleType | None:
    """``backend.ee.<module>``, or None in the open source build.

    Only the whole package may be missing. A module missing or failing to import
    inside an installed ``ee/`` is a broken build and raises."""
    if not EE_INSTALLED:
        return None
    return importlib.import_module(f"{__package__}.ee.{module}")


def entitled(feature: str) -> bool:
    """True when the current license includes this Enterprise feature."""
    from . import license_state as ls
    return ls.premium_entitled(feature)


def require(feature: str) -> None:
    """The gate for an Enterprise route: 403 ``feature_needs_enterprise`` (the
    frontend turns it into the upgrade dialog) unless the license includes it.
    Use it as the first line of the handler."""
    if not entitled(feature):
        from .api_errors import ApiError
        raise ApiError("feature_needs_enterprise", 403, feature=feature)


def load_premium(engine: str) -> dict:
    """The engine's namespace."""
    return vars(importlib.import_module(f"{__package__}.premium.{_ENGINES[engine]}"))
