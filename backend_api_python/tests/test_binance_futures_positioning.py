from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest
import requests

from app.data_sources.binance_futures_positioning import (
    GLOBAL_LONG_SHORT_ACCOUNT_RATIO_PATH,
    OPEN_INTEREST_HIST_PATH,
    BinanceFuturesPositioningClient,
    align_positioning_to_bars,
    enrich_subscription_positioning_frames,
    normalize_binance_futures_symbol,
    normalize_period,
    parse_long_short_ratio_rows,
    parse_open_interest_rows,
)
from app.services.strategy_runtime.timeframes import load_live_frequency_frames
from app.services.strategy_v2.contract import inspect_strategy_v2
from app.services.strategy_v2.service import StrategyV2BacktestService


class _FakeResponse:
    def __init__(self, status_code: int = 200, payload: Any = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self.headers: dict[str, str] = {}

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def close(self) -> None:
        return None


def _ms(iso: str) -> int:
    return int(pd.Timestamp(iso, tz="UTC").timestamp() * 1000)


def _sample_4h_ohlcv(start: str = "2026-06-01 00:00:00", periods: int = 6) -> pd.DataFrame:
    idx = pd.date_range(start, periods=periods, freq="4h")
    prices = np.linspace(100_000.0, 100_500.0, periods)
    return pd.DataFrame(
        {
            "open": prices,
            "high": prices + 200.0,
            "low": prices - 200.0,
            "close": prices + 50.0,
            "volume": np.full(periods, 1500.0),
        },
        index=idx,
    )


def test_normalize_symbol_and_period():
    assert normalize_binance_futures_symbol("BTCUSDT") == "BTCUSDT"
    assert normalize_binance_futures_symbol("BTC/USDT") == "BTCUSDT"
    assert normalize_binance_futures_symbol("BTC/USDT:USDT") == "BTCUSDT"
    assert normalize_binance_futures_symbol("Crypto:BTC/USDT@swap") == "BTCUSDT"
    assert normalize_binance_futures_symbol("Crypto:BTC/USDT@binance:swap") == "BTCUSDT"
    assert normalize_period("4H") == "4h"
    with pytest.raises(ValueError):
        normalize_period("7h")


def test_parse_filters_dirty_points_and_truncates_future():
    cutoff = _ms("2026-06-01 12:00:00")
    oi_payload = [
        {"symbol": "BTCUSDT", "sumOpenInterest": "85000.5", "timestamp": _ms("2026-06-01 04:00:00")},
        {"symbol": "BTCUSDT", "sumOpenInterest": "0", "timestamp": _ms("2026-06-01 08:00:00")},
        {"symbol": "BTCUSDT", "sumOpenInterest": None, "timestamp": _ms("2026-06-01 08:00:00")},
        {"symbol": "BTCUSDT", "sumOpenInterest": "-12.5", "timestamp": _ms("2026-06-01 08:00:00")},
        {"symbol": "BTCUSDT", "sumOpenInterest": "NaN", "timestamp": _ms("2026-06-01 08:00:00")},
        {"symbol": "BTCUSDT", "sumOpenInterest": "86100.0", "timestamp": _ms("2026-06-01 12:00:00")},
        # Future observation after cutoff must be excluded.
        {"symbol": "BTCUSDT", "sumOpenInterest": "99999.0", "timestamp": _ms("2026-06-01 16:00:00")},
    ]
    oi_points, dirty, future = parse_open_interest_rows(oi_payload, cutoff_close_ms=cutoff)
    assert oi_points == [
        (_ms("2026-06-01 04:00:00"), 85000.5),
        (_ms("2026-06-01 12:00:00"), 86100.0),
    ]
    assert dirty == 4
    assert future == 1

    ls_payload = [
        {"symbol": "BTCUSDT", "longShortRatio": "1.42", "timestamp": _ms("2026-06-01 04:00:00")},
        {"symbol": "BTCUSDT", "longShortRatio": "0.0", "timestamp": _ms("2026-06-01 08:00:00")},
        {"symbol": "BTCUSDT", "longShortRatio": "", "timestamp": _ms("2026-06-01 08:00:00")},
        {"symbol": "BTCUSDT", "longShortRatio": "1.65", "timestamp": _ms("2026-06-01 12:00:00")},
        {"symbol": "BTCUSDT", "longShortRatio": "2.10", "timestamp": _ms("2026-06-01 16:00:00")},
    ]
    ls_points, ls_dirty, ls_future = parse_long_short_ratio_rows(ls_payload, cutoff_close_ms=cutoff)
    assert ls_points == [
        (_ms("2026-06-01 04:00:00"), 1.42),
        (_ms("2026-06-01 12:00:00"), 1.65),
    ]
    assert ls_dirty == 2
    assert ls_future == 1


def test_align_positioning_to_bars_causal_and_no_dirty_forward_fill():
    frame = _sample_4h_ohlcv("2026-06-01 00:00:00", periods=5)
    # Bars open at 00:00, 04:00, 08:00, 12:00, 16:00 and close at 04:00, 08:00, 12:00, 16:00, 20:00.
    # Bar 08:00..12:00 intentionally has NO valid OI (simulating a dropped OI=0 dirty point).
    oi_points = [
        (_ms("2026-06-01 03:55:00"), 80000.0),  # sub-bar point inside (00:00, 04:00]
        (_ms("2026-06-01 08:00:00"), 81000.0),  # exact close of bar 04:00
        (_ms("2026-06-01 16:00:00"), 83000.0),  # exact close of bar 12:00
        (_ms("2026-06-01 20:00:00"), 84000.0),  # exact close of bar 16:00
        (_ms("2026-06-01 20:05:00"), 99999.0),  # future observation beyond bar 16:00 close
    ]
    ls_points = [
        (_ms("2026-06-01 04:00:00"), 1.20),
        (_ms("2026-06-01 08:00:00"), 1.30),
        (_ms("2026-06-01 12:00:00"), 1.40),
        (_ms("2026-06-01 16:00:00"), 1.50),
        (_ms("2026-06-01 20:00:00"), 1.60),
    ]

    # Cutoff at 16:00 UTC -> bar 16:00 (closing at 20:00) must NOT receive 20:00 data.
    aligned = align_positioning_to_bars(
        frame,
        open_interest_points=oi_points,
        long_short_ratio_points=ls_points,
        timeframe="4h",
        cutoff_close=pd.Timestamp("2026-06-01 16:00:00"),
    )
    assert aligned.loc[pd.Timestamp("2026-06-01 00:00:00"), "open_interest"] == pytest.approx(80000.0)
    assert aligned.loc[pd.Timestamp("2026-06-01 04:00:00"), "open_interest"] == pytest.approx(81000.0)
    # Missing/dirty bar 08:00 must stay NaN (not forward-filled with 81000).
    assert np.isnan(aligned.loc[pd.Timestamp("2026-06-01 08:00:00"), "open_interest"])
    assert aligned.loc[pd.Timestamp("2026-06-01 12:00:00"), "open_interest"] == pytest.approx(83000.0)
    # Bar 16:00 closes after cutoff 16:00 -> strictly NaN (zero lookahead).
    assert np.isnan(aligned.loc[pd.Timestamp("2026-06-01 16:00:00"), "open_interest"])
    assert np.isnan(aligned.loc[pd.Timestamp("2026-06-01 16:00:00"), "long_short_ratio"])


def test_client_cache_ttl_monotonic_merge_and_causal_slice():
    now = [1000.0]
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_get(url: str, *, params: dict[str, Any], **_kwargs: Any) -> _FakeResponse:
        calls.append((url, dict(params)))
        end_time = int(params["endTime"])
        if end_time <= _ms("2026-06-01 08:00:00"):
            return _FakeResponse(
                200,
                [
                    {"symbol": "BTCUSDT", "sumOpenInterest": "80000", "timestamp": _ms("2026-06-01 04:00:00")},
                    {"symbol": "BTCUSDT", "sumOpenInterest": "81000", "timestamp": _ms("2026-06-01 08:00:00")},
                ],
            )
        # Simulate Binance rolling window dropping 04:00 while adding 12:00.
        return _FakeResponse(
            200,
            [
                {"symbol": "BTCUSDT", "sumOpenInterest": "81000", "timestamp": _ms("2026-06-01 08:00:00")},
                {"symbol": "BTCUSDT", "sumOpenInterest": "82500", "timestamp": _ms("2026-06-01 12:00:00")},
            ],
        )

    client = BinanceFuturesPositioningClient(
        http_get=fake_get,
        cache_ttl_sec=300.0,
        retry_backoff_sec=0.0,
        monotonic_fn=lambda: now[0],
        sleep_fn=lambda _s: None,
    )

    first = client.fetch_open_interest_history("BTC/USDT", "4h", cutoff_close=_ms("2026-06-01 08:00:00"))
    assert len(first) == 2
    assert len(calls) == 1

    # Within TTL and same cutoff -> cache hit, no new HTTP request.
    now[0] += 60.0
    second = client.fetch_open_interest_history("BTC/USDT", "4h", cutoff_close=_ms("2026-06-01 08:00:00"))
    assert second == first
    assert len(calls) == 1

    # Cutoff advances to next 4h bar close -> fetches and monotonically merges older 04:00 point.
    third = client.fetch_open_interest_history("BTC/USDT", "4h", cutoff_close=_ms("2026-06-01 12:00:00"))
    assert [pt[0] for pt in third] == [
        _ms("2026-06-01 04:00:00"),
        _ms("2026-06-01 08:00:00"),
        _ms("2026-06-01 12:00:00"),
    ]
    assert len(calls) == 2

    # Reading with an older cutoff strictly slices cached data without lookahead.
    earlier = client.fetch_open_interest_history("BTC/USDT", "4h", cutoff_close=_ms("2026-06-01 04:00:00"))
    assert earlier == [(_ms("2026-06-01 04:00:00"), 80000.0)]
    assert len(calls) == 2
    stats = client.stats()
    assert stats["cache_hits"] == 2
    assert stats["cache_misses"] == 2


def test_client_retries_transient_errors_and_degrades_gracefully():
    attempts = {"count": 0}
    mode = {"fail": "retry_then_ok"}

    def fake_get(url: str, *, params: dict[str, Any], **_kwargs: Any) -> _FakeResponse:
        attempts["count"] += 1
        if mode["fail"] == "retry_then_ok":
            if attempts["count"] == 1:
                raise requests.Timeout("timed out")
            if attempts["count"] == 2:
                return _FakeResponse(503, text="service unavailable")
            return _FakeResponse(
                200,
                [{"symbol": "BTCUSDT", "longShortRatio": "1.55", "timestamp": _ms("2026-06-01 04:00:00")}],
            )
        if mode["fail"] == "always_500":
            return _FakeResponse(500, text="boom")
        return _FakeResponse(400, text="invalid startTime")

    client = BinanceFuturesPositioningClient(
        http_get=fake_get,
        cache_ttl_sec=0.0,
        max_retries=2,
        retry_backoff_sec=0.0,
        sleep_fn=lambda _s: None,
    )

    ok_points = client.fetch_long_short_account_ratio("BTCUSDT", "4h", cutoff_close=_ms("2026-06-01 04:00:00"))
    assert ok_points == [(_ms("2026-06-01 04:00:00"), 1.55)]
    assert attempts["count"] == 3
    assert client.stats()["retries"] == 2

    # On subsequent outage, degrade to cached points <= cutoff without crashing.
    mode["fail"] = "always_500"
    degraded = client.fetch_long_short_account_ratio("BTCUSDT", "4h", cutoff_close=_ms("2026-06-01 08:00:00"))
    assert degraded == [(_ms("2026-06-01 04:00:00"), 1.55)]
    assert client.stats()["degraded_reads"] == 1
    assert client.stats()["api_errors"] == 1

    # Cold client + HTTP 400 must NOT retry and must degrade to NaN columns on frame enrichment.
    cold_calls = {"count": 0}

    def bad_request_get(*_args: Any, **_kwargs: Any) -> _FakeResponse:
        cold_calls["count"] += 1
        return _FakeResponse(400, text="invalid request")

    cold_client = BinanceFuturesPositioningClient(
        http_get=bad_request_get,
        max_retries=2,
        retry_backoff_sec=0.0,
        sleep_fn=lambda _s: None,
    )
    enriched = cold_client.enrich_ohlcv_frame(_sample_4h_ohlcv(periods=3), symbol="BTC/USDT", period="4h")
    assert cold_calls["count"] == 2  # 1 for OI + 1 for L/S, zero retries on 400
    assert "open_interest" in enriched.columns
    assert "long_short_ratio" in enriched.columns
    assert enriched["open_interest"].isna().all()
    assert enriched["long_short_ratio"].isna().all()


def test_enrich_subscription_positioning_frames_preserves_existing_and_enriches_live():
    code = '''"""Positioning Probe"""
def initialize(context):
    g.symbol = "Crypto:BTC/USDT@swap"
    context.set_universe([g.symbol])
    context.subscribe(frequency="4h", fields=["open", "high", "low", "close", "volume", "open_interest", "long_short_ratio"])
    context.set_warmup(2)

def handle_data(context, data):
    return
'''
    manifest = inspect_strategy_v2(code).manifest
    ohlcv = _sample_4h_ohlcv("2026-06-01 00:00:00", periods=4)

    # 1. Pre-populated frame must NOT trigger external calls or get overwritten.
    preloaded = ohlcv.copy()
    preloaded["open_interest"] = 90000.0
    preloaded["long_short_ratio"] = 1.11
    called = {"n": 0}

    def spy_enricher(frame, _member, _freq, _fields):
        called["n"] += 1
        return frame

    out_preloaded = enrich_subscription_positioning_frames(
        {"4h": {"Crypto:BTC/USDT@swap": preloaded}},
        [{"key": "Crypto:BTC/USDT@swap", "market": "Crypto", "symbol": "BTC/USDT", "market_type": "swap"}],
        manifest,
        enricher=spy_enricher,
    )
    assert called["n"] == 0
    assert float(out_preloaded["4h"]["Crypto:BTC/USDT@swap"]["open_interest"].iloc[-1]) == pytest.approx(90000.0)

    # 2. Live loader enriches missing positioning columns via Binance client even when OHLCV venue is OKX.
    def fake_binance_get(url: str, *, params: dict[str, Any], **_kwargs: Any) -> _FakeResponse:
        if url.endswith(OPEN_INTEREST_HIST_PATH):
            return _FakeResponse(
                200,
                [
                    {"symbol": "BTCUSDT", "sumOpenInterest": "85000", "timestamp": _ms("2026-06-01 04:00:00")},
                    {"symbol": "BTCUSDT", "sumOpenInterest": "88000", "timestamp": _ms("2026-06-01 16:00:00")},
                ],
            )
        if url.endswith(GLOBAL_LONG_SHORT_ACCOUNT_RATIO_PATH):
            return _FakeResponse(
                200,
                [
                    {"symbol": "BTCUSDT", "longShortRatio": "1.25", "timestamp": _ms("2026-06-01 04:00:00")},
                    {"symbol": "BTCUSDT", "longShortRatio": "2.05", "timestamp": _ms("2026-06-01 16:00:00")},
                ],
            )
        return _FakeResponse(404)

    fake_client = BinanceFuturesPositioningClient(
        http_get=fake_binance_get,
        retry_backoff_sec=0.0,
        sleep_fn=lambda _s: None,
    )
    service = StrategyV2BacktestService(
        frame_fetcher=lambda *_args, **_kwargs: ohlcv.copy(),
        positioning_enricher=lambda frame, member, freq, fields: fake_client.enrich_ohlcv_frame(
            frame, symbol=str(member["symbol"]), period=freq, fields=fields
        ),
    )
    candidates = [
        {
            "key": "Crypto:BTC/USDT@okx:swap",
            "market": "Crypto",
            "symbol": "BTC/USDT",
            "exchange_id": "okx",
            "market_type": "swap",
        }
    ]
    bundles = load_live_frequency_frames(
        service=service,
        candidates=candidates,
        manifest=manifest,
        end_date=datetime(2026, 6, 1, 16, 0, tzinfo=timezone.utc),
    )
    enriched = bundles["4h"]["Crypto:BTC/USDT@okx:swap"]
    assert enriched.loc[pd.Timestamp("2026-06-01 00:00:00"), "open_interest"] == pytest.approx(85000.0)
    assert enriched.loc[pd.Timestamp("2026-06-01 12:00:00"), "open_interest"] == pytest.approx(88000.0)
    assert enriched.loc[pd.Timestamp("2026-06-01 12:00:00"), "long_short_ratio"] == pytest.approx(2.05)

    # 3. Strategy without positioning subscription skips enrichment completely.
    plain_manifest = SimpleNamespace(
        subscriptions=(SimpleNamespace(frequency="4h", fields=("open", "high", "low", "close", "volume")),)
    )
    out_plain = enrich_subscription_positioning_frames(
        {"4h": {"Crypto:BTC/USDT@swap": ohlcv.copy()}},
        [{"key": "Crypto:BTC/USDT@swap", "market": "Crypto", "symbol": "BTC/USDT", "market_type": "swap"}],
        plain_manifest,
        enricher=spy_enricher,
    )
    assert called["n"] == 0
    assert "open_interest" not in out_plain["4h"]["Crypto:BTC/USDT@swap"].columns
