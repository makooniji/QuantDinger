"""Notices to the person: the in-app bell, Telegram when the profile has it, and speech on the Jarvis HUD.

Every event has a key and one row in qd_agent_notices, written before anything is sent, so no event is told twice.
The row keeps what each channel answered, which the Jarvis trade page shows. Nothing here trades or changes a strategy.
"""
from __future__ import annotations

import json
import re
import time
import zlib
from datetime import datetime

from app.services.multi_agent import desk, lab, market, watch
from app.services.multi_agent.common import cursor, rows, run, single
from app.utils.logger import get_logger
from app.utils.trade_close_reason import label_for_reason

logger = get_logger(__name__)

DAY = 86400
FRESH = 1800             # older events are history, for example after the worker was off
OUTAGE = 180             # seconds without a price before it counts; shorter gaps heal by themselves
DEAD = 300               # seconds without a heartbeat of the strategy's process
KEEP = 30 * DAY          # the same news headline is not told again in this time
ERROR_QUIET = 6 * 3600   # the same error of the same strategy is told once in this time
TREND_QUIET = 3600       # two trend changes of one strategy are at least this far apart
MAJOR_PER_DAY = 5        # major news and market extremes together, per Beijing day
DAILY_HOUR = 8           # Beijing time
BEIJING = market.BEIJING

SIDES = {"long": "多头", "short": "空头"}
REASONS = {"stop_loss": "止损", "take_profit": "止盈", "trailing_stop": "移动止损", "bull_trend_shift": "趋势转多", "bear_trend_shift": "趋势转空",
           "death_cross": "均线死叉", "ema_trend_exit": "趋势结束", "lab_exit": "信号结束", "user_stop_and_close": "你手动停止并平仓"}
ERRORS = {"strategyRuntime.stopTimeout": "停止超时", "strategyRuntime.startFailed": "启动失败", "strategyRuntime.leaseLost": "运行权丢失，另一个进程会接手",
          "strategyRuntime.virtualFillFailed": "模拟成交失败"}


# --- delivery ----------------------------------------------------------------------------------------

def profile(uid):
    """The user's notification settings, as saved in their profile."""
    found = rows("SELECT notification_settings FROM qd_users WHERE id = %s", uid)
    raw = found[0]["notification_settings"] if found else None
    try:
        settings = raw if isinstance(raw, dict) else json.loads(raw or "{}")
    except ValueError:
        settings = {}
    return settings if isinstance(settings, dict) else {}


def channels(settings):
    """The bell is always on; Telegram follows the profile's switch."""
    return ["browser"] + (["telegram"] if "telegram" in (settings.get("default_channels") or []) else [])


def failure(error):
    """A Telegram error in words, without the token or chat id that the raw answer may carry."""
    error = str(error or "")
    code = re.match(r"http_(\d+)", error)
    if code:
        return {"400": "聊天不存在，或消息被拒绝", "401": "机器人令牌无效", "403": "机器人被移出聊天或被屏蔽", "404": "机器人令牌无效",
                "429": "发送太频繁，被 Telegram 限制"}.get(code[1], f"Telegram 返回错误 {code[1]}")
    return "没有填写机器人令牌" if "bot_token" in error else "没有填写 chat id" if "chat_id" in error else "连不上 Telegram"


def tell(uid, key, kind, title, text, *, speech=None, strategy_id=None, symbol="", signal_type="", payload=None, sent=()):
    """Tell the person about one event, once. `sent` names channels that already carried it. Returns False for a repeat."""
    from app.services.signal_notifier import SignalNotifier

    with cursor() as cur:
        cur.execute("""INSERT INTO qd_agent_notices (user_id, key, kind, title, text, speech, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (user_id, key) DO NOTHING RETURNING id""", (uid, key, kind, title, text, speech, int(time.time())))
        claimed = cur.fetchone()
    if not claimed:
        return False
    settings, results = profile(uid), {}
    for channel in channels(settings):
        if channel in sent:
            results[channel] = {"ok": True, "by": "strategy"}
            continue
        try:
            if channel == "browser":
                run("""INSERT INTO qd_strategy_notifications (user_id, strategy_id, symbol, signal_type, channels, title, message, payload_json, created_at)
                       VALUES (%s, %s, %s, %s, 'browser', %s, %s, %s, NOW())""",
                    uid, strategy_id, symbol, signal_type or kind, title, text, json.dumps(payload or {"agent_notice": key}))
                ok, error = True, ""
            else:
                ok, error = SignalNotifier()._notify_telegram(chat_id=str(settings.get("telegram_chat_id") or "").strip(), text=f"{title}\n{text}",
                                                              token_override=str(settings.get("telegram_bot_token") or "").strip())
                error = "" if ok else failure(error)
        except Exception as problem:
            logger.warning("Notice %s: %s failed: %s", key, channel, type(problem).__name__)
            ok, error = False, "写入站内通知失败" if channel == "browser" else "发送出错"
        if not ok:
            logger.warning("Notice %s: %s not delivered: %s", key, channel, error)
        results[channel] = {"ok": ok, **({"error": error} if error else {})}
    run("UPDATE qd_agent_notices SET results = %s WHERE user_id = %s AND key = %s", json.dumps(results, ensure_ascii=False), uid, key)
    return True


# --- what is worth telling ---------------------------------------------------------------------------

def tell_lab(uid, now):
    """A night that failed for good, and each idea that passed every test."""
    for b in rows("""SELECT * FROM qd_strategy_lab_batches WHERE user_id = %s AND status = 'error' AND retry_at IS NULL
                     AND night IS NOT NULL AND finished_at > %s""", uid, now - DAY):
        tell(uid, f"lab-failed:{b['id']}", "lab", f"策略实验室 {b['night']:%m-%d} 没有跑成",
             f"{lab.explain(b)}。共试了 {b['tries']} 次，下一批在明天 02:00 开始。", speech="策略实验室这一晚没有跑成。" + lab.explain(b))
    for i in rows("SELECT id, idea, final FROM qd_strategy_lab_ideas WHERE user_id = %s AND stage = 'waiting' AND final IS NOT NULL", uid):
        f = i["final"]
        tell(uid, f"lab-passed:{i['id']}", "lab", f"策略实验室：{i['idea']['name']} 通过终审",
             f"终审收益 {f['return']:+.1f}%，持有 BTC {f['hold_return']:+.1f}%，夏普 {f['sharpe']:.2f}，最大回撤 {f['drawdown']:.0f}%。"
             "到 Jarvis 交易大脑决定要不要上模拟盘。", speech=f"策略实验室的{i['idea']['name']}通过终审，等你决定要不要上模拟盘。")


CLOSES_SQL = """
SELECT t.id, t.strategy_id, s.strategy_name AS name, t.symbol, t.type, t.price::float AS price, t.profit::float AS profit, t.close_reason AS reason,
       COALESCE(o.dispatch_note, '') AS note, t.created_at < NOW() - INTERVAL '2 minutes' AS settled
FROM qd_strategy_virtual_trades t JOIN qd_strategies_trading s ON s.id = t.strategy_id LEFT JOIN pending_orders o ON o.id = t.pending_order_id
WHERE t.user_id = %s AND (t.type LIKE 'close%%' OR t.type LIKE 'reduce%%') AND s.execution_mode = 'signal'
  AND t.created_at > NOW() - INTERVAL '30 minutes' ORDER BY t.id
"""
ERRORS_SQL = """
SELECT l.id, l.strategy_id, s.strategy_name AS name, l.message FROM qd_strategy_logs l JOIN qd_strategies_trading s ON s.id = l.strategy_id
WHERE s.user_id = %s AND s.execution_mode = 'signal' AND l.level = 'error' AND l.timestamp > NOW() - INTERVAL '30 minutes' ORDER BY l.id
"""
# A strategy whose newest price message is the stale warning has had no price since then.
HEALTH_SQL = """
SELECT s.strategy_name AS name, w.seen_at,
       (SELECT (r.state_json->>'last_heartbeat_at')::float FROM strategy_runtime_state r WHERE r.strategy_id = s.id AND r.state_key = 'health'
        ORDER BY r.strategy_run_id DESC LIMIT 1) AS beat,
       (SELECT CASE WHEN l.message LIKE 'Live price is stale%%' THEN extract(epoch FROM NOW()::timestamp - l.timestamp)::float END FROM qd_strategy_logs l
        WHERE l.strategy_id = s.id AND (l.message LIKE 'Live price %%' OR l.message LIKE 'Strategy runtime ready%%') ORDER BY l.id DESC LIMIT 1) AS stale
FROM qd_strategies_trading s JOIN qd_agent_watch w ON w.strategy_id = s.id
WHERE s.user_id = %s AND s.status = 'running' AND s.execution_mode = 'signal' ORDER BY s.id
"""


def short(name):
    return name.replace(" (paper)", "")


def tell_trend(uid, now):
    """The trend a strategy computes has turned. This comes before its entry, which also waits for other conditions."""
    for w in rows("""SELECT w.*, s.strategy_name AS name FROM qd_agent_watch w JOIN qd_strategies_trading s ON s.id = w.strategy_id
                     WHERE w.user_id = %s AND s.status = 'running' AND s.execution_mode = 'signal'""", uid):
        new, old = w["data"].get("direction"), w["told_direction"]
        if not new or new == old or old and now - w["told_at"] < TREND_QUIET:
            continue
        if old:
            title = f"{short(w['name'])}：趋势转为{SIDES[new]}"
            tell(uid, f"trend:{w['strategy_id']}:{w['data']['bar']}", "trend", title,
                 f"之前是{SIDES[old]}。K 线收盘价 {w['data']['price']:,.1f}。这只是方向变化，进场还要满足其他条件，见 Jarvis 交易页的入场观察。",
                 speech=title, strategy_id=w["strategy_id"])
        # The first reading is only remembered, so nothing is told when a strategy starts.
        run("UPDATE qd_agent_watch SET told_direction = %s, told_at = %s WHERE strategy_id = %s", new, now if old else 0, w["strategy_id"])


def tell_closes(uid, now):
    """Simulated exits. The trading worker already told the strategy's own channels; this adds the others and the voice."""
    for t in rows(CLOSES_SQL, uid):
        sent = re.search(r"notified_ok=([\w,]+)", t["note"])
        if not t["note"] and not t["settled"] or "batch_notification_pending" in t["note"]:
            continue  # the trading worker is still sending
        action = ("减仓" if t["type"].startswith("reduce") else "平仓") + ("（多单）" if t["type"].endswith("long") else "（空单）")
        why = REASONS.get(t["reason"]) or label_for_reason(t["reason"]) or "没有记录"
        title = f"{short(t['name'])}：{'止损' if t['reason'].endswith('stop_loss') else ''}{action}"
        tell(uid, f"close:{t['id']}", "close", title, f"{t['symbol']} @ {t['price']:,.1f}，盈亏 {t['profit']:+.2f} USDT（模拟盘）。原因：{why}。",
             speech=f"{title}，盈亏{t['profit']:+.1f}美元。", strategy_id=t["strategy_id"], symbol=t["symbol"], signal_type=t["type"],
             sent=sent[1].split(",") if sent else ())


def told_since(uid, prefix, since):
    return bool(rows("SELECT 1 AS found FROM qd_agent_notices WHERE user_id = %s AND starts_with(key, %s) AND created_at > %s LIMIT 1", uid, prefix, since))


def tell_errors(uid, now):
    for e in rows(ERRORS_SQL, uid):
        same = f"error:{e['strategy_id']}:{zlib.crc32(re.sub(r'[0-9]+', '', e['message']).encode()):x}:"
        if told_since(uid, same, now - ERROR_QUIET):
            continue
        title = f"{short(e['name'])}：策略报错"
        tell(uid, f"{same}{e['id']}", "error", title, ERRORS.get(e["message"], e["message"][:300]), speech=title, strategy_id=e["strategy_id"])


def tell_outage(uid, now):
    """One notice when running strategies lose their price or their process, and one when all of them are back."""
    found = rows(HEALTH_SQL, uid)
    run("UPDATE qd_agent_watch SET seen_at = %s WHERE user_id = %s", now, uid)
    # After a gap in our own checks (the computer slept) everything looks old; the next check decides.
    if not found or now - max(s["seen_at"] for s in found) > OUTAGE:
        return
    down = []
    for s in found:
        if s["beat"] and now - s["beat"] > DEAD:
            down.append(f"{short(s['name'])}：运行进程 {(now - s['beat']) / 60:.0f} 分钟没有响应")
        elif s["stale"] and s["stale"] > OUTAGE:
            down.append(f"{short(s['name'])}：{s['stale'] / 60:.0f} 分钟没有新价格，进出场都暂停")
    last = rows("SELECT kind FROM qd_agent_notices WHERE user_id = %s AND kind IN ('outage', 'recovered') ORDER BY id DESC LIMIT 1", uid)
    open_ = bool(last) and last[0]["kind"] == "outage"
    if down and not open_:
        tell(uid, f"outage:{now}", "outage", f"数据中断：{len(down)} 个策略受影响", "\n".join(down), speech=f"注意，数据中断，{len(down)}个策略受影响。")
    elif open_ and not down:
        tell(uid, f"recovered:{now}", "recovered", "数据已恢复", f"{len(found)} 个运行中的策略都恢复了。", speech="数据已恢复。")


def tell_desk(uid, now):
    """The desk's rating changed or its paper account traded. A repeated rating without a trade stays silent."""
    done = rows("SELECT * FROM qd_agent_desk_rounds WHERE user_id = %s AND status = 'done' ORDER BY id DESC LIMIT 2", uid)
    if done and now - done[0]["finished_at"] < FRESH:
        r, before = done[0], done[1]["rating"] if len(done) > 1 else None
        traded = {"buy": "模拟买入", "sell": "模拟卖出"}.get(r["side"], "")
        if traded or before and before != r["rating"]:
            change = f"评级 {before} → {r['rating']}" if before and before != r["rating"] else f"评级 {r['rating']}"
            tell(uid, f"desk:{r['id']}", "desk", f"交易台：{change}" + (f"，{traded}" if traded else ""),
                 f"BTC {r['price']:,.1f}，模拟账户现在有 {r['weight']:.0%} 在 BTC。{((r['said'] or {}).get('manager') or {}).get('headline', '')}", speech=f"交易台{change.replace('→', '变为')}。{traded}")
    for t in rows("SELECT * FROM qd_agent_desk_trades WHERE user_id = %s AND ts > %s AND reason IN ('stop loss', 'max drawdown')", uid, now - FRESH):
        why = "止损" if t["reason"] == "stop loss" else "回撤到上限，停止交易"
        tell(uid, f"desk-exit:{t['id']}", "desk", f"交易台：{why}，模拟卖出", f"卖出 {t['btc']:.5f} BTC @ {t['price']:,.1f}。", speech=f"交易台{why}，已模拟卖出。")


def tell_major(uid, now):
    """Market extremes by fixed rules, and the major news the desk's analyst picked in a call it makes anyway. Warnings only."""
    events = [(f"news:{zlib.crc32(desk.title_key(e['title']).encode()):x}", "news", f"重大消息：{e['why']}", f"{e['title']}（{e['source']}，{e['hours_ago']:.0f} 小时前）", KEEP)
              for r in rows("SELECT said FROM qd_agent_desk_rounds WHERE user_id = %s AND started_at > %s ORDER BY id", uid, now - 2 * FRESH)
              for e in ((r["said"] or {}).get("news") or {}).get("events", [])]
    events += [(event, "market", title, text, days * DAY) for event, days, title, text in market.warnings(now)]
    midnight = datetime.fromtimestamp(now, BEIJING).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    left = MAJOR_PER_DAY - rows("SELECT COUNT(*) AS n FROM qd_agent_notices WHERE user_id = %s AND kind IN ('news', 'market') AND created_at >= %s", uid, midnight)[0]["n"]
    for event, kind, title, text, same in events:
        if left <= 0:
            return
        if not told_since(uid, f"{event}:", now - same):
            left -= tell(uid, f"{event}:{now}", kind, title, f"{text}\n只是风险提示，不会触发交易。", speech=title, symbol="BTC/USDT")


def missing(s):
    """What a strategy still waits for, on the side nearest to an entry it can take from here."""
    held = (s["position"] or {}).get("side")
    sides = {side: [i for i in items if not i["ok"]] for side, items in (s.get("conditions") or {}).items() if side != held}
    if s.get("reason") or not sides:
        return s.get("reason") or s.get("note") or "没有可以拆开的条件"
    side = min(sides, key=lambda k: len(sides[k]))
    lacks = "；".join(f"{i['text']}（{i['now']}）" for i in sides[side])
    return f"{'反手' if held else ''}{'做多' if side == 'long' else '做空'}" + (f"还差：{lacks}" if lacks else "的条件都满足了")


def daily(uid, now):
    """The morning report. It goes out without any trade too, which shows that the system is alive."""
    lines, strategies = [], watch.view(uid)
    lines.append(f"【策略】{len(strategies)} 个模拟策略在运行" + ("" if strategies else "，所以不会有入场信号"))
    for s in strategies:
        p = s["position"]
        state = (f"持{'多' if p['side'] == 'long' else '空'} {p['size']:.4f} @ {p['entry']:,.0f}，浮动 {p['pnl']:+.2f}"
                 + (f"，止损 {p['stop']:,.0f}" if p["stop"] else "，没有找到止损记录")) if p else "空仓"
        lines.append(f"· {short(s['name'])}：{state}；累计 {s['pnl']:+.2f} USDT\n  {missing(s)}")
    n = rows("""SELECT COUNT(*) AS fills, COUNT(*) FILTER (WHERE type LIKE 'open%%') AS opens FROM qd_strategy_virtual_trades
                WHERE user_id = %s AND created_at > NOW() - INTERVAL '24 hours'""", uid)[0]
    lines.append(f"过去 24 小时：开仓 {n['opens']} 笔，全部成交 {n['fills']} 笔")
    view = desk.view(uid)
    if view:
        last = next((r for r in view["rounds"] if r["status"] == "done"), None)
        said = ((last["said"] or {}).get("manager") or {}).get("headline", "") if last else ""
        lines.append(f"【交易台】账户 {view['equity']:,.2f} USDT，BTC 占 {view['weight']:.0%}" + ("，已停止交易" if view["halted"] else "")
                     + (f"\n{last['rating']}（{(now - last['finished_at']) / 3600:.0f} 小时前）：{said}" if last else "\n还没有结论"))
    night = datetime.fromtimestamp(now, BEIJING).date()
    batch = rows("SELECT * FROM qd_strategy_lab_batches WHERE user_id = %s AND night = %s", uid, night)
    if not batch:
        lines.append("【实验室】昨晚没有运行")
    elif batch[0]["status"] == "error":
        lines.append(f"【实验室】昨晚失败：{lab.explain(batch[0])}")
    else:
        i = rows("""SELECT COUNT(*) AS ideas, COUNT(*) FILTER (WHERE stage IN ('new', 'screened')) AS left_, COUNT(*) FILTER (WHERE stage = 'waiting') AS waiting
                    FROM qd_strategy_lab_ideas WHERE batch_id = %s""", batch[0]["id"])[0]
        lines.append(f"【实验室】昨晚 {i['ideas']} 个想法，{i['waiting']} 个通过终审等你决定" + (f"，{i['left_']} 个还在测" if i["left_"] else ""))
    return "\n".join(lines)


def tell_daily(uid, now):
    local = datetime.fromtimestamp(now, BEIJING)
    key = f"daily:{local:%Y-%m-%d}"
    if local.hour >= DAILY_HOUR and not rows("SELECT 1 AS found FROM qd_agent_notices WHERE user_id = %s AND key = %s", uid, key):
        tell(uid, key, "daily", f"交易大脑日报 {local:%m-%d}", daily(uid, now))


SWEEPS = (tell_lab, tell_trend, tell_closes, tell_errors, tell_outage, tell_desk, tell_major, tell_daily)


def tick(uid):
    """Look for new events. Each check stands alone, so one that fails does not silence the others."""
    with single("notices", uid) as held:
        if not held:
            return "busy"
        failed = []
        for sweep in SWEEPS:
            try:
                sweep(uid, int(time.time()))
            except Exception:
                logger.exception("Notices: %s failed", sweep.__name__)
                failed.append(sweep.__name__)
        return f"failed: {', '.join(failed)}" if failed else "ok"


def quiet(uid):
    """Why there is no entry signal to show, in words for the person."""
    held = [s["position"] for s in watch.view(uid)]
    if not held:
        return "没有运行中的模拟策略，所以不会有入场信号。"
    last = rows("""SELECT extract(epoch FROM MAX(t.created_at))::float AS at FROM qd_strategy_virtual_trades t JOIN qd_strategies_trading s ON s.id = t.strategy_id
                   WHERE t.user_id = %s AND t.type LIKE 'open%%' AND s.status = 'running' AND s.execution_mode = 'signal'""", uid)[0]["at"]
    since = f"运行中的策略最近一次开仓是 {datetime.fromtimestamp(last, BEIJING):%m-%d %H:%M}，之后没有新的开仓" if last else "运行中的策略还没有开过仓"
    return f"入场信号只在策略新开仓时产生。{since}。现在 {held.count(None)} 个空仓，{len(held) - held.count(None)} 个持仓，各自还差什么见“BTC 入场观察”。"


def view(uid):
    """For the Jarvis HUD: which channels are on, and the latest notices with what each channel answered."""
    settings = profile(uid)
    recent = rows("SELECT id, kind, title, text, speech, created_at, results FROM qd_agent_notices WHERE user_id = %s ORDER BY id DESC LIMIT 20", uid)
    return {"channels": channels(settings), "recent": recent, "quiet": quiet(uid)}
