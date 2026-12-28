"""Unit tests for exchange-native stop-loss sync and unknown-protection emergency policies."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import Mock

import pandas as pd
import pytest

from app.services.live_trading.base import LiveTradingError
from app.services.live_trading.binance import BinanceFuturesClient
from app.services.live_trading.binance_spot import BinanceSpotClient
from app.services.live_trading.bitget import BitgetMixClient
from app.services.live_trading.bitget_classic import BitgetClassicMixClient
from app.services.live_trading.bitget_spot import BitgetSpotClient
from app.services.live_trading.bitget_spot_classic import BitgetClassicSpotClient
from app.services.live_trading.bybit import BybitClient
from app.services.live_trading.gate import GateSpotClient, GateUsdtFuturesClient
from app.services.live_trading.htx import HtxClient
from app.services.live_trading.native_protection import (
    NativeProtectionOrderSnapshot,
    NativeProtectionRequest,
    cancel_native_protection_order,
    extract_native_protection_order_ref,
    is_native_protection_order_active,
    is_native_protection_order_already_closed,
    list_active_native_protection_orders,
    native_stop_locks_spot_balance,
    place_native_protection_orders,
    supports_native_stop_sync,
)
from app.services.live_trading.native_stop_sync import (
    effective_stop_loss_target,
    session_effective_stop_map,
    sync_strategy_native_stops,
)
from app.services.live_trading.okx import OkxClient
from app.services.strategy_runtime.protection_carryover import (
    UnknownProtectionPolicy,
    parse_unknown_protection_policy,
)
from app.services.strategy_v2.protection import ProtectionSpec, ProtectionState


def _req(**overrides):
    base = dict(
        symbol="BTC/USDT",
        pos_side="long",
        quantity=1.5,
        entry_price=100.0,
        stop_loss_price=90.0,
        client_order_id="qdsl1r1-abc",
        market_type="swap",
    )
    base.update(overrides)
    return NativeProtectionRequest(**base)


def test_binance_futures_cancel_native_stop():
    client = BinanceFuturesClient(api_key="k", secret_key="s")
    client._signed_request = Mock(return_value={"algoId": "123", "status": "CANCELED"})
    cancel_native_protection_order(client, symbol="BTC/USDT", market_type="swap", order_id="123")
    client._signed_request.assert_called_once_with(
        "DELETE", "/fapi/v1/algoOrder", params={"symbol": "BTCUSDT", "algoId": "123"},
    )
    client._signed_request.reset_mock()
    cancel_native_protection_order(client, symbol="BTC/USDT", market_type="swap", client_order_id="cid-1")
    client._signed_request.assert_called_once_with(
        "DELETE", "/fapi/v1/algoOrder", params={"symbol": "BTCUSDT", "clientAlgoId": "cid-1"},
    )


def test_binance_spot_place_cancel_and_balance_lock():
    client = BinanceSpotClient(api_key="k", secret_key="s")
    client._normalize_quantity = Mock(return_value=(Decimal("1.5"), 4))
    client._normalize_price = Mock(side_effect=lambda *, symbol, price: Decimal(f"{price:.2f}"))
    client._signed_request = Mock(return_value={"orderId": 9981, "clientOrderId": "qd-spot-sl"})
    client.cancel_order = Mock(return_value={"status": "CANCELED"})

    assert native_stop_locks_spot_balance(client) is True
    assert supports_native_stop_sync("binance", "spot") is True

    responses = place_native_protection_orders(client, _req(market_type="spot"))
    assert len(responses) == 1
    method, path = client._signed_request.call_args.args
    params = client._signed_request.call_args.kwargs["params"]
    assert (method, path) == ("POST", "/api/v3/order")
    assert params["type"] == "STOP_LOSS_LIMIT"
    assert params["side"] == "SELL"
    assert params["stopPrice"] == "90"
    assert Decimal(params["price"]) < Decimal(params["stopPrice"])
    oid, cid, ids = extract_native_protection_order_ref(responses)
    assert oid == "9981" and cid == "qd-spot-sl" and len(ids) == 2

    cancel_native_protection_order(client, symbol="BTC/USDT", market_type="spot", order_id="9981")
    client.cancel_order.assert_called_once_with(symbol="BTC/USDT", order_id="9981", client_order_id="")

    with pytest.raises(LiveTradingError, match="spot_native_protection_long_only"):
        place_native_protection_orders(client, _req(market_type="spot", pos_side="short"))


def test_okx_spot_place_and_swap_spot_cancel():
    client = OkxClient(api_key="k", secret_key="s", passphrase="p")
    client._normalize_order_size = Mock(return_value=(Decimal("1.5"), 4))
    client._normalize_price = Mock(return_value=(Decimal("90.0"), 1))
    client._signed_request = Mock(return_value={"data": [{"algoId": "okx-1", "algoClOrdId": "cl-1"}]})
    client.cancel_algo_order = Mock(return_value={"code": "0"})

    responses = place_native_protection_orders(client, _req(market_type="spot"))
    body = client._signed_request.call_args.kwargs["json_body"]
    assert body["instId"] == "BTC-USDT"
    assert body["tdMode"] == "cash"
    assert body["side"] == "sell"
    assert body["slTriggerPx"] == "90"
    assert body["slOrdPx"] == "-1"
    assert "reduceOnly" not in body
    assert extract_native_protection_order_ref(responses)[:2] == ("okx-1", "cl-1")

    cancel_native_protection_order(client, symbol="BTC/USDT", market_type="spot", order_id="okx-1")
    client.cancel_algo_order.assert_called_with(algo_id="okx-1", inst_id="BTC-USDT", ord_type="conditional")
    cancel_native_protection_order(client, symbol="BTC/USDT", market_type="swap", order_id="okx-2")
    client.cancel_algo_order.assert_called_with(algo_id="okx-2", inst_id="BTC-USDT-SWAP", ord_type="conditional")


def test_bybit_spot_place_and_linear_spot_cancel():
    client = BybitClient(api_key="k", secret_key="s", category="spot")
    client._normalize_qty = Mock(return_value=(Decimal("1.5"), 4))
    client._normalize_price = Mock(return_value=(Decimal("90.0"), 1))
    client._signed_request = Mock(return_value={"result": {"orderId": "byb-1", "orderLinkId": "lnk-1"}})

    responses = place_native_protection_orders(client, _req(market_type="spot"))
    body = client._signed_request.call_args.kwargs["json_body"]
    assert body["category"] == "spot"
    assert body["orderFilter"] == "StopOrder"
    assert body["triggerDirection"] == 2
    assert extract_native_protection_order_ref(responses)[:2] == ("byb-1", "lnk-1")

    client._signed_request.reset_mock()
    cancel_native_protection_order(client, symbol="BTC/USDT", market_type="spot", order_id="byb-1")
    cancel_body = client._signed_request.call_args.kwargs["json_body"]
    assert cancel_body == {"category": "spot", "symbol": "BTCUSDT", "orderFilter": "StopOrder", "orderId": "byb-1"}

    client.category = "linear"
    client._signed_request.reset_mock()
    cancel_native_protection_order(client, symbol="BTC/USDT", market_type="swap", order_id="byb-2")
    assert client._signed_request.call_args.kwargs["json_body"] == {
        "category": "linear", "symbol": "BTCUSDT", "orderId": "byb-2",
    }


def test_bitget_uta_and_classic_swap_and_spot_place_and_cancel():
    mix_uta = BitgetMixClient(api_key="k", secret_key="s", passphrase="p")
    mix_uta._signed_request = Mock(return_value={"code": "00000"})
    cancel_native_protection_order(mix_uta, symbol="BTC/USDT", market_type="swap", order_id="bg-u1")
    assert mix_uta._signed_request.call_args.args == ("POST", "/api/v3/trade/cancel-strategy-order")

    mix_classic = BitgetClassicMixClient(api_key="k", secret_key="s", passphrase="p")
    mix_classic._signed_request = Mock(return_value={"code": "00000"})
    cancel_native_protection_order(mix_classic, symbol="BTC/USDT", market_type="swap", order_id="bg-c1")
    assert mix_classic._signed_request.call_args.args == ("POST", "/api/v2/mix/order/cancel-plan-order")

    spot_uta = BitgetSpotClient(api_key="k", secret_key="s", passphrase="p")
    spot_uta._normalize_base_size = Mock(return_value=(Decimal("1.5"), 4))
    spot_uta._normalize_limit_price = Mock(return_value=(Decimal("90.0"), 1))
    spot_uta._signed_request = Mock(return_value={"data": {"orderId": "bgs-u1", "clientOid": "c-u1"}})
    res_u = place_native_protection_orders(spot_uta, _req(market_type="spot"))
    assert spot_uta._signed_request.call_args.args == ("POST", "/api/v3/trade/place-strategy-order")
    assert extract_native_protection_order_ref(res_u)[:2] == ("bgs-u1", "c-u1")
    cancel_native_protection_order(spot_uta, symbol="BTC/USDT", market_type="spot", order_id="bgs-u1")
    assert spot_uta._signed_request.call_args.args == ("POST", "/api/v3/trade/cancel-strategy-order")

    spot_classic = BitgetClassicSpotClient(api_key="k", secret_key="s", passphrase="p")
    spot_classic._normalize_base_size = Mock(return_value=(Decimal("1.5"), 4))
    spot_classic._normalize_limit_price = Mock(return_value=(Decimal("90.0"), 1))
    spot_classic._signed_request = Mock(return_value={"data": {"orderId": "bgs-c1", "clientOid": "c-c1"}})
    res_c = place_native_protection_orders(spot_classic, _req(market_type="spot"))
    assert spot_classic._signed_request.call_args.args == ("POST", "/api/v2/spot/trade/place-plan-order")
    assert extract_native_protection_order_ref(res_c)[:2] == ("bgs-c1", "c-c1")
    cancel_native_protection_order(spot_classic, symbol="BTC/USDT", market_type="spot", order_id="bgs-c1")
    assert spot_classic._signed_request.call_args.args == ("POST", "/api/v2/spot/trade/cancel-plan-order")


def test_gate_swap_and_spot_and_htx_swap_cancel_and_spot_boundary():
    gate_fut = GateUsdtFuturesClient(api_key="k", secret_key="s")
    gate_fut._signed_request = Mock(return_value={"id": "gf-1"})
    cancel_native_protection_order(gate_fut, symbol="BTC/USDT", market_type="swap", order_id="gf-1")
    gate_fut._signed_request.assert_called_once_with("DELETE", "/api/v4/futures/usdt/price_orders/gf-1")

    gate_spot = GateSpotClient(api_key="k", secret_key="s")
    gate_spot._signed_request = Mock(return_value={"id": "gs-1"})
    res = place_native_protection_orders(gate_spot, _req(market_type="spot"))
    assert gate_spot._signed_request.call_args.args == ("POST", "/api/v4/spot/price_orders")
    assert extract_native_protection_order_ref(res)[0] == "gs-1"
    cancel_native_protection_order(gate_spot, symbol="BTC/USDT", market_type="spot", order_id="gs-1")
    assert gate_spot._signed_request.call_args.args == ("DELETE", "/api/v4/spot/price_orders/gs-1")

    htx = HtxClient(api_key="k", secret_key="s", market_type="swap")
    htx._swap_private_request_raw = Mock(return_value={"status": "ok"})
    cancel_native_protection_order(htx, symbol="BTC/USDT", market_type="swap", order_id="h-1", margin_mode="cross")
    assert htx._swap_private_request_raw.call_args.args == ("POST", "/linear-swap-api/v1/swap_cross_tpsl_cancel")
    cancel_native_protection_order(htx, symbol="BTC/USDT", market_type="swap", order_id="h-2", margin_mode="isolated")
    assert htx._swap_private_request_raw.call_args.args == ("POST", "/linear-swap-api/v1/swap_tpsl_cancel")

    assert supports_native_stop_sync("htx", "spot") is False
    assert supports_native_stop_sync("alpaca", "spot") is False
    with pytest.raises(LiveTradingError, match="native_protection_not_supported:HtxSpot"):
        place_native_protection_orders(htx, _req(market_type="spot"))


@pytest.mark.parametrize("msg,expected", [
    ('Binance HTTP 400 {"code":-2011,"msg":"Unknown order sent."}', True),
    ('OKX error 51400: Order does not exist', True),
    ('Bybit 110001: order not exists or too late to cancel', True),
    ('Gate HTTP 404 ORDER_NOT_FOUND', True),
    ('Bitget 43001 plan order does not exist', True),
    ('Binance HTTP 500 internal server error', False),
    ('Connection timed out', False),
])
def test_already_closed_error_classification(msg, expected):
    assert is_native_protection_order_already_closed(LiveTradingError(msg)) is expected


def test_effective_stop_loss_target_uses_tighter_trailing_stop_for_long_and_short():
    now = pd.Timestamp("2026-01-01T00:00Z")
    long_spec = ProtectionSpec(stop_loss_price=90.0, trailing_stop_pct=0.05, trailing_activation_pct=0.10)
    long_state = ProtectionState.open(symbol="BTC/USDT", side="long", entry_price=100.0, spec=long_spec, opened_at=now)
    assert effective_stop_loss_target(long_state, position_qty=2.0) == pytest.approx((90.0, 2.0))

    long_state.highest_price = 120.0
    long_state.trailing_active = True
    # Trailing trigger is 120 * 0.95 = 114 > 90 -> tighter stop wins!
    assert effective_stop_loss_target(long_state, position_qty=2.0) == pytest.approx((114.0, 2.0))

    short_spec = ProtectionSpec(stop_loss_price=110.0, trailing_stop_pct=0.05, trailing_activation_pct=0.10)
    short_state = ProtectionState.open(symbol="BTC/USDT", side="short", entry_price=100.0, spec=short_spec, opened_at=now)
    assert effective_stop_loss_target(short_state, position_qty=3.0) == pytest.approx((110.0, 3.0))

    short_state.lowest_price = 80.0
    short_state.trailing_active = True
    # Trailing trigger is 80 * 1.05 = 84 < 110 -> tighter stop wins!
    assert effective_stop_loss_target(short_state, position_qty=3.0) == pytest.approx((84.0, 3.0))

    snapshot = {"states": {"Crypto:BTC/USDT@swap": short_state.metadata()}}
    assert session_effective_stop_map(snapshot) == {"Crypto:BTC/USDT@swap": pytest.approx(84.0)}


@pytest.mark.parametrize("config,expected", [
    (None, UnknownProtectionPolicy("pause_only", 0.0)),
    ({}, UnknownProtectionPolicy("pause_only", 0.0)),
    ({"unknown_protection_mode": "pause_only"}, UnknownProtectionPolicy("pause_only", 0.0)),
    ({"unknownProtectionMode": "auto_close"}, UnknownProtectionPolicy("auto_close", 0.0)),
    ({"unknown_protection_mode": "emergency_stop_loss", "unknown_protection_stop_loss_pct": 0.05},
     UnknownProtectionPolicy("emergency_stop_loss", 0.05)),
    ({"unknownProtectionMode": "emergency_stop_loss", "unknownProtectionStopLossPct": "0.08"},
     UnknownProtectionPolicy("emergency_stop_loss", 0.08)),
])
def test_unknown_protection_policy_valid_configs(config, expected):
    assert parse_unknown_protection_policy(config, strict=True) == expected


@pytest.mark.parametrize("bad_config", [
    {"unknown_protection_mode": "unknown_mode"},
    {"unknown_protection_mode": "emergency_stop_loss"},
    {"unknown_protection_mode": "emergency_stop_loss", "unknown_protection_stop_loss_pct": 0},
    {"unknown_protection_mode": "emergency_stop_loss", "unknown_protection_stop_loss_pct": -0.05},
    {"unknown_protection_mode": "emergency_stop_loss", "unknown_protection_stop_loss_pct": 1.0},
    {"unknown_protection_mode": "emergency_stop_loss", "unknown_protection_stop_loss_pct": float("nan")},
    {"unknown_protection_mode": "emergency_stop_loss", "unknown_protection_stop_loss_pct": True},
    {"unknown_protection_mode": "pause_only", "unknown_protection_stop_loss_pct": -0.1},
    {"unknown_protection_mode": "auto_close", "unknown_protection_stop_loss_pct": 1.2},
])
def test_unknown_protection_policy_rejects_invalid_and_degrades_safely_when_non_strict(bad_config):
    with pytest.raises(ValueError, match="strategyV2.invalidUnknownProtectionPolicy"):
        parse_unknown_protection_policy(bad_config, strict=True)
    assert parse_unknown_protection_policy(bad_config, strict=False) == UnknownProtectionPolicy("pause_only", 0.0)


def test_strategy_service_patch_trading_config_validates_unknown_protection_policy(monkeypatch):
    from contextlib import nullcontext
    from app.services import strategy as strategy_mod

    service = strategy_mod.StrategyService()
    existing = {"id": 9, "user_id": 1, "trading_config": {"unknown_protection_mode": "pause_only"}}
    monkeypatch.setattr(service, "get_strategy", lambda *_a, **_k: existing)
    db = Mock()
    db.cursor.return_value.rowcount = 1
    monkeypatch.setattr(strategy_mod, "get_db_connection", lambda: nullcontext(db))

    with pytest.raises(ValueError, match="strategyV2.invalidUnknownProtectionPolicy"):
        service.patch_trading_config(9, {"unknown_protection_mode": "emergency_stop_loss"})
    with pytest.raises(ValueError, match="strategyV2.invalidUnknownProtectionPolicy"):
        service.patch_trading_config(9, {"unknown_protection_mode": "bogus"})
    assert service.patch_trading_config(
        9, {"unknown_protection_mode": "emergency_stop_loss", "unknown_protection_stop_loss_pct": 0.05},
    ) is True
    assert service.patch_trading_config(9, {"unknown_protection_mode": "auto_close"}) is True


def test_list_active_native_protection_orders_binance_futures_and_spot():
    fut = BinanceFuturesClient(api_key="k", secret_key="s")
    fut._signed_request = Mock(return_value={
        "raw": [
            {"algoId": 1001, "clientAlgoId": "cid-live", "algoStatus": "NEW"},
            {"algoId": 1002, "clientAlgoId": "cid-dead", "algoStatus": "CANCELED"},
            {"algoId": 1003, "clientAlgoId": "cid-exp", "algoStatus": "EXPIRED"},
        ],
    })
    snap = list_active_native_protection_orders(fut, symbol="BTC/USDT", market_type="swap")
    fut._signed_request.assert_called_once_with(
        "GET", "/fapi/v1/openAlgoOrders", params={"symbol": "BTCUSDT"},
    )
    assert snap.supported is True
    assert is_native_protection_order_active(snap, order_id="1001") is True
    assert is_native_protection_order_active(snap, client_order_id="cid-live") is True
    assert is_native_protection_order_active(snap, order_id="1002") is False
    assert is_native_protection_order_active(snap, order_id="1003") is False
    assert is_native_protection_order_active(snap, order_id="9999") is False

    fut._signed_request = Mock(return_value={"code": -1000, "msg": "bad"})
    with pytest.raises(LiveTradingError, match="invalid_native_protection_orders_response"):
        list_active_native_protection_orders(fut, symbol="BTC/USDT", market_type="swap")

    spot = BinanceSpotClient(api_key="k", secret_key="s")
    spot._signed_request = Mock(return_value=[
        {"orderId": 2001, "clientOrderId": "spot-live", "status": "NEW"},
        {"orderId": 2002, "clientOrderId": "spot-done", "status": "FILLED"},
    ])
    spot_snap = list_active_native_protection_orders(spot, symbol="BTC/USDT", market_type="spot")
    spot._signed_request.assert_called_once_with(
        "GET", "/api/v3/openOrders", params={"symbol": "BTCUSDT"},
    )
    assert spot_snap.supported is True
    assert is_native_protection_order_active(spot_snap, order_id="2001") is True
    assert is_native_protection_order_active(spot_snap, client_order_id="spot-live") is True
    assert is_native_protection_order_active(spot_snap, order_id="2002") is False


def test_list_active_native_protection_orders_okx_bybit_bitget_gate_and_unsupported():
    okx = OkxClient(api_key="k", secret_key="s", passphrase="p")
    okx.get_algo_orders = Mock(return_value={
        "code": "0",
        "data": [
            {"algoId": "okx-1", "algoClOrdId": "okx-c1", "state": "live"},
            {"algoId": "okx-2", "algoClOrdId": "okx-c2", "state": "effective"},
        ],
    })
    okx_snap = list_active_native_protection_orders(okx, symbol="BTC/USDT", market_type="swap")
    okx.get_algo_orders.assert_called_once_with(ord_type="conditional", inst_type="SWAP", inst_id="BTC-USDT-SWAP")
    assert is_native_protection_order_active(okx_snap, order_id="okx-1") is True
    assert is_native_protection_order_active(okx_snap, order_id="okx-2") is False

    bybit = BybitClient(api_key="k", secret_key="s", category="linear")
    bybit._signed_request = Mock(side_effect=[
        {"retCode": 0, "result": {"list": [{"orderId": "byb-1", "orderLinkId": "bl-1", "orderStatus": "Untriggered"}], "nextPageCursor": "p2"}},
        {"retCode": 0, "result": {"list": [{"orderId": "byb-2", "orderLinkId": "bl-2", "orderStatus": "Cancelled"}], "nextPageCursor": ""}},
    ])
    bybit_snap = list_active_native_protection_orders(bybit, symbol="BTC/USDT", market_type="swap")
    assert bybit._signed_request.call_count == 2
    assert bybit._signed_request.call_args_list[0].kwargs["params"]["orderFilter"] == "StopOrder"
    assert is_native_protection_order_active(bybit_snap, order_id="byb-1") is True
    assert is_native_protection_order_active(bybit_snap, order_id="byb-2") is False

    bg_uta = BitgetMixClient(api_key="k", secret_key="s", passphrase="p")
    bg_uta._signed_request = Mock(return_value={
        "code": "00000",
        "data": {"list": [{"orderId": "bgu-1", "clientOid": "bgc-1", "status": "live"}], "cursor": ""},
    })
    bgu_snap = list_active_native_protection_orders(bg_uta, symbol="BTC/USDT", market_type="swap")
    assert bg_uta._signed_request.call_args.args == ("GET", "/api/v3/trade/unfilled-strategy-orders")
    assert is_native_protection_order_active(bgu_snap, order_id="bgu-1") is True

    bg_classic = BitgetClassicMixClient(api_key="k", secret_key="s", passphrase="p")
    bg_classic._signed_request = Mock(return_value={
        "code": "00000",
        "data": {"entrustedList": [{"orderId": "bgv2-1", "clientOid": "bgv2-c1", "planStatus": "live"}]},
    })
    bgc_snap = list_active_native_protection_orders(bg_classic, symbol="BTC/USDT", market_type="swap")
    assert bg_classic._signed_request.call_args.args == ("GET", "/api/v2/mix/order/orders-plan-pending")
    assert is_native_protection_order_active(bgc_snap, client_order_id="bgv2-c1") is True

    bgs_classic = BitgetClassicSpotClient(api_key="k", secret_key="s", passphrase="p")
    bgs_classic._signed_request = Mock(return_value={
        "code": "00000",
        "data": {"orderList": [{"orderId": "bgs-1", "clientOid": "bgs-c1", "status": "not_trigger"}]},
    })
    bgs_snap = list_active_native_protection_orders(bgs_classic, symbol="BTC/USDT", market_type="spot")
    assert bgs_classic._signed_request.call_args.args == ("GET", "/api/v2/spot/trade/current-plan-order")
    assert is_native_protection_order_active(bgs_snap, order_id="bgs-1") is True

    gate_fut = GateUsdtFuturesClient(api_key="k", secret_key="s")
    gate_fut._signed_request = Mock(return_value=[
        {"id": 8801, "status": "open", "initial": {"text": "t-qdsl-1"}},
        {"id": 8802, "status": "finished", "initial": {"text": "t-qdsl-2"}},
    ])
    gf_snap = list_active_native_protection_orders(gate_fut, symbol="BTC/USDT", market_type="swap")
    assert gate_fut._signed_request.call_args.args == ("GET", "/api/v4/futures/usdt/price_orders")
    assert is_native_protection_order_active(gf_snap, order_id="8801") is True
    assert is_native_protection_order_active(gf_snap, client_order_id="t-qdsl-1") is True
    assert is_native_protection_order_active(gf_snap, order_id="8802") is False

    gate_spot = GateSpotClient(api_key="k", secret_key="s")
    gate_spot._signed_request = Mock(return_value=[
        {"id": "gs-1", "status": "open", "put": {"text": "t-qdspot-1"}},
    ])
    gs_snap = list_active_native_protection_orders(gate_spot, symbol="BTC/USDT", market_type="spot")
    assert gate_spot._signed_request.call_args.args == ("GET", "/api/v4/spot/price_orders")
    assert is_native_protection_order_active(gs_snap, client_order_id="t-qdspot-1") is True

    # Unsupported clients MUST return supported=False and active=None (never misjudged as cancelled).
    htx = HtxClient(api_key="k", secret_key="s", market_type="swap")
    htx_snap = list_active_native_protection_orders(htx, symbol="BTC/USDT", market_type="swap")
    assert htx_snap.supported is False and "HtxClient" in htx_snap.reason
    assert is_native_protection_order_active(htx_snap, order_id="h-1") is None


def _setup_case2_unit_harness(monkeypatch, *, positions=None, tracked_legs=None, clock_start=1000.0):
    from contextlib import nullcontext
    from app.services.live_trading import native_stop_sync as mod

    now = [float(clock_start)]
    state_store = {"legs": dict(tracked_legs or {}), "failed_legs": {}, "unsupported_logged": {}}
    logs = []
    missing_notices = []
    recovered_notices = []
    failure_notices = []
    list_calls = []
    cancel_calls = []
    place_calls = []
    seq = [10]
    snapshot_fn = [lambda *_a, **_k: NativeProtectionOrderSnapshot(supported=True, orders=())]
    place_error = [None]

    monkeypatch.setattr(mod.time, "time", lambda: now[0])
    monkeypatch.setattr(mod, "trade_execution_lock", lambda *_a, **_k: nullcontext())
    monkeypatch.setattr(mod, "_load_strategy_row", lambda sid: {
        "id": sid, "user_id": 1, "strategy_name": "Demo", "execution_mode": "live",
        "status": "running", "market_type": "swap",
        "exchange_config": {"exchange_id": "binance", "credential_id": 1},
        "trading_config": {"exchange_id": "binance", "credential_id": 1},
        "notification_config": {"channels": ["browser", "telegram"]},
    })
    default_positions = positions if positions is not None else [{
        "symbol": "BTC/USDT", "symbol_canonical": "BTC/USDT", "side": "long",
        "size": 1.5, "entry_price": 100.0, "market_type": "swap", "credential_id": 1, "strategy_run_id": 7,
    }]
    monkeypatch.setattr(mod, "_load_open_positions", lambda _sid: list(default_positions))
    monkeypatch.setattr(mod, "_load_latest_session_protection", lambda _sid: (7, {
        "states": {
            f"Crypto:BTC/USDT@swap::{p['side']}": {
                "symbol": "Crypto:BTC/USDT@swap",
                "side": p["side"],
                "entry_price": 100.0,
                "spec": {"stop_loss_price": 90.0 if p["side"] == "long" else 110.0},
                "opened_at": "2026-01-01T00:00:00+00:00",
                "highest_price": 100.0,
                "lowest_price": 100.0,
                "trailing_active": False,
                "disabled_reasons": [],
            }
            for p in default_positions
        },
    }))
    monkeypatch.setattr(mod, "load_native_stop_state", lambda _sid: {
        "legs": {k: dict(v) for k, v in state_store["legs"].items()},
        "failed_legs": {k: dict(v) for k, v in state_store["failed_legs"].items()},
        "unsupported_logged": dict(state_store["unsupported_logged"]),
    })

    def save_state(_sid, st):
        state_store["legs"] = {k: dict(v) for k, v in (st.get("legs") or {}).items()}
        state_store["failed_legs"] = {k: dict(v) for k, v in (st.get("failed_legs") or {}).items()}
        state_store["unsupported_logged"] = dict(st.get("unsupported_logged") or {})

    monkeypatch.setattr(mod, "save_native_stop_state", save_state)
    monkeypatch.setattr(mod, "_resolve_live_client", lambda *_a, **_k: (object(), {"exchange_id": "binance"}))
    monkeypatch.setattr(mod, "_register_stop_binding", lambda **_k: None)
    monkeypatch.setattr(mod, "append_strategy_log", lambda _sid, level, msg: logs.append((level, msg)))
    monkeypatch.setattr(mod, "_notify_missing", lambda _row, **kw: missing_notices.append(kw))
    monkeypatch.setattr(mod, "_notify_recovered", lambda _row, **kw: recovered_notices.append(kw))
    monkeypatch.setattr(mod, "_notify_failure", lambda _row, **kw: failure_notices.append(kw))

    def fake_list(client, **kw):
        list_calls.append(kw)
        return snapshot_fn[0](client, **kw)

    def fake_cancel(client, **kw):
        cancel_calls.append(kw)
        return {"status": "CANCELED"}

    def fake_place(_client, req):
        place_calls.append(req)
        if place_error[0] is not None:
            raise place_error[0]
        seq[0] += 1
        oid = f"algo-{seq[0]}"
        return [{
            "algoId": oid,
            "_qd_protection": {
                "role": "stop_loss",
                "identifiers": [
                    {"type": "algo_id", "value": oid},
                    {"type": "algo_client_id", "value": req.client_order_id},
                ],
            },
        }]

    monkeypatch.setattr(mod, "list_active_native_protection_orders", fake_list)
    monkeypatch.setattr(mod, "cancel_native_protection_order", fake_cancel)
    monkeypatch.setattr(mod, "place_native_protection_orders", fake_place)
    return {
        "now": now, "state": state_store, "logs": logs,
        "missing": missing_notices, "recovered": recovered_notices, "failures": failure_notices,
        "list_calls": list_calls, "cancel_calls": cancel_calls, "place_calls": place_calls,
        "snapshot_fn": snapshot_fn, "place_error": place_error,
    }


def _tracked_long_leg(*, updated_at=1000.0, verified_at=1000.0, order_id="algo-1", cid="qdsl1r1-orig"):
    return {
        "BTC/USDT|swap|long": {
            "symbol": "BTC/USDT", "market_type": "swap", "pos_side": "long",
            "quantity": 1.5, "stop_price": 90.0, "entry_price": 100.0,
            "margin_mode": "cross", "product_type": "USDT-FUTURES", "margin_coin": "USDT",
            "exchange_id": "binance", "credential_id": 1,
            "order_id": order_id, "client_order_id": cid,
            "status": "active", "revision": 1,
            "updated_at": updated_at, "verified_at": verified_at,
        },
    }


def test_case2_liveness_throttle_and_confirmed_active_noop(monkeypatch):
    monkeypatch.setenv("NATIVE_STOP_VERIFY_INTERVAL_SEC", "30")
    h = _setup_case2_unit_harness(monkeypatch, tracked_legs=_tracked_long_leg(), clock_start=1010.0)
    h["snapshot_fn"][0] = lambda *_a, **_k: NativeProtectionOrderSnapshot(
        supported=True, orders=({"order_id": "algo-1", "client_order_id": "qdsl1r1-orig", "status": "new"},),
    )

    # Before 30s interval -> zero exchange queries, pure no-op.
    res = sync_strategy_native_stops(1)
    assert res == {"placed": [], "updated": [], "rearmed": [], "cancelled": [], "failed": [], "skipped": []}
    assert len(h["list_calls"]) == 0 and len(h["place_calls"]) == 0

    # At +31s -> queries exchange once, confirms alive, updates verified_at, zero mutations/alerts.
    h["now"][0] = 1031.0
    res2 = sync_strategy_native_stops(1)
    assert res2 == {"placed": [], "updated": [], "rearmed": [], "cancelled": [], "failed": [], "skipped": []}
    assert len(h["list_calls"]) == 1
    assert len(h["place_calls"]) == 0 and len(h["cancel_calls"]) == 0
    assert h["missing"] == [] and h["failures"] == []
    assert h["state"]["legs"]["BTC/USDT|swap|long"]["verified_at"] == 1031.0

    # Immediately after verification -> throttled again.
    h["now"][0] = 1045.0
    sync_strategy_native_stops(1)
    assert len(h["list_calls"]) == 1


def test_case2_external_cancel_detected_alerts_and_rearms_successfully(monkeypatch):
    monkeypatch.setenv("NATIVE_STOP_VERIFY_INTERVAL_SEC", "30")
    h = _setup_case2_unit_harness(monkeypatch, tracked_legs=_tracked_long_leg(), clock_start=1035.0)
    # Exchange returns empty active list -> tracked order algo-1 was externally cancelled!
    h["snapshot_fn"][0] = lambda *_a, **_k: NativeProtectionOrderSnapshot(supported=True, orders=())

    res = sync_strategy_native_stops(1)
    assert res["rearmed"] == ["BTC/USDT|swap|long"]
    assert res["failed"] == []
    assert len(h["list_calls"]) == 1
    assert len(h["cancel_calls"]) == 0  # Already confirmed missing; never attempts redundant cancel.
    assert len(h["place_calls"]) == 1
    assert h["place_calls"][0].quantity == pytest.approx(1.5)
    assert h["place_calls"][0].stop_loss_price == pytest.approx(90.0)
    assert h["place_calls"][0].client_order_id != "qdsl1r1-orig"  # Fresh revision ID!

    # Persisted state updated with new order ID, revision=2, verified_at=now.
    tracked = h["state"]["legs"]["BTC/USDT|swap|long"]
    assert tracked["status"] == "active"
    assert tracked["order_id"] == "algo-11"
    assert tracked["revision"] == 2
    assert tracked["verified_at"] == 1035.0
    assert h["state"]["failed_legs"] == {}

    # Clear warning + recovery logs and in-app/configured alerts fired.
    assert any(level == "warning" and "externally cancelled" in msg for level, msg in h["logs"])
    assert any(level == "info" and "re-armed" in msg and "algo-11" in msg for level, msg in h["logs"])
    assert len(h["missing"]) == 1 and h["missing"][0]["order_id"] == "algo-1"
    assert len(h["recovered"]) == 1 and h["recovered"][0]["previous_order_id"] == "algo-1"
    assert h["recovered"][0]["order_id"] == "algo-11"


def test_case2_external_cancel_rearm_failure_persists_failed_leg_and_alerts(monkeypatch):
    monkeypatch.setenv("NATIVE_STOP_VERIFY_INTERVAL_SEC", "30")
    h = _setup_case2_unit_harness(monkeypatch, tracked_legs=_tracked_long_leg(), clock_start=1035.0)
    h["snapshot_fn"][0] = lambda *_a, **_k: NativeProtectionOrderSnapshot(supported=True, orders=())
    h["place_error"][0] = LiveTradingError("binance_http_503_overloaded")

    res = sync_strategy_native_stops(1)
    assert res["failed"] == ["BTC/USDT|swap|long"]
    assert res["rearmed"] == []
    assert "BTC/USDT|swap|long" not in h["state"]["legs"]
    failed = h["state"]["failed_legs"]["BTC/USDT|swap|long"]
    assert failed["operation"] == "rearm"
    assert failed["revision"] == 2
    assert "binance_http_503_overloaded" in failed["error"]
    assert len(h["missing"]) == 1
    assert len(h["recovered"]) == 0
    assert len(h["failures"]) == 1 and h["failures"][0]["operation"] == "rearm"
    assert any(level == "error" and "re-arm failed" in msg for level, msg in h["logs"])


def test_case2_verify_query_error_does_not_duplicate_stop_and_alerts_on_streak(monkeypatch):
    monkeypatch.setenv("NATIVE_STOP_VERIFY_INTERVAL_SEC", "30")
    monkeypatch.setenv("NATIVE_STOP_VERIFY_ALERT_FAILURES", "3")
    h = _setup_case2_unit_harness(monkeypatch, tracked_legs=_tracked_long_leg(), clock_start=1035.0)

    def raise_rate_limit(*_a, **_k):
        raise LiveTradingError("Binance HTTP 429 rate limit exceeded?api_key=secret123")

    h["snapshot_fn"][0] = raise_rate_limit

    # Attempt 1: warning logged, NO duplicate placement, tracked leg preserved, throttled for next interval.
    sync_strategy_native_stops(1)
    assert len(h["place_calls"]) == 0 and len(h["cancel_calls"]) == 0
    assert h["state"]["legs"]["BTC/USDT|swap|long"]["verify_failures"] == 1
    assert h["state"]["failed_legs"] == {}
    assert len(h["failures"]) == 0
    assert any(level == "warning" and "secret123" not in msg and "<redacted>" in msg for level, msg in h["logs"])

    # Within 30s of failed verify -> throttled (protects rate-limited exchange).
    h["now"][0] = 1045.0
    sync_strategy_native_stops(1)
    assert len(h["list_calls"]) == 1

    # Attempt 2 (+31s) -> still no duplicate, no failure alert yet.
    h["now"][0] = 1066.0
    sync_strategy_native_stops(1)
    assert len(h["list_calls"]) == 2
    assert h["state"]["legs"]["BTC/USDT|swap|long"]["verify_failures"] == 2
    assert len(h["failures"]) == 0

    # Attempt 3 (+31s) -> crosses streak threshold=3, sends verify alert without placing duplicate.
    h["now"][0] = 1097.0
    sync_strategy_native_stops(1)
    assert len(h["list_calls"]) == 3
    assert len(h["place_calls"]) == 0
    assert h["state"]["legs"]["BTC/USDT|swap|long"]["verify_failures"] == 3
    assert len(h["failures"]) == 1 and h["failures"][0]["operation"] == "verify"

    # Next successful verify resets failure counter.
    h["snapshot_fn"][0] = lambda *_a, **_k: NativeProtectionOrderSnapshot(
        supported=True, orders=({"order_id": "algo-1", "client_order_id": "qdsl1r1-orig", "status": "new"},),
    )
    h["now"][0] = 1130.0
    sync_strategy_native_stops(1)
    assert "verify_failures" not in h["state"]["legs"]["BTC/USDT|swap|long"]
    assert h["state"]["legs"]["BTC/USDT|swap|long"]["verified_at"] == 1130.0


def test_case2_reuses_verify_query_across_legs_on_same_symbol_and_handles_unsupported(monkeypatch):
    monkeypatch.setenv("NATIVE_STOP_VERIFY_INTERVAL_SEC", "30")
    positions = [
        {"symbol": "BTC/USDT", "symbol_canonical": "BTC/USDT", "side": "long",
         "size": 1.5, "entry_price": 100.0, "market_type": "swap", "credential_id": 1, "strategy_run_id": 7},
        {"symbol": "BTC/USDT", "symbol_canonical": "BTC/USDT", "side": "short",
         "size": 2.0, "entry_price": 100.0, "market_type": "swap", "credential_id": 1, "strategy_run_id": 7},
    ]
    tracked = {
        **_tracked_long_leg(),
        "BTC/USDT|swap|short": {
            "symbol": "BTC/USDT", "market_type": "swap", "pos_side": "short",
            "quantity": 2.0, "stop_price": 110.0, "entry_price": 100.0,
            "margin_mode": "cross", "product_type": "USDT-FUTURES", "margin_coin": "USDT",
            "exchange_id": "binance", "credential_id": 1,
            "order_id": "algo-2", "client_order_id": "qdsl1r1-short",
            "status": "active", "revision": 1,
            "updated_at": 1000.0, "verified_at": 1000.0,
        },
    }
    h = _setup_case2_unit_harness(monkeypatch, positions=positions, tracked_legs=tracked, clock_start=1040.0)
    h["snapshot_fn"][0] = lambda *_a, **_k: NativeProtectionOrderSnapshot(
        supported=True,
        orders=(
            {"order_id": "algo-1", "client_order_id": "qdsl1r1-orig", "status": "new"},
            {"order_id": "algo-2", "client_order_id": "qdsl1r1-short", "status": "new"},
        ),
    )

    sync_strategy_native_stops(1)
    assert len(h["list_calls"]) == 1  # Reused across long + short legs on same symbol!
    assert len(h["place_calls"]) == 0

    # Unsupported snapshot never triggers false cancellation.
    h["now"][0] = 1080.0
    h["snapshot_fn"][0] = lambda *_a, **_k: NativeProtectionOrderSnapshot(
        supported=False, reason="native_protection_list_not_supported:HtxClient",
    )
    sync_strategy_native_stops(1)
    assert len(h["list_calls"]) == 2
    assert len(h["place_calls"]) == 0
    assert h["missing"] == []
    assert h["state"]["legs"]["BTC/USDT|swap|long"]["verified_at"] == 1080.0


def test_signal_notifier_native_stop_missing_and_recovered_deliver_browser_and_telegram(monkeypatch):
    from app.services.signal_notifier import SignalNotifier

    notifier = SignalNotifier()
    browser = Mock(return_value=(True, ""))
    telegram = Mock(return_value=(True, ""))
    monkeypatch.setattr(notifier, "_notify_browser", browser)
    monkeypatch.setattr(notifier, "_notify_telegram", telegram)
    cfg = {"channels": ["telegram"], "targets": {"telegram": "12345"}, "language": "zh-CN"}

    notifier.notify_native_stop_missing(
        strategy_id=9, strategy_name="FP-4a", symbol="BTC/USDT", pos_side="long",
        market_type="swap", order_id="algo-77", quantity=0.5, stop_price=88000.0,
        notification_config=cfg,
    )
    assert browser.call_count == 1 and telegram.call_count == 1
    assert "algo-77" in telegram.call_args.kwargs["text"]
    assert "外部" in telegram.call_args.kwargs["text"]

    notifier.notify_native_stop_recovered(
        strategy_id=9, strategy_name="FP-4a", symbol="BTC/USDT", pos_side="long",
        market_type="swap", previous_order_id="algo-77", order_id="algo-88",
        quantity=0.5, stop_price=88000.0, notification_config=cfg,
    )
    assert browser.call_count == 2 and telegram.call_count == 2
    assert "algo-88" in telegram.call_args.kwargs["text"]
