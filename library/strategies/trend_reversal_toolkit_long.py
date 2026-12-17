"""Trend Reversal Toolkit Long
Long-only BTC/USDT spot strategy from the Trend Reversal Toolkit indicator, on completed bars.
Buys when "Bull Trend Shift" appears above the trend EMA. Sells when the fast EMA is below the slow EMA,
which covers both "Death" and "Bear Trend Shift". ATR stop set at entry, no leverage.
"""
import numpy as np

# @param fast_ema int 21 Fast EMA period range=5:100:1
# @param slow_ema int 55 Slow EMA period range=10:200:1
# @param trend_ema int 200 Long trend EMA period range=50:200:10
# @param atr_len int 14 ATR period range=5:50:1
# @param atr_mult float 2.0 Stop distance in ATR range=0.5:10:0.5
# @param rsi_len int 14 RSI period range=5:50:1
# @param rsi_bull float 55.0 RSI bullish threshold range=50:80:1
# @param target_pct float 0.95 Share of equity per position range=0.05:0.95:0.05

FREQUENCY = "4h"


def initialize(context):
    g.symbol = "Crypto:BTC/USDT@spot"
    context.set_universe([g.symbol])
    context.subscribe(frequency=FREQUENCY)
    context.set_warmup(800)
    context.set_benchmark(g.symbol)
    context.set_metadata(direction_mode="long_only")


def handle_data(context, data):
    p = context.params
    bars = get_history(800, FREQUENCY, ["high", "low", "close"], g.symbol)
    if len(bars) < 800:
        return
    close = bars["close"]
    fast = close.ewm(span=int(p.get("fast_ema", 21)), adjust=False).mean()
    slow = close.ewm(span=int(p.get("slow_ema", 55)), adjust=False).mean()
    if float(get_position(g.symbol).amount or 0.0) > 0:
        if float(fast.iloc[-1]) < float(slow.iloc[-1]):
            order_target(g.symbol, 0, reason="death_cross")
        return

    move = close.diff()
    alpha = 1.0 / int(p.get("rsi_len", 14))
    gain = move.clip(lower=0).ewm(alpha=alpha, adjust=False).mean()
    loss = (-move).clip(lower=0).ewm(alpha=alpha, adjust=False).mean()
    rsi = 100 * gain / (gain + loss).replace(0, np.nan)
    bull = (fast > slow) & (close > slow) & (rsi >= float(p.get("rsi_bull", 55.0)))
    trend = close.ewm(span=int(p.get("trend_ema", 200)), adjust=False).mean()
    price = float(close.iloc[-1])
    if not bool(bull.iloc[-1]) or bool(bull.iloc[-2]) or price <= float(trend.iloc[-1]):
        return
    previous = close.shift(1)
    true_range = np.maximum(bars["high"], previous) - np.minimum(bars["low"], previous)
    atr = float(true_range.ewm(alpha=1.0 / int(p.get("atr_len", 14)), adjust=False).mean().iloc[-1])
    stop = price - float(p.get("atr_mult", 2.0)) * atr
    if stop > 0:
        order_target_percent(g.symbol, float(p.get("target_pct", 0.95)), reason="bull_trend_shift", stop_loss_price=stop)
