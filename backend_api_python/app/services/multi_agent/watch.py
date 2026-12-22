"""Entry watch: how far each running simulated strategy is from its next trade.

The strategy's own source runs in the platform's sandbox on closed candles. Log lines added to a copy of that source
report the numbers it computed itself, and the trigger price is found by letting it judge made-up next candles. Nothing
is reimplemented here, no order is sent, and what cannot be worked out is reported as a reason instead of a number.
"""
from __future__ import annotations

import ast
import json
import math
import time
from datetime import datetime, timezone
from functools import partial

from celery.exceptions import SoftTimeLimitExceeded

from app.services.multi_agent.common import rows, run, single
from app.utils.logger import get_logger

logger = get_logger(__name__)

REACH = 10       # how far the next close is tried, in percent each way
STEP = 1         # shortcut: a trigger zone narrower than 1% is missed, use smaller steps if a strategy has one
NAMES = {"fast": "快均线", "slow": "慢均线", "trend": "长期均线", "close": "收盘价", "rsi": "RSI ", "diff": "快均线减慢均线"}
OPS = {ast.Gt: ("高于", lambda a, b: a > b), ast.GtE: ("不低于", lambda a, b: a >= b),
       ast.Lt: ("低于", lambda a, b: a < b), ast.LtE: ("不高于", lambda a, b: a <= b)}
HELPER = '''
import json as watch_json
import numpy as watch_np


def watch_log(name, *values):
    if hasattr(values[0], "iloc"):  # a series, not a setting that happens to have the same name
        log("watch " + watch_json.dumps([name] + [[float(x) for x in watch_np.ravel(v)[-2:]] for v in values]))
'''

SQL = """
SELECT s.id, s.strategy_name AS name, s.timeframe, s.market_type AS market, s.initial_capital::float AS capital, s.source_version_id AS version,
       v.code, COALESCE(s.trading_config->'params', '{}'::jsonb) AS params,
       (SELECT json_build_object('side', p.side, 'size', p.size::float, 'entry', p.entry_price::float, 'pnl', p.unrealized_pnl::float)
        FROM qd_strategy_virtual_positions p WHERE p.strategy_id = s.id AND p.size > 0 ORDER BY p.id LIMIT 1) AS position,
       COALESCE(a.cash_balance - a.initial_cash, 0)::float AS cash_pnl,
       (SELECT r.state_json FROM strategy_runtime_state r WHERE r.strategy_id = s.id AND r.state_key = 'strategy_v2_session'
        ORDER BY r.strategy_run_id DESC LIMIT 1) AS state,
       w.key, w.data
FROM qd_strategies_trading s JOIN qd_script_source_versions v ON v.id = s.source_version_id
LEFT JOIN qd_strategy_virtual_accounts a ON a.strategy_id = s.id LEFT JOIN qd_agent_watch w ON w.strategy_id = s.id
WHERE s.user_id = %s AND s.status = 'running' AND s.execution_mode = 'signal' ORDER BY s.id
"""


class Unclear(Exception):
    """Why a strategy cannot be read, in words for the person."""


class Stale(Unclear):
    """The same, for a reason that may be gone in a minute."""


# --- reading the strategy ----------------------------------------------------------------------------

def instrument(code):
    """The source with a log line after each assignment in handle_data that NAMES or a chain of comparisons explains.

    Returns it with the comparisons per name, as (left, operator, right) source text, in the order they are logged."""
    tree, chains = ast.parse(code), {}
    handler = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "handle_data"), None)
    if handler is None:
        raise Unclear("这个策略不是按 K 线收盘判断的，无法推算")

    def parts(node):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitAnd):
            left, right = parts(node.left), parts(node.right)
            return left + right if left and right else []
        return [node] if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in OPS else []

    class Log(ast.NodeTransformer):
        def visit_Assign(self, node):
            name = node.targets[0].id if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) else ""
            chain = parts(node.value) if name in ("bull", "bear") else []
            if name not in NAMES and not chain:
                return node
            lines = [f"watch_log({name!r}, {name})"]
            if chain:
                chains[name] = [(ast.unparse(c.left), OPS[type(c.ops[0])], ast.unparse(c.comparators[0])) for c in chain]
                lines += [f"watch_log('{name}.{i}', {left}, {right})" for i, (left, _, right) in enumerate(chains[name])]
            return [node, *ast.parse("\n".join(lines)).body]

    Log().visit(handler)
    at = tree.body.index(next(n for n in tree.body if isinstance(n, ast.FunctionDef)))
    tree.body[at:at] = ast.parse(HELPER).body
    return ast.unparse(tree), chains


def keeps_private_state(code, namespace):
    """True when the handlers write to `g` and the platform does not save it, so a trial candle would leave traces."""
    writes = any(isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and isinstance(n.value, ast.Name) and n.value.id == "g"
                 for f in ast.parse(code).body if isinstance(f, ast.FunctionDef) and f.name != "initialize" for n in ast.walk(f))
    return writes and not namespace.get("PERSIST_RUNTIME_STATE")


def show(value):
    return f"{value:,.0f}" if abs(value) >= 1000 else f"{value:.1f}"


def rules(values, chains):
    """What must hold for an entry on each side: {side: [{text, now, ok}]}, from the numbers the strategy logged."""
    out = {}
    for name, side in (("bull", "long"), ("bear", "short")):
        if name not in chains or f"{name}.0" not in values:
            continue
        items = []
        for i, (left, (word, holds), right) in enumerate(chains[name]):
            a, b = (v[-1] for v in values[f"{name}.{i}"])
            label = NAMES.get(right)
            items.append({"text": f"{NAMES.get(left, left)}{word}{label or ' ' + show(b)}", "ok": holds(a, b),
                          "now": f"{show(a)} 对 {show(b)}，差 {abs(a / b - 1):.2%}" if label and b else f"现在 {show(a)}"})
        if name == "bull" and "trend" in values:
            a, b = values["close"][0][-1], values["trend"][0][-1]
            items.append({"text": "收盘价高于长期均线", "ok": a > b, "now": f"{show(a)} 对 {show(b)}，差 {abs(a / b - 1):.2%}"})
        fresh = not values[name][0][0]
        items.append({"text": "上一根 K 线还没有同时满足（只在刚转向时进场）", "ok": fresh, "now": "" if fresh else "转向信号已经过去，要先失效再重新出现"})
        out[side] = items
    if "diff" in values and not out:
        before, now = values["diff"][0]
        out["long"] = [{"text": "快均线高于慢均线", "ok": now > 0, "now": f"{'高' if now > 0 else '低'} {show(abs(now))}"},
                       {"text": "上一根 K 线快均线还不高于慢均线（只在刚上穿时进场）", "ok": before <= 0,
                        "now": "" if before <= 0 else "已经上穿过，要先跌回慢均线下方"}]
    return out


def direction(values):
    gap = values["fast"][0][-1] - values["slow"][0][-1] if "fast" in values and "slow" in values else values["diff"][0][-1] if "diff" in values else math.nan
    return "" if math.isnan(gap) else "long" if gap > 0 else "short"


def action(orders, held):
    """What the strategy's orders do to its position: long, short, close, or nothing."""
    if not orders:
        return ""
    order = orders[-1]
    if order.kind.startswith("target") and not order.value:
        return "close" if held else ""
    if not order.kind.startswith("target") and held * order.value < 0:
        return "close"
    return "long" if order.value > 0 else "short"


def load_frames(uid, program, now):
    """The candles the trading worker would load, closed ones only."""
    from app.services.strategy_runtime.timeframes import load_live_frequency_frames
    from app.services.strategy_v2 import StrategyV2BacktestService
    from app.services.strategy_v2.market_data import load_strategy_frame
    from app.services.trading_executor import _apply_market_data_defaults

    at = datetime.fromtimestamp(now, timezone.utc)
    service = StrategyV2BacktestService(frame_fetcher=partial(load_strategy_frame, required_warmup_bars=max(1, program.manifest.warmup_bars)))
    candidates, _ = service.resolve_candidates(user_id=uid, manifest=program.manifest, start_date=at, end_date=at)
    _apply_market_data_defaults(candidates)
    return load_live_frequency_frames(service=service, candidates=candidates, manifest=program.manifest, end_date=at)


def study(uid, s, now):
    """One strategy's distance to its next trade."""
    import pandas as pd

    from app.services.strategy_v2 import inspect_strategy_v2
    from app.services.strategy_v2.frequencies import frequency_seconds
    from app.services.strategy_v2.sandbox import IsolatedStrategyV2LiveSession

    code, chains = instrument(s["code"])
    program = inspect_strategy_v2(code)
    frequency = program.manifest.driving_frequency
    seconds = frequency_seconds(frequency)
    bundles = load_frames(uid, program, now)
    if len(bundles[frequency]) != 1 or program.manifest.schedules:
        raise Unclear("多品种或定时调仓的策略，无法推算触发条件")
    if keeps_private_state(code, program.namespace):
        raise Unclear("策略有平台没有保存的内部状态，在这里推算会不准")
    key, frame = next(iter(bundles[frequency].items()))
    frame = frame[frame.index <= pd.Timestamp(now - seconds, unit="s")]
    last, price = frame.index[-1], float(frame["close"].iloc[-1])
    closed = int(last.timestamp()) + seconds
    if now - closed > 2 * seconds:
        raise Stale(f"行情没有更新，最近一根 K 线收于 {datetime.fromtimestamp(closed):%m-%d %H:%M}")
    state = {**(s["state"] or {}), "lastProcessed": frame.index[-2].isoformat()}
    held = s["position"] or {}
    held = {key: {"amount": held["size"], "side": held["side"], "avg_cost": held["entry"], "last_price": price}} if held else {}
    amount = sum(p["amount"] * (-1 if p["side"] == "short" else 1) for p in held.values())
    session = IsolatedStrategyV2LiveSession(code=code, frames={key: frame}, frequency_frames={**bundles, frequency: {key: frame}},
                                            initial_capital=s["capital"] or 1000.0, params=s["params"], program=program)

    def judge(candles, positions, processed):
        session.restore_session_snapshot({**state, "lastProcessed": processed.isoformat()})
        session.synchronize_positions(positions, available_cash=s["capital"], total_value=s["capital"])
        return session.process({key: candles}, frequency_frames={**bundles, frequency: {key: candles}})[:2]

    try:
        # Flat, because some strategies skip the entry numbers while they hold a position.
        orders, logs = judge(frame, {}, frame.index[-2])
        entry = action(orders, 0)
        values = {}
        for line in logs:
            if "watch " in line:
                name, *found = json.loads(line.split("watch ", 1)[1])
                values[name] = found
        if any(not all(map(math.isfinite, v)) for found in values.values() for v in found):
            raise Unclear("策略的指标还没有算出来，历史 K 线可能不够")
        conditions = rules(values, chains)
        met = [side for side, items in conditions.items() if all(i["ok"] for i in items)]
        note = ""
        if conditions and met != ([entry] if entry else []):
            conditions, note = {}, "拆出来的条件和策略的实际判断不一致，所以不显示"
        elif not conditions:
            note = "这个策略的条件无法逐条拆开，只能推算触发价"

        def outcome(close):
            bar = pd.DataFrame({"open": price, "high": max(price, close), "low": min(price, close), "close": close,
                                "volume": float(frame["volume"].iloc[-1])}, index=[last + pd.Timedelta(seconds=seconds)])
            return action(judge(pd.concat([frame, bar.reindex(columns=frame.columns, fill_value=0.0)]), held, last)[0], amount)

        triggers = []
        if len(bundles) == 1:
            for sign in (1, -1):
                for percent in range(STEP, REACH + 1, STEP):
                    far = price * (1 + sign * percent / 100)
                    what = outcome(far)
                    if what:
                        near = price * (1 + sign * (percent - STEP) / 100)
                        for _ in range(7):  # to within about 0.01%
                            middle = (near + far) / 2
                            near, far = (near, middle) if outcome(middle) == what else (middle, far)
                        triggers.append({"action": what, "price": round(far, 1), "move": round((far / price - 1) * 100, 2)})
                        break
        else:
            note = note or "策略同时看多个周期，无法用一根假设的 K 线推算触发价"
    finally:
        session.close()
    refs = [{"name": NAMES[n], "price": round(values[n][0][-1], 1)} for n in ("fast", "slow", "trend") if n in values]
    return {"bar": closed, "price": price, "direction": direction(values), "conditions": conditions, "triggers": triggers, "tested": len(bundles) == 1,
            "refs": refs, "note": note, "reason": "", "reversal": 2 if "bear" in chains else 1 if "bull" in chains else 0}


# --- the job -----------------------------------------------------------------------------------------

def tick(uid):
    """Study each strategy once per closed candle, or again after its position, code or parameters changed."""
    from app.services.strategy_v2.frequencies import frequency_seconds

    with single("watch", uid) as held:
        if not held:
            return "busy"
        done = 0
        for s in rows(SQL, uid):
            now = int(time.time())
            seconds = frequency_seconds(s["timeframe"])
            side = (s["position"] or {}).get("side", "flat")
            name = lambda bar: f"{bar} {s['version']} {side} {json.dumps(s['params'], sort_keys=True)}"
            if s["key"] == name(now - now % seconds):
                continue
            try:
                data = study(uid, s, now)
            except SoftTimeLimitExceeded:
                raise
            except Unclear as why:
                data = {"bar": 0 if isinstance(why, Stale) else now - now % seconds, "reason": str(why)}
            except Exception as error:  # e.g. the exchange is unreachable; tried again on the next tick
                logger.warning("Entry watch: strategy %s failed: %s", s["id"], error)
                data = {"bar": 0, "reason": f"这次没有算出来，稍后重试：{type(error).__name__}"}
            run("""INSERT INTO qd_agent_watch (strategy_id, user_id, key, data, updated_at) VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (strategy_id) DO UPDATE SET key = EXCLUDED.key, data = EXCLUDED.data, updated_at = EXCLUDED.updated_at""",
                s["id"], uid, name(data["bar"]), json.dumps(data, ensure_ascii=False), now)
            done += 1
        return f"studied {done}"


def stop_price(s):
    """The stop the running session holds for the open position, or None when it holds none."""
    for spec in (((s["state"] or {}).get("protection") or {}).get("specs") or {}).values():
        if spec.get("stop_loss_price"):
            return spec["stop_loss_price"]
        if spec.get("stop_loss_pct") and s["position"]:
            return s["position"]["entry"] * (1 - spec["stop_loss_pct"] * (-1 if s["position"]["side"] == "short" else 1))
    return None


def view(uid):
    """Every running strategy with its live paper position, trend reversal strategies first."""
    out = []
    for s in rows(SQL, uid):
        position, data = s["position"], s["data"] or {"reason": "正在计算"}
        if position:
            position = {**position, "stop": stop_price(s)}
        out.append({"id": s["id"], "name": s["name"], "timeframe": s["timeframe"], "market": s["market"], "position": position,
                    "pnl": round(s["cash_pnl"] + (position["pnl"] if position else 0), 2), "reversal": 0, **data})
    return sorted(out, key=lambda s: -s["reversal"])
