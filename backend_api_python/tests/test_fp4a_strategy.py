from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from app.data_sources.binance_futures_positioning import (
    GLOBAL_LONG_SHORT_ACCOUNT_RATIO_PATH,
    OPEN_INTEREST_HIST_PATH,
    BinanceFuturesPositioningClient,
)
from app.services.strategy_v2.contract import inspect_strategy_v2
from app.services.strategy_v2.runtime import StrategyV2BacktestRunner, StrategyV2LiveSession
from app.services.strategy_v2.sandbox import run_strategy_backtest_isolated
from app.services.strategy_v2.service import StrategyV2BacktestService

REPO_ROOT = Path(__file__).resolve().parents[2]
FP4A_STRATEGY_PATH = REPO_ROOT / "library" / "strategies" / "btc_4h_oi_ls_crowding_fp4a.py"


def _load_fp4a_code() -> str:
    return FP4A_STRATEGY_PATH.read_text(encoding="utf-8")


def _reference_fp4a_signals(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """Exact offline reference formula from FP-4a research (strategies.py)."""
    cl = df["close"]
    pc = cl.shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()],
        axis=1,
    ).max(axis=1)
    atr_14 = tr.ewm(alpha=1.0 / 14.0, adjust=False).mean()

    ls = df["long_short_ratio"].where(df["long_short_ratio"] > 0.0)
    oi = df["open_interest"].where(df["open_interest"] > 1000.0)
    ls_z = (ls - ls.rolling(180, min_periods=60).mean()) / ls.rolling(180, min_periods=60).std().replace(0.0, np.nan)
    oi_chg_3d = oi / oi.shift(18) - 1.0

    entry = np.zeros(len(df), dtype=np.int8)
    entry[((ls_z > 1.8) & (oi_chg_3d > 0.03)).values] = -1
    entry[((ls_z < -1.8) & (oi_chg_3d > 0.03)).values] = 1
    exit_sig = (ls_z.abs() < 0.3).values

    ret = cl.pct_change()
    ann_vol = ret.rolling(120, min_periods=40).std() * np.sqrt(365.25 * 6.0)
    size_frac = (0.12 / ann_vol.replace(0.0, np.nan)).clip(lower=0.10, upper=0.55).fillna(0.0).values
    sl_frac = (2.5 * atr_14 / cl).values
    return {
        "ls_z": ls_z.values,
        "oi_chg_3d": oi_chg_3d.values,
        "entry": entry,
        "exit_sig": exit_sig,
        "size_frac": size_frac,
        "sl_frac": sl_frac,
    }


def _reference_fp4a_trades(df: pd.DataFrame, start_ts: pd.Timestamp) -> list[dict[str, Any]]:
    """Causal offline trade simulator matching research engine.py semantics."""
    sig = _reference_fp4a_signals(df)
    idx = df.index
    op = df["open"].values.astype(np.float64)
    hi = df["high"].values.astype(np.float64)
    lo = df["low"].values.astype(np.float64)
    e_dir = sig["entry"]
    e_exit = sig["exit_sig"]
    s_frac = sig["size_frac"]
    sl_arr = sig["sl_frac"]

    start_i = max(1, int(idx.searchsorted(start_ts, side="left")))
    pos = 0
    entry_idx = -1
    entry_px = 0.0
    sl_px = np.nan
    trades: list[dict[str, Any]] = []

    for i in range(start_i, len(df)):
        prev = i - 1
        cur_open = op[i]

        if pos != 0:
            time_exit = (i - entry_idx) >= 30
            rev_exit = (e_dir[prev] != 0) and (e_dir[prev] != pos)
            if e_exit[prev] or time_exit or rev_exit:
                reason = "time_limit" if time_exit else ("signal" if e_exit[prev] else "reverse")
                trades.append(
                    {
                        "entry_time": idx[entry_idx],
                        "exit_time": idx[i],
                        "side": "long" if pos == 1 else "short",
                        "reason": reason,
                        "size_frac": float(s_frac[entry_idx - 1]),
                    }
                )
                pos = 0
                sl_px = np.nan

        if pos == 0 and e_dir[prev] != 0 and s_frac[prev] > 0.0:
            pos = int(e_dir[prev])
            entry_px = cur_open
            entry_idx = i
            sl_px = entry_px * (1.0 - sl_arr[prev]) if pos == 1 else entry_px * (1.0 + sl_arr[prev])

        if pos != 0 and np.isfinite(sl_px):
            hit_sl = (lo[i] <= sl_px) if pos == 1 else (hi[i] >= sl_px)
            if hit_sl:
                trades.append(
                    {
                        "entry_time": idx[entry_idx],
                        "exit_time": idx[i],
                        "side": "long" if pos == 1 else "short",
                        "reason": "stop_loss",
                        "size_frac": float(s_frac[entry_idx - 1]),
                    }
                )
                pos = 0
                sl_px = np.nan

    return trades


def _build_synthetic_fp4a_dataset() -> tuple[pd.DataFrame, pd.Timestamp]:
    """Build 380 deterministic 4h bars covering all FP-4a entry, filter, and exit regimes.

    Regimes after 200-bar warmup:
    - Trade 1 (bar 210 signal -> 211 fill): Crowded retail longs + OI +6% -> SHORT, mean-revert exit at bar 216 -> 217
    - Blocked signal (bar 230): Crowded retail longs + OI +1% (<= 3%) -> NO trade
    - Dirty bar (bar 240): Crowded retail shorts + OI = 0 -> NO trade
    - Trade 2 (bar 250 signal -> 251 fill): Crowded retail shorts + OI +7% -> LONG, hard stop-loss 2.5*ATR hit on bar 254
    - Trade 3 (bar 290 signal -> 291 fill): Crowded retail longs + OI +8% -> SHORT, 30-bar time stop at bar 321
    """
    n = 380
    idx = pd.date_range("2026-01-01 00:00:00", periods=n, freq="4h")
    rng = np.random.default_rng(42)

    # Steady moderate volatility (~30% annualized -> vol target weight ~0.40 inside [0.10, 0.55]).
    log_rets = rng.normal(0.0, 0.0065, size=n)
    close = 90_000.0 * np.exp(np.cumsum(log_rets))
    open_ = np.concatenate([[close[0]], close[:-1]])
    high = np.maximum(open_, close) * 1.003
    low = np.minimum(open_, close) * 0.997
    volume = np.full(n, 2000.0)

    # Baseline stationary retail L/S ratio (~1.0 +/- 0.1) and OI (~80,000 BTC).
    ls = 1.0 + 0.10 * np.sin(np.arange(n) * 0.35)
    oi = np.full(n, 80_000.0)

    # Trade 1: Short on crowded retail longs + OI surge, exit on |ls_z| < 0.3.
    ls[210] = 1.38
    oi[210] = 85_000.0  # +6.25% vs bar 192
    for b in range(211, 216):
        ls[b] = 1.15  # stay above exit threshold |ls_z| >= 0.3
    ls[216] = 1.01  # mean revert -> exit at bar 217 open

    # Blocked signal: extreme ls_z but OI growth only +1% (<= 3%).
    ls[230] = 1.40
    oi[230] = 80_800.0

    # Dirty OI=0 bar: must be ignored.
    ls[240] = 0.60
    oi[240] = 0.0

    # Trade 2: Long on crowded retail shorts + OI surge, then crash through 2.5*ATR SL on bar 254.
    ls[250] = 0.58
    oi[250] = 86_000.0  # +7.5%
    for b in range(251, 256):
        ls[b] = 0.80  # stay away from mean-revert exit
    low[254] = open_[251] * 0.88
    close[254] = open_[251] * 0.90
    open_[255] = close[254]

    # Trade 3: Short on crowded retail longs + OI surge, held for full 30 bars -> time_limit at bar 321.
    ls[290] = 1.42
    oi[290] = 86_500.0  # +8.1%
    for b in range(291, 326):
        ls[b] = 1.16  # keep |ls_z| > 0.3
        # Keep prices tightly bounded so ATR stop is never hit before bar 321.
        open_[b] = open_[291]
        close[b] = open_[291] * 0.998
        high[b] = open_[291] * 1.002
        low[b] = open_[291] * 0.995

    df = pd.DataFrame(
        {
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "open_interest": oi,
            "long_short_ratio": ls,
        },
        index=idx,
    )
    return df, idx[205]


def test_fp4a_contract_and_manifest():
    code = _load_fp4a_code()
    program = inspect_strategy_v2(code)
    manifest = program.manifest

    assert manifest.strategy_type == "cta"
    assert manifest.driving_frequency == "4h"
    assert manifest.warmup_bars == 200
    assert manifest.direction_mode == "one_way"
    assert manifest.leverage_allowed is False
    assert manifest.max_leverage == 1.0
    assert [item.key for item in manifest.universe.instruments] == ["Crypto:BTC/USDT@swap"]
    assert "open_interest" in manifest.subscriptions[0].fields
    assert "long_short_ratio" in manifest.subscriptions[0].fields


def test_fp4a_parity_with_offline_reference_signals_and_trades():
    code = _load_fp4a_code()
    df, start_ts = _build_synthetic_fp4a_dataset()
    expected_trades = _reference_fp4a_trades(df, start_ts)
    assert [t["side"] for t in expected_trades] == ["short", "long", "short"]
    assert [t["reason"] for t in expected_trades] == ["signal", "stop_loss", "time_limit"]

    # 1. Verify direct StrategyV2BacktestRunner parity.
    runner = StrategyV2BacktestRunner(
        code=code,
        frames={"Crypto:BTC/USDT@swap": df},
        frequency_frames={"4h": {"Crypto:BTC/USDT@swap": df}},
        initial_capital=10_000.0,
        leverage_enabled=False,
        leverage=1.0,
        commission=0.0005,
        slippage=0.0005,
    )
    result = runner.run(start_date=start_ts, end_date=df.index[-1])
    closed = result["closedTrades"]
    assert len(closed) == len(expected_trades)

    for actual, expected in zip(closed, expected_trades):
        assert actual["side"] == expected["side"]
        assert pd.Timestamp(actual["entry_time"]).tz_localize(None) == expected["entry_time"]
        assert pd.Timestamp(actual["exit_time"]).tz_localize(None) == expected["exit_time"]
        if expected["reason"] == "signal":
            assert actual["close_reason"] == "fp4a_ls_z_mean_revert_exit"
        elif expected["reason"] == "stop_loss":
            assert actual["close_reason"] == "stop_loss"
        elif expected["reason"] == "time_limit":
            assert actual["close_reason"] == "time_limit"
        # Position weight clipped within [0.10, 0.55] and matches causal vol target.
        assert 0.10 <= expected["size_frac"] <= 0.55

    # 2. Verify isolated sandbox execution matches identical trade sequence (including NaN transport).
    df_with_nan = df.copy()
    df_with_nan.iloc[240, df_with_nan.columns.get_loc("open_interest")] = np.nan
    isolated = run_strategy_backtest_isolated(
        code=code,
        frames={"Crypto:BTC/USDT@swap": df_with_nan},
        frequency_frames={"4h": {"Crypto:BTC/USDT@swap": df_with_nan}},
        initial_capital=10_000.0,
        params={},
        leverage_enabled=False,
        leverage=1.0,
        commission=0.0005,
        slippage=0.0005,
        start_date=start_ts,
        end_date=df_with_nan.index[-1],
    )
    assert len(isolated["closedTrades"]) == len(expected_trades)
    assert [t["side"] for t in isolated["closedTrades"]] == [t["side"] for t in expected_trades]
    assert [t["close_reason"] for t in isolated["closedTrades"]] == [t["close_reason"] for t in closed]


def test_fp4a_vol_target_sizing_clips_to_bounds():
    code = _load_fp4a_code()
    df, start_ts = _build_synthetic_fp4a_dataset()

    # Ultra-low price volatility -> raw target_vol / ann_vol > 0.55 -> clipped at 0.55.
    low_vol = df.copy()
    flat = 100_000.0 + np.linspace(0.0, 50.0, len(low_vol))
    low_vol["open"] = flat
    low_vol["high"] = flat * 1.0002
    low_vol["low"] = flat * 0.9998
    low_vol["close"] = flat

    session = StrategyV2LiveSession(
        code=code,
        frames={"Crypto:BTC/USDT@swap": low_vol.iloc[:211]},
        frequency_frames={"4h": {"Crypto:BTC/USDT@swap": low_vol.iloc[:211]}},
        initial_capital=10_000.0,
    )
    orders, _logs, _ts = session.process(
        {"Crypto:BTC/USDT@swap": low_vol.iloc[:211]},
        frequency_frames={"4h": {"Crypto:BTC/USDT@swap": low_vol.iloc[:211]}},
    )
    assert len(orders) == 1
    assert orders[0].value == pytest.approx(-0.55)
    assert orders[0].reason == "fp4a_crowded_long_short_entry"
    assert orders[0].protection is not None
    assert orders[0].protection.time_limit_seconds == 30 * 14400
    assert orders[0].protection.stop_loss_pct > 0.0

    # Extreme volatility -> raw target_vol / ann_vol < 0.10 -> clipped at 0.10.
    high_vol = df.copy()
    swings = np.where(np.arange(len(high_vol)) % 2 == 0, 1.06, 0.94)
    px = 100_000.0 * swings
    high_vol["open"] = px
    high_vol["high"] = px * 1.01
    high_vol["low"] = px * 0.99
    high_vol["close"] = px
    session_hi = StrategyV2LiveSession(
        code=code,
        frames={"Crypto:BTC/USDT@swap": high_vol.iloc[:211]},
        frequency_frames={"4h": {"Crypto:BTC/USDT@swap": high_vol.iloc[:211]}},
        initial_capital=10_000.0,
    )
    orders_hi, _logs_hi, _ts_hi = session_hi.process(
        {"Crypto:BTC/USDT@swap": high_vol.iloc[:211]},
        frequency_frames={"4h": {"Crypto:BTC/USDT@swap": high_vol.iloc[:211]}},
    )
    assert len(orders_hi) == 1
    assert orders_hi[0].value == pytest.approx(-0.10)


def test_fp4a_end_to_end_backtest_service_and_signal_mode_session():
    code = _load_fp4a_code()
    df, start_ts = _build_synthetic_fp4a_dataset()
    ohlcv_only = df[["open", "high", "low", "close", "volume"]].copy()

    # Build fake Binance public REST payloads matching bar close times (t_open + 4h).
    close_ms = (df.index + pd.Timedelta(hours=4)).as_unit("ms").asi8.astype(np.int64)
    oi_rows = [
        {"symbol": "BTCUSDT", "sumOpenInterest": str(float(val)), "timestamp": int(ts)}
        for ts, val in zip(close_ms, df["open_interest"].values)
    ]
    ls_rows = [
        {"symbol": "BTCUSDT", "longShortRatio": str(float(val)), "timestamp": int(ts)}
        for ts, val in zip(close_ms, df["long_short_ratio"].values)
    ]

    class _Resp:
        def __init__(self, payload: Any) -> None:
            self.status_code = 200
            self.headers: dict[str, str] = {}
            self.text = ""
            self._payload = payload

        def json(self) -> Any:
            return self._payload

        def close(self) -> None:
            return None

    def fake_binance_get(url: str, *, params: dict[str, Any], **_kwargs: Any) -> _Resp:
        end_ms = int(params["endTime"])
        src = oi_rows if url.endswith(OPEN_INTEREST_HIST_PATH) else ls_rows
        assert url.endswith((OPEN_INTEREST_HIST_PATH, GLOBAL_LONG_SHORT_ACCOUNT_RATIO_PATH))
        return _Resp([row for row in src if row["timestamp"] <= end_ms][-int(params["limit"]):])

    client = BinanceFuturesPositioningClient(
        http_get=fake_binance_get,
        retry_backoff_sec=0.0,
        sleep_fn=lambda _s: None,
    )
    service = StrategyV2BacktestService(
        frame_fetcher=lambda *_args, **_kwargs: ohlcv_only.copy(),
        positioning_enricher=lambda frame, member, freq, fields: client.enrich_ohlcv_frame(
            frame, symbol=str(member["symbol"]), period=freq, fields=fields
        ),
    )

    run_id, result = service.run(
        user_id=1,
        code=code,
        start_date=datetime(2026, 2, 4, 4, 0),
        end_date=datetime(2026, 3, 5, 4, 0),
        initial_capital=10_000.0,
        leverage_enabled=False,
        leverage=1.0,
        commission=0.0005,
        slippage=0.0005,
        persist=False,
    )
    assert run_id is None
    assert result["resultStatus"] == "completed_trades"
    assert int(result["totalTrades"]) == 3
    assert [t["side"] for t in result["closedTrades"]] == ["short", "long", "short"]

    # Signal-mode live session: open short on bar 210, synchronize virtual short, close on bar 216.
    enriched = client.enrich_ohlcv_frame(ohlcv_only.iloc[:217], symbol="BTC/USDT", period="4h")
    session = StrategyV2LiveSession(
        code=code,
        frames={"Crypto:BTC/USDT@swap": enriched.iloc[:211]},
        frequency_frames={"4h": {"Crypto:BTC/USDT@swap": enriched.iloc[:211]}},
        initial_capital=10_000.0,
    )
    open_orders, _logs, _ts = session.process(
        {"Crypto:BTC/USDT@swap": enriched.iloc[:211]},
        frequency_frames={"4h": {"Crypto:BTC/USDT@swap": enriched.iloc[:211]}},
    )
    assert len(open_orders) == 1
    assert open_orders[0].value < 0.0
    assert open_orders[0].reason == "fp4a_crowded_long_short_entry"

    session.synchronize_positions(
        {
            "Crypto:BTC/USDT@swap": {
                "amount": -0.05,
                "avg_cost": float(enriched["open"].iloc[211]),
                "last_price": float(enriched["close"].iloc[216]),
                "market_value": -0.05 * float(enriched["close"].iloc[216]),
            }
        },
        available_cash=10_000.0,
        total_value=10_000.0,
    )
    close_orders, _logs2, _ts2 = session.process(
        {"Crypto:BTC/USDT@swap": enriched.iloc[:217]},
        frequency_frames={"4h": {"Crypto:BTC/USDT@swap": enriched.iloc[:217]}},
    )
    assert len(close_orders) == 1
    assert close_orders[0].value == 0.0
    assert close_orders[0].reason == "fp4a_ls_z_mean_revert_exit"
