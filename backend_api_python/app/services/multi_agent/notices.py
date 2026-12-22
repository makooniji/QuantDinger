"""Notices to the person: the in-app bell, Telegram when the profile has it, and speech on the Jarvis HUD.

Every event has a key and one row in qd_agent_notices, written before anything is sent, so no event is told twice.
The row keeps what each channel answered, which the Jarvis trade page shows. Nothing here trades or changes a strategy.
"""
from __future__ import annotations

import json
import re
import time

from app.services.multi_agent import lab
from app.services.multi_agent.common import cursor, rows, run, single
from app.utils.logger import get_logger

logger = get_logger(__name__)

DAY = 86400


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


SWEEPS = (tell_lab,)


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


def view(uid):
    """For the Jarvis HUD: which channels are on, and the latest notices with what each channel answered."""
    settings = profile(uid)
    recent = rows("SELECT id, kind, title, text, speech, created_at, results FROM qd_agent_notices WHERE user_id = %s ORDER BY id DESC LIMIT 20", uid)
    return {"channels": channels(settings), "recent": recent}
