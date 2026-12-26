# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""共享测试前提。

登录默认开启后，任何直接打 `/api/*` 的 TestClient 都会撞上 401。这些用例
测的是路由和业务逻辑，不是那道门 —— 让它们每条都先去登录一次，只会把
"这条路由算错了" 的失败信息淹没在 401 里。

所以这里统一把它们当成"已登录的运维在操作"。门本身由
test_session_auth.py 覆盖：令牌签发/过期/改签名/换密码/限流，外加一条
真正走 TestClient、不吃这个 fixture 的路由级拦截测试。
"""
from __future__ import annotations

import logging
import os
import sys
import tempfile
from pathlib import Path

import pytest

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

# Same reasoning for the session store: it holds the signing key and every live
# session, and its default path is inside the checkout. Without this the suite
# would write app/sessions.json and carry sessions between runs.
os.environ.setdefault(
    "RST_SESSION_STORE", str(Path(tempfile.gettempdir()) / "rst-test-sessions.json")
)
try:
    Path(os.environ["RST_SESSION_STORE"]).unlink()
except OSError:
    pass

# 同理，许可证记录也别读这台机器上真装着的那张。它是模块级状态：任何一条用
# `with TestClient(app)` 的用例都会跑 lifespan，lifespan 会 reload_license，于是
# 开发机上那张很久没心跳的许可被读进进程，之后每条打受闸路由的用例都吃 403
# heartbeat_lost —— 结果取决于收集顺序，也取决于跑的人机器上装没装许可。
# 指到一个空路径上，全量跑和全新 checkout / CI 看到的是同一件事：未激活。
os.environ.setdefault(
    "RST_LICENSE_FILE", str(Path(tempfile.gettempdir()) / "rst-test-license.json")
)
try:
    Path(os.environ["RST_LICENSE_FILE"]).unlink()
except OSError:
    pass

# 网关每天去 GitHub Releases 查一次新版本（所有版本都查）。lifespan 起的心跳循环
# 在测试里也会跑到那一步 —— 指到本机一个没人监听的端口，立刻失败，不出网。
os.environ.setdefault("RST_UPDATE_URL", "http://127.0.0.1:9")

# 定时自动发现（D14）在测试里不跑：lifespan 起的循环会去打 Prometheus、写台账。
os.environ.setdefault("RST_DISCOVERY_INTERVAL_SECONDS", "0")

# The suite must not write to whatever database the developer's shell points
# at. Store tests that need PostgreSQL use the `pg` fixture below.
os.environ.pop("RST_DB_URL", None)
os.environ.pop("RST_USER_DB_URL", None)

from backend import auth, session_auth  # noqa: E402


_PG_SCHEMA = "rst_pytest"


@pytest.fixture
def pg(monkeypatch):
    """A migrated, empty PostgreSQL for store tests.

    Needs RST_TEST_PG_URL (any writable database with pgvector available, e.g.
    `docker run -p 15499:5432 -e POSTGRES_PASSWORD=rst pgvector/pgvector:pg16`).
    Everything happens in a scratch schema `rst_pytest` that is dropped and
    rebuilt per test, so it never touches the app's own tables. Skipped — not
    passed — without the variable.
    """
    url = os.environ.get("RST_TEST_PG_URL", "").strip()
    if not url:
        pytest.skip("needs RST_TEST_PG_URL (see conftest.pg)")
    import psycopg

    from backend import db

    with psycopg.connect(url, autocommit=True) as conn:
        # Extension in public so the scratch schema's migration finds it there
        # instead of installing it into a schema that is about to be dropped.
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector SCHEMA public")
        conn.execute(f"DROP SCHEMA IF EXISTS {_PG_SCHEMA} CASCADE")
        conn.execute(f"CREATE SCHEMA {_PG_SCHEMA}")
    sep = "&" if "?" in url else "?"
    monkeypatch.setenv("RST_DB_URL", f"{url}{sep}options=-csearch_path%3D{_PG_SCHEMA},public")
    db.close()
    db.migrate()
    yield db
    db.close()

def premium_core(feature: str) -> dict:
    """The engine's namespace."""
    from backend import feature_unlock
    return feature_unlock.load_premium(feature)


@pytest.fixture(autouse=True)
def enterprise_entitled(monkeypatch):
    """The suite runs unactivated (see RST_LICENSE_FILE above), which locks
    the Enterprise features. Most tests are not about the gate, so entitle them by
    default; tests about the gate itself patch this back to False."""
    from backend import feature_unlock
    # The core forwards to ee/licensing, and the Enterprise modules ask it directly.
    # Without ee/ (the open source tree) there is nothing to entitle.
    licensing = feature_unlock.load_ee("licensing")
    if licensing is not None:
        monkeypatch.setattr(licensing, "premium_entitled", lambda feature: True)
        monkeypatch.setattr(licensing, "is_licensed", lambda: True)


@pytest.fixture(autouse=True)
def authenticated_operator(monkeypatch):
    """把每个请求当作携带有效会话 —— 见模块 docstring。

    阶段 03 起要打两处。`session_valid` 只喂中间件的登录闸；授权走
    `current_user()` → `effective_role()`，它读的是 `session_identity`。只打前者
    的话请求能进门，却谁也不是，于是每个 require_admin 都 403。

    身份就是配置里那个账号 —— 没有用户库时 `user_db` 也正是这么回答的，所以
    这里给出的名字能一路解析成 admin 角色。要测真实闸门的用例照旧自己撤销
    （见 test_session_auth.py::real_gate）。
    """
    monkeypatch.setattr(auth, "session_valid", lambda request: True)
    monkeypatch.setattr(
        auth, "session_identity",
        lambda request: {"username": session_auth.username(), "roles": ["admin"],
                         "source": "password"},
    )


@pytest.fixture(autouse=True)
def rst_logs_reach_caplog(monkeypatch):
    """让 `rst.*` 的日志能被 caplog 抓到。

    `configure_logging()` 给 `rst` 树设了 `propagate: False`（生产上对的：日志
    只走那一个 JSON handler，不重复打到 root）。但 caplog 的 handler 装在 root
    上，所以任何断言日志的测试，能不能通过取决于本进程此前有没有导入过
    backend.main —— 也就是取决于测试收集顺序。CI 与本地的跳过集合不同，
    test_a_long_outage_is_capped_and_says_so 就是这样在 CI 上红、本地绿的。
    """
    monkeypatch.setattr(logging.getLogger("rst"), "propagate", True)


@pytest.fixture(autouse=True)
def isolated_env():
    """每条用例前后还原 os.environ。

    `settings.save()` 按设计直写 `os.environ`（界面改完立即生效），monkeypatch
    不知道这些写入，存进去的数据源地址会一路留给后面所有用例，让结果取决于
    收集顺序。
    """
    saved = os.environ.copy()
    yield
    os.environ.clear()
    os.environ.update(saved)


@pytest.fixture(autouse=True)
def rate_limits_off(monkeypatch):
    """限流桶在测试进程里放到很大。

    桶是按 (IP, 路径) 计数的进程内状态，而所有 TestClient 都是同一个 IP、同一个
    app —— 一个文件里连打三十次 `/api/platform/interpret` 就会撞上 30 次/分的
    默认值，于是「这条路由算错了」变成了取决于收集顺序的 429。真正测限流的用例
    自己设 RST_RATELIMIT_*（见 test_session_auth.py）。
    """
    from backend import llm_cost, rate_limit

    for env_var, _ in llm_cost.rate_limits().values():
        if env_var:
            monkeypatch.setenv(env_var, "100000")
    rate_limit.reload()
    yield
    rate_limit.reload()


@pytest.fixture(autouse=True)
def no_live_names_carried_over(monkeypatch):
    """Device names cached from one test's Prometheus stub must not mask the next test,
    and a test without a Prometheus must not sit out the lookup."""
    from backend.network import context
    monkeypatch.setattr(context, "_LIVE_WAIT_S", 0.2)
    context.reset_live_values()
