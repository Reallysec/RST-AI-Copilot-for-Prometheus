# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Product identity — the one place the product ID and display name live.

The license server, the release / content-pack signatures and the host
fingerprint salt all key on PRODUCT_ID, so every module reads it from here
instead of spelling the string out.

`RST_PRODUCT_ID` / `RST_APP_NAME` override the defaults. The default ID is the
name the license server registers this product under.
"""
from __future__ import annotations

import os

DEFAULT_PRODUCT_ID = "rst_prometheus_ai_copilot"
# Display name only (UI, notifications, reports). Technical identifiers below
# never follow it — renaming the product must not move the release repository
# or the bundle names an installed gateway updates from.
DEFAULT_APP_NAME = "RST AI Copilot for Prometheus"

PRODUCT_ID = os.environ.get("RST_PRODUCT_ID", "").strip() or DEFAULT_PRODUCT_ID
APP_NAME = os.environ.get("RST_APP_NAME", "").strip() or DEFAULT_APP_NAME
# The public release repository and the bundle file names: a fixed technical identifier,
# not derived from APP_NAME (see above). Renamed from RST-Prometheus-AI-Copilot on
# 2026-10-08. GitHub redirects the old repository name; never create a repository under
# it. Bundles changed name at the same time, so 0.1.x gateways cannot update online to
# 0.2.0 (they ask for the old file name) and upgrade once by hand (DEPLOYMENT §11).
APP_SLUG = "RST-AI-Copilot-for-Prometheus"
RELEASE_REPO = APP_SLUG
