"""BTC/USDT 4h OI + Retail L/S Crowding Reversal (FP-4a)
Contrarian 4h BTC/USDT perpetual strategy driven by Binance Futures Open
Interest buildup and retail Long/Short Account Ratio crowding.

Universe: Crypto:BTC/USDT@swap on completed 4h bars (one-way, 1x / no leverage).
Signals (frozen FP-4a defaults):
- Retail L/S account ratio 30-day (180 x 4h) rolling Z-score (min_periods=60)
- 3-day (18 x 4h) Open Interest change rate: OI_t / OI_{t-18} - 1
- Short entry: ls_z > +1.8 and oi_chg_3d > +3%
- Long entry:  ls_z < -1.8 and oi_chg_3d > +3%
- Exit: |ls_z| < 0.3, hard stop loss 2.5 * ATR(14), or 30-bar (5-day) time stop
- Sizing: causal inverse-volatility target clip(12% / 20d_ann_vol, 0.10, 0.55)
"""

import math

import numpy as np
import pandas as pd

# @param z_win int 180 Rolling Z-score window in 4h bars (30d) range=60:360:10
# @param z_min_periods int 60 Minimum valid bars for rolling Z-score range=20:180:10
# @param ls_z_threshold float 1.8 Retail L/S Z-score entry threshold range=1.0:3.0:0.1
# @param ls_z_exit float 0.3 Retail L/S Z-score mean-reversion exit range=0.05:1.0:0.05
# @param oi_lookback int 18 Open Interest change lookback in 4h bars (3d) range=6:42:6
# @param oi_chg_min float 0.03 Minimum 3-day Open Interest growth rate range=0.0:0.15:0.01
# @param min_valid_oi float 1000.0 Minimum valid BTC Open Interest filter range=0.0:5000.0:100.0
# @param atr_period int 14 Wilder ATR period range=5:30:1
# @param sl_atr_mult float 2.5 Hard stop-loss distance in ATR multiples range=1.0:5.0:0.25
# @param max_hold_bars int 30 Maximum holding bars on 4h timeframe (5d) range=6:60:6
# @param vol_lookback int 120 Realized volatility lookback in 4h bars (20d) range=30:240:10
# @param target_vol float 0.12 Annualized target volatility range=0.05:0.30:0.01
# @param min_weight float 0.10 Minimum position equity weight range=0.05:0.30:0.05
# @param max_weight float 0.55 Maximum position equity weight (unlevered) range=0.10:1.0:0.05

BAR_SECONDS_4H = 14400
BARS_PER_YEAR_4H = 2191.5
HISTORY_BARS = 240


def initialize(context):
    g.symbol = "Crypto:BTC/USDT@swap"
    context.set_universe([g.symbol])
    context.set_benchmark(g.symbol)
    context.subscribe(
        frequency="4h",
        fields=[
            "open",
            "high",
            "low",
            "close",
            "volume",
            "open_interest",
            "long_short_ratio",
        ],
    )
    context.set_warmup(200)
    context.set_metadata(
        direction_mode="one_way",
        strategy_family="positioning_crowding",
        strategy_code="FP-4a",
    )
    context.allow_leverage(max_leverage=1)


def _wilder_atr(high, low, close, period):
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / float(period), adjust=False).mean()


def _causal_vol_target_weight(close, lookback, target_vol, min_weight, max_weight):
    ret = close.pct_change()
    min_periods = max(20, int(lookback) // 3)
    ann_vol = float(
        ret.rolling(int(lookback), min_periods=min_periods).std().iloc[-1]
    ) * math.sqrt(BARS_PER_YEAR_4H)
    if not math.isfinite(ann_vol) or ann_vol <= 0.0:
        return 0.0
    raw = float(target_vol) / ann_vol
    return float(min(max(raw, float(min_weight)), float(max_weight)))


def handle_data(context, data):
    p = context.params
    z_win = max(20, int(p.get("z_win", 180)))
    z_min_periods = max(10, min(z_win, int(p.get("z_min_periods", 60))))
    ls_z_threshold = float(p.get("ls_z_threshold", 1.8))
    ls_z_exit = float(p.get("ls_z_exit", 0.3))
    oi_lookback = max(1, int(p.get("oi_lookback", 18)))
    oi_chg_min = float(p.get("oi_chg_min", 0.03))
    min_valid_oi = float(p.get("min_valid_oi", 1000.0))
    atr_period = max(2, int(p.get("atr_period", 14)))
    sl_atr_mult = float(p.get("sl_atr_mult", 2.5))
    max_hold_bars = max(1, int(p.get("max_hold_bars", 30)))
    vol_lookback = max(20, int(p.get("vol_lookback", 120)))
    target_vol = float(p.get("target_vol", 0.12))
    min_weight = float(p.get("min_weight", 0.10))
    max_weight = min(1.0, float(p.get("max_weight", 0.55)))

    lookback_count = max(HISTORY_BARS, z_win + 20, vol_lookback + 20, oi_lookback + 20)
    bars = get_history(
        lookback_count,
        "4h",
        ["high", "low", "close", "open_interest", "long_short_ratio"],
        g.symbol,
    )
    if (
        len(bars) < max(z_min_periods, oi_lookback + 1, atr_period + 1)
        or "open_interest" not in bars.columns
        or "long_short_ratio" not in bars.columns
    ):
        return

    close = pd.to_numeric(bars["close"], errors="coerce")
    high = pd.to_numeric(bars["high"], errors="coerce")
    low = pd.to_numeric(bars["low"], errors="coerce")
    ls = pd.to_numeric(bars["long_short_ratio"], errors="coerce")
    ls = ls.where(ls > 0.0)
    oi = pd.to_numeric(bars["open_interest"], errors="coerce")
    oi = oi.where(oi > min_valid_oi)

    ls_mean = ls.rolling(z_win, min_periods=z_min_periods).mean()
    ls_std = ls.rolling(z_win, min_periods=z_min_periods).std().replace(0.0, np.nan)
    ls_z_series = (ls - ls_mean) / ls_std
    ls_z = float(ls_z_series.iloc[-1])

    oi_chg_series = oi / oi.shift(oi_lookback) - 1.0
    oi_chg_3d = float(oi_chg_series.iloc[-1])

    close_now = float(close.iloc[-1])
    atr_now = float(_wilder_atr(high, low, close, atr_period).iloc[-1])
    size_weight = _causal_vol_target_weight(
        close,
        vol_lookback,
        target_vol,
        min_weight,
        max_weight,
    )

    position = get_position(g.symbol)
    amount = float(position.amount or 0.0)
    pos_dir = 1 if amount > 1e-12 else (-1 if amount < -1e-12 else 0)

    if not math.isfinite(ls_z):
        return

    entry_dir = 0
    if math.isfinite(oi_chg_3d) and oi_chg_3d > oi_chg_min:
        if ls_z > ls_z_threshold:
            entry_dir = -1
        elif ls_z < -ls_z_threshold:
            entry_dir = 1

    exit_signal = abs(ls_z) < ls_z_exit
    time_limit_seconds = int(max_hold_bars * BAR_SECONDS_4H)
    sl_pct = (
        min(0.99, (sl_atr_mult * atr_now) / close_now)
        if math.isfinite(atr_now) and atr_now > 0.0 and math.isfinite(close_now) and close_now > 0.0
        else 0.0
    )

    if pos_dir != 0:
        if exit_signal:
            order_target_percent(
                g.symbol,
                0.0,
                reason="fp4a_ls_z_mean_revert_exit",
            )
            return
        if entry_dir != 0 and entry_dir != pos_dir:
            if size_weight > 0.0 and sl_pct > 0.0:
                order_target_percent(
                    g.symbol,
                    float(entry_dir) * size_weight,
                    reason=(
                        "fp4a_reverse_long_entry"
                        if entry_dir > 0
                        else "fp4a_reverse_short_entry"
                    ),
                    stop_loss_pct=sl_pct,
                    time_limit_seconds=time_limit_seconds,
                )
            else:
                order_target_percent(
                    g.symbol,
                    0.0,
                    reason="fp4a_reverse_signal_exit",
                )
        return

    if entry_dir != 0 and size_weight > 0.0 and sl_pct > 0.0:
        order_target_percent(
            g.symbol,
            float(entry_dir) * size_weight,
            reason=(
                "fp4a_crowded_short_long_entry"
                if entry_dir > 0
                else "fp4a_crowded_long_short_entry"
            ),
            stop_loss_pct=sl_pct,
            time_limit_seconds=time_limit_seconds,
        )
