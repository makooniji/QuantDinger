"""BTC 15m Trend Reversal Long Short
BTC/USDT perpetual strategy from the Trend Reversal Toolkit indicator, on completed 15m bars.
Goes long on "Bull Trend Shift", reverses to short on "Bear Trend Shift", and holds until the opposite signal
or the ATR stop. After a stop it waits for the next signal. One-way position, 1x leverage.
The EMA defaults are slower than the indicator's 21/55, which loses to trading costs on 15m bars.
"""
import numpy as np

# @param fast_ema int 336 Fast EMA period range=5:400:1
# @param slow_ema int 880 Slow EMA period range=10:1000:1
# @param atr_len int 14 ATR period range=5:50:1
# @param atr_mult float 20.0 Stop distance in ATR range=0.5:30:0.5
# @param rsi_len int 14 RSI period range=5:50:1
# @param rsi_bull float 55.0 RSI bullish threshold range=50:80:1
# @param rsi_bear float 45.0 RSI bearish threshold range=20:50:1
# @param target_pct float 0.95 Share of equity per position range=0.05:0.95:0.05

BARS = 2800


def initialize(context):
    g.symbol = "Crypto:BTC/USDT@swap"
    context.set_universe([g.symbol])
    context.subscribe(frequency="15m")
    context.set_warmup(BARS)
    context.set_benchmark(g.symbol)
    context.set_metadata(direction_mode="one_way")
    context.allow_leverage(max_leverage=1)


def handle_data(context, data):
    p = context.params
    bars = get_history(BARS, "15m", ["high", "low", "close"], g.symbol)
    if len(bars) < BARS:
        return
    close = bars["close"]
    fast = close.ewm(span=int(p.get("fast_ema", 336)), adjust=False).mean()
    slow = close.ewm(span=int(p.get("slow_ema", 880)), adjust=False).mean()
    move = close.diff()
    alpha = 1.0 / int(p.get("rsi_len", 14))
    gain = move.clip(lower=0).ewm(alpha=alpha, adjust=False).mean()
    loss = (-move).clip(lower=0).ewm(alpha=alpha, adjust=False).mean()
    rsi = 100 * gain / (gain + loss).replace(0, np.nan)
    bull = (fast > slow) & (close > slow) & (rsi >= float(p.get("rsi_bull", 55.0)))
    bear = (fast < slow) & (close < slow) & (rsi <= float(p.get("rsi_bear", 45.0)))

    if bool(bull.iloc[-1]) and not bool(bull.iloc[-2]):
        side = 1
    elif bool(bear.iloc[-1]) and not bool(bear.iloc[-2]):
        side = -1
    else:
        return
    if float(get_position(g.symbol).amount or 0.0) * side > 0:
        return
    previous = close.shift(1)
    true_range = np.maximum(bars["high"], previous) - np.minimum(bars["low"], previous)
    atr = float(true_range.ewm(alpha=1.0 / int(p.get("atr_len", 14)), adjust=False).mean().iloc[-1])
    stop = float(close.iloc[-1]) - side * float(p.get("atr_mult", 20.0)) * atr
    if stop > 0:
        order_target_percent(
            g.symbol,
            side * float(p.get("target_pct", 0.95)),
            reason="bull_trend_shift" if side > 0 else "bear_trend_shift",
            stop_loss_price=stop,
        )
