"""Scheduled ticks of the paper-only agent desk and strategy lab. Each tick is finite, and overlapping ticks do nothing."""
from __future__ import annotations

from app.celery_app import celery_app


@celery_app.task(name="quantdinger.tasks.agent_desk_tick", soft_time_limit=1800, time_limit=2100)
def agent_desk_tick() -> str:
    from app.services.multi_agent import common, desk

    uid = common.user_id()
    common.heartbeat(uid, desk.CASH)
    return desk.tick(uid)


@celery_app.task(name="quantdinger.tasks.agent_lab_tick", soft_time_limit=3000, time_limit=3300)
def agent_lab_tick() -> str:
    from app.services.multi_agent import common, desk, lab

    uid = common.user_id()
    common.heartbeat(uid, desk.CASH)
    return lab.tick(uid)


@celery_app.task(name="quantdinger.tasks.agent_hud_tick", soft_time_limit=60, time_limit=90)
def agent_hud_tick() -> str:
    """Mirror the desk, the lab and the vital signs into the Jarvis vault."""
    from app.services.multi_agent import common, hud

    uid = common.user_id()
    hud.mirror(uid)
    hud.record_metrics(uid)
    return "ok"


@celery_app.task(name="quantdinger.tasks.agent_hud_backtests", soft_time_limit=3000, time_limit=3300)
def agent_hud_backtests() -> str:
    """Backtest the running simulated strategies for the Jarvis trade page, at most once a day each."""
    from app.services.multi_agent import common, hud

    return hud.backtests(common.user_id())
