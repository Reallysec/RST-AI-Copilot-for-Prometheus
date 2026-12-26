# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Display name vs technical identifiers: renaming the product (or setting
RST_APP_NAME) must not move the release repository or the bundle names."""
from __future__ import annotations

import importlib

from backend import product, release_store


def test_display_name_and_fixed_identifiers():
    assert product.DEFAULT_APP_NAME == "RST AI Copilot for Prometheus"
    assert product.DEFAULT_PRODUCT_ID == "rst_prometheus_ai_copilot"
    assert product.APP_SLUG == "RST-AI-Copilot-for-Prometheus"
    assert product.RELEASE_REPO == "RST-AI-Copilot-for-Prometheus"
    assert release_store.UPDATE_URL == "https://github.com/reallysec/RST-AI-Copilot-for-Prometheus/releases"
    assert release_store._asset_name("bundle", "1.2.3") == "RST-AI-Copilot-for-Prometheus-1.2.3.tar.gz"


def test_custom_display_name_does_not_rename_bundles(monkeypatch):
    monkeypatch.setenv("RST_APP_NAME", "Acme Network Copilot")
    try:
        p = importlib.reload(product)
        assert p.APP_NAME == "Acme Network Copilot"
        assert p.APP_SLUG == "RST-AI-Copilot-for-Prometheus"
    finally:
        monkeypatch.delenv("RST_APP_NAME")
        importlib.reload(product)
