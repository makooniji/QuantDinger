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
    NativeProtectionRequest,
    cancel_native_protection_order,
    extract_native_protection_order_ref,
    is_native_protection_order_already_closed,
    native_stop_locks_spot_balance,
    place_native_protection_orders,
    supports_native_stop_sync,
)
from app.services.live_trading.native_stop_sync import (
    effective_stop_loss_target,
    session_effective_stop_map,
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
