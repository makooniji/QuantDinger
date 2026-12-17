"""Paper desk and strategy lab: limits, verdicts, scheduling, and tenant isolation."""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import unittest
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.services.multi_agent import common, desk, lab

CODE = "def want_long(bars, P, holding):\n    return bars['close'].iloc[-1] > bars['close'].mean() * P['k']"
IDEA = {"name": 'a"""b', "hypothesis": "h", "source": "own", "timeframe": "4h", "stop_loss_pct": 0.1, "code": CODE,
        "params": [{"name": "n", "value": 20}, {"name": "k", "value": 1.5}, {"name": "one", "value": 1}]}
GOOD = {"return": 50.0, "drawdown": -20.0, "trades": 15, "win_rate": 50, "sharpe": 1.2, "hold_sharpe": 0.7, "hold_return": 40.0}


def test_limits_hold_whatever_the_models_say():
    base = {"weight": 0.0, "equity": 1000, "day_open": 1000, "halted": False}
    assert desk.safe_target("Buy", 9, base) == desk.MAX_WEIGHT and desk.safe_target("Buy", 0.2, base) == 0.2
    assert desk.safe_target("Buy", -1, base) == 0
    assert desk.safe_target("Sell", 0.5, {**base, "weight": 0.03}) == 0, "a small position can still be closed"
    assert desk.safe_target("Buy", 0.5, {**base, "weight": 0.48}) == 0.48, "no churn"
    assert desk.safe_target("Buy", 0.5, {**base, "weight": 0.2, "equity": 960}) == 0.2, "day loss blocks adding"
    assert desk.safe_target("Buy", 0.5, {**base, "halted": True}) == 0
    assert desk.safe_target("Hold", 0.1, {**base, "weight": 0.4}) == 0.1, "the risk cap also shrinks a held position"


def test_debate_order_and_blind_openings():
    seen, steps = {}, []

    def fake(role, material):
        seen[role] = material
        return {"headline": "h", "report": role, "max_weight": 0.3, "rating": "Buy"}, 0.01

    rating, cap, cost = desk.debate({"technical": {}, "sentiment": {}}, [], {}, [], ask=fake,
                                    progress=lambda active, done: steps.append((active, len(done))))
    assert (rating, cap) == ("Buy", 0.3) and abs(cost - 0.08) < 1e-9
    assert steps[0] == (["technical", "news"], 0) and steps[-1] == ([], len(desk.ROLE_ORDER))
    assert tuple(desk.ROLES) == desk.ROLE_ORDER == tuple(seen)
    assert seen["bear_rebuttal"]["bull_case"] == "bull" and "bear" not in seen["bull"]


def test_news_and_indicators():
    feed = """<rss><channel><item><title>BTC &amp;amp; ETF up - CNBC</title><description>&lt;b&gt;Flows&lt;/b&gt; rose</description>
      <pubDate>Thu, 17 Dec 2026 10:00:00 GMT</pubDate></item><item><title>Old</title><pubDate>Mon, 01 Jan 2001 00:00:00 GMT</pubDate></item>
      <item><title>Undated</title></item></channel></rss>"""
    items = desk.parse_feed("A", feed.encode(), 1797508800)
    assert items == [(2.0, "A", "BTC & ETF up - CNBC", "Flows rose")]
    assert desk.timeline(items + [(1.0, "B", "BTC & ETF up", "")]) == [{"hours_ago": 1.0, "source": "B", "title": "BTC & ETF up"}]
    bars = [{"time": i * 60, "high": i + 2, "low": i, "close": i + 1, "volume": 1} for i in range(60)]
    summary = desk.summarize(bars, 60, 59 * 60 + 5)
    assert summary["last_close"] == 59 and summary["rsi14"] == 100 and summary["atr14"] == 2, "the open bar is left out"


def test_verdicts():
    assert lab.judge_eras([GOOD, GOOD]) is None
    for change in ({"trades": 2}, {"return": -1.0}, {"drawdown": -50.0}, {"sharpe": 0.1}, {"hold_sharpe": 3.0}):
        assert lab.judge_eras([GOOD, {**GOOD, **change}]), change
    assert lab.judge_robust([GOOD] * 2, {"-20%": [GOOD] * 2}) is None
    assert lab.judge_robust([GOOD] * 2, {"+20%": [{**GOOD, "sharpe": 0.3}] * 2})
    assert lab.final_bar(1, 2) == 0.5 and lab.final_bar(5, 2) < lab.final_bar(50, 2)
    assert lab.judge_final(GOOD, 0.5) is None and lab.judge_final(GOOD, 1.3) and lab.judge_final({**GOOD, "trades": 1}, 0.5)


def test_only_one_signal_function_is_accepted():
    lab.check_code(CODE)
    ast.parse(lab.build(IDEA))
    assert "'n': 16" in lab.build(IDEA, 0.8)
    for frequency, bars in lab.HISTORY.items():  # the platform's range rule, for the longest test
        assert lab.FINAL_DAYS + 1 + bars * (1.89 if frequency == "1d" else 0.25) <= 1095
    for bad in ("import os", CODE + "\nx = 1", CODE.replace("return", "import os\n    return"),
                CODE.replace("bars['close'].mean()", "order_target(1)"), CODE.replace("holding", "h")):
        with pytest.raises(ValueError):
            lab.check_code(bad)


def test_model_process_gets_no_platform_secrets(monkeypatch):
    monkeypatch.setenv("POSTGRES_PASSWORD", "x")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "t")
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs["env"]))
        return SimpleNamespace(stdout='{"structured_output": {"a": 1}, "total_cost_usd": 0.1}', stderr="", returncode=0)

    monkeypatch.setattr(common.subprocess, "run", fake_run)
    assert common.claude("s", {"a": {"type": "number"}}, {}, "sonnet") == ({"a": 1}, 0.1)
    command, env = calls[0]
    assert command[command.index("--tools") + 1] == "" and "--safe-mode" in command
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "t" and "POSTGRES_PASSWORD" not in env


def test_ticks_run_only_on_the_optional_agents_queue():
    from app.celery_app import celery_app

    for name in ("quantdinger.tasks.agent_desk_tick", "quantdinger.tasks.agent_lab_tick"):
        assert celery_app.conf.task_routes[name]["queue"] == "agents"

    script = "from app.celery_app import celery_app; print('agent-desk' in celery_app.conf.beat_schedule)"
    for enabled in ("false", "true"):
        out = subprocess.run([sys.executable, "-c", script], env={**os.environ, "MULTI_AGENT_ENABLED": enabled}, capture_output=True, text=True, check=True)
        assert out.stdout.strip().lower().endswith(enabled)


@unittest.skipUnless(os.environ.get("QD_TEST_POSTGRES_DSN"), "Isolated PostgreSQL DSN required")
class MultiAgentPostgres(unittest.TestCase):
    """All writes are confined to a disposable schema."""

    def setUp(self):
        import psycopg2
        from psycopg2.extras import RealDictCursor

        from app.utils.db_postgres import PostgresCursor

        dsn, schema = os.environ["QD_TEST_POSTGRES_DSN"], "qd_multi_agent_test_" + uuid4().hex

        @contextmanager
        def connect():
            native = psycopg2.connect(dsn, options=f"-c search_path={schema}")
            try:
                yield SimpleNamespace(cursor=lambda: PostgresCursor(native.cursor(cursor_factory=RealDictCursor)), commit=native.commit)
            finally:
                native.close()

        admin = psycopg2.connect(dsn)
        admin.autocommit = True
        self.addCleanup(admin.close)
        admin.cursor().execute(f"CREATE SCHEMA {schema}")
        self.addCleanup(lambda: admin.cursor().execute(f"DROP SCHEMA {schema} CASCADE"))
        patcher = patch.object(common, "get_db_connection", connect)
        patcher.start()
        self.addCleanup(patcher.stop)
        migration = (Path(__file__).parents[1] / "migrations/20261217_multi_agent.sql").read_text()
        with common.cursor() as cur:
            cur.execute("CREATE TABLE qd_users (id INTEGER PRIMARY KEY)")
            cur.execute("INSERT INTO qd_users VALUES (1), (2) RETURNING id")
            cur.execute(migration)
            cur.execute(migration)
        common.heartbeat(1, desk.CASH)

    def add_idea(self, uid=1, **fields):
        batch = common.insert("INSERT INTO qd_strategy_lab_batches (user_id, started_at) VALUES (%s, 1)", uid)
        idea = common.insert("INSERT INTO qd_strategy_lab_ideas (user_id, batch_id, idea) VALUES (%s, %s, %s)",
                           uid, batch, lab.json.dumps(IDEA))
        if fields:
            lab.update(idea, **fields)
        return idea

    def stage(self, idea):
        return common.rows("SELECT stage FROM qd_strategy_lab_ideas WHERE id = %s", idea)[0]["stage"]

    def test_paper_account_and_exits(self):
        day = 86400 * 20000
        desk.guard(1, 100.0, day)
        assert desk.trade_to(1, 0.5, 100.0, "Buy", day) == "buy"
        a = desk.account(1, 100.0)
        assert abs(a["equity"] - (1000 - 500 * desk.SLIPPAGE - 500 * (1 + desk.SLIPPAGE) * desk.FEE)) < 1e-6 and abs(a["entry"] - 100.05) < 1e-9
        assert desk.guard(1, 96.0, day + 1)["btc"] > 0
        assert desk.guard(1, 95.0, day + 2)["btc"] == 0, "stop loss"
        assert desk.trade_to(1, 0, 95.0, "Sell", day + 3) is None
        common.run("UPDATE qd_agent_desk_accounts SET cash = 800 WHERE user_id = 1")
        assert desk.guard(1, 95.0, day + 4)["halted"], "maximum drawdown"
        assert len(desk.view(1)["trades"]) == 2 and desk.view(2) is None

    def test_a_round_runs_once_per_candle_and_stops_after_three_failures(self):
        with patch.object(desk, "claude_ready", lambda: True), patch.object(desk, "current_price", lambda: 100.0), \
                patch.object(desk, "klines", side_effect=RuntimeError("no data")):
            for _ in range(desk.MAX_TRIES):
                with self.assertRaises(RuntimeError):
                    desk.tick(1)
            assert desk.tick(1) == "guard"
        assert [r["status"] for r in desk.view(1)["rounds"]] == ["error"] * desk.MAX_TRIES
        common.run("DELETE FROM qd_agent_desk_rounds")
        with patch.object(desk, "claude_ready", lambda: True), patch.object(desk, "current_price", lambda: 100.0), \
                patch.object(desk, "klines", lambda *a: {"1m": [{"time": desk.time.time(), "close": 100}], "1H": 0, "4H": 0, "1D": 0}), \
                patch.object(desk, "summarize", lambda *a: {}), patch.object(desk, "sentiment", lambda: {}), \
                patch.object(desk, "headlines", lambda now: {}), \
                patch.object(desk, "debate", lambda *a, progress: (progress([], {"risk": {"headline": "h", "report": "r"}}), ("Buy", 0.4, 0.1))[1]):
            assert desk.tick(1) == "round" and desk.tick(1) == "guard"
        done = desk.view(1)["rounds"][0]
        assert done["status"] == "done" and done["side"] == "buy" and 0.39 < done["weight"] < 0.41 and done["said"]["risk"]["report"] == "r"
        assert desk.past_decisions(1, 110.0, done["finished_at"])[0]["btc_move_pct"] == 10.0

    def test_jobs_never_overlap(self):
        with common.single("desk", 1) as held:
            assert held and desk.tick(1) == "busy"
            with common.single("desk", 2) as other:
                assert other, "each user has an own desk"

    def test_funnel_and_resume(self):
        passed, dropped = self.add_idea(), self.add_idea(attempts=lab.MAX_ATTEMPTS)
        with patch.object(lab, "backtest", lambda uid, jobs: [GOOD for _ in jobs]), patch.object(lab, "claude_ready", lambda: False):
            assert [lab.tick(1) for _ in range(3)] == ["tested", "dropped", "idle"]
        assert (self.stage(passed), self.stage(dropped)) == ("waiting", "broken")
        assert lab.funnel(1) == {"ideas": 2, "tested": 1, "screened": 1, "passed": 1, "paper": 0}
        failed = self.add_idea(stage="final_failed", eras=[GOOD], final=GOOD, reason="final Sharpe 0.10 is below 0.50")
        told = lab.past_ideas(1)[0]
        assert told["outcome"] == "failed the locked final test" and len(told["open_eras"]) == 1, "final numbers stay secret"
        assert failed and lab.funnel(2)["ideas"] == 0 and lab.view(2)["ideas"] == []

    def test_only_the_owner_can_approve_and_only_a_passed_idea(self):
        waiting, failed = self.add_idea(stage="waiting"), self.add_idea(stage="tested")
        with patch.object(lab, "launch", return_value=7) as launch:
            assert lab.decide(2, waiting, True) is None and lab.decide(1, failed, True) is None
            launch.assert_not_called()
            assert lab.decide(1, waiting, True) == "paper" and lab.decide(1, waiting, True) is None
            assert launch.call_count == 1
        retry = self.add_idea(stage="waiting")
        with patch.object(lab, "launch", side_effect=RuntimeError("no worker")):
            assert lab.decide(1, retry, True) == "launch_failed"
        assert lab.decide(1, retry, False) == "rejected"

    def test_one_batch_per_night_even_after_a_failure(self):
        night = SimpleNamespace(now=lambda: datetime(2026, 12, 18, 3))
        with patch.object(lab, "claude_ready", lambda: True), patch.object(lab, "research", lambda: []), patch.object(lab, "datetime", night):
            with patch.object(lab, "claude", side_effect=RuntimeError("limit")), self.assertRaises(RuntimeError):
                lab.tick(1)
            assert lab.tick(1) == "idle"
            common.run("DELETE FROM qd_strategy_lab_batches")
            with patch.object(lab, "claude", return_value=({"ideas": [IDEA] * 6}, 0.5)):
                assert lab.tick(1) == "proposed"
        assert lab.funnel(1)["ideas"] == 6
