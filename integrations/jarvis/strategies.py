#!/usr/bin/env python3
"""Backtest the running simulated strategies once a day for the HUD's trade page. Read-only towards QuantDinger.

Usage: strategies.py <vault> | --self-test

The platform's own engine runs inside the backtest worker and nothing is saved there. Safe to start every few minutes:
finished results are reused until the day, the code or the parameters change, and a second copy exits at once.
"""
import fcntl
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from agents import USER_ID, write

SQL = f"""
select coalesce(json_agg(json_build_object(
  'id', s.id, 'name', s.strategy_name, 'timeframe', s.timeframe, 'market', s.market_type, 'version', s.source_version_id,
  'params', coalesce(s.trading_config->'params', '{{}}'::jsonb), 'capital', s.initial_capital::float, 'leverage', s.leverage,
  'paper', json_build_object(
    'since', to_char(s.created_at, 'YYYY-MM-DD'),
    'pnl', coalesce(a.cash_balance - a.initial_cash, 0)::float + coalesce((select sum(unrealized_pnl) from qd_strategy_virtual_positions where strategy_id = s.id), 0)::float,
    'fills', (select count(*) from qd_strategy_virtual_trades where strategy_id = s.id))) order by s.id), '[]')
from qd_strategies_trading s left join qd_strategy_virtual_accounts a on a.strategy_id = s.id
where s.user_id = {USER_ID} and s.status = 'running' and s.execution_mode = 'signal' and s.source_version_id is not null
"""

# Runs in the worker container; gets one strategy as JSON in argv.
ENGINE = r"""
import json, sys
from datetime import datetime, timedelta
from app.services.backtest_limits import backtest_range_policy_metadata
from app.services.strategy_v2 import StrategyV2BacktestService, inspect_strategy_v2
from app.utils.db import get_db_connection
s = json.loads(sys.argv[1])
with get_db_connection() as db:
    cur = db.cursor()
    cur.execute("SELECT code FROM qd_script_source_versions WHERE id = %s", (s["version"],))
    code = cur.fetchone()["code"]
    cur.close()
warmup = inspect_strategy_v2(code).manifest.warmup_bars
days = backtest_range_policy_metadata(markets=["Crypto"], timeframe=s["timeframe"], warmup_bars=warmup)["maxSelectedDays"] - 2
end = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
_, r = StrategyV2BacktestService().run(user_id=s["user"], code=code, start_date=end - timedelta(days=days), end_date=end, initial_capital=s["capital"],
    leverage_enabled=s["leverage"] > 1, leverage=float(s["leverage"]), commission=0.001, slippage=0.0005, params=s["params"], persist=False)
keep = ("totalReturn", "maxDrawdown", "totalTrades", "winRate", "profitLossRatio", "sharpeRatio", "benchmarkTotalReturn")
print("RESULT " + json.dumps({**{k: r.get(k) for k in keep},
    "curve": [[p["time"], p["value"]] for p in r["equityCurve"]], "hold": [[p["time"], p["value"]] for p in r.get("benchmarkCurve") or []],
    "trades": [[t["side"], t["entry_time"], t["exit_time"], t["entry_price"], t["exit_price"], t["profit"], t["close_reason"]] for t in r["closedTrades"]]}))
"""

WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
SESSIONS = ((0, 8, "亚洲 00–08"), (8, 14, "欧洲 08–14"), (14, 24, "美洲 14–24"))  # UTC hours


def docker(container, args, stdin=None, timeout=60):
    done = subprocess.run(["docker", "exec", "-i", *container, *args], input=stdin, capture_output=True, text=True, timeout=timeout)
    if done.returncode:
        raise RuntimeError((done.stderr.strip().splitlines() or ["no output"])[-1][:300])
    return done.stdout


def summarize(raw):
    """Engine output to what the page draws: daily closes, monthly returns, and profit by weekday and session of entry."""
    day_end = lambda points: {time[:10]: value for time, value in points}
    curve, hold = day_end(raw["curve"]), day_end(raw["hold"])
    months, before = [], next(iter(raw["curve"]))[1]
    month_end = {day[:7]: value for day, value in curve.items()}
    for month, value in month_end.items():
        months.append([month, round((value / before - 1) * 100, 1) if before > 0 else 0.0])
        before = value

    def group(labels, pick):
        out = [{"label": label, "pnl": 0.0, "trades": 0, "wins": 0} for label in labels]
        for trade in raw["trades"]:
            slot = out[pick(datetime.fromisoformat(trade[1].replace("Z", "+00:00")))]
            slot["pnl"] = round(slot["pnl"] + trade[5], 2)
            slot["trades"] += 1
            slot["wins"] += trade[5] > 0
        return out

    return {"return": raw["totalReturn"], "hold_return": raw["benchmarkTotalReturn"], "drawdown": raw["maxDrawdown"], "trades": raw["totalTrades"],
            "win_rate": raw["winRate"], "payoff": raw["profitLossRatio"], "sharpe": raw["sharpeRatio"],
            "curve": [[day, round(value, 2), round(hold[day], 2) if day in hold else None] for day, value in curve.items()], "months": months,
            "weekdays": group(WEEKDAYS, lambda t: t.weekday()),
            "sessions": group([s[2] for s in SESSIONS], lambda t: next(i for i, s in enumerate(SESSIONS) if s[0] <= t.hour < s[1])),
            "last_trades": [{"side": t[0], "entry": t[1], "exit": t[2], "entry_price": t[3], "exit_price": t[4], "pnl": round(t[5], 2), "reason": t[6]}
                            for t in raw["trades"][:-13:-1]]}


def backtest(strategy):
    out = docker(["-e", "PYTHONPATH=/app", "-w", "/app", "quantdinger-celery-backtest-worker"],
                 ["python", "-", json.dumps({**strategy, "user": USER_ID})], ENGINE, 1200)
    return summarize(json.loads(next(line for line in out.splitlines() if line.startswith("RESULT "))[7:]))


def main(vault):
    path = Path(vault) / "system" / "metrics" / "strategy-results.json"
    lock = open(Path(__file__).parent / ".cache" / "strategies.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    psql = 'psql -X -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
    strategies = json.loads(docker(["quantdinger-db"], ["sh", "-c", psql], SQL))
    old = {s["id"]: s for s in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else {}
    save = lambda: write(path, json.dumps(strategies, ensure_ascii=False))
    now = datetime.now(timezone.utc)
    for s in strategies:
        s["key"] = f"{now:%Y-%m-%d} {s['version']} {json.dumps(s['params'], sort_keys=True)} {s['capital']} {s['leverage']}"
        last = old.get(s["id"], {})
        s["result"], s["error"], s["tried"] = last.get("result"), last.get("error"), last.get("tried")
        # An hour between attempts, so a strategy that cannot be tested does not keep the worker busy.
        s["due"] = last.get("key") != s["key"] or bool(s["error"]) and s["tried"] != f"{now:%d %H}"
    todo = [s for s in strategies if s.pop("due")]
    for s in todo:
        s["key"], key = "", s["key"]  # stays unfinished if this run is interrupted
        save()
        try:
            s["result"], s["error"] = backtest(s), None
        except (RuntimeError, subprocess.TimeoutExpired, StopIteration) as error:
            s["error"] = f"{type(error).__name__}: {error}"[:300]
        s["key"], s["tried"] = key, f"{now:%d %H}"
        print(f"{now:%Y-%m-%d} backtest #{s['id']}: {s['error'] or 'ok'}", flush=True)
    save()


def self_test():
    curve = [["2026-01-05T00:00:00Z", 100], ["2026-01-31T00:00:00Z", 104], ["2026-01-31T12:00:00Z", 110], ["2026-02-02T00:00:00Z", 99]]
    trades = [["long", "2026-01-05T09:00:00Z", "2026-01-06T00:00:00Z", 1, 2, 10.0, "x"], ["short", "2026-01-05T23:00:00Z", "2026-02-01T00:00:00Z", 1, 2, -11.0, "y"]]
    raw = dict.fromkeys(("totalReturn", "benchmarkTotalReturn", "maxDrawdown", "totalTrades", "winRate", "profitLossRatio", "sharpeRatio"), 1)
    r = summarize({**raw, "curve": curve, "hold": curve[:1], "trades": trades})
    assert r["curve"] == [["2026-01-05", 100, 100], ["2026-01-31", 110, None], ["2026-02-02", 99, None]]
    assert r["months"] == [["2026-01", 10.0], ["2026-02", -10.0]]
    assert r["weekdays"][0] == {"label": "周一", "pnl": -1.0, "trades": 2, "wins": 1}
    assert [s["pnl"] for s in r["sessions"]] == [0.0, 10.0, -11.0] and r["last_trades"][0]["side"] == "short"
    print("strategies.py self-test OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
    elif len(sys.argv) == 2:
        main(sys.argv[1])
    else:
        sys.exit(__doc__)
