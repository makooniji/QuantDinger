"""Unit and PostgreSQL tests for MULTI_AGENT_DESK_HOURS_BJ and MULTI_AGENT_LAB_ENABLED switches."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.commands import multi_agent as multi_agent_cli
from app.services.multi_agent import common, desk, lab, market, notices, signals, watch
from app.tasks import multi_agent as multi_agent_tasks

_REAL_SYNC_ENV = common._sync_runtime_llm_env
BEIJING = market.BEIJING
SAMPLE_IDEA = {
    "name": "均线趋势",
    "hypothesis": "顺势持有",
    "source": "own",
    "timeframe": "4h",
    "stop_loss_pct": 0.1,
    "params": [{"name": "n", "value": 20}],
    "code": "def want_long(bars, P, holding):\n    return bars['close'].iloc[-1] > bars['close'].mean()",
}


def _bj_ts(hour: int, minute: int = 5, second: int = 0, day: int = 23) -> int:
    return int(datetime(2026, 12, day, hour, minute, second, tzinfo=BEIJING).timestamp())


@contextmanager
def _fake_single(_name, _uid):
    yield True


@pytest.fixture(autouse=True)
def isolated_schedule_env(monkeypatch):
    """Keep tests deterministic regardless of host .env settings."""
    for key in ("MULTI_AGENT_DESK_HOURS_BJ", "MULTI_AGENT_LAB_ENABLED", "MULTI_AGENT_LLM_MODE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(common, "_env_file_stamp", None)
    monkeypatch.setattr(common, "_env_file_snapshot", {})
    monkeypatch.setattr(common, "_sync_runtime_llm_env", lambda extra_keys=(): None)
    yield


def test_default_behavior_compatible_when_env_unset():
    assert desk.desk_hours_bj() is None
    assert lab.lab_enabled() is True
    for hour in (0, 4, 8, 12, 16, 20):
        now = _bj_ts(hour)
        assert desk.bar_scheduled(now - now % desk.BAR) is True


def test_desk_hours_bj_parsing_edge_cases(monkeypatch):
    monkeypatch.setenv("MULTI_AGENT_DESK_HOURS_BJ", " 08, 20 , ")
    assert desk.desk_hours_bj() == frozenset({8, 20})

    monkeypatch.setenv("MULTI_AGENT_DESK_HOURS_BJ", "8,invalid,25,-1,20")
    assert desk.desk_hours_bj() == frozenset({8, 20})

    monkeypatch.setenv("MULTI_AGENT_DESK_HOURS_BJ", "bad,99")
    assert desk.desk_hours_bj() is None


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("", True),
        ("true", True),
        ("TRUE", True),
        ("1", True),
        ("yes", True),
        ("on", True),
        ("false", False),
        ("FALSE", False),
        ("0", False),
        ("no", False),
        ("off", False),
        ("unexpected", True),
    ],
)
def test_lab_enabled_parsing(monkeypatch, raw, expected):
    monkeypatch.setenv("MULTI_AGENT_LAB_ENABLED", raw)
    assert lab.lab_enabled() is expected


@pytest.mark.parametrize(
    "hour,minute,second,expected",
    [
        (0, 5, 0, "guard"),
        (4, 5, 0, "guard"),
        (7, 59, 59, "guard"),
        (8, 0, 0, "round"),
        (8, 5, 0, "round"),
        (12, 5, 0, "guard"),
        (16, 5, 0, "guard"),
        (19, 59, 59, "guard"),
        (20, 0, 0, "round"),
        (20, 5, 0, "round"),
    ],
)
def test_desk_tick_schedule_8_and_20_bj_preserves_guard(monkeypatch, hour, minute, second, expected):
    monkeypatch.setenv("MULTI_AGENT_DESK_HOURS_BJ", "8,20")
    now = _bj_ts(hour, minute, second)
    rounds_called: list[tuple[int, int]] = []
    guards_called: list[tuple[int, float, int]] = []

    monkeypatch.setattr(desk, "single", _fake_single)
    monkeypatch.setattr(desk, "run", lambda *a, **kw: None)
    monkeypatch.setattr(desk, "rows", lambda *a, **kw: [])
    monkeypatch.setattr(desk, "claude_ready", lambda: True)
    monkeypatch.setattr(desk.time, "time", lambda: now)
    monkeypatch.setattr(desk, "current_price", lambda: 90000.0)
    monkeypatch.setattr(desk, "run_round", lambda uid, ts: rounds_called.append((uid, ts)))
    monkeypatch.setattr(desk, "guard", lambda uid, price, ts: guards_called.append((uid, price, ts)))

    result = desk.tick(1)
    assert result == expected
    if expected == "round":
        assert rounds_called == [(1, now)]
        assert guards_called == []
    else:
        assert rounds_called == []
        assert guards_called == [(1, 90000.0, now)]


def test_desk_tick_default_unset_runs_on_all_4h_bars(monkeypatch):
    for hour in (0, 4, 8, 12, 16, 20):
        now = _bj_ts(hour)
        called = []
        monkeypatch.setattr(desk, "single", _fake_single)
        monkeypatch.setattr(desk, "run", lambda *a, **kw: None)
        monkeypatch.setattr(desk, "rows", lambda *a, **kw: [])
        monkeypatch.setattr(desk, "claude_ready", lambda: True)
        monkeypatch.setattr(desk.time, "time", lambda: now)
        monkeypatch.setattr(desk, "run_round", lambda uid, ts: called.append(ts))
        assert desk.tick(1) == "round"
        assert called == [now]


def test_lab_tick_disabled_skips_nightly_auto_propose_cleanly(monkeypatch):
    monkeypatch.setenv("MULTI_AGENT_LAB_ENABLED", "false")
    proposed = []
    monkeypatch.setattr(lab, "single", _fake_single)
    monkeypatch.setattr(lab, "run", lambda *a, **kw: None)
    monkeypatch.setattr(lab, "rows", lambda *a, **kw: [])
    monkeypatch.setattr(lab, "claude_ready", lambda: True)
    monkeypatch.setattr(lab, "datetime", SimpleNamespace(now=lambda: datetime(2026, 12, 23, 2, 5)))
    monkeypatch.setattr(lab, "propose", lambda *a, **kw: proposed.append((a, kw)) or True)

    assert lab.tick(1) == "idle"
    assert proposed == []

    # Switching back to true immediately re-enables nightly proposal.
    monkeypatch.setenv("MULTI_AGENT_LAB_ENABLED", "true")
    assert lab.tick(1) == "proposed"
    assert len(proposed) == 1


def test_lab_tick_disabled_still_tests_manually_proposed_ideas(monkeypatch):
    monkeypatch.setenv("MULTI_AGENT_LAB_ENABLED", "false")
    tested = []
    monkeypatch.setattr(lab, "single", _fake_single)
    monkeypatch.setattr(lab, "run", lambda *a, **kw: None)
    monkeypatch.setattr(lab, "update", lambda *a, **kw: None)
    monkeypatch.setattr(lab, "rows", lambda *a, **kw: [{"id": 42, "idea": SAMPLE_IDEA, "attempts": 0}])
    monkeypatch.setattr(lab, "test_idea", lambda uid, idea_id, idea, today: tested.append((uid, idea_id)))

    assert lab.tick(1) == "tested"
    assert tested == [(1, 42)]


def test_manual_cli_triggers_work_when_desk_filtered_and_lab_disabled(monkeypatch):
    monkeypatch.setenv("MULTI_AGENT_DESK_HOURS_BJ", "8,20")
    monkeypatch.setenv("MULTI_AGENT_LAB_ENABLED", "false")
    called = []

    monkeypatch.setattr(common, "single", _fake_single)
    monkeypatch.setattr(common, "heartbeat", lambda uid, cash: called.append(("heartbeat", uid)))
    monkeypatch.setattr(desk, "run_round", lambda uid, ts: called.append(("desk", uid, ts)))
    monkeypatch.setattr(lab, "propose", lambda uid, size: called.append(("propose", uid, size)) or True)
    monkeypatch.setattr(multi_agent_cli.time, "time", lambda: _bj_ts(12, 5))

    multi_agent_cli.main(["desk"])
    multi_agent_cli.main(["propose", "3"])

    assert called == [
        ("heartbeat", 1),
        ("desk", 1, _bj_ts(12, 5)),
        ("propose", 1, 3),
    ]


def test_runtime_env_sync_hot_reloads_desk_hours_and_lab_enabled(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "REDIS_HOST=localhost\nMULTI_AGENT_DESK_HOURS_BJ=\nMULTI_AGENT_LAB_ENABLED=true\n",
        encoding="utf-8",
    )

    with patch.dict(os.environ, {"QUANTDINGER_ENV_FILE": str(env_file), "REDIS_HOST": "redis"}, clear=False):
        os.environ.pop("MULTI_AGENT_DESK_HOURS_BJ", None)
        os.environ.pop("MULTI_AGENT_LAB_ENABLED", None)
        monkeypatch.setattr(common, "_env_file_stamp", None)
        monkeypatch.setattr(common, "_env_file_snapshot", {})
        monkeypatch.setattr(common, "_sync_runtime_llm_env", _REAL_SYNC_ENV)

        # First call records baseline without overwriting container topology.
        assert desk.desk_hours_bj() is None
        assert lab.lab_enabled() is True
        assert os.environ["REDIS_HOST"] == "redis"

        # Operator edits .env on disk without restarting agents-worker.
        env_file.write_text(
            "REDIS_HOST=wrong-host\nMULTI_AGENT_DESK_HOURS_BJ=8,20\nMULTI_AGENT_LAB_ENABLED=false\n",
            encoding="utf-8",
        )
        st = env_file.stat()
        os.utime(env_file, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))

        assert desk.desk_hours_bj() == frozenset({8, 20})
        assert lab.lab_enabled() is False
        assert os.environ["REDIS_HOST"] == "redis"

        # Operator flips back to defaults.
        env_file.write_text(
            "REDIS_HOST=wrong-host\nMULTI_AGENT_DESK_HOURS_BJ=\nMULTI_AGENT_LAB_ENABLED=true\n",
            encoding="utf-8",
        )
        st = env_file.stat()
        os.utime(env_file, ns=(st.st_atime_ns, st.st_mtime_ns + 20_000_000))

        assert desk.desk_hours_bj() is None
        assert lab.lab_enabled() is True


def test_watch_signals_market_notices_tasks_unaffected(monkeypatch):
    monkeypatch.setenv("MULTI_AGENT_DESK_HOURS_BJ", "8,20")
    monkeypatch.setenv("MULTI_AGENT_LAB_ENABLED", "false")
    events = []

    monkeypatch.setattr(watch, "tick", lambda uid: events.append(("watch", uid)) or "studied 1")
    monkeypatch.setattr(notices, "tick", lambda uid: events.append(("notices", uid)) or "ok")
    monkeypatch.setattr(market, "refresh", lambda: events.append(("market",)))
    monkeypatch.setattr(signals, "tick", lambda uid: events.append(("signals", uid)) or "new 1")

    assert multi_agent_tasks.agent_notice_tick.run() == "ok"
    assert multi_agent_tasks.agent_signal_tick.run() == "new 1"
    assert events == [("watch", 1), ("notices", 1), ("market",), ("signals", 1)]


@pytest.mark.skipif(not os.environ.get("QD_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL DSN required")
def test_postgres_schedule_switches_guard_daily_report_and_notices(monkeypatch):
    """End-to-end DB check: desk 8/20 filter keeps stop-loss, lab pause emits no failure, watch/signals/notices/daily run."""
    import psycopg2
    from psycopg2.extras import RealDictCursor

    from app.utils.db_postgres import PostgresCursor

    dsn = os.environ["QD_TEST_POSTGRES_DSN"]
    schema = "qd_ma_sched_pg_" + uuid4().hex

    @contextmanager
    def connect():
        native = psycopg2.connect(dsn, options=f"-c search_path={schema}")
        try:
            yield SimpleNamespace(cursor=lambda: PostgresCursor(native.cursor(cursor_factory=RealDictCursor)), commit=native.commit)
        finally:
            native.close()

    admin = psycopg2.connect(dsn)
    admin.autocommit = True
    admin.cursor().execute(f"CREATE SCHEMA {schema}")
    try:
        monkeypatch.setattr(common, "get_db_connection", connect)
        mig_dir = Path(__file__).parents[1] / "migrations"
        with common.cursor() as cur:
            cur.execute("CREATE TABLE qd_users (id INTEGER PRIMARY KEY, notification_settings TEXT)")
            cur.execute(
                """CREATE TABLE qd_strategies_trading (id INTEGER PRIMARY KEY, user_id INTEGER, strategy_name TEXT, status TEXT,
                   execution_mode TEXT, created_at TIMESTAMP DEFAULT NOW(), timeframe TEXT DEFAULT '15m', market_type TEXT DEFAULT 'swap',
                   initial_capital NUMERIC DEFAULT 1000, source_version_id INTEGER DEFAULT 1, trading_config JSONB DEFAULT '{}')"""
            )
            cur.execute("CREATE TABLE qd_script_source_versions (id INTEGER PRIMARY KEY, code TEXT)")
            cur.execute("INSERT INTO qd_script_source_versions VALUES (1, 'code')")
            cur.execute("CREATE TABLE qd_strategy_virtual_accounts (strategy_id INTEGER PRIMARY KEY, initial_cash NUMERIC, cash_balance NUMERIC)")
            cur.execute(
                """CREATE TABLE qd_strategy_virtual_positions (id SERIAL PRIMARY KEY, strategy_id INTEGER, side TEXT, size NUMERIC,
                   entry_price NUMERIC, unrealized_pnl NUMERIC)"""
            )
            cur.execute("CREATE TABLE strategy_runtime_state (id SERIAL PRIMARY KEY, strategy_run_id INTEGER, strategy_id INTEGER, state_key TEXT, state_json JSONB)")
            cur.execute("CREATE TABLE qd_strategy_logs (id SERIAL PRIMARY KEY, strategy_id INTEGER, level TEXT, message TEXT, timestamp TIMESTAMP DEFAULT NOW())")
            cur.execute("CREATE TABLE pending_orders (id SERIAL PRIMARY KEY, dispatch_note TEXT)")
            cur.execute(
                """CREATE TABLE qd_strategy_virtual_trades (id SERIAL PRIMARY KEY, user_id INTEGER, strategy_id INTEGER, symbol TEXT,
                   type TEXT, side TEXT, price NUMERIC, amount NUMERIC, profit NUMERIC DEFAULT 0, close_reason TEXT DEFAULT '',
                   pending_order_id INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT NOW())"""
            )
            cur.execute(
                """CREATE TABLE qd_strategy_notifications (id SERIAL PRIMARY KEY, user_id INTEGER, strategy_id INTEGER, symbol TEXT,
                   signal_type TEXT, channels TEXT, title TEXT, message TEXT, payload_json TEXT, created_at TIMESTAMP)"""
            )
            cur.execute("INSERT INTO qd_users VALUES (1, '{}')")
            cur.execute((mig_dir / "20261217_multi_agent.sql").read_text())
            cur.execute((mig_dir / "20261223_agent_notices.sql").read_text())

        common.heartbeat(1, desk.CASH)
        monkeypatch.setenv("MULTI_AGENT_DESK_HOURS_BJ", "8,20")
        monkeypatch.setenv("MULTI_AGENT_LAB_ENABLED", "false")

        # 1) Open a paper desk position at 100, then at 12:05 BJ (skipped hour) price drops to 94 -> stop-loss MUST fire.
        t_open = _bj_ts(8, 10)
        desk.guard(1, 100.0, t_open)
        assert desk.trade_to(1, 0.5, 100.0, "Buy", t_open) == "buy"

        t_skip = _bj_ts(12, 5)
        monkeypatch.setattr(desk.time, "time", lambda: t_skip)
        monkeypatch.setattr(desk, "claude_ready", lambda: True)
        monkeypatch.setattr(desk, "current_price", lambda: 94.0)
        assert desk.tick(1) == "guard"
        assert desk.account(1, 94.0)["btc"] == 0.0
        assert desk.view(1)["rounds"] == []
        assert desk.view(1)["trades"][0]["reason"] == "stop loss"

        # 2) At 20:05 BJ (scheduled hour), desk.tick runs a full debate round once.
        t_sched = _bj_ts(20, 5)
        monkeypatch.setattr(desk.time, "time", lambda: t_sched)
        monkeypatch.setattr(desk, "current_price", lambda: 100.0)
        monkeypatch.setattr(desk, "klines", lambda *a: {"1m": [{"time": t_sched, "close": 100.0}], "1H": [], "4H": [], "1D": []})
        monkeypatch.setattr(desk, "summarize", lambda *a: {})
        monkeypatch.setattr(desk, "sentiment", lambda: {})
        monkeypatch.setattr(desk, "headlines", lambda now: {"items": [], "unavailable_sources": []})
        monkeypatch.setattr(desk.btc, "for_agents", lambda now: {})
        monkeypatch.setattr(
            desk,
            "debate",
            lambda *a, progress: (progress([], {"manager": {"headline": "谨慎观望", "report": "r"}}), ("Hold", 0.3, 0.0))[1],
        )
        assert desk.tick(1) == "round"
        assert desk.tick(1) == "guard"
        assert len(desk.view(1)["rounds"]) == 1 and desk.view(1)["rounds"][0]["status"] == "done"

        # 3) At 02:05, lab.tick skips nightly auto-propose with zero batches and zero failure notices.
        monkeypatch.setattr(lab, "claude_ready", lambda: True)
        monkeypatch.setattr(lab, "datetime", SimpleNamespace(now=lambda: datetime(2026, 12, 24, 2, 5)))
        assert lab.tick(1) == "idle"
        assert common.rows("SELECT * FROM qd_strategy_lab_batches") == []
        notices.tell_lab(1, _bj_ts(8, 0, day=24))
        assert [n for n in notices.view(1)["recent"] if n["kind"] == "lab"] == []

        # 4) Manual lab.propose still works while MULTI_AGENT_LAB_ENABLED=false, and lab.tick tests the proposed idea.
        monkeypatch.setattr(lab, "research", lambda: [])
        monkeypatch.setattr(lab, "claude", lambda *a, **kw: ({"ideas": [SAMPLE_IDEA]}, 0.0))
        assert lab.propose(1, size=1) is True
        assert len(common.rows("SELECT * FROM qd_strategy_lab_ideas")) == 1
        good = {"return": 50.0, "drawdown": -20.0, "trades": 15, "win_rate": 50, "sharpe": 1.2, "hold_sharpe": 0.7, "hold_return": 40.0}
        monkeypatch.setattr(lab, "backtest", lambda uid, jobs: [good for _ in jobs])
        assert lab.tick(1) == "tested"
        assert lab.tick(1) == "idle"  # Marks batch done, still skips nightly auto-propose!
        assert common.rows("SELECT status FROM qd_strategy_lab_batches")[0]["status"] == "done"

        # 5) watch, signals, market extreme warnings, and 08:00 BJ daily report all work normally.
        common.run("INSERT INTO qd_strategies_trading (id, user_id, strategy_name, status, execution_mode) VALUES (3, 1, 'S3 (paper)', 'running', 'signal')")
        common.run(
            "INSERT INTO qd_strategy_virtual_trades (user_id, strategy_id, symbol, type, side, price, amount) VALUES (1, 3, 'BTC/USDT', 'open_long', 'long', 100, 0.5)"
        )
        monkeypatch.setattr(
            watch,
            "study",
            lambda *a: {"bar": _bj_ts(8, 0, day=24), "price": 100.0, "direction": "long", "reason": "", "reversal": 1, "conditions": {}, "triggers": []},
        )
        assert watch.tick(1) == "studied 1"
        monkeypatch.setattr(signals, "claude_ready", lambda: False)
        assert signals.tick(1) == "new 1"

        t_daily = _bj_ts(8, 5, day=24)
        monkeypatch.setattr(market, "warnings", lambda now: [("funding:long", 7, "资金费率过高", "测试告警")])
        notices.tell_major(1, t_daily)
        notices.tell_daily(1, t_daily)
        recent = notices.view(1)["recent"]
        assert any(n["kind"] == "market" for n in recent)
        daily_notices = [n for n in recent if n["kind"] == "daily"]
        assert len(daily_notices) == 1
        assert "【交易台】" in daily_notices[0]["text"]
        assert "【实验室】昨晚没有运行" in daily_notices[0]["text"]
        assert "S3" in daily_notices[0]["text"]
        assert json.dumps(daily_notices[0]["results"])
    finally:
        admin.cursor().execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        admin.close()
