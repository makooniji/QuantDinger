"""Paper desk and strategy lab: limits, verdicts, scheduling, and tenant isolation."""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import time
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.services.multi_agent import common, desk, hud, lab, market, notices, signals, watch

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
        return {"headline": "h", "report": role, "max_weight": 0.3, "rating": "Buy", "events": [{"id": 7, "why": "w"}, {"id": 99, "why": "made up"}]}, 0.01

    news = {"items": [{"id": 7, "hours_ago": 1.0, "source": "A", "title": "T"}], "unavailable_sources": ["B"]}
    done = {}
    rating, cap, cost = desk.debate({"technical": {}, "sentiment": {}, "readings": {"etf": "R"}}, news, {}, [], ask=fake,
                                    progress=lambda active, said: (steps.append((active, len(said))), done.update(said)))
    assert done["news"]["events"] == [{"title": "T", "source": "A", "hours_ago": 1.0, "why": "w"}], "only items that are in the feeds"
    assert done["news"]["failed_feeds"] == ["B"]
    assert [role for role, material in seen.items() if "market_readings" in material] == ["news", "risk"], "nobody who argues for a trade gets the numbers"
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


def test_a_dead_feed_and_a_placeholder_count_as_missing():
    for dead in ("<html></html>", "<rss><channel><item><title>Old</title><pubDate>Mon, 01 Jan 2001 00:00:00 GMT</pubDate></item></channel></rss>"):
        with pytest.raises(RuntimeError):
            desk.parse_feed("A", dead.encode(), 1797508800)
    from app.data_providers import sentiment

    with patch.object(sentiment, "fetch_fear_greed_index", lambda: {"value": 50, "source": "N/A"}), patch.object(sentiment, "fetch_vix", lambda: {"value": 15}), \
            patch.object(sentiment, "fetch_dollar_index", lambda: {"value": 104, "source": "estimate"}):
        assert desk.sentiment() == {"fear_greed": None, "vix": {"value": 15}, "dollar_index": None}


ETF_PAGE = """<table><tr><th></th><th>IBIT</th><th>GBTC</th><th>Total</th></tr>
<tr><td><span>18 Dec 2026</span></td><td>18.6</td><td><span class="redFont">(6.0)</span></td><td>12.6</td></tr>
<tr><td>21 Dec 2026</td><td>(1,102.0)</td><td>0.4</td><td>(1,101.6)</td></tr>
<tr><td>22 Dec 2026</td><td>-</td><td>-</td><td>0.0</td></tr><tr><td>Total</td><td>59,455</td><td>(28,509)</td><td>30,946</td></tr></table>"""
ETF_DAY = int(datetime(2026, 12, 21, 20, tzinfo=timezone.utc).timestamp())


def futures_rows(end, **last):
    row = {"last_funding_rate": "0.0001", "open_interest": 1000, "open_interest_usd": 4e9, "lsr_account": 1.4, "long_liq_usd": 10, "short_liq_usd": 1}
    return [{**row, "time": end - i * 3600} for i in range(24, 0, -1)] + [{**row, **last, "time": end}]


def test_market_readings_are_real_or_absent():
    etf = market.parse_etf(ETF_PAGE)
    assert (etf["day"], etf["net_flow_musd"], etf["as_of"], etf["not_yet_published"]) == ("2026-12-21", -1101.6, ETF_DAY, "2026-12-22"), "an unpublished day is not a zero flow"
    assert etf["last_days_musd"] == {"2026-12-18": 12.6, "2026-12-21": -1101.6} and etf["sum_last_days_musd"] == -1089.0
    for broken in ("<html>blocked</html>", ETF_PAGE.replace("(1,101.6)", "12.0")):
        with pytest.raises(RuntimeError):
            market.parse_etf(broken)
    f = market.parse_futures(futures_rows(360000, open_interest=1100, last_funding_rate="-0.0006"))
    assert (f["as_of"], f["open_interest_change_24h_pct"], f["funding_rate_pct_8h"], f["liquidated_longs_24h_usd"]) == (360000, 10.0, -0.06, 240)
    with pytest.raises(KeyError):
        market.parse_futures(futures_rows(360000)[:3] + futures_rows(360000)[4:])


@pytest.fixture
def cache(monkeypatch):
    from app.utils.cache import MemoryCache

    memory = MemoryCache()
    fake = SimpleNamespace(get=lambda key: lab.json.loads(memory.get(key) or "null"), set=lambda key, value, ttl: memory.setex(key, ttl, lab.json.dumps(value)))
    monkeypatch.setattr(market, "CacheManager", lambda: fake)
    return fake


def test_an_old_or_failed_reading_says_so(cache, monkeypatch):
    clock, calls = [ETF_DAY + 3600], []

    def source():
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("blocked")
        return market.parse_etf(ETF_PAGE)

    monkeypatch.setattr(market.time, "time", lambda: clock[0])
    monkeypatch.setitem(market.SOURCES, "etf", (source, *market.SOURCES["etf"][1:]))
    monkeypatch.setitem(market.SOURCES, "futures", (lambda: 1 / 0, *market.SOURCES["futures"][1:]))
    status = lambda: {name: r["status"] for name, r in market.readings(clock[0]).items()}
    assert status() == {"etf": "missing", "futures": "missing"}
    market.refresh()
    market.refresh()
    assert len(calls) == 1 and status() == {"etf": "ok", "futures": "missing"}, "a source is not read more often than it needs"
    assert market.for_agents(clock[0])["etf"]["hours_ago"] == 1 and len(market.warnings(clock[0])) == 1
    clock[0] += 7 * 3600
    market.refresh()
    kept = market.readings(clock[0])["etf"]
    assert len(calls) == 2 and kept["status"] == "stale" and kept["net_flow_musd"] == -1101.6 and kept["read_at"] == ETF_DAY + 3600
    assert not market.warnings(clock[0]), "nothing is announced from an old reading"


def test_only_extremes_are_worth_a_warning(cache):
    now = 360000
    save = lambda **last: cache.set("agent-desk:futures", {"data": market.parse_futures(futures_rows(now, **last)), "read_at": now}, 60)
    save()
    assert market.warnings(now) == []
    save(last_funding_rate="0.0006", open_interest=850, long_liq_usd=4e7)
    assert [w[0] for w in market.warnings(now)] == ["funding:long", "interest:down", "liquidated:longs"]
    assert market.warnings(now + 3 * 3600) == []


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

    for name in ("agent_desk_tick", "agent_lab_tick", "agent_signal_tick", "agent_notice_tick", "agent_hud_tick", "agent_hud_backtests"):
        assert celery_app.conf.task_routes[f"quantdinger.tasks.{name}"]["queue"] == "agents"

    script = "from app.celery_app import celery_app as c; print('agent-desk' in c.conf.beat_schedule, 'agent-hud' in c.conf.beat_schedule)"
    for enabled, vault, expected in (("false", "/v", "False False"), ("true", "", "True False"), ("true", "/v", "True True")):
        env = {**os.environ, "MULTI_AGENT_ENABLED": enabled, "JARVIS_VAULT": vault}
        out = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, check=True)
        assert out.stdout.strip().endswith(expected), (enabled, vault, out.stdout)


def test_hud_views():
    result = {"return": 50.0, "hold_return": 40.0, "sharpe": 1.2, "hold_sharpe": 0.7, "drawdown": -20.0, "trades": 15, "win_rate": 50}
    idea = {"name": "n", "hypothesis": "h", "source": "own", "timeframe": "4h", "stop_loss_pct": 0.1, "params": [{"name": "k", "value": 2}], "code": "x"}
    row = {"id": 3, "batch_id": 9, "idea": idea, "stage": "waiting", "reason": None, "eras": [result, result], "final": result}
    said = {role: {"headline": "h", "report": role} for role in hud.TITLES}
    data = {"account": {"cash": 500.0, "btc": 5.0, "halted": False, "worker_seen_at": 7}, "mark": {"ts": 1, "price": 100.0, "equity": 1000.0},
            "rounds": [{"status": "running", "said": {"technical": said["technical"]}, "active": ["news"]},
                       {"status": "done", "said": said, "active": [], "finished_at": 1797508800, "rating": "Buy", "price": 100.0, "side": None, "weight": 0.5, "risk_cap": 0.5}],
            "batches": [{"id": 9, "status": "done", "started_at": 1797508800}], "ideas": [row], "counts": {"waiting": 1, "tested": 2, "new": 1},
            "tested": 3, "sources": {"own": 4}}
    view = hud.desk_view(data)
    assert view["weight"] == 0.5 and [a["state"] for a in view["agents"]][:3] == ["done", "thinking", "waiting"]
    lab_view = hud.lab_view(data)
    assert lab_view["waiting"][0]["sharpe"] == 1.2 and lab_view["failed"] == 2
    assert lab_view["funnel"] == {"ideas": 4, "tested": 3, "screened": 1, "passed": 1, "paper": 0}
    assert len(hud.notes(data)) == 2


LIMIT = "RuntimeError: Claude gave no usable answer: You've hit your 5-hour limit · resets 8pm (UTC)"


@pytest.fixture
def beijing(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Shanghai")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_a_usage_limit_is_retried_when_it_resets_but_only_tonight(beijing):
    two = int(datetime(2026, 12, 22, 2, 0, 22).timestamp())
    assert lab.retry_time(LIMIT, 1, two) == int(datetime(2026, 12, 22, 4, 2).timestamp())
    assert lab.retry_time(LIMIT.replace("8pm", "10pm"), 1, two) is None, "06:00 is after the window"
    assert lab.retry_time(LIMIT.replace("8pm", "Dec 25, 8pm"), 1, two) == two + lab.RETRY_AFTER, "unknown reset: a plain wait"
    assert lab.retry_time(LIMIT, lab.MAX_TRIES, two) is None and lab.retry_time("ValueError: bad json", 1, two) is None
    assert lab.reset_time("resets 12:30am (UTC)", two) == int(datetime(2026, 12, 22, 8, 30).timestamp())
    assert lab.reset_time("resets 8pm (Nowhere/Land)", two) is None
    batch = {"error": LIMIT, "finished_at": two, "started_at": two}
    assert lab.explain(batch) == "Claude 订阅额度用完，04:00 恢复"
    assert lab.explain({**batch, "error": "the worker stopped"}) == "生成想法时后台服务中断"


LIBRARY = Path(__file__).parents[2] / "library/strategies"


def candles(moves, seconds, now, price=45000.0):
    """Closed candles up to `now` whose closes follow the given moves and end at `price`."""
    import numpy as np
    import pandas as pd

    close = np.exp(np.cumsum(moves))
    close = close / close[-1] * price
    start = np.concatenate([close[:1], close[:-1]])
    end = now // seconds * seconds - seconds
    index = pd.to_datetime([end - (len(close) - 1 - i) * seconds for i in range(len(close))], unit="s")
    return pd.DataFrame({"open": start, "high": np.maximum(start, close), "low": np.minimum(start, close), "close": close, "volume": 1.0}, index=index)


def test_the_watch_copy_only_adds_log_lines_to_the_strategy():
    code = (LIBRARY / "btc_15m_trend_reversal_long_short.py").read_text()
    copy, chains = watch.instrument(code)
    tree = ast.parse(copy)
    handler = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "handle_data")
    logged = [n for n in handler.body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and n.value.func.id == "watch_log"]
    handler.body = [n for n in handler.body if n not in logged]
    original = next(n for n in ast.parse(code).body if isinstance(n, ast.FunctionDef) and n.name == "handle_data")
    assert ast.dump(handler) == ast.dump(original) and len(logged) == 12
    assert [c[1][0] for c in chains["bull"]] == ["高于", "高于", "不低于"] and [c[1][0] for c in chains["bear"]] == ["低于", "低于", "不高于"]
    with pytest.raises(watch.Unclear):
        watch.instrument("def initialize(context):\n    pass")
    stateful = "def initialize(context):\n    g.a = 1\ndef handle_data(context, data):\n    g.a = 2"
    assert watch.keeps_private_state(stateful, {}) and not watch.keeps_private_state(stateful, {"PERSIST_RUNTIME_STATE": True})
    assert not watch.keeps_private_state(code, {})


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the strategy sandbox needs Linux memory limits")
def test_the_watch_agrees_with_the_strategy(monkeypatch):
    import numpy as np

    now = int(time.time())
    code = (LIBRARY / "trend_reversal_toolkit_long.py").read_text()
    # A long decline that has just started to turn: flat, bearish, and a strong next candle would trigger the entry.
    frame = candles(np.concatenate([np.full(1000, -0.0003), np.tile([0.003, -0.003], 50)]), 4 * 3600, now)
    monkeypatch.setattr(watch, "load_frames", lambda uid, program, at: {"4h": {"Crypto:BTC/USDT@binance:spot": frame}})
    strategy = {"code": code, "state": None, "position": None, "capital": 1000.0, "params": {}}
    r = watch.study(1, strategy, now)
    close = frame["close"].tail(800)
    fast, slow = (float(close.ewm(span=n, adjust=False).mean().iloc[-1]) for n in (21, 55))
    assert {x["name"]: x["price"] for x in r["refs"]}["慢均线"] == round(slow, 1) and r["direction"] == ("long" if fast > slow else "short")
    assert r["bar"] <= now and r["conditions"]["long"] and not r["note"] and set(r["conditions"]) == {"long"}
    up = next(t for t in r["triggers"] if t["action"] == "long")

    def signal(price):
        import pandas as pd

        c = pd.concat([frame["close"], pd.Series([price])]).tail(800)
        f, s, t = (c.ewm(span=n, adjust=False).mean() for n in (21, 55, 200))
        gain, loss = (m.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean() for m in (c.diff(), -c.diff()))
        bull = (f > s) & (c > s) & (100 * gain / (gain + loss) >= 55)
        return bool(bull.iloc[-1] and not bull.iloc[-2] and price > t.iloc[-1])

    assert signal(up["price"] * 1.0002) and not signal(up["price"] * 0.9998), "the trigger is where the strategy itself turns"
    frame.index = frame.index - (frame.index[-1] - frame.index[-4])
    with pytest.raises(watch.Stale):
        watch.study(1, strategy, now)


def test_telegram_errors_never_show_the_token_or_chat():
    for error in ("missing_telegram_bot_token (x)", "missing_telegram_chat_id", 'http_400:{"migrate_to_chat_id":-100123}', "http_502:x", "delivery_failed"):
        shown = notices.failure(error)
        assert shown and "100123" not in shown and "{" not in shown


def test_hud_metrics_keep_other_rows():
    text = f"{hud.HEADER}\n2026-01-01T00:00:00Z,youtube,subscribers,5,ok,\n"
    for i in range(hud.KEEP + 3):
        text = hud.merge(text, {"btc_price": i}, f"t{i}")
    lines = text.splitlines()
    prices = [line for line in lines if ",btc_price," in line]
    assert "youtube,subscribers,5" in lines[1] and len(prices) == hud.KEEP and prices[0].startswith("t3,")


def test_hud_backtest_summary():
    curve = [["2026-01-05T00:00:00Z", 100], ["2026-01-31T00:00:00Z", 104], ["2026-01-31T12:00:00Z", 110], ["2026-02-02T00:00:00Z", 99]]
    trades = [["long", "2026-01-05T09:00:00Z", "2026-01-06T00:00:00Z", 1, 2, 10.0, "x"], ["short", "2026-01-05T23:00:00Z", "2026-02-01T00:00:00Z", 1, 2, -11.0, "y"]]
    raw = dict.fromkeys(("totalReturn", "benchmarkTotalReturn", "maxDrawdown", "totalTrades", "winRate", "profitLossRatio", "sharpeRatio"), 1)
    r = hud.summarize({**raw, "curve": curve, "hold": curve[:1], "trades": trades})
    assert r["curve"] == [["2026-01-05", 100, 100], ["2026-01-31", 110, None], ["2026-02-02", 99, None]]
    assert r["months"] == [["2026-01", 10.0], ["2026-02", -10.0]]
    assert r["weekdays"][0] == {"label": "周一", "pnl": -1.0, "trades": 2, "wins": 1}
    assert [s["pnl"] for s in r["sessions"]] == [0.0, 10.0, -11.0] and r["last_trades"][0]["side"] == "short"


def test_hud_needs_a_real_vault(tmp_path, monkeypatch):
    monkeypatch.setattr(hud, "VAULT", tmp_path)
    with pytest.raises(RuntimeError):
        hud.metrics_dir()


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
        migrations = [(Path(__file__).parents[1] / f"migrations/{name}.sql").read_text() for name in ("20261217_multi_agent", "20261223_agent_notices")]
        with common.cursor() as cur:
            cur.execute("CREATE TABLE qd_users (id INTEGER PRIMARY KEY, notification_settings TEXT)")
            # Just the columns that the signals, the entry watch, the notices and the weekly note read from the trading tables.
            cur.execute("""CREATE TABLE qd_strategies_trading (id INTEGER PRIMARY KEY, user_id INTEGER, strategy_name TEXT, status TEXT,
                           execution_mode TEXT, created_at TIMESTAMP DEFAULT NOW(), timeframe TEXT DEFAULT '15m', market_type TEXT DEFAULT 'swap',
                           initial_capital NUMERIC DEFAULT 1000, source_version_id INTEGER DEFAULT 1, trading_config JSONB DEFAULT '{}')""")
            cur.execute("CREATE TABLE qd_script_source_versions (id INTEGER PRIMARY KEY, code TEXT)")
            cur.execute("INSERT INTO qd_script_source_versions VALUES (1, 'code') RETURNING id")
            cur.execute("CREATE TABLE qd_strategy_virtual_accounts (strategy_id INTEGER PRIMARY KEY, initial_cash NUMERIC, cash_balance NUMERIC)")
            cur.execute("""CREATE TABLE qd_strategy_virtual_positions (id SERIAL PRIMARY KEY, strategy_id INTEGER, side TEXT, size NUMERIC,
                           entry_price NUMERIC, unrealized_pnl NUMERIC)""")
            cur.execute("CREATE TABLE strategy_runtime_state (id SERIAL PRIMARY KEY, strategy_run_id INTEGER, strategy_id INTEGER, state_key TEXT, state_json JSONB)")
            cur.execute("CREATE TABLE qd_strategy_logs (id SERIAL PRIMARY KEY, strategy_id INTEGER, level TEXT, message TEXT, timestamp TIMESTAMP DEFAULT NOW())")
            cur.execute("CREATE TABLE pending_orders (id SERIAL PRIMARY KEY, dispatch_note TEXT)")
            cur.execute("""CREATE TABLE qd_strategy_virtual_trades (id SERIAL PRIMARY KEY, user_id INTEGER, strategy_id INTEGER, symbol TEXT,
                           type TEXT, side TEXT, price NUMERIC, amount NUMERIC, profit NUMERIC DEFAULT 0, close_reason TEXT DEFAULT '',
                           pending_order_id INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT NOW())""")
            cur.execute("""CREATE TABLE qd_strategy_notifications (id SERIAL PRIMARY KEY, user_id INTEGER, strategy_id INTEGER, symbol TEXT,
                           signal_type TEXT, channels TEXT, title TEXT, message TEXT, payload_json TEXT, created_at TIMESTAMP)""")
            cur.execute("INSERT INTO qd_users VALUES (1), (2) RETURNING id")
            for migration in migrations * 2:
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

    def test_hud_mirror_is_per_user_and_passes_decisions(self):
        import tempfile

        vault = Path(tempfile.mkdtemp())
        (vault / "system" / "metrics").mkdir(parents=True)
        self.addCleanup(lambda: __import__("shutil").rmtree(vault))
        waiting, foreign = self.add_idea(stage="waiting"), self.add_idea(uid=2, stage="waiting")
        for idea in (waiting, foreign):
            (vault / "system" / "metrics" / f"strategy-lab-decision-{idea}.json").write_text(f'{{"id": {idea}, "decision": "reject"}}')
        with patch.object(hud, "VAULT", vault):
            hud.mirror(1)
        assert self.stage(waiting) == "rejected" and self.stage(foreign) == "waiting", "a decision only reaches the owner's ideas"
        assert not list((vault / "system" / "metrics").glob("strategy-lab-decision-*"))
        lab_view = hud.json.loads((vault / "system" / "metrics" / "strategy-lab.json").read_text())
        assert lab_view["funnel"]["ideas"] == 1 and lab_view["sources"] == {"own": 1}, "counts are per user"
        assert hud.json.loads((vault / "system" / "metrics" / "trade-signals.json").read_text())["pending"] == []
        assert list((vault / "QuantDinger" / "周报").glob("*.md")), "last week's note"

    def test_signals_wait_for_their_owner_and_follow_the_strategy_out(self):
        fill = lambda sid, uid, kind, side, price: common.insert(
            "INSERT INTO qd_strategy_virtual_trades (user_id, strategy_id, symbol, type, side, price, amount) VALUES (%s, %s, 'BTC/USDT', %s, %s, %s, 0.5)",
            uid, sid, kind, side, price)
        common.run("INSERT INTO qd_strategies_trading (id, user_id, strategy_name, status, execution_mode) VALUES (7, 1, 'S7', 'running', 'signal'), (8, 2, 'S8', 'running', 'signal')")
        fill(7, 1, "open_short", "short", 100)
        fill(8, 2, "open_long", "long", 100)
        common.run("INSERT INTO qd_strategy_virtual_trades (user_id, strategy_id, symbol, type, side, price, amount, created_at) VALUES (1, 7, 'BTC/USDT', 'open_long', 'long', 1, 1, NOW() - INTERVAL '2 hours')")
        with patch.object(signals, "claude_ready", lambda: False):
            assert signals.tick(1) == "new 1", "only fresh fills of the user's own strategies"
            assert signals.tick(1) == "new 0"
        pending = signals.view(1)["pending"]
        assert [(p["strategy_id"], p["side"], p["analysis"]["verdict"]) for p in pending] == [(7, "short", "unknown")]
        assert common.rows("SELECT COUNT(*) AS n FROM qd_strategy_notifications WHERE user_id = 1")[0]["n"] == 1
        sid = pending[0]["id"]
        assert signals.decide(2, sid, True, price=100.0) is None, "another user cannot decide it"
        assert signals.decide(1, sid, True, price=100.0) == "approved"
        assert signals.decide(1, sid, False) is None, "decided once"
        fill(7, 1, "close_short", "short", 90)
        signals.tick(1)
        closed = signals.view(1)["recent"][0]
        assert closed["status"] == "closed" and abs(closed["pnl"] - 0.5 * (10 - 190 * signals.COST)) < 1e-9
        fill(7, 1, "open_long", "long", 95)
        with patch.object(signals, "claude_ready", lambda: False):
            signals.tick(1)
        common.run("UPDATE qd_agent_signals SET expires_at = 0 WHERE status = 'pending'")
        signals.tick(1)
        assert signals.view(1)["book"]["expired"] == 1 and not signals.view(1)["pending"]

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
            assert lab.tick(1) == "idle", "only a usage limit is retried"
            common.run("DELETE FROM qd_strategy_lab_batches")
            with patch.object(lab, "claude", return_value=({"ideas": [IDEA] * 6}, 0.5)):
                assert lab.tick(1) == "proposed"
        assert lab.funnel(1)["ideas"] == 6

    def test_a_usage_limit_is_waited_out_and_only_the_final_failure_is_told(self):
        clock = [datetime(2026, 12, 22, 2)]

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock[0]

        def at(hour, minute=0):
            clock[0] = datetime(2026, 12, 22, hour, minute)

        told = lambda: [n["title"] for n in self.told("lab")]
        # Any zone works: the reset is given in the zone this test runs in.
        zone = os.environ.get("TZ") or "UTC"
        limit = RuntimeError(f"Claude gave no usable answer: You've hit your 5-hour limit · resets 4am ({zone})")
        with patch.dict(os.environ, {"TZ": zone}), patch.object(lab, "datetime", Clock), patch.object(lab.time, "time", lambda: clock[0].timestamp()), \
                patch.object(lab, "claude_ready", lambda: True), patch.object(lab, "research", lambda: []):
            time.tzset()
            with patch.object(lab, "claude", side_effect=limit) as claude:
                assert lab.tick(1) == "waiting"
                batch = common.rows("SELECT * FROM qd_strategy_lab_batches")[0]
                assert datetime.fromtimestamp(batch["retry_at"]) == datetime(2026, 12, 22, 4, 2)
                at(3)
                assert lab.tick(1) == "idle" and claude.call_count == 1, "it waits for the reset"
                notices.tick(1)
                assert not told(), "a failure that will be retried is not told"
            at(4, 2)
            with patch.object(lab, "claude", return_value=({"ideas": [IDEA]}, 0.5)):
                assert lab.tick(1) == "proposed"
            assert len(common.rows("SELECT id FROM qd_strategy_lab_batches")) == 1, "the retry reuses the night's batch"

            common.run("DELETE FROM qd_strategy_lab_batches")
            at(5, 50)
            unknown = RuntimeError("usage limit reached")
            with patch.object(lab, "claude", side_effect=unknown), self.assertRaises(RuntimeError):
                lab.tick(1)  # the next try would be after 06:00
            for _ in range(2):
                notices.tick(1)
            assert told() == ["策略实验室 12-22 没有跑成"]

            common.run("DELETE FROM qd_strategy_lab_batches")
            at(2)
            with patch.object(lab, "claude", side_effect=unknown) as claude:
                for _ in range(lab.MAX_TRIES - 1):
                    assert lab.tick(1) == "waiting"
                    clock[0] = datetime.fromtimestamp(clock[0].timestamp() + lab.RETRY_AFTER)
                with self.assertRaises(RuntimeError):
                    lab.tick(1)
                assert lab.tick(1) == "idle" and claude.call_count == lab.MAX_TRIES, "bounded"

            common.run("UPDATE qd_strategy_lab_batches SET retry_at = 1")
            at(6)
            assert lab.tick(1) == "idle" and common.rows("SELECT retry_at FROM qd_strategy_lab_batches")[0]["retry_at"] is None, "a missed retry is final"

    def test_a_notice_goes_out_once_and_keeps_what_each_channel_said(self):
        from app.services.signal_notifier import SignalNotifier

        common.run("UPDATE qd_users SET notification_settings = %s WHERE id = 1",
                   '{"default_channels": ["browser", "telegram"], "telegram_chat_id": "-42", "telegram_bot_token": "secret"}')
        with patch.object(SignalNotifier, "_notify_telegram", return_value=(False, "http_403:-42")) as telegram:
            assert notices.tell(1, "x:1", "lab", "t", "body") and not notices.tell(1, "x:1", "lab", "t", "body")
            assert telegram.call_count == 1 and telegram.call_args.kwargs["text"] == "t\nbody"
            notices.tell(1, "x:2", "close", "t", "body", sent=("telegram",))
            assert telegram.call_count == 1, "a channel that already carried the event is left alone"
        shown = notices.view(1)
        assert shown["channels"] == ["browser", "telegram"]
        assert shown["recent"][1]["results"] == {"browser": {"ok": True}, "telegram": {"ok": False, "error": "机器人被移出聊天或被屏蔽"}}
        assert "secret" not in str(shown) and "-42" not in str(shown)
        assert notices.tell(2, "x:1", "lab", "t", "body") and notices.view(2)["channels"] == ["browser"], "each user has an own list"

    def add_strategy(self, sid=7, uid=1, name="S7 (paper)", **fields):
        common.run("INSERT INTO qd_strategies_trading (id, user_id, strategy_name, status, execution_mode) VALUES (%s, %s, %s, 'running', 'signal')", sid, uid, name)

    def told(self, kind):
        return [n for n in notices.view(1)["recent"] if n["kind"] == kind]

    def sweep(self, check, now=None):
        check(1, now or int(time.time()))

    def test_the_watch_runs_once_per_candle_and_shows_reasons(self):
        self.add_strategy()
        good = {"bar": int(time.time()) // 900 * 900, "price": 100.0, "direction": "short", "reason": "", "reversal": 2, "conditions": {}, "triggers": []}
        with patch.object(watch, "study", return_value=good) as study:
            assert watch.tick(1) == "studied 1" and watch.tick(1) == "studied 0"
            common.run("INSERT INTO qd_strategy_virtual_positions (strategy_id, side, size, entry_price, unrealized_pnl) VALUES (7, 'short', 0.5, 100, 2)")
            common.run("""INSERT INTO strategy_runtime_state (strategy_run_id, strategy_id, state_key, state_json)
                          VALUES (1, 7, 'strategy_v2_session', '{"protection": {"specs": {"x": {"stop_loss_price": 0, "stop_loss_pct": 0.1}}}}')""")
            assert watch.tick(1) == "studied 1" and study.call_count == 2, "a new position is looked at again"
        shown = watch.view(1)[0]
        assert abs(shown["position"]["stop"] - 110) < 1e-9 and shown["pnl"] == 2 and watch.view(2) == []
        common.run("UPDATE qd_agent_watch SET key = ''")
        with patch.object(watch, "study", side_effect=RuntimeError("no route")) as study:
            watch.tick(1)
            watch.tick(1)
            assert study.call_count == 2, "a failure is tried again"
        shown = watch.view(1)[0]
        assert "RuntimeError" in shown["reason"] and "price" not in shown, "no old or invented numbers beside a reason"

    def test_a_trend_change_is_told_once_and_not_while_it_flickers(self):
        self.add_strategy()
        turn = lambda direction, bar: common.run("""INSERT INTO qd_agent_watch (strategy_id, user_id, key, data, updated_at) VALUES (7, 1, '', %s, 1)
            ON CONFLICT (strategy_id) DO UPDATE SET data = EXCLUDED.data""", lab.json.dumps({"direction": direction, "bar": bar, "price": 100.0}))
        now = int(time.time())
        turn("short", 1)
        self.sweep(notices.tell_trend, now)
        assert not self.told("trend"), "the first reading is only remembered"
        turn("long", 2)
        self.sweep(notices.tell_trend, now)
        self.sweep(notices.tell_trend, now)
        turn("short", 3)
        self.sweep(notices.tell_trend, now + 60)
        turn("long", 4)
        self.sweep(notices.tell_trend, now + 120)
        assert [n["title"] for n in self.told("trend")] == ["S7：趋势转为多头"]
        turn("short", 5)
        self.sweep(notices.tell_trend, now + notices.TREND_QUIET)
        assert len(self.told("trend")) == 2 and self.told("trend")[0]["speech"] == "S7：趋势转为空头"

    def test_an_exit_is_told_once_on_the_channels_the_strategy_missed(self):
        from app.services.signal_notifier import SignalNotifier

        self.add_strategy()
        common.run("UPDATE qd_users SET notification_settings = %s WHERE id = 1", '{"default_channels": ["telegram"], "telegram_chat_id": "1", "telegram_bot_token": "x"}')
        order = common.insert("INSERT INTO pending_orders (dispatch_note) VALUES ('')")
        common.run("""INSERT INTO qd_strategy_virtual_trades (user_id, strategy_id, symbol, type, side, price, amount, profit, close_reason, pending_order_id)
                      VALUES (1, 7, 'BTC/USDT', 'close_short', 'short', 110, 1, -10, 'stop_loss', %s)""", order)
        with patch.object(SignalNotifier, "_notify_telegram", return_value=(True, "")) as telegram:
            self.sweep(notices.tell_closes)
            assert not self.told("close"), "the trading worker is still sending"
            common.run("UPDATE pending_orders SET dispatch_note = 'virtual_filled=1;notified_ok=browser;fail=telegram'")
            for _ in range(2):
                self.sweep(notices.tell_closes)
            assert telegram.call_count == 1, "telegram failed for the strategy, so it is sent here"
        exit_ = self.told("close")[0]
        assert exit_["title"] == "S7：止损平仓（空单）" and "-10.00" in exit_["text"] and exit_["results"]["browser"]["by"] == "strategy"
        assert common.rows("SELECT COUNT(*) AS n FROM qd_strategy_notifications")[0]["n"] == 0

    def test_errors_and_outages_do_not_flood(self):
        self.add_strategy()
        common.run("INSERT INTO qd_agent_watch (strategy_id, user_id, key, data, updated_at) VALUES (7, 1, '', '{}', 1)")
        log = lambda level, message, ago=0: common.run(
            "INSERT INTO qd_strategy_logs (strategy_id, level, message, timestamp) VALUES (7, %s, %s, NOW() - %s * INTERVAL '1 second')", level, message, ago)
        log("error", "timeout after 10 seconds")
        log("error", "timeout after 12 seconds")
        log("error", "strategyRuntime.stopTimeout")
        for _ in range(2):
            self.sweep(notices.tell_errors)
        assert [n["text"] for n in self.told("error")] == ["停止超时", "timeout after 10 seconds"]

        now, stale = int(time.time()), "Live price is stale; new entries and runtime exits are paused until recovery"
        log("warning", stale, ago=400)
        self.sweep(notices.tell_outage, now)
        assert not self.told("outage"), "after a gap in our own checks the next one decides"
        for later in (60, 120):
            self.sweep(notices.tell_outage, now + later)
        assert len(self.told("outage")) == 1 and "S7：" in self.told("outage")[0]["text"]
        log("info", "Live price feed recovered")
        for later in (180, 240):
            self.sweep(notices.tell_outage, now + later)
        assert len(self.told("recovered")) == 1
        log("warning", stale, ago=20)
        self.sweep(notices.tell_outage, now + 300)
        assert len(self.told("outage")) == 1, "a short gap is not an outage"
        common.run("INSERT INTO strategy_runtime_state (strategy_run_id, strategy_id, state_key, state_json) VALUES (1, 7, 'health', %s)",
                   lab.json.dumps({"last_heartbeat_at": now - 600}))
        self.sweep(notices.tell_outage, now + 360)
        assert "没有响应" in self.told("outage")[0]["text"]

    def test_the_desk_speaks_up_only_for_a_new_rating_or_a_trade(self):
        now = int(time.time())
        done = lambda rating, side=None: common.insert("""INSERT INTO qd_agent_desk_rounds (user_id, bar, started_at, finished_at, status, price, rating, weight, side)
            VALUES (1, 0, 0, %s, 'done', 100, %s, 0.2, %s)""", now, rating, side)
        for rating, side in (("Hold", None), ("Hold", None), ("Buy", "buy"), ("Buy", None), ("Buy", "buy")):
            done(rating, side)
            for _ in range(2):
                self.sweep(notices.tell_desk)
        assert [n["title"] for n in self.told("desk")] == ["交易台：评级 Buy，模拟买入", "交易台：评级 Hold → Buy，模拟买入"]
        common.run("INSERT INTO qd_agent_desk_trades (user_id, ts, side, price, btc, fee, reason) VALUES (1, %s, 'sell', 95, 0.1, 0, 'stop loss')", now)
        self.sweep(notices.tell_desk)
        assert self.told("desk")[0]["title"] == "交易台：止损，模拟卖出"

    def test_major_news_and_extremes_are_told_once_and_capped(self):
        from app.services.signal_notifier import SignalNotifier

        common.run("UPDATE qd_users SET notification_settings = %s WHERE id = 1",
                   '{"default_channels": ["telegram"], "telegram_chat_id": "-42", "telegram_bot_token": "secret"}')
        noon = int(datetime(2026, 12, 23, 12, tzinfo=notices.BEIJING).timestamp())

        def round_with(*titles, at):
            said = {"news": {"headline": "h", "report": "r", "failed_feeds": ["CoinDesk"],
                             "events": [{"title": t, "source": "A", "hours_ago": 2.0, "why": f"因为{t}"} for t in titles]}}
            common.run("INSERT INTO qd_agent_desk_rounds (user_id, bar, started_at, said) VALUES (1, 0, %s, %s)", at, lab.json.dumps(said))

        clock = [noon]
        extreme = [("funding:long", 7, "资金费率过高", "x")]
        with patch.object(notices.time, "time", lambda: clock[0]), patch.object(market, "warnings", lambda now: extreme), \
                patch.object(SignalNotifier, "_notify_telegram", return_value=(True, "")) as telegram:
            round_with("Fed cuts - CNBC", at=noon - 60)
            self.sweep(notices.tell_major, noon)
            round_with("Fed cuts!", at=noon - 30)
            self.sweep(notices.tell_major, noon + 60)
            assert telegram.call_count == 2, "the news and the extreme, once each"
            assert self.told("news")[0]["title"] == "重大消息：因为Fed cuts - CNBC" and "不会触发交易" in self.told("news")[0]["text"]
            assert desk.told_news(1, noon) == ["Fed cuts - CNBC（A，2 小时前）"] and desk.told_news(2, noon) == []
            round_with("a", "b", "c", "d", at=noon)
            self.sweep(notices.tell_major, noon + 120)
            assert len(self.told("news")) == 4 and telegram.call_count == notices.MAJOR_PER_DAY, "the daily limit"
            clock[0] = noon + 8 * notices.DAY
            self.sweep(notices.tell_major, clock[0])
            assert len(self.told("market")) == 2 and len(self.told("news")) == 4, "a new extreme a week later; old rounds are history"
        assert market.view(1, noon)["feeds"]["failed"] == ["CoinDesk"] and market.view(2, noon)["feeds"] is None
        assert not common.rows("SELECT 1 AS x FROM qd_agent_desk_trades") and not common.rows("SELECT 1 AS x FROM qd_agent_signals"), "a warning trades nothing"

    def test_the_morning_report_goes_out_daily_even_when_nothing_happened(self):
        eight = int(datetime(2026, 12, 23, 8, tzinfo=notices.BEIJING).timestamp())
        self.sweep(notices.tell_daily, eight - 60)
        assert not self.told("daily")
        for later in (0, 60, 3600):
            self.sweep(notices.tell_daily, eight + later)
        assert len(self.told("daily")) == 1 and "0 个模拟策略" in self.told("daily")[0]["text"] and "昨晚没有运行" in self.told("daily")[0]["text"]
        self.add_strategy()
        wait = {"bar": 1, "price": 100.0, "direction": "short", "reason": "", "note": "", "reversal": 2, "triggers": [], "conditions": {
            "long": [{"text": "快均线高于慢均线", "ok": False, "now": "差 1%"}], "short": [{"text": "x", "ok": False, "now": ""}, {"text": "y", "ok": False, "now": ""}]}}
        common.run("INSERT INTO qd_agent_watch (strategy_id, user_id, key, data, updated_at) VALUES (7, 1, '', %s, 1)", lab.json.dumps(wait))
        common.run("INSERT INTO qd_strategy_lab_batches (user_id, night, started_at, finished_at, status, error) VALUES (1, '2026-12-24', 1, 1, 'error', 'usage limit')")
        self.sweep(notices.tell_daily, eight + notices.DAY)
        text = self.told("daily")[0]["text"]
        assert "S7：空仓" in text and "做多还差：快均线高于慢均线（差 1%）" in text and "昨晚失败：Claude 订阅额度用完" in text

    def test_one_broken_check_does_not_silence_the_others(self):
        with patch.object(notices, "SWEEPS", (lambda uid, now: 1 / 0, notices.tell_lab)), patch.object(notices.lab, "explain", lambda b: "x"):
            common.run("INSERT INTO qd_strategy_lab_batches (user_id, night, started_at, finished_at, status) VALUES (1, '2026-12-24', 1, %s, 'error')", int(time.time()))
            assert notices.tick(1).startswith("failed") and self.told("lab")
