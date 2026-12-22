"""A new run adopts protection only for the position the previous run was protecting."""

import threading
from unittest.mock import Mock

import pandas as pd
import pytest

from app.services import distributed_runtime_host as host_module
from app.services.strategy_runtime import state as state_module
from app.services.strategy_runtime import protection_carryover as module
from app.services.strategy_runtime.protection_carryover import LegFill, PositionProtection, held_positions, resolve_leg
from app.services.strategy_v2 import StrategyV2LiveSession
from app.services.strategy_v2.protection import ProtectionSpec, ProtectionState
from tests.test_distributed_runtime_host import _running_host

ENTRY = 100.0
SPOT = "Crypto:BTC/USDT@spot"
SWAP = "Crypto:BTC/USDT@swap"


def _session(symbol=SPOT, protection="stop_loss_price=90, take_profit_price=130, trailing_stop_pct=0.05,"
             " trailing_activation_pct=0.1", target=1.0):
    code = f'''
def initialize(context):
    g.symbol = "{symbol}"
    context.set_universe([g.symbol])
    context.subscribe(frequency="4h")

def handle_data(context, data):
    if get_position(g.symbol).amount == 0:
        order_target_percent(g.symbol, {target}, reason="entry", {protection})
'''
    frame = pd.DataFrame(
        [(100, 101, 99, 100, 1000)], columns=["open", "high", "low", "close", "volume"],
        index=pd.date_range("2026-01-01", periods=1, freq="4h"),
    )
    session = StrategyV2LiveSession(code=code, frames={symbol: frame}, initial_capital=10_000)
    session.process({symbol: frame})
    return session


def _position(side="long", amount=2.0, avg_cost=ENTRY):
    return {"side": side, "amount": amount, "avg_cost": avg_cost, "last_price": avg_cost}


OLD_RUN, NEW_RUN = 1, 2


def _fill(quantity=2.0, price=ENTRY, *, entry=True, order=1, run=OLD_RUN, known=True, filled=True, reason="",
          age=60.0, **protection):
    return LegFill(entry, quantity, price, age, order, run, known, filled, ProtectionSpec.from_value(protection), reason)


@pytest.fixture
def ledger(monkeypatch):
    """The recorded fills, newest first, and the newest protected order of the current run."""
    values = {"fills": [], "own": 0, "previous": {}}
    monkeypatch.setattr(module, "load_leg_fills", lambda *_a, **_k: (values["fills"], values["own"]))
    monkeypatch.setattr(module, "load_previous_session", lambda *_a: values["previous"])
    return values


def _restart(ledger, session, symbol, position):
    ledger["previous"] = session.session_snapshot()
    restarted = _session(symbol)
    # The new run has not placed an order, so drop the spec its own entry produced.
    restarted.restore_protection_snapshot({})
    protection = PositionProtection(restarted, 7, NEW_RUN, None, virtual=False)
    protection.check({symbol: position})
    protection.check({symbol: position})
    restarted.synchronize_positions({symbol: position})
    return restarted, protection.unresolved


def test_all_protection_state_survives_a_new_run(ledger):
    session = _session()
    session.synchronize_positions({SPOT: _position()})
    assert session.evaluate_protections({SPOT: 120.0}) == []  # arms the trailing stop at 114

    restarted, unresolved = _restart(ledger, session, SPOT, _position())

    assert unresolved == {}
    assert restarted.evaluate_protections({SPOT: 115.0}) == []
    exits = restarted.evaluate_protections({SPOT: 113.0})
    assert [(item.reason, item.value) for item in exits] == [("trailing_stop", 0.0)]


def test_short_swap_stop_survives_and_closes_after_a_gap_through_the_stop(ledger):
    session = _session(SWAP, "stop_loss_price=110", -1.0)
    session.synchronize_positions({SWAP: _position("short")})
    restarted, _ = _restart(ledger, session, SWAP, _position("short"))
    assert restarted.evaluate_protections({SWAP: 109.0}) == []
    assert [item.reason for item in restarted.evaluate_protections({SWAP: 140.0})] == ["stop_loss"]


@pytest.mark.parametrize("position", [
    _position(amount=1.0),
    _position(amount=3.0, avg_cost=104.0),
    _position(avg_cost=101.0),
    _position(side="short"),
], ids=["reduced", "scaled-in", "reopened", "reversed"])
def test_changed_position_without_recorded_fills_never_gets_the_old_stop(ledger, position):
    session = _session()
    session.synchronize_positions({SPOT: _position()})
    restarted, unresolved = _restart(ledger, session, SPOT, position)
    assert list(unresolved) == [SPOT]
    assert restarted.evaluate_protections({SPOT: 1.0}) == []


def test_scale_in_seen_by_the_old_run_is_still_the_same_position(ledger):
    session = _session()
    session.synchronize_positions({SPOT: _position()})
    session.synchronize_positions({SPOT: _position(amount=3.0, avg_cost=104.0)})
    restarted, unresolved = _restart(ledger, session, SPOT, _position(amount=3.0, avg_cost=104.0))
    assert unresolved == {}
    assert [item.reason for item in restarted.evaluate_protections({SPOT: 89.0})] == ["stop_loss"]


def test_other_market_type_and_hedge_leg_do_not_match(ledger):
    session = _session(SWAP)
    session.synchronize_positions({SWAP: _position()})
    for key in (SPOT, f"{SWAP}::long", "Crypto:BTC/USDT@okx:swap"):
        ledger["previous"] = session.session_snapshot()
        restarted = _session(SWAP)
        restarted.restore_protection_snapshot({})
        protection = PositionProtection(restarted, 7, NEW_RUN, None, virtual=False)
        protection.check({key: _position()})
        assert list(protection.unresolved) == [key]
        assert restarted.session_snapshot()["protection"]["specs"] == {}


LONG = held_positions({"leg": _position()})["leg"]


def test_the_last_placed_order_decides_even_when_an_older_one_fills_later():
    fills = [_fill(1.0, order=1, stop_loss_price=70), _fill(1.0, order=2, stop_loss_price=90)]
    assert resolve_leg(SPOT, LONG, fills).state.spec.stop_loss_price == 90


def test_unprotected_add_keeps_the_opening_stop_but_never_one_from_a_closed_position():
    opening = [_fill(1.0, order=3), _fill(1.0, order=2, stop_loss_price=90)]
    closed = [_fill(5.0, entry=False, order=1), _fill(5.0, order=1, stop_loss_price=50)]
    assert resolve_leg(SPOT, LONG, [*opening, *closed]).state.spec.stop_loss_price == 90
    assert resolve_leg(SPOT, LONG, [_fill(2.0, order=3), *closed]) == module.Resolution()


@pytest.mark.parametrize("fills", [
    [],
    [_fill(known=False)],
    [_fill(1.0, order=3, known=False), _fill(1.0, order=2, stop_loss_price=90)],
    [_fill(1.0, order=3), _fill(5.0, order=2, stop_loss_price=90)],
    [_fill(stop_loss_price=120)],
], ids=["no-fills", "lost-order", "lost-add", "sizes-disagree", "stop-beyond-entry"])
def test_uncertain_protection_is_a_problem_not_a_guess(fills):
    assert resolve_leg(SPOT, LONG, fills).problem


def test_position_opened_on_purpose_without_protection_is_not_a_problem():
    assert resolve_leg(SPOT, LONG, [_fill()]) == module.Resolution()
    assert resolve_leg(SPOT, LONG, [_fill(1.0), _fill(9.0)]) == module.Resolution()


def test_completed_partial_exit_does_not_fire_again():
    protection = {"take_profit_price": 110, "stop_loss_price": 90, "take_profit_exit_fraction": 0.5}
    exit_fill = _fill(2.0, 110.0, entry=False, order=2, reason="take_profit")
    fills = [exit_fill, _fill(4.0, order=1, **protection)]
    assert resolve_leg(SPOT, LONG, fills).state.disabled_reasons == {"take_profit"}
    protection.pop("stop_loss_price")
    assert resolve_leg(SPOT, LONG, [exit_fill, _fill(4.0, order=1, **protection)]) == module.Resolution()


def test_trailing_peak_and_age_survive_a_reduction_across_a_restart():
    spec = ProtectionSpec(trailing_stop_pct=0.05, time_limit_seconds=600)
    saved = ProtectionState.open(symbol=SPOT, side="long", entry_price=ENTRY, spec=spec, opened_at="2026-01-01T00:00Z")
    saved.highest_price, saved.trailing_active = 120.0, True
    recorded = {"side": "long", "amount": 3.0, "avg_cost": ENTRY}
    state = resolve_leg(SPOT, LONG, [_fill(1.0, 118.0, entry=False)], recorded, saved).state
    assert (state.highest_price, state.trailing_active, state.opened_at) == (120.0, True, saved.opened_at)
    fresh = resolve_leg(SPOT, LONG, [_fill(age=300.0, time_limit_seconds=600)]).state
    assert 299 <= (pd.Timestamp.now(tz="UTC") - fresh.opened_at).total_seconds() <= 330


def test_own_newer_order_keeps_its_stop_when_a_cancelled_old_order_fills(ledger):
    session = _session()  # this run's entry is placed but not filled: stop 90
    protection = PositionProtection(session, 7, NEW_RUN, {}, virtual=False)
    protection.check({})
    ledger.update(fills=[_fill(order=1, stop_loss_price=70)], own=2)
    assert protection.check({SPOT: _position()}) == ([], {})
    session.synchronize_positions({SPOT: _position()})
    assert [item.reason for item in session.evaluate_protections({SPOT: 89.0})] == ["stop_loss"]


def test_own_entries_and_exits_never_rewrite_the_session(ledger, monkeypatch):
    session = _session()
    protection = PositionProtection(session, 7, NEW_RUN, {}, virtual=False)
    protection.check({})
    monkeypatch.setattr(session, "restore_protection_snapshot", Mock(side_effect=AssertionError("rewritten")))
    ledger["fills"] = [_fill(run=NEW_RUN, stop_loss_price=70)]
    for position in (_position(), _position(amount=3.0, avg_cost=101.0), _position(amount=1.0, avg_cost=101.0)):
        assert protection.check({SPOT: position}) == ([], {})
        session.synchronize_positions({SPOT: position})
    assert protection.unresolved == {}


def test_fill_recorded_between_two_reads_pauses_entries_without_an_alarm(ledger):
    session = _session()
    session.restore_protection_snapshot({})
    protection = PositionProtection(session, 7, NEW_RUN, {}, virtual=False)
    protection.check({})
    assert protection.check({SPOT: _position()}) == ([], {}) and protection.unresolved
    ledger["fills"] = [_fill(stop_loss_price=90)]
    assert protection.check({SPOT: _position()}) == ([SPOT], {}) and not protection.unresolved


def test_unreadable_ledger_is_checked_again(ledger, monkeypatch):
    session = _session()
    session.restore_protection_snapshot({})
    protection = PositionProtection(session, 7, NEW_RUN, None, virtual=False)
    ledger["fills"] = [_fill(stop_loss_price=90)]
    with monkeypatch.context() as patch:
        patch.setattr(module, "load_leg_fills", Mock(side_effect=state_module.RuntimeStateUnavailableError()))
        with pytest.raises(state_module.RuntimeStateUnavailableError):
            protection.check({SPOT: _position()})
    assert protection.check({SPOT: _position()}) == ([SPOT], {})


@pytest.mark.parametrize("mode", ["signal", "live"])
def test_unknown_protection_blocks_entries_but_not_exits(monkeypatch, mode):
    from app.services import trading_executor as runtime

    executor = runtime.TradingExecutor(external_bar_triggers=False)
    gateway = Mock(has_inflight=Mock(return_value=False), submit=Mock(return_value=5))
    executor.order_gateway = gateway
    monkeypatch.setattr(runtime, "append_strategy_log", Mock())
    monkeypatch.setattr(executor, "_load_strategy", lambda _sid: {"user_id": 1, "status": "running"})
    executor._unknown_protection[7] = {SPOT: "unknown"}

    def send(action):
        return executor._execute_signal(
            strategy_id=7, strategy_run_id=1, symbol="BTC/USDT", signal_type=action, script_base_qty=1.0,
            current_price=100.0, initial_capital=10_000, execution_mode=mode, market_type="spot",
            market_category="Crypto", current_positions=[{"side": "long", "size": 1.0, "entry_price": 100.0}],
        )

    try:
        assert not send("open_long") and not send("add_long") and not gateway.submit.called
        assert send("reduce_long") and send("close_long")
        executor._unknown_protection.clear()
        assert send("add_long")
    finally:
        executor.close()


def test_unfinished_partial_exit_is_rearmed_without_the_old_order_latch(ledger):
    session = _session(protection="stop_loss_price=90, exit_fraction=0.5")
    session.synchronize_positions({SPOT: _position()})
    assert session.evaluate_protections({SPOT: 89.0})[0].value == pytest.approx(1.0)
    restarted, unresolved = _restart(ledger, session, SPOT, _position())
    assert unresolved == {} and restarted.pending_protection_exit_symbols() == set()
    assert restarted.evaluate_protections({SPOT: 89.0})[0].value == pytest.approx(1.0)


def test_failed_state_read_is_not_an_empty_state(monkeypatch):
    monkeypatch.setattr(state_module, "get_db_connection", Mock(side_effect=TimeoutError("db")))
    store = state_module.RuntimeStateStore(strategy_id=7, strategy_run_id=1)
    with pytest.raises(state_module.RuntimeStateUnavailableError):
        store.load()


def test_state_read_retries_then_gives_up_and_stops_waiting_on_request():
    error = state_module.RuntimeStateUnavailableError()
    waits = Mock()
    waits.wait.return_value = False
    read = Mock(side_effect=[error, error, {"ok": 1}])
    assert state_module.read_state_with_retry(read, waits) == {"ok": 1}
    assert waits.wait.call_count == 2

    read = Mock(side_effect=error)
    with pytest.raises(state_module.RuntimeStateUnavailableError):
        state_module.read_state_with_retry(read, waits)
    assert read.call_count == 4

    stopping = threading.Event()
    stopping.set()
    read = Mock(side_effect=error)
    with pytest.raises(state_module.RuntimeStateUnavailableError):
        state_module.read_state_with_retry(read, stopping)
    assert read.call_count == 1


def test_prepare_after_lease_loss_keeps_the_run(monkeypatch):
    host, _repository, executor = _running_host(monkeypatch)
    assert host.prepare(7)
    host._lease_heartbeat.forget_strategy(7)
    assert host.prepare(7)
    assert executor.stops == [(7, {"persist_status": False, "preserve_run": True})]


def test_unreadable_state_keeps_the_run_for_the_next_start(monkeypatch):
    host, _repository, executor = _running_host(monkeypatch)
    monkeypatch.setattr(executor, "wait_strategy_running",
                        lambda *_a, **_k: (False, host_module.STATE_UNAVAILABLE))
    assert not host.prepare(7)
    assert executor.stops == [(7, {"persist_status": False, "cancel_orders": False, "preserve_run": True})]
