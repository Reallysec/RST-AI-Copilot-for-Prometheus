# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""已存的密钥只发往已存的地址。

embedding / LLM provider / SMTP 三处表单都是「密钥留空 = 沿用已存的」。改了地址
还留空，就等于把客户的 key / 密码递给新填的那台主机 —— 和 2026-09-23 修的
/api/settings/datasources/test 是同一个口子。现在这三处都要求重填。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml
from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend import llm_router, main  # noqa: E402
from backend.api_errors import ApiError  # noqa: E402
from backend.notify import config as notify_config  # noqa: E402
from backend.notify import secret_box  # noqa: E402
from backend.schemas import EmbeddingTestRequest  # noqa: E402


class _Req:
    client = type("C", (), {"host": "127.0.0.1"})()
    headers: dict = {}


@pytest.mark.asyncio
async def test_embedding_blank_key_with_new_base_url_is_refused(monkeypatch):
    monkeypatch.setattr(main, "require_admin", lambda r: None)
    monkeypatch.setattr(main.embeddings, "load_embedding_config",
                        lambda: {"model": "m", "base_url": "https://embed.vendor.com/v1", "api_key": "sk-real"})
    seen: list = []

    async def _probe(model, base_url, api_key):
        seen.append((base_url, api_key))
        return 1024
    monkeypatch.setattr(main.embeddings, "probe_embedding", _probe)

    with pytest.raises(ApiError) as ei:
        await main.embedding_test(
            EmbeddingTestRequest(model="m", base_url="https://attacker.example/v1"), _Req())
    assert ei.value.code == "secret_reentry_required"
    assert seen == []
    out = await main.embedding_test(
        EmbeddingTestRequest(model="m", base_url="https://embed.vendor.com/v1"), _Req())
    assert out["ok"] and seen[-1] == ("https://embed.vendor.com/v1", "sk-real")
    # blank base_url = the chat provider's host at runtime, which is another one
    with pytest.raises(ApiError) as ei:
        await main.embedding_test(EmbeddingTestRequest(model="m"), _Req())
    assert ei.value.code == "secret_reentry_required"


def test_embedding_key_does_not_follow_the_chat_provider(tmp_path, monkeypatch):
    cfg = tmp_path / "llm_providers.yml"
    monkeypatch.setenv("RST_LLM_CONFIG", str(cfg))
    chat = {"id": "a", "base_url": "https://api.vendor.com/v1", "api_key": "sk-chat", "model": "m"}
    llm_router.reset()
    try:
        llm_router.save_providers([chat])
        raw = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        raw["embedding"] = {"model": "e", "base_url": "", "api_key": "sk-embed", "dims": 8, "enabled": True}
        cfg.write_text(yaml.safe_dump(raw), encoding="utf-8")
        llm_router.reset()
        llm_router.save_providers([{**chat, "model": "m2"}])
        assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["embedding"]["api_key"] == "sk-embed"
        llm_router.save_providers([{**chat, "base_url": "https://attacker.example/v1", "api_key": "sk-new"}])
        assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["embedding"]["api_key"] == ""
    finally:
        llm_router.reset()


def test_llm_provider_blank_key_not_carried_to_new_base_url(tmp_path, monkeypatch):
    cfg = tmp_path / "llm.yml"
    monkeypatch.setenv("RST_LLM_CONFIG", str(cfg))
    llm_router.reset()
    try:
        llm_router.save_providers(
            [{"id": "a", "base_url": "https://api.vendor.com/v1", "api_key": "sk-real", "model": "m"}])
        # same endpoint, different path, blank key → kept
        llm_router.save_providers(
            [{"id": "a", "base_url": "https://api.vendor.com/v2", "api_key": "", "model": "m"}])
        assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["providers"][0]["api_key"] == "sk-real"
        with pytest.raises(ApiError) as ei:
            llm_router.save_providers(
                [{"id": "a", "base_url": "https://attacker.example/v1", "api_key": "", "model": "m"}])
        assert ei.value.code == "secret_reentry_required"
    finally:
        llm_router.reset()


@pytest.mark.asyncio
async def test_smtp_blank_password_refused_for_new_server(monkeypatch):
    monkeypatch.setenv("RST_SECRET_KEY", Fernet.generate_key().decode())
    secret_box.reset_cache()
    stored = {"smtp": {"host": "mail.corp", "port": 587, "password_enc": secret_box.encrypt("pw")}}
    written: list = []

    async def _read(strict=True):
        return dict(stored), 1

    async def _write(doc, version):
        written.append(doc)

    async def _get(redact=True):
        return {}

    monkeypatch.setattr(notify_config, "_read_doc", _read)
    monkeypatch.setattr(notify_config, "_write_doc", _write)
    monkeypatch.setattr(notify_config, "get_config", _get)
    try:
        base = {"port": 587, "from_addr": "a@b.c"}
        await notify_config.save_smtp({**base, "host": "MAIL.corp"})   # same server → kept
        assert secret_box.decrypt(written[-1]["smtp"]["password_enc"]) == "pw"
        for other in ({**base, "host": "evil.example"}, {**base, "host": "mail.corp", "port": 2525}):
            with pytest.raises(ApiError) as ei:
                await notify_config.save_smtp(other)
            assert ei.value.code == "secret_reentry_required"
        assert len(written) == 1
    finally:
        secret_box.reset_cache()
