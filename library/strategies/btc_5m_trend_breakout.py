"""BTC 5m Trend Breakout
Long-only BTC/USDT spot, checked on every completed 5m bar but built to trade rarely, because costs decide at 5m.
Buys when the 5m close breaks the 7-day high while the 4h trend is up. Sells when it breaks the 3-day low.
Fixed stop, no leverage.
"""

# @param entry_hours int 168 Breakout above the high of this many hours range=24:190:1
# @param exit_hours int 72 Exit below the low of this many hours range=6:190:1
# @param stop_loss_pct float 0.08 Stop loss from entry cost range=0.02:0.2:0.01
# @param target_pct float 0.95 Share of equity per position range=0.05:0.95:0.05


def initialize(context):
    g.symbol = "Crypto:BTC/USDT@spot"
    context.set_universe([g.symbol])
    context.subscribe(frequency="5m")
    context.subscribe(frequency="1h")
    context.subscribe(frequency="4h")
    context.set_warmup(200)
    context.set_benchmark(g.symbol)
    context.set_metadata(direction_mode="long_only")


def handle_data(context, data):
    entry_hours = int(context.params.get("entry_hours", 168))
    exit_hours = int(context.params.get("exit_hours", 72))
    last = get_history(1, "5m", "close", g.symbol)
    hours = get_history(190, "1h", ["high", "low"], g.symbol)
    trend = get_history(200, "4h", "close", g.symbol)
    if len(last) < 1 or len(hours) < max(entry_hours, exit_hours) or len(trend) < 150:
        return
    price = float(last["close"].iloc[-1])

    if float(get_position(g.symbol).amount or 0.0) > 0:
        if price < float(hours["low"].tail(exit_hours).min()):
            order_target(g.symbol, 0, reason="channel_low_exit")
        return

    if price <= float(hours["high"].tail(entry_hours).max()):
        return
    close = trend["close"]
    slow = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
    if float(close.ewm(span=20, adjust=False).mean().iloc[-1]) > slow and float(close.iloc[-1]) > slow:
        order_target_percent(
            g.symbol,
            float(context.params.get("target_pct", 0.95)),
            reason="channel_high_breakout",
            stop_loss_pct=float(context.params.get("stop_loss_pct", 0.08)),
        )
