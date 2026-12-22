"""Keep every open position tied to the protection its own orders asked for.

Positions belong to the strategy and outlive a run, while protection state is
saved per run. Saved state is reused only for the very same position. Any other
change is traced through the fill ledger to the orders that made the position,
because an order from an earlier run can fill at any time.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import pandas as pd

from app.services.strategy_runtime.state import RuntimeStateUnavailableError
from app.services.strategy_v2.instruments import parse_instrument
from app.services.strategy_v2.protection import ProtectionEngine, ProtectionSpec, ProtectionState
from app.utils.db import get_db_connection

# shortcut: longer histories are judged by their newest fills, raise it if one leg needs more
_MAX_FILLS = 1000


def load_previous_session(strategy_id: int, strategy_run_id: int) -> dict[str, Any]:
    """Return the session saved by the newest earlier run that has one."""
    try:
        with get_db_connection() as db:
            cur = db.cursor()
            cur.execute(
                """
                SELECT state_json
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
        return dict(state)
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


@dataclass(frozen=True)
class LegFill:
    """One recorded fill of a position leg, with the order that caused it."""

    entry: bool
    quantity: float
    price: float
    age_seconds: float
    order_id: int
    run_id: int
    order_known: bool
    order_filled: bool
    spec: ProtectionSpec | None
    reason: str = ""


def load_leg_fills(
    strategy_id: int, strategy_run_id: int, key: str, side: str, *, virtual: bool,
) -> tuple[list[LegFill], int]:
    """Return a leg's fills, newest first, and this run's newest protected entry order.

    The run comes from the order: the venue may report an old order's fill under the new run.
    """
    from app.services.live_trading.records import normalize_strategy_symbol
    from app.services.pending_orders.fill_records import spot_position_fill_quantity
    from app.services.virtual_trading import _symbol_aliases

    symbol = parse_instrument(key.rsplit("::", 1)[0]).symbol
    symbols = [*_symbol_aliases(symbol), str(normalize_strategy_symbol(symbol)).upper()]
    entries = [f"open_{side}", f"add_{side}"]
    table = "qd_strategy_virtual_trades" if virtual else "qd_strategy_trades"
    breakdown = "NULL" if virtual else "t.commission_breakdown"
    try:
        with get_db_connection() as db:
            cur = db.cursor()
            cur.execute(
                f"""
                SELECT t.type, t.amount, t.price, t.market_type, t.symbol, t.close_reason,
                       {breakdown} AS fees, t.pending_order_id,
                       EXTRACT(EPOCH FROM (NOW() - t.created_at)) AS age_seconds,
                       po.id AS order_id, po.strategy_run_id AS run_id, po.status AS order_status,
                       NULLIF(po.payload_json, '')::jsonb -> 'protection' AS protection
                FROM {table} t
                LEFT JOIN pending_orders po ON po.id = t.pending_order_id AND po.strategy_id = t.strategy_id
                WHERE t.strategy_id = %s AND t.type = ANY(%s)
                  AND UPPER(split_part(COALESCE(NULLIF(t.symbol_canonical, ''), t.symbol), ':', 1)) = ANY(%s)
                ORDER BY t.id DESC
                LIMIT {_MAX_FILLS}
                """,
                (int(strategy_id), [*entries, f"reduce_{side}", f"close_{side}"], symbols),
            )
            rows = cur.fetchall() or []
            cur.execute(
                """
                SELECT COALESCE(MAX(id), 0) AS id FROM pending_orders
                WHERE strategy_id = %s AND strategy_run_id = %s AND signal_type = ANY(%s)
                  AND UPPER(split_part(symbol, ':', 1)) = ANY(%s)
                  AND COALESCE(NULLIF(payload_json, '')::jsonb -> 'protection', '{}'::jsonb) <> '{}'::jsonb
                """,
                (int(strategy_id), int(strategy_run_id), entries, symbols),
            )
            own_order_id = int((cur.fetchone() or {}).get("id") or 0)
            cur.close()
        fills = []
        for row in rows:
            fees, protection = (
                json.loads(value) if isinstance(value, str) else value
                for value in (row["fees"], row["protection"])
            )
            fills.append(LegFill(
                entry=row["type"] in entries,
                quantity=spot_position_fill_quantity(
                    market_type=row["market_type"], symbol=row["symbol"], signal_type=row["type"],
                    gross_quantity=row["amount"], fees_by_ccy=fees or {},
                ),
                price=float(row["price"] or 0.0),
                age_seconds=max(0.0, float(row["age_seconds"] or 0.0)),
                order_id=int(row["pending_order_id"] or 0),
                run_id=int(row["run_id"] or 0),
                order_known=row["order_id"] is not None,
                order_filled=row["order_status"] == "filled",
                spec=ProtectionSpec.from_value(protection),
                reason=str(row["close_reason"] or ""),
            ))
        return fills, own_order_id
    except Exception as exc:
        raise RuntimeStateUnavailableError() from exc


@dataclass(frozen=True)
class Resolution:
    """The protection of one open leg; ``problem`` says why it could not be determined."""

    state: ProtectionState | None = None
    problem: str = ""
    continues: bool = False


def resolve_leg(
    key: str,
    position: Mapping[str, Any],
    fills: Sequence[LegFill],
    recorded: Mapping[str, Any] | None = None,
    saved: ProtectionState | None = None,
    saved_spec: ProtectionSpec | None = None,
) -> Resolution:
    """Trace an open leg back to a saved position, or to flat, and take its orders' protection."""
    if saved is None or not recorded or recorded.get("side") != position["side"] or saved.side != position["side"]:
        recorded = None
    if position["avg_cost"] <= 0:
        return Resolution(problem="it has no entry price")
    newer, continues, complete = _fills_since(recorded, position, fills)
    entries = [fill for fill in newer if fill.entry]
    if not continues and not complete:
        if not entries or not entries[0].spec:
            if entries and all(fill.order_known and not fill.spec for fill in fills if fill.entry):
                return Resolution()  # No order on this leg ever asked for protection.
            return Resolution(problem="its size does not match the recorded fills")
        entries = [fill for fill in entries if fill.order_known]
    # Like the runtime, the last protected order placed decides, not the last one filled.
    protected = max((fill for fill in entries if fill.spec), key=lambda fill: fill.order_id, default=None)
    if any(not fill.order_known and (not fill.order_id or not protected or fill.order_id > protected.order_id)
           for fill in entries):
        return Resolution(problem="an order that opened it is no longer on record", continues=continues)
    spec = protected.spec if protected else (saved_spec or saved.spec) if continues else None
    if spec is None:
        return Resolution()

    now = pd.Timestamp.now(tz="UTC")
    if continues:
        state = ProtectionState.from_metadata(saved.metadata())
        if entries:
            state.apply_scale_in(entry_price=position["avg_cost"], fill_price=entries[0].price, spec=spec,
                                 scaled_at=now - pd.Timedelta(seconds=entries[0].age_seconds))
    else:
        opened = entries[0 if spec.trailing_rebase_on_scale_in else -1]
        state = ProtectionState.open(symbol=key, side=position["side"], entry_price=position["avg_cost"], spec=spec,
                                     opened_at=now - pd.Timedelta(seconds=opened.age_seconds))
    for fill in newer:
        if fill.entry:
            break
        # A completed partial exit is spent; it must not fire again on the rest.
        if fill.order_filled and fill.reason in spec.enabled_reasons() and spec.exit_fraction_for(fill.reason) < 1:
            state.disabled_reasons.add(fill.reason)
    if not state.has_active_protection:
        return Resolution(continues=continues)
    if ("stop_loss" in spec.enabled_reasons() - state.disabled_reasons
            and ProtectionEngine._stop_trigger(state) is None):
        return Resolution(state, "its stop price is not on the losing side of the entry price", continues)
    return Resolution(state, continues=continues)


def _fills_since(recorded, position, fills) -> tuple[list[LegFill], bool, bool]:
    """Undo fills from the newest until the recorded position (continues) or flat (complete)."""
    amount, cost, newer = position["amount"], position["avg_cost"], []

    def reached() -> bool:
        return bool(recorded) and _near(amount, recorded.get("amount")) and _near(cost, recorded.get("avg_cost"))

    for fill in fills:
        if reached():
            return newer, True, False
        newer.append(fill)
        if not fill.entry:
            amount += fill.quantity
            continue
        before = amount - fill.quantity
        if before <= max(2e-8, fill.quantity * 1e-6):
            return newer, False, _near(amount, fill.quantity)
        amount, cost = before, (amount * cost - fill.quantity * fill.price) / before
    return newer, reached(), False


class PositionProtection:
    """Checks each open leg whenever it changes and settles which protection it has."""

    def __init__(self, session, strategy_id: int, strategy_run_id: int, saved: Mapping[str, Any] | None,
                 *, virtual: bool) -> None:
        self._session, self._ids, self._virtual = session, (int(strategy_id), int(strategy_run_id)), virtual
        # None means a new run, which has saved nothing itself yet.
        self._source, self._adopting = saved, saved is None
        self._starting: set[str] | None = None
        self._seen: dict[str, dict[str, Any]] = {}
        self._suspects: dict[str, dict[str, Any]] = {}
        # Saved with the session, so a restart cannot mistake an unknown stop for a known one.
        self.unresolved: dict[str, str] = {}

    def check(self, positions: Mapping[str, Mapping[str, Any]]) -> tuple[list[str], dict[str, str]]:
        """Settle changed legs; return those given protection here and new unresolved ones."""
        known_problems = {key: text for key, text in self.unresolved.items() if key not in self._suspects}
        held = held_positions(positions)
        changed = [key for key, position in held.items() if position != self._seen.get(key)]
        given: list[str] = []
        problems: dict[str, str] = {}
        if changed:
            current = dict(self._session.session_snapshot().get("protection") or {})
            if self._source is None and self._starting is None:
                self._source = load_previous_session(*self._ids).get("protection") or {}
            edited = {name: dict(current.get(name) or {}) for name in ("specs", "states", "exitTargets", "exitReasons",
                                                                     "exitOrders")}
            edited["exitPending"] = list(current.get("exitPending") or ())
            before = json.dumps(edited, sort_keys=True, default=str)
            for key in changed:
                starting = self._starting is None or key in self._starting
                source = self._source if starting else {**current, "unresolved": known_problems}
                problem = self._settle(key, held[key], source, edited, starting)
                if problem:
                    problems[key] = problem
                elif key in edited["specs"] and edited["specs"][key] != (current.get("specs") or {}).get(key):
                    given.append(key)
            if json.dumps(edited, sort_keys=True, default=str) != before:
                self._session.restore_protection_snapshot(edited)
        # Entries wait at once, but a fill recorded between two reads is not worth an alarm.
        announced = {key: text for key, text in problems.items() if self._suspects.get(key) == held[key]}
        self._suspects = {key: held[key] for key in problems if key not in announced}
        self.unresolved = {
            **{key: text for key, text in self.unresolved.items() if key in held and key not in changed}, **problems,
        }
        self._seen = {key: position for key, position in held.items() if key not in self._suspects}
        self._starting = {key for key in self._suspects if self._starting is None or key in self._starting}
        return given, announced

    def _settle(self, key, position, source, edited, starting) -> str:
        adopting = starting and self._adopting
        spec = ProtectionSpec.from_value((source.get("specs") or {}).get(key))
        raw_state = (source.get("states") or {}).get(key)
        saved = ProtectionState.from_metadata(raw_state) if spec and raw_state else None
        if saved and adopting and key in (source.get("exitPending") or ()):
            # Order references are scoped to the old run, so re-arm its unfinished
            # exit. The order gateway still blocks a duplicate while one is in flight.
            saved.disabled_reasons.discard((source.get("exitReasons") or {}).get(key))
        recorded = (source.get("positions") or {}).get(key) if saved else None
        same = bool(recorded) and recorded.get("side") == position["side"] == saved.side and _same(
            recorded.get("avg_cost"), position["avg_cost"])
        problem = str((source.get("unresolved") or {}).get(key) or "")
        if same and _same(recorded.get("amount"), position["amount"]):
            if adopting:
                self._apply(key, source, edited, spec, saved, adopting, True)
            return problem
        if same and not adopting and float(recorded["amount"]) > position["amount"]:
            return problem  # Only reduced: the session tracks its own exits.
        fills, own_order_id = load_leg_fills(*self._ids, key, position["side"], virtual=self._virtual)
        newest = next((fill for fill in fills if fill.entry), None)
        if not starting and spec and (newest is None or newest.run_id == self._ids[1] or (
            newest.order_known and own_order_id > newest.order_id
        )):
            return ""  # This run placed the order and already holds its protection.
        result = resolve_leg(key, position, fills, recorded, saved, spec)
        if result.state:
            self._apply(key, source, edited, result.state.spec, result.state, adopting, result.continues)
        elif result.problem and result.continues:
            # A known stop outlives an unknown addition to the same position.
            self._apply(key, source, edited, spec, saved, adopting, True)
        elif not (result.problem and recorded and not adopting):
            self._drop(key, edited)
        return result.problem

    @staticmethod
    def _drop(key, edited) -> None:
        for name in ("specs", "states", "exitTargets", "exitReasons", "exitOrders"):
            edited[name].pop(key, None)
        edited["exitPending"] = [item for item in edited["exitPending"] if item != key]

    def _apply(self, key, source, edited, spec, state, adopting, continues) -> None:
        if adopting or not continues:
            self._drop(key, edited)
        if adopting and continues and (source.get("exitReasons") or {}).get(key) not in state.disabled_reasons:
            for name in ("exitTargets", "exitReasons"):
                if key in (source.get(name) or {}):
                    edited[name][key] = source[name][key]
        edited["specs"][key], edited["states"][key] = spec.metadata(), state.metadata()


def _same(left: Any, right: Any) -> bool:
    try:
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=0.0) and float(right) > 0
    except (TypeError, ValueError):
        return False


def _near(left: Any, right: Any) -> bool:
    """Equal up to the rounding of the ledger's eight decimals."""
    return math.isclose(float(left or 0.0), float(right or 0.0), rel_tol=1e-6, abs_tol=2e-8)
