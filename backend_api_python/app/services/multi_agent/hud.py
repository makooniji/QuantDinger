"""Feed for the Jarvis HUD (integrations/jarvis): mirrors QuantDinger into an Obsidian vault mounted at JARVIS_VAULT_MOUNT.

Writes only into the vault, except decisions made on the HUD, which go through the strategy lab's own checks and can only
start simulation. Runs in the agents worker; see the README next to this file.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from celery.exceptions import SoftTimeLimitExceeded

from app.services.multi_agent import lab, market, notices, signals, watch
from app.services.multi_agent.common import rows, single
from app.utils.logger import get_logger

logger = get_logger(__name__)

VAULT = Path(os.getenv("JARVIS_VAULT_MOUNT", "/vault"))
METRICS_EVERY = 300  # seconds between metrics.csv points


def enabled() -> bool:
    return bool(os.getenv("JARVIS_VAULT", "").strip())


def metrics_dir() -> Path:
    path = VAULT / "system" / "metrics"
    if not path.is_dir():
        raise RuntimeError(f"{path} is missing: JARVIS_VAULT must point at an Agentic OS vault")
    return path

# In speaking order, which is also the order on the HUD.
TITLES = {"technical": "技术分析师", "news": "消息分析师", "bull": "多头", "bear": "空头",
          "bull_rebuttal": "多头反驳", "bear_rebuttal": "空头反驳", "risk": "风控", "manager": "组合经理"}
VERDICTS = {"new": "测试中", "broken": "代码无法运行", "tested": "初筛未过", "screened": "终审中", "final_failed": "终审未过",
            "waiting": "通过，等你决定", "paper": "模拟盘运行", "rejected": "你已否决", "launch_failed": "模拟启动失败"}
PERIODS = ("2021–2022", "2023–2024")

DESK_SQL = """
select json_build_object(
  'account', (select row_to_json(a) from qd_agent_desk_accounts a where user_id = %(uid)s),
  'mark', (select row_to_json(m) from (select ts, price, equity from qd_agent_desk_marks where user_id = %(uid)s order by ts desc, id desc limit 1) m),
  'rounds', (select coalesce(json_agg(r order by id desc), '[]') from (select * from qd_agent_desk_rounds where user_id = %(uid)s order by id desc limit 6) r),
  'batches', (select coalesce(json_agg(b order by id desc), '[]') from (select * from qd_strategy_lab_batches where user_id = %(uid)s order by id desc limit 3) b),
  'counts', (select coalesce(json_object_agg(stage, n), '{}') from (select stage, count(*) n from qd_strategy_lab_ideas where user_id = %(uid)s group by 1) c),
  'ideas', (select coalesce(json_agg(i order by id), '[]') from qd_strategy_lab_ideas i where user_id = %(uid)s and (stage in ('waiting', 'launch_failed')
            or batch_id in (select id from qd_strategy_lab_batches where user_id = %(uid)s order by id desc limit 3))),
  'sources', (select coalesce(json_object_agg(kind, n), '{}') from (select case when idea->>'source' ilike 'arxiv%%' then 'arxiv'
            when idea->>'source' ilike 'github%%' then 'github' else 'own' end kind, count(*) n from qd_strategy_lab_ideas where user_id = %(uid)s group by 1) k),
  'tested', (select count(eras) from qd_strategy_lab_ideas where user_id = %(uid)s)) as data
"""


def query(sql, uid):
    """One JSON value. Every %(uid)s in the SQL is the user id."""
    from app.services.multi_agent.common import cursor

    with cursor() as cur:
        cur.execute(sql.replace("%(uid)s", "%s"), (uid,) * sql.count("%(uid)s"))
        value = cur.fetchone()["data"]
    return json.loads(value) if isinstance(value, str) else value


def write(path, text):
    """Replace atomically, and only on change: the HUD and Obsidian may read at any moment."""
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.tmp")
    part.write_text(text, encoding="utf-8")
    os.replace(part, path)


def desk_view(data):
    account, mark, last = data["account"], data["mark"], (data["rounds"] or [{}])[0]
    said, active = last.get("said") or {}, last.get("active") or []
    equity = mark["equity"] if mark else account["cash"]
    return {"status": last.get("status", ""), "started": last.get("started_at") or 0, "finished": last.get("finished_at") or 0,
            "updated": account["worker_seen_at"], "rating": last.get("rating") or "", "price": last.get("price") or (mark or {}).get("price") or 0,
            "equity": round(equity, 2), "weight": round(account["btc"] * mark["price"] / equity, 4) if mark else 0, "halted": account["halted"],
            "agents": [{"role": role, "title": title, "state": "done" if role in said else "thinking" if role in active else "waiting",
                        **said.get(role, {})} for role, title in TITLES.items()]}


def describe(row):
    """One idea as Markdown."""
    idea, final = row["idea"], row["final"]
    line = lambda label, r: (f"| {label} | {r['return']:+.1f}% | {r['hold_return']:+.1f}% | {r['sharpe']:.2f} | {r['hold_sharpe']:.2f} "
                             f"| {r['drawdown']:.1f}% | {r['trades']} | {r['win_rate']:.0f}% |")
    tests = [line(label, r) for label, r in zip(PERIODS, row["eras"] or [])] + ([line("终审", final)] if final else [])
    table = ("\n\n| 时段 | 收益 | 持有 BTC | 夏普 | 持有夏普 | 最大回撤 | 交易 | 胜率 |\n|---|---|---|---|---|---|---|---|\n" + "\n".join(tests)) if tests else ""
    return (f"## #{row['id']} {idea['name']}\n\n**{VERDICTS[row['stage']]}**" + (f"：{row['reason']}" if row["reason"] else "")
            + f"\n\n{idea['hypothesis']}\n\n周期 {idea['timeframe']}，止损 {idea['stop_loss_pct']:.0%}，来源：{idea['source']}" + table
            + f"\n\n```python\nP = { {p['name']: p['value'] for p in idea['params']} }\n\n{idea['code'].strip()}\n```")


def funnel(data):
    count = lambda *stages: sum(data["counts"].get(stage, 0) for stage in stages)
    passed = ("waiting", "paper", "rejected", "launch_failed")
    return {"ideas": sum(data["counts"].values()), "tested": data["tested"], "screened": count("screened", "final_failed", *passed),
            "passed": count(*passed), "paper": count("paper")}


def lab_view(data):
    last = (data["batches"] or [{}])[0]
    latest = [row for row in data["ideas"] if row["batch_id"] == last.get("id")]
    testing = next((row for row in latest if row["stage"] in ("new", "screened")), None)
    waiting = [row for row in data["ideas"] if row["stage"] in ("waiting", "launch_failed") and row["final"]][-5:]
    failed = last.get("status") == "error"
    return {"status": "testing" if testing else "retrying" if failed and last["retry_at"] else {"proposing": "proposing", "error": "error"}.get(last.get("status"), "idle"),
            "error": lab.explain(last) if failed else "", "failed_at": last["finished_at"] or 0 if failed else 0,
            "retry_at": last["retry_at"] or 0 if failed else 0, "tries": last["tries"] if failed else 0,
            "now": testing["idea"]["name"] if testing else "", "alive": data["account"]["worker_seen_at"], "updated": data["account"]["worker_seen_at"],
            "funnel": funnel(data), "sources": data["sources"], "failed": sum(data["counts"].get(stage, 0) for stage in ("broken", "tested", "final_failed")),
            "waiting": [{"id": r["id"], "name": r["idea"]["name"], "stage": r["stage"], "reason": r["reason"] or "", "sharpe": r["final"]["sharpe"],
                         "return": r["final"]["return"], "hold": r["final"]["hold_return"], "drawdown": r["final"]["drawdown"], "report": describe(r)} for r in waiting],
            "latest": [{"id": r["id"], "name": r["idea"]["name"], "verdict": VERDICTS[r["stage"]]} for r in latest],
            "report": "\n\n".join(describe(r) for r in latest)}


def notes(data):
    """Vault notes of finished rounds and batches as {path: text}. They are written once, so edits in Obsidian stay."""
    out = {}
    for r in data["rounds"]:
        if r["status"] == "done" and r["said"]:
            when = datetime.fromtimestamp(r["finished_at"])
            out[f"多Agent/{when:%Y-%m-%d %H%M}.md"] = (
                f"---\ntype: multi-agent\nrating: {r['rating']}\nprice: {r['price']}\n---\n\n# 多 Agent 决策 {when:%Y-%m-%d %H:%M}\n\n"
                f"> 模拟盘。{r['rating']} | BTC {r['price']:,.1f} | {r['side'] or 'no trade'} | weight {r['weight']:.0%} (risk cap {r['risk_cap'] or 0:.0%})\n\n"
                + "\n\n".join(f"## {TITLES[k]}\n\n{r['said'][k]['report']}" for k in ("manager", *(t for t in TITLES if t != "manager")) if k in r["said"]) + "\n")
    for batch in data["batches"]:
        ideas = [row for row in data["ideas"] if row["batch_id"] == batch["id"]]
        if batch["status"] == "done" and ideas:
            when = datetime.fromtimestamp(batch["started_at"])
            out[f"策略实验室/{when:%Y-%m-%d %H%M}.md"] = (
                f"---\ntype: strategy-lab\nideas: {len(ideas)}\nwaiting: {sum(r['stage'] == 'waiting' for r in ideas)}\n---\n\n"
                f"# 策略实验室 {when:%Y-%m-%d %H:%M}\n\n" + "\n\n".join(describe(r) for r in ideas) + "\n")
    return out


def pass_decisions(metrics, uid):
    """Buttons on the HUD leave one small file per decision; the lab or the signal book checks it again."""
    for prefix, decide in (("strategy-lab-decision-", lab.decide), ("trade-signal-decision-", signals.decide)):
        for path in sorted(metrics.glob(f"{prefix}*.json")):
            try:
                choice = json.loads(path.read_text(encoding="utf-8"))
                item, approve = int(choice["id"]), {"approve": True, "reject": False}[choice["decision"]]
            except (ValueError, KeyError, TypeError) as error:
                logger.warning("Jarvis: ignored %s: %s", path.name, error)
            else:
                try:
                    logger.info("Jarvis: %s%s %s -> %s", prefix, item, choice["decision"], decide(uid, item, approve))
                except Exception:  # e.g. a stale price: the signal stays pending and the person can try again
                    logger.exception("Jarvis: %s%s failed", prefix, item)
            path.unlink(missing_ok=True)


def weekly(uid, today):
    """Last week's note: each simulated strategy and the approvals, so the person can judge readiness for live trading."""
    from app.services.multi_agent.common import cursor

    start = today - timedelta(days=today.weekday() + 7)
    end = start + timedelta(days=7)
    with cursor() as cur:
        cur.execute("""SELECT s.strategy_name AS name, COUNT(t.id) AS trades, COUNT(t.id) FILTER (WHERE t.profit > 0) AS wins,
                              COALESCE(SUM(t.profit), 0)::float AS pnl,
                              (SELECT COUNT(*) FROM qd_strategy_virtual_trades a WHERE a.strategy_id = s.id AND a.type LIKE 'close%%') AS total,
                              (SELECT COALESCE(SUM(profit), 0)::float FROM qd_strategy_virtual_trades a WHERE a.strategy_id = s.id) AS total_pnl,
                              to_char(s.created_at, 'YYYY-MM-DD') AS since
                       FROM qd_strategies_trading s LEFT JOIN qd_strategy_virtual_trades t
                         ON t.strategy_id = s.id AND t.type LIKE 'close%%' AND t.created_at >= %s AND t.created_at < %s
                       WHERE s.user_id = %s AND s.status = 'running' AND s.execution_mode = 'signal' GROUP BY s.id ORDER BY s.id""",
                    (start, end, uid))
        strategies = cur.fetchall()
        cur.execute("""SELECT status, COUNT(*) AS n, COALESCE(SUM(pnl), 0)::float AS pnl FROM qd_agent_signals
                       WHERE user_id = %s AND created_at >= %s AND created_at < %s GROUP BY 1""",
                    (uid, int(datetime(start.year, start.month, start.day).timestamp()), int(datetime(end.year, end.month, end.day).timestamp())))
        book = {r["status"]: r for r in cur.fetchall()}
    lines = [f"| {s['name']} | {s['since']} | {s['trades']} | {s['wins']} | {s['pnl']:+.2f} | {s['total']} | {s['total_pnl']:+.2f} |" for s in strategies]
    count = lambda *keys: sum(book[k]["n"] for k in keys if k in book)
    return (f"---\ntype: trade-weekly\nweek: {start:%G-W%V}\n---\n\n# 交易周报 {start:%Y-%m-%d} 至 {end - timedelta(days=1):%Y-%m-%d}\n\n"
            "## 模拟盘策略\n\n| 策略 | 开始 | 本周平仓 | 盈利笔数 | 本周盈亏 USDT | 累计平仓 | 累计盈亏 USDT |\n|---|---|---|---|---|---|---|\n"
            + ("\n".join(lines) or "| 没有运行中的模拟策略 | | | | | | |")
            + f"\n\n## 入场信号\n\n共 {count(*book)} 个：批准 {count('approved', 'closed', 'missed')}，否决 {count('rejected')}，过期 {count('expired')}。"
            + f"批准后已平仓的合计 {book['closed']['pnl'] if 'closed' in book else 0:+.2f} USDT。\n\n"
            "> 参考：一个策略模拟满 4 周、累计平仓不少于 20 笔、累计盈亏为正，且回撤不比回测差太多，再考虑开实盘。\n")


def mirror(uid):
    """The desk, the lab and their notes. Every 15 seconds."""
    root, metrics = VAULT, metrics_dir()
    pass_decisions(metrics, uid)
    data = query(DESK_SQL, uid)
    if not data["account"]:
        return
    write(metrics / "multi-agent.json", json.dumps(desk_view(data), ensure_ascii=False))
    write(metrics / "strategy-lab.json", json.dumps(lab_view(data), ensure_ascii=False))
    write(metrics / "trade-signals.json", json.dumps({"updated": int(time.time()), **signals.view(uid)}, ensure_ascii=False))
    write(metrics / "trade-notices.json", json.dumps({"updated": int(time.time()), **notices.view(uid)}, ensure_ascii=False))
    write(metrics / "entry-watch.json", json.dumps({"updated": int(time.time()), "strategies": watch.view(uid)}, ensure_ascii=False))
    write(metrics / "market-readings.json", json.dumps({"updated": int(time.time()), **market.view(uid, int(time.time()))}, ensure_ascii=False))
    today = datetime.now().date()
    week = f"周报/{today - timedelta(days=today.weekday() + 7):%G-W%V}.md"
    pending = notes(data)
    if not (root / "QuantDinger" / week).exists():
        pending[week] = weekly(uid, today)
    for name, text in pending.items():
        if not (root / "QuantDinger" / name).exists():
            write(root / "QuantDinger" / name, text)


# --- metrics.csv: the HUD's vital signs ---------------------------------------------------------------

HEADER = "timestamp,source,metric,value,status,error"
SOURCE = "quantdinger"
KEEP = 96  # points kept per metric; the HUD draws the last 24

METRICS_SQL = """
select json_build_object(
  'strategies_running', count(*),
  'paper_pnl', coalesce(sum(coalesce(a.cash_balance - a.initial_cash, 0) + coalesce(p.pnl, 0)), 0),
  'btc_position', coalesce(sum(p.btc), 0)) as data
from qd_strategies_trading s
left join qd_strategy_virtual_accounts a on a.strategy_id = s.id
left join (select strategy_id, sum(unrealized_pnl) pnl,
                  sum(case when symbol like 'BTC/%%' then case when side = 'short' then -size else size end end) btc
           from qd_strategy_virtual_positions group by 1) p on p.strategy_id = s.id
where s.status = 'running' and s.execution_mode = 'signal' and s.user_id = %(uid)s
"""

def merge(text, readings, stamp):
    """Return the CSV with new readings added and our own old rows trimmed; other rows stay as they are."""
    rows = [line for line in text.splitlines()[1:] if line.strip()]
    rows += [f"{stamp},{SOURCE},{name},{value},ok," for name, value in readings.items()]
    seen, kept = {}, []
    for row in reversed(rows):
        cols = row.split(",")
        if len(cols) > 2 and cols[1] == SOURCE:
            seen[cols[2]] = seen.get(cols[2], 0) + 1
            if seen[cols[2]] > KEEP:
                continue
        kept.append(row)
    return "\n".join([HEADER, *reversed(kept)]) + "\n"


def record_metrics(uid):
    """Add one reading to metrics.csv when the last one is older than METRICS_EVERY."""
    from app.data_sources.factory import DataSourceFactory

    path = metrics_dir() / "metrics.csv"
    if path.exists() and time.time() - path.stat().st_mtime < METRICS_EVERY - 10:
        return
    readings = query(METRICS_SQL, uid)
    readings["btc_price"] = float(DataSourceFactory.get_kline("Crypto", "BTC/USDT", "1m", 2)[-1]["close"])
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write(path, merge(path.read_text(encoding="utf-8") if path.exists() else HEADER, readings, stamp))


# --- strategy-results.json: a daily backtest of every running simulated strategy -------------------------

STRATEGIES_SQL = """
select coalesce(json_agg(json_build_object(
  'id', s.id, 'name', s.strategy_name, 'timeframe', s.timeframe, 'market', s.market_type, 'version', s.source_version_id,
  'params', coalesce(s.trading_config->'params', '{}'::jsonb), 'capital', s.initial_capital::float, 'leverage', s.leverage,
  'paper', json_build_object(
    'since', to_char(s.created_at, 'YYYY-MM-DD'),
    'pnl', coalesce(a.cash_balance - a.initial_cash, 0)::float + coalesce((select sum(unrealized_pnl) from qd_strategy_virtual_positions where strategy_id = s.id), 0)::float,
    'fills', (select count(*) from qd_strategy_virtual_trades where strategy_id = s.id))) order by s.id), '[]') as data
from qd_strategies_trading s left join qd_strategy_virtual_accounts a on a.strategy_id = s.id
where s.user_id = %(uid)s and s.status = 'running' and s.execution_mode = 'signal' and s.source_version_id is not null
"""

WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
SESSIONS = ((0, 8, "亚洲 00–08"), (8, 14, "欧洲 08–14"), (14, 24, "美洲 14–24"))  # UTC hours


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


def backtest(uid, strategy):
    """The platform's engine over the longest range its limits allow for the strategy's timeframe, ending at today's UTC midnight."""
    from app.services.backtest_limits import backtest_range_policy_metadata
    from app.services.strategy_v2 import StrategyV2BacktestService, inspect_strategy_v2

    code = rows("SELECT code FROM qd_script_source_versions WHERE id = %s", strategy["version"])[0]["code"]
    warmup = inspect_strategy_v2(code).manifest.warmup_bars
    days = backtest_range_policy_metadata(markets=["Crypto"], timeframe=strategy["timeframe"], warmup_bars=warmup)["maxSelectedDays"] - 2
    end = datetime.now(timezone.utc).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
    _, r = StrategyV2BacktestService().run(user_id=uid, code=code, start_date=end - timedelta(days=days), end_date=end,
                                           initial_capital=strategy["capital"], leverage_enabled=strategy["leverage"] > 1,
                                           leverage=float(strategy["leverage"]), commission=lab.COMMISSION, slippage=lab.SLIPPAGE,
                                           params=strategy["params"], persist=False)
    return summarize({**{k: r.get(k) for k in ("totalReturn", "maxDrawdown", "totalTrades", "winRate", "profitLossRatio", "sharpeRatio", "benchmarkTotalReturn")},
                      "curve": [[p["time"], p["value"]] for p in r["equityCurve"]], "hold": [[p["time"], p["value"]] for p in r.get("benchmarkCurve") or []],
                      "trades": [[t["side"], t["entry_time"], t["exit_time"], t["entry_price"], t["exit_price"], t["profit"], t["close_reason"]]
                                 for t in r["closedTrades"]]})


def backtests(uid):
    """Reuse results until the day, the code or the parameters change; retry a failed one after an hour."""
    with single("jarvis-backtests", uid) as held:
        if not held:
            return "busy"
        path = metrics_dir() / "strategy-results.json"
        strategies = query(STRATEGIES_SQL, uid)
        old = {s["id"]: s for s in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else {}
        save = lambda: write(path, json.dumps(strategies, ensure_ascii=False))
        now = datetime.now(timezone.utc)
        for s in strategies:
            s["key"] = f"{now:%Y-%m-%d} {s['version']} {json.dumps(s['params'], sort_keys=True)} {s['capital']} {s['leverage']}"
            last = old.get(s["id"], {})
            s["result"], s["error"], s["tried"] = last.get("result"), last.get("error"), last.get("tried")
            s["due"] = last.get("key") != s["key"] or bool(s["error"]) and s["tried"] != f"{now:%d %H}"
        todo = [s for s in strategies if s.pop("due")]
        for s in todo:
            s["key"], key = "", s["key"]  # stays unfinished if this run is interrupted
            save()
            try:
                s["result"], s["error"] = backtest(uid, s), None
            except SoftTimeLimitExceeded:
                raise
            except Exception as error:
                logger.exception("Jarvis: backtest of strategy %s failed", s["id"])
                s["error"] = f"{type(error).__name__}: {error}"[:300]
            s["key"], s["tried"] = key, f"{now:%d %H}"
        save()
        return f"tested {len(todo)}"
