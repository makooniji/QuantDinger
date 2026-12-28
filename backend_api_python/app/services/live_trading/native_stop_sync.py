"""Synchronize exchange-native stop-loss orders with live strategy positions.

Owned by the trading worker (PendingOrderWorker / reconciliation loops). Evaluators
persist desired protection state to PostgreSQL and never submit or cancel exchange
orders directly.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from app.services.live_trading.base import LiveTradingError
from app.services.live_trading.execution_lock import trade_execution_key, trade_execution_lock
from app.services.live_trading.leg_context import credential_id_from_exchange_config
from app.services.live_trading.native_protection import (
    NativeProtectionRequest,
    cancel_native_protection_order,
    extract_native_protection_order_ref,
    is_native_protection_order_active,
    is_native_protection_order_already_closed,
    list_active_native_protection_orders,
    native_stop_locks_spot_balance,
    place_native_protection_orders,
    protection_prices_from_payload,
    supports_native_stop_sync,
)
from app.services.live_trading.records import normalize_strategy_symbol
from app.services.strategy_v2.instruments import parse_instrument
from app.services.strategy_v2.protection import ProtectionEngine, ProtectionSpec, ProtectionState
from app.utils.db import get_db_connection
from app.utils.logger import get_logger
from app.utils.redaction import redact_secrets
from app.utils.strategy_runtime_logs import append_strategy_log

logger = get_logger(__name__)

NATIVE_STOP_STATE_KEY = "native_stop_orders"
_RETRY_BACKOFF_SEC = 15.0
_DEFAULT_VERIFY_INTERVAL_SEC = 30.0
_DEFAULT_VERIFY_ALERT_FAILURES = 3
_QTY_REL_TOL = 1e-6
_QTY_ABS_TOL = 1e-8
_PRICE_REL_TOL = 1e-6
_PRICE_ABS_TOL = 1e-8


def _verify_interval_sec() -> float:
    raw = os.getenv("NATIVE_STOP_VERIFY_INTERVAL_SEC", str(_DEFAULT_VERIFY_INTERVAL_SEC))
    try:
        value = float(str(raw).strip())
    except Exception:
        return _DEFAULT_VERIFY_INTERVAL_SEC
    if not math.isfinite(value) or value < 0:
        return _DEFAULT_VERIFY_INTERVAL_SEC
    return value


def _verify_alert_failures() -> int:
    raw = os.getenv("NATIVE_STOP_VERIFY_ALERT_FAILURES", str(_DEFAULT_VERIFY_ALERT_FAILURES))
    try:
        value = int(str(raw).strip())
    except Exception:
        return _DEFAULT_VERIFY_ALERT_FAILURES
    return max(1, value)


def _verify_cache_key(
    *,
    user_id: int,
    credential_id: int,
    exchange_id: str,
    market_type: str,
    symbol: str,
) -> Tuple[int, int, str, str, str]:
    norm_sym = str(normalize_strategy_symbol(symbol) or symbol).strip().upper()
    return (int(user_id or 0), int(credential_id or 0), str(exchange_id or "").strip().lower(), _norm_market_type(market_type), norm_sym)


def _json_obj(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return {}
    return {}


def _norm_market_type(value: Any) -> str:
    mt = str(value or "swap").strip().lower()
    if mt in ("futures", "future", "perp", "perpetual"):
        return "swap"
    return mt or "swap"


def _norm_side(value: Any) -> str:
    side = str(value or "long").strip().lower()
    return "short" if side == "short" else "long"


def native_stop_leg_key(symbol: str, market_type: str, pos_side: str) -> str:
    sym = str(normalize_strategy_symbol(symbol) or symbol).strip().upper()
    return f"{sym}|{_norm_market_type(market_type)}|{_norm_side(pos_side)}"


def _near(left: float, right: float, *, rel_tol: float, abs_tol: float) -> bool:
    return math.isclose(float(left or 0.0), float(right or 0.0), rel_tol=rel_tol, abs_tol=abs_tol)


def effective_stop_loss_target(
    state: ProtectionState,
    *,
    position_qty: float,
) -> Tuple[float, float]:
    """Return ``(stop_price, stop_quantity)`` for the active stop/trailing protection."""
    qty = abs(float(position_qty or 0.0))
    if qty <= 1e-12 or state is None or state.entry_price <= 0:
        return 0.0, 0.0
    candidates: List[Tuple[float, str]] = []
    if "stop_loss" not in state.disabled_reasons:
        fixed = ProtectionEngine._stop_trigger(state)
        if fixed is not None and math.isfinite(fixed) and fixed > 0:
            candidates.append((float(fixed), "stop_loss"))
    if "trailing_stop" not in state.disabled_reasons and state.trailing_active:
        trailing = ProtectionEngine()._trailing_trigger(state)
        if trailing is not None and math.isfinite(trailing) and trailing > 0:
            # Guard against degenerate negative/zero triggers on large point offsets.
            candidates.append((float(trailing), "trailing_stop"))
    if not candidates:
        return 0.0, 0.0
    chosen_price, chosen_reason = (
        max(candidates, key=lambda item: item[0])
        if state.side == "long"
        else min(candidates, key=lambda item: item[0])
    )
    fraction = state.spec.exit_fraction_for(chosen_reason)
    stop_qty = qty * fraction
    if stop_qty <= 1e-12:
        return 0.0, 0.0
    return float(chosen_price), float(stop_qty)


def session_effective_stop_map(protection_snapshot: Mapping[str, Any]) -> Dict[str, float]:
    """Extract effective stop prices from a session protection snapshot for change detection."""
    out: Dict[str, float] = {}
    states = protection_snapshot.get("states") if isinstance(protection_snapshot, Mapping) else None
    if not isinstance(states, Mapping):
        return out
    for key, raw_state in states.items():
        if not isinstance(raw_state, Mapping):
            continue
        state = ProtectionState.from_metadata(raw_state)
        if state is None:
            continue
        stop_price, _ = effective_stop_loss_target(state, position_qty=1.0)
        if stop_price > 0:
            out[str(key)] = round(stop_price, 10)
    return out


def _empty_state() -> Dict[str, Any]:
    return {"legs": {}, "failed_legs": {}, "unsupported_logged": {}}


def load_native_stop_state(strategy_id: int) -> Dict[str, Any]:
    """Read durable native stop state for ``strategy_id``."""
    sid = int(strategy_id or 0)
    if sid <= 0:
        return _empty_state()
    with get_db_connection() as db:
        cur = db.cursor()
        cur.execute(
            """
            SELECT state_json
            FROM strategy_runtime_state
            WHERE strategy_run_id = 0 AND strategy_id = %s AND state_key = %s
            LIMIT 1
            """,
            (sid, NATIVE_STOP_STATE_KEY),
        )
        row = cur.fetchone() or {}
        cur.close()
    raw = _json_obj(row.get("state_json"))
    state = _empty_state()
    if isinstance(raw.get("legs"), dict):
        state["legs"] = dict(raw["legs"])
    if isinstance(raw.get("failed_legs"), dict):
        state["failed_legs"] = dict(raw["failed_legs"])
    if isinstance(raw.get("unsupported_logged"), dict):
        state["unsupported_logged"] = dict(raw["unsupported_logged"])
    return state


def save_native_stop_state(strategy_id: int, state: Mapping[str, Any]) -> None:
    """Persist durable native stop state for ``strategy_id``."""
    sid = int(strategy_id or 0)
    if sid <= 0:
        return
    payload = {
        "legs": dict(state.get("legs") or {}),
        "failed_legs": dict(state.get("failed_legs") or {}),
        "unsupported_logged": dict(state.get("unsupported_logged") or {}),
    }
    with get_db_connection() as db:
        cur = db.cursor()
        cur.execute(
            """
            INSERT INTO strategy_runtime_state (strategy_run_id, strategy_id, state_key, state_json)
            VALUES (0, %s, %s, %s::jsonb)
            ON CONFLICT (strategy_run_id, strategy_id, state_key) DO UPDATE
            SET state_json = EXCLUDED.state_json,
                version = strategy_runtime_state.version + 1,
                updated_at = NOW()
            """,
            (sid, NATIVE_STOP_STATE_KEY, json.dumps(payload, ensure_ascii=False)),
        )
        db.commit()
        cur.close()


def has_native_stop_failure(
    strategy_id: int,
    *,
    symbol: str = "",
    market_type: str = "",
    pos_side: str = "",
) -> Optional[Dict[str, Any]]:
    """Return active native stop-loss failure metadata blocking new entries/additions."""
    try:
        state = load_native_stop_state(strategy_id)
    except Exception:
        logger.debug("Unable to read native stop state for strategy=%s", strategy_id, exc_info=True)
        return None
    failed = state.get("failed_legs") or {}
    if not failed:
        return None
    if symbol and market_type and pos_side:
        key = native_stop_leg_key(symbol, market_type, pos_side)
        if key in failed:
            return dict(failed[key])
    # Any leg with a failed native stop blocks further risk expansion on the strategy.
    first_key = next(iter(failed))
    return dict(failed[first_key])


def _load_strategy_row(strategy_id: int) -> Optional[Dict[str, Any]]:
    with get_db_connection() as db:
        cur = db.cursor()
        cur.execute(
            """
            SELECT id, user_id, strategy_name, execution_mode, status, market_type,
                   market_category, exchange_config, trading_config, notification_config
            FROM qd_strategies_trading
            WHERE id = %s
            LIMIT 1
            """,
            (int(strategy_id),),
        )
        row = cur.fetchone()
        cur.close()
    return dict(row) if row else None


def _load_open_positions(strategy_id: int) -> List[Dict[str, Any]]:
    with get_db_connection() as db:
        cur = db.cursor()
        cur.execute(
            """
            SELECT symbol, symbol_canonical, side, size, entry_price, market_type,
                   credential_id, strategy_run_id
            FROM qd_strategy_positions
            WHERE strategy_id = %s AND COALESCE(size, 0) > 1e-12
            ORDER BY id ASC
            """,
            (int(strategy_id),),
        )
        rows = [dict(row) for row in (cur.fetchall() or [])]
        cur.close()
    return rows


def _load_latest_session_protection(strategy_id: int) -> Tuple[int, Dict[str, Any]]:
    with get_db_connection() as db:
        cur = db.cursor()
        cur.execute(
            """
            SELECT strategy_run_id, state_json
            FROM strategy_runtime_state
            WHERE strategy_id = %s AND state_key = 'strategy_v2_session'
            ORDER BY strategy_run_id DESC, updated_at DESC
            LIMIT 1
            """,
            (int(strategy_id),),
        )
        row = cur.fetchone() or {}
        cur.close()
    run_id = int(row.get("strategy_run_id") or 0)
    state = _json_obj(row.get("state_json"))
    protection = state.get("protection") if isinstance(state.get("protection"), dict) else {}
    return run_id, protection


def _match_session_protection_state(
    protection: Mapping[str, Any],
    *,
    symbol: str,
    market_type: str,
    pos_side: str,
) -> Optional[ProtectionState]:
    states = protection.get("states") if isinstance(protection, Mapping) else None
    if not isinstance(states, Mapping):
        return None
    target_sym = str(normalize_strategy_symbol(symbol) or symbol).strip().upper()
    target_mt = _norm_market_type(market_type)
    target_side = _norm_side(pos_side)
    fallback_match: Optional[ProtectionState] = None
    for raw_key, raw_state in states.items():
        if not isinstance(raw_state, Mapping):
            continue
        parsed_state = ProtectionState.from_metadata(raw_state)
        if parsed_state is None or parsed_state.side != target_side:
            continue
        base_key = str(raw_key).rsplit("::", 1)[0]
        try:
            instrument = parse_instrument(base_key)
            key_sym = str(normalize_strategy_symbol(instrument.symbol) or instrument.symbol).strip().upper()
            key_mt = _norm_market_type(instrument.market_type) if instrument.market_type else ""
        except Exception:
            key_sym = str(normalize_strategy_symbol(base_key) or base_key).strip().upper()
            key_mt = ""
        if key_sym != target_sym:
            continue
        if key_mt and key_mt == target_mt:
            return parsed_state
        if not key_mt:
            fallback_match = parsed_state
    return fallback_match


def _latest_entry_pending_order(strategy_id: int, symbol: str, pos_side: str) -> Tuple[int, Dict[str, Any]]:
    sym = str(normalize_strategy_symbol(symbol) or symbol).strip().upper()
    entry_signals = (f"open_{pos_side}", f"add_{pos_side}")
    with get_db_connection() as db:
        cur = db.cursor()
        cur.execute(
            """
            SELECT id, payload_json
            FROM pending_orders
            WHERE strategy_id = %s
              AND signal_type IN (%s, %s)
              AND UPPER(split_part(symbol, ':', 1)) = %s
            ORDER BY id DESC
            LIMIT 1
            """,
            (int(strategy_id), entry_signals[0], entry_signals[1], sym),
        )
        row = cur.fetchone() or {}
        cur.close()
    return int(row.get("id") or 0), _json_obj(row.get("payload_json"))


def _latest_entry_pending_order_id(strategy_id: int, symbol: str, pos_side: str) -> int:
    order_id, _ = _latest_entry_pending_order(strategy_id, symbol, pos_side)
    return order_id


def _register_stop_binding(
    *,
    strategy_id: int,
    user_id: int,
    run_id: int,
    symbol: str,
    pos_side: str,
    market_type: str,
    exchange_id: str,
    credential_id: int,
    binding_order_id: int,
    identifiers: Iterable[Mapping[str, Any]],
) -> None:
    order_id = int(binding_order_id or 0) or _latest_entry_pending_order_id(strategy_id, symbol, pos_side)
    if order_id <= 0:
        return
    try:
        from app.services.execution_streams.repository import ExecutionEventRepository

        repo = ExecutionEventRepository()
        binding_id = repo.register_binding(
            credential_id=int(credential_id or 0),
            exchange_id=str(exchange_id or "").lower(),
            market_type=_norm_market_type(market_type),
            owner_type="pending_order",
            owner_id=order_id,
            user_id=int(user_id or 1),
            strategy_id=int(strategy_id),
            pending_order_id=order_id,
            strategy_run_id=int(run_id or 0),
            symbol=str(symbol or ""),
            signal_type=f"open_{_norm_side(pos_side)}",
        )
        if binding_id > 0:
            repo.register_identifiers(binding_id, list(identifiers), role="stop_loss")
    except Exception:
        logger.warning(
            "Native stop binding registration failed strategy=%s symbol=%s order_id=%s",
            strategy_id,
            symbol,
            order_id,
            exc_info=True,
        )


def _client_order_id_for_revision(strategy_id: int, leg_key: str, revision: int) -> str:
    digest = hashlib.blake2s(f"{strategy_id}:{leg_key}:{revision}".encode("utf-8"), digest_size=6).hexdigest()
    return f"qdsl{int(strategy_id)}r{int(revision)}-{digest}"


def _exchange_params(trading_config: Mapping[str, Any], exchange_config: Mapping[str, Any]) -> Dict[str, Any]:
    margin_mode = str(
        trading_config.get("margin_mode")
        or trading_config.get("marginMode")
        or exchange_config.get("margin_mode")
        or exchange_config.get("marginMode")
        or "cross"
    ).strip().lower()
    return {
        "margin_mode": "isolated" if margin_mode in ("isolated", "iso") else "cross",
        "leverage": float(trading_config.get("leverage") or exchange_config.get("leverage") or 1.0),
        "product_type": str(
            trading_config.get("product_type")
            or exchange_config.get("product_type")
            or exchange_config.get("productType")
            or "USDT-FUTURES"
        ),
        "margin_coin": str(
            trading_config.get("margin_coin")
            or exchange_config.get("margin_coin")
            or exchange_config.get("marginCoin")
            or "USDT"
        ),
    }


def _resolve_live_client(
    strategy_row: Mapping[str, Any],
    *,
    market_type: str,
    exchange_config: Optional[Mapping[str, Any]] = None,
) -> Tuple[Any, Dict[str, Any]]:
    from app.services.exchange_execution import resolve_exchange_config
    from app.services.live_trading.factory import create_client

    user_id = int(strategy_row.get("user_id") or 1)
    raw_cfg = dict(exchange_config) if exchange_config else _json_obj(strategy_row.get("exchange_config"))
    resolved = resolve_exchange_config(raw_cfg, user_id=user_id)
    client = create_client(resolved, market_type=_norm_market_type(market_type), user_id=user_id)
    return client, resolved


def _notify_failure(
    strategy_row: Mapping[str, Any],
    *,
    run_id: int,
    symbol: str,
    pos_side: str,
    market_type: str,
    operation: str,
    error: str,
    quantity: float,
    stop_price: float,
) -> None:
    try:
        from app.services.strategy_lifecycle import notify_native_stop_failure

        notify_native_stop_failure(
            strategy_id=int(strategy_row.get("id") or 0),
            strategy=dict(strategy_row),
            run_id=int(run_id or 0),
            symbol=symbol,
            pos_side=pos_side,
            market_type=market_type,
            operation=operation,
            error=error,
            quantity=quantity,
            stop_price=stop_price,
        )
    except Exception:
        logger.exception("Failed to send native stop failure notification strategy=%s", strategy_row.get("id"))


def _notify_missing(
    strategy_row: Mapping[str, Any],
    *,
    run_id: int,
    symbol: str,
    pos_side: str,
    market_type: str,
    order_id: str,
    quantity: float,
    stop_price: float,
) -> None:
    try:
        from app.services.strategy_lifecycle import notify_native_stop_missing

        notify_native_stop_missing(
            strategy_id=int(strategy_row.get("id") or 0),
            strategy=dict(strategy_row),
            run_id=int(run_id or 0),
            symbol=symbol,
            pos_side=pos_side,
            market_type=market_type,
            order_id=order_id,
            quantity=quantity,
            stop_price=stop_price,
        )
    except Exception:
        logger.exception("Failed to send native stop missing notification strategy=%s", strategy_row.get("id"))


def _notify_recovered(
    strategy_row: Mapping[str, Any],
    *,
    run_id: int,
    symbol: str,
    pos_side: str,
    market_type: str,
    previous_order_id: str,
    order_id: str,
    quantity: float,
    stop_price: float,
) -> None:
    try:
        from app.services.strategy_lifecycle import notify_native_stop_recovered

        notify_native_stop_recovered(
            strategy_id=int(strategy_row.get("id") or 0),
            strategy=dict(strategy_row),
            run_id=int(run_id or 0),
            symbol=symbol,
            pos_side=pos_side,
            market_type=market_type,
            previous_order_id=previous_order_id,
            order_id=order_id,
            quantity=quantity,
            stop_price=stop_price,
        )
    except Exception:
        logger.exception("Failed to send native stop recovered notification strategy=%s", strategy_row.get("id"))


def release_locking_spot_native_stop(
    *,
    strategy_id: int,
    client: Any,
    symbol: str,
    pos_side: str = "long",
) -> bool:
    """Cancel a spot native stop order that locks base balance before a sell/close."""
    if not native_stop_locks_spot_balance(client):
        return False
    leg_key = native_stop_leg_key(symbol, "spot", pos_side)
    state = load_native_stop_state(strategy_id)
    tracked = state["legs"].get(leg_key)
    if not isinstance(tracked, dict) or tracked.get("status") != "active":
        return False
    oid = str(tracked.get("order_id") or "")
    cid = str(tracked.get("client_order_id") or "")
    if not oid and not cid:
        return False
    try:
        cancel_native_protection_order(
            client,
            symbol=str(tracked.get("symbol") or symbol),
            market_type="spot",
            order_id=oid,
            client_order_id=cid,
            role="stop_loss",
        )
    except Exception as exc:
        if not is_native_protection_order_already_closed(exc):
            logger.error(
                "Failed to release locking spot native stop strategy=%s symbol=%s order_id=%s: %s",
                strategy_id,
                symbol,
                oid or cid,
                exc,
            )
            append_strategy_log(
                strategy_id,
                "error",
                f"Failed to cancel locking spot native stop before close: {symbol} ({oid or cid}): {exc}",
            )
            return False
    state["legs"].pop(leg_key, None)
    save_native_stop_state(strategy_id, state)
    append_strategy_log(
        strategy_id,
        "info",
        f"Released spot native stop before close: {symbol} order={oid or cid}",
    )
    return True


def sync_strategy_native_stops(
    strategy_id: int,
    *,
    client: Any = None,
    exchange_config: Optional[Mapping[str, Any]] = None,
    fallback_payload: Optional[Mapping[str, Any]] = None,
    fallback_symbol: str = "",
    fallback_pos_side: str = "",
    fallback_market_type: str = "",
    fallback_order_id: int = 0,
    run_id: int = 0,
    force_retry: bool = False,
    force_verify: bool = False,
    _verify_cache: Optional[Dict[Tuple[Any, ...], Any]] = None,
) -> Dict[str, Any]:
    """Reconcile exchange-native stop-loss orders against current live positions and protection state."""
    sid = int(strategy_id or 0)
    summary: Dict[str, Any] = {
        "placed": [],
        "updated": [],
        "rearmed": [],
        "cancelled": [],
        "failed": [],
        "skipped": [],
    }
    if sid <= 0:
        return summary
    strategy_row = _load_strategy_row(sid)
    if not strategy_row or str(strategy_row.get("execution_mode") or "").strip().lower() != "live":
        return summary

    trading_config = _json_obj(strategy_row.get("trading_config"))
    raw_ex_cfg = dict(exchange_config) if exchange_config else _json_obj(strategy_row.get("exchange_config"))
    exchange_id = str(
        raw_ex_cfg.get("exchange_id")
        or trading_config.get("exchange_id")
        or ""
    ).strip().lower()
    user_id = int(strategy_row.get("user_id") or 1)
    credential_id = int(
        credential_id_from_exchange_config(raw_ex_cfg)
        or trading_config.get("credential_id")
        or 0
    )

    lock_key = trade_execution_key(
        user_id=user_id,
        credential_id=credential_id,
        market_type="native_stop_sync",
        symbol=f"strategy:{sid}",
    )
    with trade_execution_lock(lock_key, timeout_sec=10.0):
        state = load_native_stop_state(sid)
        session_run_id, protection = _load_latest_session_protection(sid)
        effective_run_id = int(run_id or session_run_id or 0)
        positions = _load_open_positions(sid)

        # Build desired map keyed by canonical leg_key.
        desired: Dict[str, Dict[str, Any]] = {}
        fallback_leg = (
            native_stop_leg_key(fallback_symbol, fallback_market_type or strategy_row.get("market_type") or "swap", fallback_pos_side)
            if fallback_symbol and fallback_pos_side
            else ""
        )
        for pos in positions:
            pos_symbol = str(pos.get("symbol_canonical") or pos.get("symbol") or "").strip()
            pos_mt = _norm_market_type(pos.get("market_type") or strategy_row.get("market_type") or "swap")
            pos_side = _norm_side(pos.get("side") or "long")
            qty = abs(float(pos.get("size") or 0.0))
            entry_price = float(pos.get("entry_price") or 0.0)
            if not pos_symbol or qty <= 1e-12:
                continue
            leg_key = native_stop_leg_key(pos_symbol, pos_mt, pos_side)
            stop_price = 0.0
            stop_qty = qty
            if fallback_payload and leg_key == fallback_leg:
                fb_stop, _, _, _ = protection_prices_from_payload(
                    fallback_payload,
                    entry_price=entry_price,
                    pos_side=pos_side,
                )
                if fb_stop > 0:
                    stop_price = fb_stop
            session_state = _match_session_protection_state(
                protection, symbol=pos_symbol, market_type=pos_mt, pos_side=pos_side,
            )
            if session_state is not None and stop_price <= 0:
                stop_price, stop_qty = effective_stop_loss_target(session_state, position_qty=qty)
            elif session_state is not None and stop_price > 0 and session_state.trailing_active:
                # Never widen an already-active trailing stop on an entry fill fallback.
                sess_stop, sess_qty = effective_stop_loss_target(session_state, position_qty=qty)
                if sess_stop > 0:
                    tighter = max(stop_price, sess_stop) if pos_side == "long" else min(stop_price, sess_stop)
                    if tighter == sess_stop:
                        stop_price, stop_qty = sess_stop, sess_qty
            elif session_state is None and stop_price <= 0:
                # Evaluator may not have flushed strategy_v2_session yet after a recent fill
                # (or may be restarting); fall back to the latest entry order's protection spec
                # so periodic worker sync never cancels an active stop before the evaluator ticks.
                latest_oid, latest_payload = _latest_entry_pending_order(sid, pos_symbol, pos_side)
                if latest_payload:
                    ord_stop, _, _, _ = protection_prices_from_payload(
                        latest_payload, entry_price=entry_price, pos_side=pos_side,
                    )
                    if ord_stop > 0:
                        stop_price = ord_stop
                        if fallback_order_id <= 0 and leg_key == fallback_leg:
                            fallback_order_id = latest_oid
            if stop_price > 0 and stop_qty > 1e-12:
                desired[leg_key] = {
                    "symbol": pos_symbol,
                    "market_type": pos_mt,
                    "pos_side": pos_side,
                    "quantity": stop_qty,
                    "stop_price": stop_price,
                    "entry_price": entry_price,
                    "binding_order_id": int(fallback_order_id or 0) if leg_key == fallback_leg else 0,
                }

        all_leg_keys = list(dict.fromkeys([*state["legs"].keys(), *state["failed_legs"].keys(), *desired.keys()]))
        if not all_leg_keys:
            return summary

        clients_by_mt: Dict[str, Tuple[Any, Dict[str, Any]]] = {}
        if client is not None and fallback_market_type:
            clients_by_mt[_norm_market_type(fallback_market_type)] = (client, raw_ex_cfg)
        elif client is not None and len({item["market_type"] for item in desired.values()} | {
            _norm_market_type(v.get("market_type")) for v in state["legs"].values() if isinstance(v, dict)
        }) <= 1:
            only_mt = next(
                (item["market_type"] for item in desired.values()),
                next(
                    (_norm_market_type(v.get("market_type")) for v in state["legs"].values() if isinstance(v, dict)),
                    _norm_market_type(strategy_row.get("market_type") or "swap"),
                ),
            )
            clients_by_mt[only_mt] = (client, raw_ex_cfg)

        def get_client(mt: str) -> Tuple[Any, Dict[str, Any]]:
            norm_mt = _norm_market_type(mt)
            if norm_mt not in clients_by_mt:
                clients_by_mt[norm_mt] = _resolve_live_client(
                    strategy_row, market_type=norm_mt, exchange_config=raw_ex_cfg or None,
                )
            return clients_by_mt[norm_mt]

        verify_cache: Dict[Tuple[Any, ...], Any] = _verify_cache if _verify_cache is not None else {}
        dirty = False
        now = time.time()
        for leg_key in all_leg_keys:
            target = desired.get(leg_key)
            tracked = state["legs"].get(leg_key) if isinstance(state["legs"].get(leg_key), dict) else None
            failed = state["failed_legs"].get(leg_key) if isinstance(state["failed_legs"].get(leg_key), dict) else None

            mt = (
                target["market_type"]
                if target
                else _norm_market_type((tracked or failed or {}).get("market_type") or strategy_row.get("market_type"))
            )
            sym = (
                target["symbol"]
                if target
                else str((tracked or failed or {}).get("symbol") or "")
            )
            side = (
                target["pos_side"]
                if target
                else _norm_side((tracked or failed or {}).get("pos_side") or "long")
            )
            leg_ex_id = str((tracked or {}).get("exchange_id") or exchange_id or "").strip().lower()

            # Case 1: Position flat or no active stop desired -> cancel any leftover native stop.
            if target is None:
                if failed is not None:
                    state["failed_legs"].pop(leg_key, None)
                    dirty = True
                if tracked is None or tracked.get("status") != "active":
                    if tracked is not None:
                        state["legs"].pop(leg_key, None)
                        dirty = True
                    continue
                if client is None and leg_ex_id and not supports_native_stop_sync(leg_ex_id, mt):
                    state["legs"].pop(leg_key, None)
                    dirty = True
                    continue
                try:
                    c, resolved_cfg = get_client(mt)
                    ex_params = _exchange_params(trading_config, resolved_cfg)
                    cancel_native_protection_order(
                        c,
                        symbol=sym,
                        market_type=mt,
                        order_id=str(tracked.get("order_id") or ""),
                        client_order_id=str(tracked.get("client_order_id") or ""),
                        role="stop_loss",
                        margin_mode=str(tracked.get("margin_mode") or ex_params["margin_mode"]),
                        product_type=str(tracked.get("product_type") or ex_params["product_type"]),
                        margin_coin=str(tracked.get("margin_coin") or ex_params["margin_coin"]),
                    )
                except Exception as exc:
                    if not is_native_protection_order_already_closed(exc):
                        err_text = str(exc) or type(exc).__name__
                        prev_err = str((failed or {}).get("error") or "")
                        state["failed_legs"][leg_key] = {
                            "symbol": sym,
                            "market_type": mt,
                            "pos_side": side,
                            "quantity": float(tracked.get("quantity") or 0.0),
                            "stop_price": float(tracked.get("stop_price") or 0.0),
                            "operation": "cancel",
                            "error": err_text,
                            "failed_at": now,
                        }
                        dirty = True
                        summary["failed"].append(leg_key)
                        logger.error(
                            "Native stop cancel failed strategy=%s leg=%s order=%s: %s",
                            sid, leg_key, tracked.get("order_id") or tracked.get("client_order_id"), err_text,
                        )
                        if prev_err != err_text:
                            append_strategy_log(
                                sid, "error",
                                f"Native stop-loss cancel failed ({sym} {side} {mt}): {err_text}. "
                                "New entries/additions are paused until native stop sync recovers.",
                            )
                            _notify_failure(
                                strategy_row, run_id=effective_run_id, symbol=sym, pos_side=side,
                                market_type=mt, operation="cancel", error=err_text,
                                quantity=float(tracked.get("quantity") or 0.0),
                                stop_price=float(tracked.get("stop_price") or 0.0),
                            )
                        continue
                state["legs"].pop(leg_key, None)
                state["failed_legs"].pop(leg_key, None)
                verify_cache.pop(
                    _verify_cache_key(
                        user_id=user_id,
                        credential_id=credential_id,
                        exchange_id=leg_ex_id,
                        market_type=mt,
                        symbol=sym,
                    ),
                    None,
                )
                dirty = True
                summary["cancelled"].append(leg_key)
                append_strategy_log(
                    sid, "info",
                    f"Native stop-loss cancelled: {sym} {side} ({mt}) order={tracked.get('order_id') or tracked.get('client_order_id')}",
                )
                continue

            # Unsupported venue/market boundary (e.g. stock brokers or HTX spot).
            if client is None and leg_ex_id and not supports_native_stop_sync(leg_ex_id, mt):
                summary["skipped"].append(leg_key)
                if leg_ex_id == "htx" and mt == "spot" and not state["unsupported_logged"].get(leg_key):
                    state["unsupported_logged"][leg_key] = True
                    dirty = True
                    append_strategy_log(
                        sid, "warning",
                        f"Native stop-loss sync is not supported on {leg_ex_id}/{mt}; runtime stop-loss remains active for {sym}.",
                    )
                continue

            # Case 2: Already synced and unchanged -> throttled exchange liveness verification.
            rearmed_from_missing = False
            missing_order_ref = ""
            rearm_prev_rev = 0
            cache_key = _verify_cache_key(
                user_id=user_id,
                credential_id=credential_id,
                exchange_id=leg_ex_id,
                market_type=mt,
                symbol=sym,
            )
            if (
                tracked is not None
                and tracked.get("status") == "active"
                and (tracked.get("order_id") or tracked.get("client_order_id"))
                and _near(tracked.get("quantity", 0.0), target["quantity"], rel_tol=_QTY_REL_TOL, abs_tol=_QTY_ABS_TOL)
                and _near(tracked.get("stop_price", 0.0), target["stop_price"], rel_tol=_PRICE_REL_TOL, abs_tol=_PRICE_ABS_TOL)
            ):
                if leg_key in state["failed_legs"]:
                    state["failed_legs"].pop(leg_key, None)
                    dirty = True

                verify_interval = _verify_interval_sec()
                last_check_at = max(
                    float(tracked.get("verified_at") or 0.0),
                    float(tracked.get("verify_failed_at") or 0.0),
                    float(tracked.get("updated_at") or 0.0),
                )
                if not force_verify and verify_interval > 0 and (now - last_check_at) < verify_interval:
                    continue

                try:
                    if cache_key in verify_cache:
                        cached_result = verify_cache[cache_key]
                        if isinstance(cached_result, Exception):
                            raise cached_result
                        snapshot = cached_result
                    else:
                        c_verify, resolved_verify_cfg = get_client(mt)
                        v_params = _exchange_params(trading_config, resolved_verify_cfg)
                        snapshot = list_active_native_protection_orders(
                            c_verify,
                            symbol=sym,
                            market_type=mt,
                            product_type=str(tracked.get("product_type") or v_params["product_type"]),
                            margin_coin=str(tracked.get("margin_coin") or v_params["margin_coin"]),
                        )
                        verify_cache[cache_key] = snapshot
                except Exception as exc:
                    if cache_key not in verify_cache:
                        verify_cache[cache_key] = exc
                    err_text = redact_secrets(str(exc) or type(exc).__name__)
                    verify_failures = int(tracked.get("verify_failures") or 0) + 1
                    prev_verify_err = str(tracked.get("verify_error") or "")
                    updated_tracked = dict(tracked)
                    updated_tracked["verify_failures"] = verify_failures
                    updated_tracked["verify_failed_at"] = now
                    updated_tracked["verify_error"] = err_text
                    state["legs"][leg_key] = updated_tracked
                    dirty = True
                    logger.warning(
                        "Native stop liveness verify failed strategy=%s leg=%s attempt=%s: %s",
                        sid, leg_key, verify_failures, err_text,
                    )
                    alert_threshold = _verify_alert_failures()
                    if verify_failures == 1 or prev_verify_err != err_text or verify_failures == alert_threshold:
                        append_strategy_log(
                            sid, "warning",
                            f"Native stop-loss liveness verification failed ({sym} {side} {mt}, attempt {verify_failures}): "
                            f"{err_text}. Keeping tracked order {tracked.get('order_id') or tracked.get('client_order_id')} "
                            "without placing a duplicate; will retry on the next check interval.",
                        )
                    if verify_failures == alert_threshold:
                        _notify_failure(
                            strategy_row, run_id=effective_run_id, symbol=sym, pos_side=side,
                            market_type=mt, operation="verify",
                            error=f"Consecutive liveness check failures ({verify_failures}): {err_text}",
                            quantity=float(target["quantity"]), stop_price=float(target["stop_price"]),
                        )
                    continue

                active = is_native_protection_order_active(
                    snapshot,
                    order_id=str(tracked.get("order_id") or ""),
                    client_order_id=str(tracked.get("client_order_id") or ""),
                )
                if active is None:
                    updated_tracked = dict(tracked)
                    updated_tracked["verified_at"] = now
                    updated_tracked.pop("verify_failures", None)
                    updated_tracked.pop("verify_failed_at", None)
                    updated_tracked.pop("verify_error", None)
                    state["legs"][leg_key] = updated_tracked
                    dirty = True
                    verify_unsupported_key = f"verify:{leg_key}"
                    if not state["unsupported_logged"].get(verify_unsupported_key):
                        state["unsupported_logged"][verify_unsupported_key] = True
                        logger.info(
                            "Native stop liveness verify unsupported strategy=%s leg=%s reason=%s",
                            sid, leg_key, snapshot.reason,
                        )
                    continue

                if active is True:
                    updated_tracked = dict(tracked)
                    updated_tracked["verified_at"] = now
                    updated_tracked.pop("verify_failures", None)
                    updated_tracked.pop("verify_failed_at", None)
                    updated_tracked.pop("verify_error", None)
                    state["legs"][leg_key] = updated_tracked
                    dirty = True
                    continue

                # active is False: exchange confirmed stop is missing/inactive while position remains open.
                missing_order_ref = str(tracked.get("order_id") or tracked.get("client_order_id") or "")
                rearm_prev_rev = int(tracked.get("revision") or 0)
                rearmed_from_missing = True
                logger.warning(
                    "Native stop missing/inactive on exchange strategy=%s leg=%s order=%s qty=%s stop=%s; re-arming",
                    sid, leg_key, missing_order_ref, target["quantity"], target["stop_price"],
                )
                append_strategy_log(
                    sid, "warning",
                    f"Exchange-native stop-loss order missing or inactive on venue (externally cancelled/expired) "
                    f"while position remains open: {sym} {side} ({mt}) order={missing_order_ref} "
                    f"qty={target['quantity']:.12g} stop={target['stop_price']:.12g}. Attempting automatic re-arm.",
                )
                _notify_missing(
                    strategy_row, run_id=effective_run_id, symbol=sym, pos_side=side,
                    market_type=mt, order_id=missing_order_ref,
                    quantity=float(target["quantity"]), stop_price=float(target["stop_price"]),
                )
                state["legs"][leg_key] = {
                    **tracked,
                    "status": "missing",
                    "order_id": "",
                    "client_order_id": "",
                    "revision": rearm_prev_rev,
                }
                save_native_stop_state(sid, state)
                dirty = False
                tracked = state["legs"][leg_key]
                verify_cache.pop(cache_key, None)

            # Backoff identical unchanged retries unless forced or immediately re-arming a missing stop.
            if (
                not force_retry
                and not rearmed_from_missing
                and failed is not None
                and _near(failed.get("quantity", 0.0), target["quantity"], rel_tol=_QTY_REL_TOL, abs_tol=_QTY_ABS_TOL)
                and _near(failed.get("stop_price", 0.0), target["stop_price"], rel_tol=_PRICE_REL_TOL, abs_tol=_PRICE_ABS_TOL)
                and (now - float(failed.get("failed_at") or 0.0)) < _RETRY_BACKOFF_SEC
            ):
                summary["skipped"].append(leg_key)
                continue

            try:
                c, resolved_cfg = get_client(mt)
            except Exception as exc:
                err_text = redact_secrets(str(exc) or type(exc).__name__)
                prev_err = str((failed or {}).get("error") or "")
                op_name = "rearm" if rearmed_from_missing else "place"
                if rearmed_from_missing:
                    state["legs"].pop(leg_key, None)
                state["failed_legs"][leg_key] = {
                    "symbol": sym,
                    "market_type": mt,
                    "pos_side": side,
                    "quantity": target["quantity"],
                    "stop_price": target["stop_price"],
                    "operation": "connect",
                    "error": err_text,
                    "failed_at": now,
                }
                dirty = True
                summary["failed"].append(leg_key)
                logger.error("Native stop sync client error strategy=%s leg=%s: %s", sid, leg_key, err_text)
                if prev_err != err_text or rearmed_from_missing:
                    append_strategy_log(
                        sid, "error",
                        f"Native stop-loss sync failed ({sym} {side} {mt}): {err_text}. "
                        "New entries/additions are paused until native stop sync recovers.",
                    )
                    _notify_failure(
                        strategy_row, run_id=effective_run_id, symbol=sym, pos_side=side,
                        market_type=mt, operation=op_name, error=err_text,
                        quantity=target["quantity"], stop_price=target["stop_price"],
                    )
                continue

            ex_params = _exchange_params(trading_config, resolved_cfg)
            was_update = False

            # Case 3: Cancel outdated active stop before placing replacement (prevents duplicates).
            if tracked is not None and tracked.get("status") == "active" and (
                tracked.get("order_id") or tracked.get("client_order_id")
            ):
                was_update = True
                try:
                    cancel_native_protection_order(
                        c,
                        symbol=sym,
                        market_type=mt,
                        order_id=str(tracked.get("order_id") or ""),
                        client_order_id=str(tracked.get("client_order_id") or ""),
                        role="stop_loss",
                        margin_mode=str(tracked.get("margin_mode") or ex_params["margin_mode"]),
                        product_type=str(tracked.get("product_type") or ex_params["product_type"]),
                        margin_coin=str(tracked.get("margin_coin") or ex_params["margin_coin"]),
                    )
                except Exception as exc:
                    if not is_native_protection_order_already_closed(exc):
                        err_text = str(exc) or type(exc).__name__
                        prev_err = str((failed or {}).get("error") or "")
                        state["failed_legs"][leg_key] = {
                            "symbol": sym,
                            "market_type": mt,
                            "pos_side": side,
                            "quantity": target["quantity"],
                            "stop_price": target["stop_price"],
                            "operation": "replace_cancel",
                            "error": err_text,
                            "failed_at": now,
                        }
                        dirty = True
                        summary["failed"].append(leg_key)
                        logger.error(
                            "Native stop cancel-before-replace failed strategy=%s leg=%s: %s",
                            sid, leg_key, err_text,
                        )
                        if prev_err != err_text:
                            append_strategy_log(
                                sid, "error",
                                f"Native stop-loss update failed while cancelling old order ({sym} {side} {mt}): {err_text}. "
                                "New entries/additions are paused until native stop sync recovers.",
                            )
                            _notify_failure(
                                strategy_row, run_id=effective_run_id, symbol=sym, pos_side=side,
                                market_type=mt, operation="replace_cancel", error=err_text,
                                quantity=target["quantity"], stop_price=target["stop_price"],
                            )
                        continue
                # Old order is gone on exchange; persist removal before placing new order.
                prev_rev = int(tracked.get("revision") or 0)
                state["legs"][leg_key] = {
                    **tracked,
                    "status": "replacing",
                    "order_id": "",
                    "client_order_id": "",
                    "revision": prev_rev,
                }
                save_native_stop_state(sid, state)
                verify_cache.pop(cache_key, None)
                dirty = False

            prev_rev = int(
                rearm_prev_rev
                or (state["legs"].get(leg_key) or {}).get("revision")
                or (failed or {}).get("revision")
                or 0
            )
            # Reuse the same revision when retrying an identical failed placement for idempotency.
            if (
                not rearmed_from_missing
                and failed is not None
                and failed.get("operation") in ("place", "rearm")
                and int(failed.get("revision") or 0) > 0
                and _near(failed.get("quantity", 0.0), target["quantity"], rel_tol=_QTY_REL_TOL, abs_tol=_QTY_ABS_TOL)
                and _near(failed.get("stop_price", 0.0), target["stop_price"], rel_tol=_PRICE_REL_TOL, abs_tol=_PRICE_ABS_TOL)
            ):
                revision = int(failed["revision"])
            else:
                revision = prev_rev + 1

            request_cid = _client_order_id_for_revision(sid, leg_key, revision)
            req = NativeProtectionRequest(
                symbol=sym,
                pos_side=side,
                quantity=float(target["quantity"]),
                entry_price=float(target["entry_price"] or 0.0),
                stop_loss_price=float(target["stop_price"]),
                margin_mode=ex_params["margin_mode"],
                leverage=ex_params["leverage"],
                product_type=ex_params["product_type"],
                margin_coin=ex_params["margin_coin"],
                client_order_id=request_cid,
                market_type=mt,
            )
            try:
                responses = place_native_protection_orders(c, req)
                order_id_ack, client_id_ack, identifiers = extract_native_protection_order_ref(
                    responses, role="stop_loss",
                )
                if not responses or (not order_id_ack and not client_id_ack):
                    raise LiveTradingError("native_stop_order_not_acknowledged")
            except Exception as exc:
                err_text = redact_secrets(str(exc) or type(exc).__name__)
                prev_err = str((failed or {}).get("error") or "")
                op_name = "rearm" if rearmed_from_missing else "place"
                state["legs"].pop(leg_key, None)
                state["failed_legs"][leg_key] = {
                    "symbol": sym,
                    "market_type": mt,
                    "pos_side": side,
                    "quantity": target["quantity"],
                    "stop_price": target["stop_price"],
                    "operation": op_name,
                    "revision": revision,
                    "error": err_text,
                    "failed_at": now,
                }
                dirty = True
                summary["failed"].append(leg_key)
                logger.error(
                    "Native stop %s failed strategy=%s leg=%s qty=%s stop=%s: %s",
                    op_name, sid, leg_key, target["quantity"], target["stop_price"], err_text,
                )
                if prev_err != err_text or not failed or rearmed_from_missing:
                    action_label = "re-arm" if rearmed_from_missing else "placement"
                    append_strategy_log(
                        sid, "error",
                        f"Native stop-loss {action_label} failed ({sym} {side} {mt}, qty={target['quantity']:.12g}, "
                        f"stop={target['stop_price']:.12g}): {err_text}. "
                        "Runtime stop remains active, and new entries/additions are paused until native stop sync succeeds.",
                    )
                    _notify_failure(
                        strategy_row, run_id=effective_run_id, symbol=sym, pos_side=side,
                        market_type=mt, operation=op_name, error=err_text,
                        quantity=target["quantity"], stop_price=target["stop_price"],
                    )
                continue

            verify_cache.pop(cache_key, None)
            _register_stop_binding(
                strategy_id=sid,
                user_id=user_id,
                run_id=effective_run_id,
                symbol=sym,
                pos_side=side,
                market_type=mt,
                exchange_id=leg_ex_id or str(resolved_cfg.get("exchange_id") or "").lower(),
                credential_id=credential_id,
                binding_order_id=int(target.get("binding_order_id") or 0),
                identifiers=identifiers,
            )
            state["legs"][leg_key] = {
                "symbol": sym,
                "market_type": mt,
                "pos_side": side,
                "quantity": float(target["quantity"]),
                "stop_price": float(target["stop_price"]),
                "entry_price": float(target["entry_price"] or 0.0),
                "margin_mode": ex_params["margin_mode"],
                "product_type": ex_params["product_type"],
                "margin_coin": ex_params["margin_coin"],
                "exchange_id": leg_ex_id or str(resolved_cfg.get("exchange_id") or "").lower(),
                "credential_id": credential_id,
                "order_id": order_id_ack,
                "client_order_id": client_id_ack,
                "identifiers": identifiers,
                "status": "active",
                "revision": revision,
                "updated_at": now,
                "verified_at": now,
            }
            recovered = leg_key in state["failed_legs"]
            state["failed_legs"].pop(leg_key, None)
            dirty = True
            if rearmed_from_missing:
                summary["rearmed"].append(leg_key)
                append_strategy_log(
                    sid, "info",
                    f"Native stop-loss re-armed after external cancellation/expiry: {sym} {side} ({mt}) "
                    f"qty={target['quantity']:.12g} stop={target['stop_price']:.12g} "
                    f"prev={missing_order_ref} order={order_id_ack or client_id_ack}",
                )
                _notify_recovered(
                    strategy_row, run_id=effective_run_id, symbol=sym, pos_side=side,
                    market_type=mt, previous_order_id=missing_order_ref,
                    order_id=order_id_ack or client_id_ack,
                    quantity=float(target["quantity"]), stop_price=float(target["stop_price"]),
                )
            else:
                summary["updated" if was_update else "placed"].append(leg_key)
                verb = "updated" if was_update else "placed"
                recovery_note = " (recovered; new entries resumed)" if recovered else ""
                append_strategy_log(
                    sid, "info",
                    f"Native stop-loss {verb}: {sym} {side} ({mt}) qty={target['quantity']:.12g} "
                    f"stop={target['stop_price']:.12g} order={order_id_ack or client_id_ack}{recovery_note}",
                )

        if dirty:
            save_native_stop_state(sid, state)
    return summary


def sync_native_stop_after_live_fill(
    *,
    strategy_id: int,
    client: Any,
    payload: Mapping[str, Any],
    symbol: str,
    signal_type: str,
    exchange_config: Mapping[str, Any],
    market_type: str,
    order_id: int,
    run_id: int = 0,
) -> Dict[str, Any]:
    """Run immediate native stop sync after a live fill commits to qd_strategy_positions."""
    sig = str(signal_type or "").strip().lower()
    pos_side = "short" if "short" in sig else "long"
    is_entry = sig in {"open_long", "add_long", "open_short", "add_short"}
    return sync_strategy_native_stops(
        int(strategy_id),
        client=client,
        exchange_config=exchange_config,
        fallback_payload=payload if is_entry else None,
        fallback_symbol=str(symbol or ""),
        fallback_pos_side=pos_side,
        fallback_market_type=str(market_type or "swap"),
        fallback_order_id=int(order_id or 0),
        run_id=int(run_id or 0),
        force_retry=True,
    )


def sync_running_strategies_native_stops(*, limit: int = 100) -> int:
    """Periodic trading-worker reconciliation pass for live strategies needing native stop sync."""
    with get_db_connection() as db:
        cur = db.cursor()
        cur.execute(
            """
            SELECT DISTINCT s.id
            FROM qd_strategies_trading s
            WHERE s.execution_mode = 'live'
              AND (
                  s.status = 'running'
                  OR EXISTS (
                      SELECT 1 FROM strategy_runtime_state st
                      WHERE st.strategy_id = s.id
                        AND st.strategy_run_id = 0
                        AND st.state_key = %s
                        AND (
                            COALESCE(st.state_json->'legs', '{}'::jsonb) <> '{}'::jsonb
                            OR COALESCE(st.state_json->'failed_legs', '{}'::jsonb) <> '{}'::jsonb
                        )
                  )
              )
            ORDER BY s.id ASC
            LIMIT %s
            """,
            (NATIVE_STOP_STATE_KEY, int(limit)),
        )
        strategy_ids = [int(row["id"]) for row in (cur.fetchall() or []) if row.get("id")]
        cur.close()
    synced = 0
    verify_cache: Dict[Tuple[Any, ...], Any] = {}
    for sid in strategy_ids:
        try:
            result = sync_strategy_native_stops(sid, _verify_cache=verify_cache)
            if any(result[k] for k in ("placed", "updated", "rearmed", "cancelled", "failed")):
                synced += 1
        except Exception:
            logger.warning("Periodic native stop sync failed strategy=%s", sid, exc_info=True)
    return synced
