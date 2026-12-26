# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Regressions found on a running install (2026-09-17):

* an ``llm_providers.yml`` holding only the ``embedding:`` section (what the
  embedding settings page writes) made the router load ZERO chat providers
  after a restart even though LLM_API_KEY / LLM_MODEL were set;
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend import llm_router  # noqa: E402


# ── llm router: embedding-only file must not hide the env provider ───────────

def test_embedding_only_config_file_falls_back_to_env(tmp_path, monkeypatch):
    cfg = tmp_path / "llm.yml"
    cfg.write_text("embedding:\n  model: doubao-embedding-vision\n  dims: 2048\n", encoding="utf-8")
    monkeypatch.setenv("RST_LLM_CONFIG", str(cfg))
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "ark-code-latest")
    monkeypatch.setenv("LLM_BASE_URL", "https://ark.example/api/coding/v3")
    router = llm_router.load_router()
    assert [p.model for p in router.providers] == ["ark-code-latest"]


def test_env_key_without_base_url_means_no_model(tmp_path, monkeypatch):
    """Prompts go only to endpoints the customer configured — no
    built-in vendor URL behind a bare LLM_API_KEY."""
    monkeypatch.setenv("RST_LLM_CONFIG", str(tmp_path / "missing.yml"))
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    assert llm_router.load_router().providers == []


def test_explicit_empty_providers_list_still_means_none(tmp_path, monkeypatch):
    cfg = tmp_path / "llm.yml"
    cfg.write_text("providers: []\n", encoding="utf-8")
    monkeypatch.setenv("RST_LLM_CONFIG", str(cfg))
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m")
    assert llm_router.load_router().providers == []


# ── release_store: default HTTP helpers must not need `requests` ─────────────

def test_release_store_default_http_uses_shipped_client(monkeypatch, tmp_path):
    """The shipped image has httpx, not requests. The download helpers used to
    import requests lazily, so /api/admin/release/download 500-ed on every
    delivered bundle with "No module named 'requests'"."""
    import builtins
    from backend import release_store

    real_import = builtins.__import__

    def _no_requests(name, *a, **k):
        if name == "requests":
            raise ImportError("No module named 'requests'")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", _no_requests)

    class _Resp:
        text = "manifest-token"
        def raise_for_status(self): pass
        def iter_bytes(self, chunk_size=0): yield b"abc"
        def __enter__(self): return self
        def __exit__(self, *a): return False

    import httpx
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _Resp())
    monkeypatch.setattr(httpx, "stream", lambda *a, **k: _Resp())
    assert release_store._default_fetch_text("https://x/m") == "manifest-token"
    dest = tmp_path / "blob.part"
    sha = release_store._default_download_to("https://x/b", dest)
    assert dest.read_bytes() == b"abc"
    assert sha == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
