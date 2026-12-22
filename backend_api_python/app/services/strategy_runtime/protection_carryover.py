"""Carry position protection from the previous strategy run into a new one.

Positions belong to the strategy and outlive a run, while protection state is
saved per run. A new run may only adopt protection for the very same position.
"""

from __future__ import annotations

import json
import math
from typing import Any, Mapping

from app.services.strategy_runtime.state import RuntimeStateUnavailableError
from app.utils.db import get_db_connection


def load_previous_session(strategy_id: int, strategy_run_id: int) -> tuple[int, dict[str, Any]]:
    """Return the newest earlier run that saved a session, and that session."""
    try:
        with get_db_connection() as db:
            cur = db.cursor()
            cur.execute(
                """
                SELECT strategy_run_id, state_json
                FROM strategy_runtime_state
                WHERE strategy_id = %s AND strategy_run_id < %s AND state_key = 'strategy_v2_session'
                ORDER BY strategy_run_id DESC
                LIMIT 1
                """,
                (int(strategy_id), int(strategy_run_id)),
            )
            row = cur.fetchone() or {}
            cur.close()
        state = row.get("state_json") or {}
        if isinstance(state, str):
            state = json.loads(state)
        return int(row.get("strategy_run_id") or 0), dict(state)
    except Exception as exc:
        raise RuntimeStateUnavailableError() from exc


def held_positions(positions: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Describe open legs; the key already names market, symbol, venue, type and hedge leg."""
    held = {}
    for key, row in positions.items():
        amount = float(row.get("amount") or 0.0)
        if abs(amount) > 1e-12:
            short = amount < 0 or str(row.get("side") or "").lower() == "short"
            held[str(key)] = {
                "side": "short" if short else "long",
                "amount": abs(amount),
                "avg_cost": float(row.get("avg_cost") or 0.0),
            }
    return held


def carry_over_protection(
    previous: Mapping[str, Any],
    positions: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Split open legs into adoptable protection and reasons for the unprotected rest."""
    source = previous.get("protection") or {}
    carried: dict[str, Any] = {"specs": {}, "states": {}, "exitTargets": {}, "exitReasons": {}}
    unprotected: dict[str, str] = {}
    for key, position in held_positions(positions).items():
        spec = (source.get("specs") or {}).get(key)
        state = (source.get("states") or {}).get(key)
        recorded = (source.get("positions") or {}).get(key)
        if not spec or not state:
            unprotected[key] = "the previous run saved no protection for it"
            continue
        if not recorded:
            unprotected[key] = "the previous run did not record this open position"
            continue
        if (
            recorded.get("side") != position["side"]
            or state.get("side") != position["side"]
            or not _same(recorded.get("amount"), position["amount"])
            or not _same(recorded.get("avg_cost"), position["avg_cost"])
        ):
            unprotected[key] = (
                f"the position changed from {_describe(recorded)} to {_describe(position)}"
            )
            continue
        state = dict(state)
        reason = (source.get("exitReasons") or {}).get(key)
        if key in (source.get("exitPending") or ()):
            # Order references are scoped to the old run, so re-arm its unfinished
            # exit. The order gateway still blocks a duplicate while one is in flight.
            state["disabled_reasons"] = [
                item for item in state.get("disabled_reasons") or () if item != reason
            ]
        carried["specs"][key] = spec
        carried["states"][key] = state
        for name in ("exitTargets", "exitReasons"):
            if key in (source.get(name) or {}):
                carried[name][key] = source[name][key]
    return carried, unprotected


def _same(left: Any, right: Any) -> bool:
    try:
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=0.0) and float(right) > 0
    except (TypeError, ValueError):
        return False


def _describe(position: Mapping[str, Any]) -> str:
    return f"{position.get('side')} {position.get('amount')} @ {position.get('avg_cost')}"
