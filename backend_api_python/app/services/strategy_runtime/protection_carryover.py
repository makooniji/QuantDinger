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
from app.utils.logger import get_logger

logger = get_logger(__name__)

# shortcut: longer histories are judged by their newest fills, raise it if one leg needs more
_MAX_FILLS = 1000

UNKNOWN_PROTECTION_MODES = frozenset({"pause_only", "emergency_stop_loss", "auto_close"})


@dataclass(frozen=True)
class UnknownProtectionPolicy:
    """Configurable emergency response when a position's original stop cannot be proven."""

    mode: str = "pause_only"
    stop_loss_pct: float = 0.0

    def metadata(self) -> dict[str, Any]:
        return {
            "unknown_protection_mode": self.mode,
            "unknown_protection_stop_loss_pct": self.stop_loss_pct,
        }


def parse_unknown_protection_policy(
    config: Mapping[str, Any] | None,
    *,
    strict: bool = True,
) -> UnknownProtectionPolicy:
    """Validate and normalize unknown-protection emergency settings from deployment or runtime config."""
    source = config if isinstance(config, Mapping) else {}
    raw_mode = source.get("unknown_protection_mode")
    if raw_mode is None or str(raw_mode).strip() == "":
        raw_mode = source.get("unknownProtectionMode")
    mode = str(raw_mode or "pause_only").strip().lower()
    if mode not in UNKNOWN_PROTECTION_MODES:
        if strict:
            raise ValueError("strategyV2.invalidUnknownProtectionPolicy")
        logger.error("Invalid unknown_protection_mode=%r; falling back to pause_only", raw_mode)
        return UnknownProtectionPolicy()

    raw_pct = source.get("unknown_protection_stop_loss_pct")
    if raw_pct is None:
        raw_pct = source.get("unknownProtectionStopLossPct")
    pct = 0.0
    if raw_pct is not None and str(raw_pct).strip() != "":
        if isinstance(raw_pct, bool):
            if strict:
                raise ValueError("strategyV2.invalidUnknownProtectionPolicy")
            logger.error("Invalid boolean unknown_protection_stop_loss_pct; falling back to pause_only")
            return UnknownProtectionPolicy()
        try:
            pct = float(raw_pct)
        except (TypeError, ValueError) as exc:
            if strict:
                raise ValueError("strategyV2.invalidUnknownProtectionPolicy") from exc
            logger.error("Invalid unknown_protection_stop_loss_pct=%r; falling back to pause_only", raw_pct)
            return UnknownProtectionPolicy()
        if not math.isfinite(pct) or pct < 0.0 or pct >= 1.0:
            if strict:
                raise ValueError("strategyV2.invalidUnknownProtectionPolicy")
            logger.error("Out-of-range unknown_protection_stop_loss_pct=%r; falling back to pause_only", raw_pct)
            return UnknownProtectionPolicy()

    if mode == "emergency_stop_loss" and not (0.0 < pct < 1.0):
        if strict:
            raise ValueError("strategyV2.invalidUnknownProtectionPolicy")
        logger.error(
            "unknown_protection_mode=emergency_stop_loss requires 0 < unknown_protection_stop_loss_pct < 1; "
            "falling back to pause_only",
        )
        return UnknownProtectionPolicy()

    return UnknownProtectionPolicy(mode=mode, stop_loss_pct=pct if mode == "emergency_stop_loss" else 0.0)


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
                 *, virtual: bool, policy: UnknownProtectionPolicy | None = None) -> None:
        self._session, self._ids, self._virtual = session, (int(strategy_id), int(strategy_run_id)), virtual
        self.policy = policy if isinstance(policy, UnknownProtectionPolicy) else UnknownProtectionPolicy()
        # None means a new run, which has saved nothing itself yet.
        self._source, self._adopting = saved, saved is None
        self._starting: set[str] | None = None
        self._seen: dict[str, dict[str, Any]] = {}
        self._suspects: dict[str, dict[str, Any]] = {}
        # Saved with the session, so a restart cannot mistake an unknown stop for a known one.
        self.unresolved: dict[str, str] = {}
        self.emergency_actions: dict[str, dict[str, Any]] = {}
        self.auto_close_legs: dict[str, str] = {}

    def check(self, positions: Mapping[str, Mapping[str, Any]]) -> tuple[list[str], dict[str, str]]:
        """Settle changed legs; return those given protection here and new unresolved ones."""
        known_problems = {key: text for key, text in self.unresolved.items() if key not in self._suspects}
        held = held_positions(positions)
        changed = [key for key, position in held.items() if position != self._seen.get(key)]
        given: list[str] = []
        problems: dict[str, str] = {}
        restored_actions: dict[str, dict[str, Any]] = {}
        current: dict[str, Any] = {}
        edited: dict[str, Any] | None = None
        before = ""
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
                source = self._source if starting else {
                    **current,
                    "unresolved": known_problems,
                    "emergencyActions": dict(self.emergency_actions),
                }
                problem = self._settle(key, held[key], source, edited, starting)
                if problem:
                    problems[key] = problem
                    prior = (source.get("emergencyActions") or {}).get(key)
                    if (
                        (starting and isinstance(prior, Mapping) and self._action_matches_policy(prior, key, edited))
                        or (
                            not starting
                            and key in known_problems
                            and isinstance(prior, Mapping)
                            and self._action_matches_policy(prior, key, edited)
                        )
                    ):
                        restored_actions[key] = dict(prior)
                elif key in edited["specs"] and edited["specs"][key] != (current.get("specs") or {}).get(key):
                    given.append(key)
        # Entries wait at once, but a fill recorded between two reads is not worth an alarm.
        announced = {
            key: text for key, text in problems.items()
            if key not in restored_actions and self._suspects.get(key) == held[key]
        }
        applied_actions: dict[str, dict[str, Any]] = {}
        if announced:
            if edited is None:
                current = dict(self._session.session_snapshot().get("protection") or {})
                edited = {name: dict(current.get(name) or {}) for name in ("specs", "states", "exitTargets",
                                                                         "exitReasons", "exitOrders")}
                edited["exitPending"] = list(current.get("exitPending") or ())
                before = json.dumps(edited, sort_keys=True, default=str)
            for key, problem in announced.items():
                applied_actions[key] = self._apply_emergency_policy(
                    key, held[key], positions.get(key) or {}, problem, edited,
                )
        if edited is not None and json.dumps(edited, sort_keys=True, default=str) != before:
            self._session.restore_protection_snapshot(edited)

        self._suspects = {
            key: held[key] for key in problems
            if key not in announced and key not in restored_actions
        }
        self.unresolved = {
            **{key: text for key, text in self.unresolved.items() if key in held and key not in changed},
            **problems,
        }
        self.emergency_actions = {
            **{key: action for key, action in self.emergency_actions.items() if key in held and key not in changed},
            **restored_actions,
            **applied_actions,
        }
        self.auto_close_legs = {
            key: self.unresolved[key]
            for key, action in self.emergency_actions.items()
            if key in held and key in self.unresolved and action.get("mode") == "auto_close"
        }
        self._seen = {key: position for key, position in held.items() if key not in self._suspects}
        self._starting = {key for key in self._suspects if self._starting is None or key in self._starting}
        return given, announced

    def _action_matches_policy(self, prior: Mapping[str, Any], key: str, edited: Mapping[str, Any]) -> bool:
        prior_mode = str(prior.get("mode") or "").strip().lower()
        if prior_mode != self.policy.mode:
            return False
        if self.policy.mode == "emergency_stop_loss":
            try:
                prior_pct = float(prior.get("stop_loss_pct") or 0.0)
            except (TypeError, ValueError):
                return False
            return math.isclose(prior_pct, self.policy.stop_loss_pct, rel_tol=1e-9, abs_tol=1e-12) and (
                key in (edited.get("states") or {})
            )
        return True

    def _apply_emergency_policy(
        self,
        key: str,
        position: Mapping[str, Any],
        raw_position: Mapping[str, Any],
        problem: str,
        edited: dict[str, Any],
    ) -> dict[str, Any]:
        mode = self.policy.mode
        if mode == "emergency_stop_loss":
            anchor = float(position.get("avg_cost") or 0.0)
            if anchor <= 0:
                anchor = float(raw_position.get("last_price") or 0.0)
            if anchor > 0:
                spec = ProtectionSpec(stop_loss_pct=self.policy.stop_loss_pct)
                state = ProtectionState.open(
                    symbol=key,
                    side=str(position.get("side") or "long"),
                    entry_price=anchor,
                    spec=spec,
                    opened_at=pd.Timestamp.now(tz="UTC"),
                )
                stop_price = float(ProtectionEngine._stop_trigger(state) or 0.0)
                if stop_price > 0:
                    self._drop(key, edited)
                    edited["specs"][key] = spec.metadata()
                    edited["states"][key] = state.metadata()
                    return {
                        "mode": "emergency_stop_loss",
                        "reason": problem,
                        "stop_loss_pct": self.policy.stop_loss_pct,
                        "stop_price": stop_price,
                        "entry_price": anchor,
                        "action": "emergency_stop_attached",
                    }
            return {
                "mode": "pause_only",
                "configured_mode": "emergency_stop_loss",
                "reason": problem,
                "action": "fallback_pause_no_price",
            }
        if mode == "auto_close":
            self._drop(key, edited)
            return {
                "mode": "auto_close",
                "reason": problem,
                "action": "auto_close_queued",
            }
        return {
            "mode": "pause_only",
            "reason": problem,
            "action": "entries_paused",
        }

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
