# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Prometheus / Alertmanager / Grafana 连接从设置界面配。

守三件事：落盘前的形状校验、保存后客户端立即用新配置、密钥打码 + 落盘加密，
以及旧路径上的配置不会因为换到持久化卷而静默消失。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import settings as gw_settings  # noqa: E402


# ───────────────────────── 数据源 URL 形状校验 ─────────────────────────


@pytest.mark.parametrize("key", ["prometheus.url", "alertmanager.url", "grafana.url"])
@pytest.mark.parametrize("bad", ["localhost:9090", "prom.corp.local", "ftp://prom:9090", "http://"])
def test_malformed_datasource_url_rejected(key, bad):
    from backend.api_errors import ApiError

    with pytest.raises(ApiError) as e:
        gw_settings._validate_datasource_urls({key: bad})
    assert e.value.code == "datasource_url_invalid" and e.value.params["key"] == key


@pytest.mark.parametrize("ok", ["http://localhost:9090", "https://prom.corp.local:9443/prometheus"])
def test_wellformed_datasource_url_accepted(ok):
    gw_settings._validate_datasource_urls({"prometheus.url": ok})


def test_blank_datasource_url_accepted():
    """留空 = 未配置，不是错误。"""
    gw_settings._validate_datasource_urls({"prometheus.url": "   "})
    gw_settings._validate_datasource_urls({})


def test_es_keys_are_gone():
    with pytest.raises(ValueError, match="unknown settings keys"):
        gw_settings.save({"es.url": "http://es:9200"})


# ───────────────────────── 保存即生效 ─────────────────────────


def test_saving_prometheus_url_takes_effect_for_the_client(tmp_path, monkeypatch):
    """prom_client 每次调用都从环境读配置 —— 保存后下一次请求就连新地址。"""
    from backend import prom_client

    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "settings.yml"))
    gw_settings.save({"prometheus.url": "http://new-prom:9090/", "prometheus.verify_tls": False})
    cfg = prom_client.config()
    assert cfg.url == "http://new-prom:9090" and cfg.verify_tls is False


def test_secrets_masked_in_snapshot(monkeypatch):
    monkeypatch.setenv("PROMETHEUS_PASSWORD", "hunter2hunter2")
    monkeypatch.setenv("ALERTMANAGER_BEARER_TOKEN", "tok-tok-tok")
    snap = gw_settings.snapshot(mask_sensitive=True)
    assert snap["prometheus.password"].startswith("<set ·")
    assert snap["alertmanager.bearer_token"].startswith("<set ·")
    assert "hunter2" not in str(snap) and "tok-tok" not in str(snap)


def test_masked_password_sentinel_does_not_overwrite(tmp_path, monkeypatch):
    """界面把打码占位符原样回传时，必须理解成「这项别动」。"""
    import os

    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "settings.yml"))
    monkeypatch.setenv("PROMETHEUS_PASSWORD", "hunter2hunter2")
    gw_settings.save({"prometheus.password": gw_settings.snapshot()["prometheus.password"]})
    assert os.environ["PROMETHEUS_PASSWORD"] == "hunter2hunter2"


def test_bearer_token_encrypted_at_rest(tmp_path, monkeypatch):
    import os

    path = tmp_path / "settings.yml"
    monkeypatch.setenv("RST_SETTINGS_FILE", str(path))
    gw_settings.save({"alertmanager.bearer_token": "c2VjcmV0a2V5"})
    assert os.environ["ALERTMANAGER_BEARER_TOKEN"] == "c2VjcmV0a2V5"
    assert "c2VjcmV0a2V5" not in path.read_text(encoding="utf-8")


def test_cleared_bearer_token_stays_cleared_after_restart(tmp_path, monkeypatch):
    """界面从 token 换回密码：重启后 .env 里的旧 token 不能又压过密码。"""
    import os

    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "settings.yml"))
    monkeypatch.setenv("PROMETHEUS_BEARER_TOKEN", "from-dotenv")
    gw_settings.save({"prometheus.bearer_token": "", "prometheus.user": "u",
                      "prometheus.password": "p"})
    assert "PROMETHEUS_BEARER_TOKEN" not in os.environ

    monkeypatch.setenv("PROMETHEUS_BEARER_TOKEN", "from-dotenv")  # 重启：dotenv 又载入一遍
    gw_settings.apply_overlay()
    assert "PROMETHEUS_BEARER_TOKEN" not in os.environ
    assert os.environ["PROMETHEUS_USER"] == "u"


# ───────────────────────── 换到持久化路径不能丢配置 ─────────────────────────


def test_legacy_settings_file_is_migrated(tmp_path, monkeypatch):
    """老部署的 settings.yml 在镜像里；换成 state 卷上的路径时要带过去。"""
    legacy = tmp_path / "legacy.yml"
    legacy.write_text("alerts:\n  poll_interval: 30\n", encoding="utf-8")
    target = tmp_path / "state" / "settings.yml"
    monkeypatch.setattr(gw_settings, "DEFAULT_PATH", legacy)
    monkeypatch.setenv("RST_SETTINGS_FILE", str(target))

    gw_settings.apply_overlay()

    assert target.exists()
    # 拷贝而非移动 —— 回滚到旧镜像时它还得在
    assert legacy.exists()
    import os

    assert os.environ["RST_ALERTS_POLL_S"] == "30"


def test_migration_never_overwrites_an_existing_file(tmp_path, monkeypatch):
    legacy = tmp_path / "legacy.yml"
    legacy.write_text("alerts:\n  poll_interval: 30\n", encoding="utf-8")
    target = tmp_path / "state" / "settings.yml"
    target.parent.mkdir()
    target.write_text("alerts:\n  poll_interval: 99\n", encoding="utf-8")
    monkeypatch.setattr(gw_settings, "DEFAULT_PATH", legacy)
    monkeypatch.setenv("RST_SETTINGS_FILE", str(target))

    gw_settings.apply_overlay()

    import os

    assert os.environ["RST_ALERTS_POLL_S"] == "99"
