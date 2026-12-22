"""A new run adopts protection only for the position the previous run was protecting."""

import threading
from unittest.mock import Mock

import pandas as pd
import pytest

from app.services import distributed_runtime_host as host_module
from app.services.strategy_runtime import state as state_module
from app.services.strategy_runtime.protection_carryover import carry_over_protection
from app.services.strategy_v2 import StrategyV2LiveSession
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


def _restart(session, symbol, position):
    carried, unprotected = carry_over_protection(session.session_snapshot(), {symbol: position})
    restarted = _session(symbol)
    # The new run has not placed an order, so drop the spec its own entry produced.
    restarted.restore_protection_snapshot(carried)
    restarted.synchronize_positions({symbol: position})
    return restarted, unprotected


def test_all_protection_state_survives_a_new_run():
    session = _session()
    session.synchronize_positions({SPOT: _position()})
    assert session.evaluate_protections({SPOT: 120.0}) == []  # arms the trailing stop at 114

    restarted, unprotected = _restart(session, SPOT, _position())

    assert unprotected == {}
    assert restarted.evaluate_protections({SPOT: 115.0}) == []
    exits = restarted.evaluate_protections({SPOT: 113.0})
    assert [(item.reason, item.value) for item in exits] == [("trailing_stop", 0.0)]


def test_short_swap_stop_survives_and_closes_after_a_gap_through_the_stop():
    session = _session(SWAP, "stop_loss_price=110", -1.0)
    session.synchronize_positions({SWAP: _position("short")})
    restarted, _ = _restart(session, SWAP, _position("short"))
    assert restarted.evaluate_protections({SWAP: 109.0}) == []
    assert [item.reason for item in restarted.evaluate_protections({SWAP: 140.0})] == ["stop_loss"]


@pytest.mark.parametrize("position", [
    _position(amount=1.0),
    _position(amount=3.0, avg_cost=104.0),
    _position(avg_cost=101.0),
    _position(side="short"),
], ids=["reduced", "scaled-in", "reopened", "reversed"])
def test_changed_position_never_gets_the_old_stop(position):
    session = _session()
    session.synchronize_positions({SPOT: _position()})
    restarted, unprotected = _restart(session, SPOT, position)
    assert list(unprotected) == [SPOT] and "position changed" in unprotected[SPOT]
    assert restarted.evaluate_protections({SPOT: 1.0}) == []


def test_scale_in_seen_by_the_old_run_is_still_the_same_position():
    session = _session()
    session.synchronize_positions({SPOT: _position()})
    session.synchronize_positions({SPOT: _position(amount=3.0, avg_cost=104.0)})
    restarted, unprotected = _restart(session, SPOT, _position(amount=3.0, avg_cost=104.0))
    assert unprotected == {}
    assert [item.reason for item in restarted.evaluate_protections({SPOT: 89.0})] == ["stop_loss"]


def test_position_opened_after_the_last_snapshot_is_reported():
    session = _session()
    carried, unprotected = carry_over_protection(session.session_snapshot(), {SPOT: _position()})
    assert carried["specs"] == {} and list(unprotected) == [SPOT]
    session.synchronize_positions({SPOT: _position()})
    session.synchronize_positions({})  # closed, then reopened identically by someone else
    carried, unprotected = carry_over_protection(session.session_snapshot(), {SPOT: _position()})
    assert carried["specs"] == {} and list(unprotected) == [SPOT]


def test_other_market_type_and_hedge_leg_do_not_match():
    session = _session(SWAP)
    session.synchronize_positions({f"{SWAP}::long": _position()})
    session.synchronize_positions({SWAP: _position()})
    snapshot = session.session_snapshot()
    for key in (SPOT, f"{SWAP}::long", "Crypto:BTC/USDT@okx:swap"):
        carried, unprotected = carry_over_protection(snapshot, {key: _position()})
        assert carried["specs"] == {} and list(unprotected) == [key]
    assert carry_over_protection(snapshot, {SPOT: _position(amount=0.0)})[1] == {}


def test_unfinished_partial_exit_is_rearmed_without_the_old_order_latch():
    session = _session(protection="stop_loss_price=90, exit_fraction=0.5")
    session.synchronize_positions({SPOT: _position()})
    assert session.evaluate_protections({SPOT: 89.0})[0].value == pytest.approx(1.0)
    restarted, unprotected = _restart(session, SPOT, _position())
    assert unprotected == {} and restarted.pending_protection_exit_symbols() == set()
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
