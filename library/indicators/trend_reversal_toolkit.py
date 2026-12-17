my_indicator_name = "Trend Reversal Toolkit"
my_indicator_description = "EMA trend filter with ATR bands, RSI confirmation, and visual reversal markers for chart analysis."

# @param fast_ema int 21 Fast EMA period
# @param slow_ema int 55 Slow EMA period
# @param trend_ema int 200 Long trend EMA period
# @param atr_len int 14 ATR period
# @param atr_mult float 2.0 ATR band multiplier
# @param rsi_len int 14 RSI period
# @param rsi_bull float 55.0 RSI bullish threshold
# @param rsi_bear float 45.0 RSI bearish threshold
# @param pivot_lookback int 3 Pivot lookback for reversal hints
# @param show_atr_bands bool True Show ATR trend bands
# @param show_trend_ema bool True Show long trend EMA

df = df.copy()

fast_ema = int(params.get('fast_ema', 21))
slow_ema = int(params.get('slow_ema', 55))
trend_ema = int(params.get('trend_ema', 200))
atr_len = int(params.get('atr_len', 14))
atr_mult = float(params.get('atr_mult', 2.0))
rsi_len = int(params.get('rsi_len', 14))
rsi_bull = float(params.get('rsi_bull', 55.0))
rsi_bear = float(params.get('rsi_bear', 45.0))
pivot_lookback = int(params.get('pivot_lookback', 3))
show_atr_bands = bool(params.get('show_atr_bands', True))
show_trend_ema = bool(params.get('show_trend_ema', True))

close = pd.to_numeric(df['close'], errors='coerce')
high = pd.to_numeric(df['high'], errors='coerce')
low = pd.to_numeric(df['low'], errors='coerce')
open_ = pd.to_numeric(df['open'], errors='coerce')

def edge(series_bool):
    s = series_bool.fillna(False).astype(bool)
    prev = s.shift(1, fill_value=False).astype(bool)
    return s & (~prev)

def to_list_clean(series):
    values = []
    for v in series.tolist():
        if pd.isna(v) or not np.isfinite(v):
            values.append(None)
        else:
            values.append(float(v))
    return values

# Core trend measures
ema_fast = close.ewm(span=fast_ema, adjust=False, min_periods=fast_ema).mean()
ema_slow = close.ewm(span=slow_ema, adjust=False, min_periods=slow_ema).mean()
ema_trend = close.ewm(span=trend_ema, adjust=False, min_periods=trend_ema).mean()

# ATR
prev_close = close.shift(1)
tr1 = (high - low).abs()
tr2 = (high - prev_close).abs()
tr3 = (low - prev_close).abs()
tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
atr = tr.ewm(alpha=1.0 / atr_len, adjust=False, min_periods=atr_len).mean()

upper_band = ema_slow + atr * atr_mult
lower_band = ema_slow - atr * atr_mult

# RSI
delta = close.diff()
gain = delta.clip(lower=0)
loss = (-delta).clip(lower=0)
avg_gain = gain.ewm(alpha=1.0 / rsi_len, adjust=False, min_periods=rsi_len).mean()
avg_loss = loss.ewm(alpha=1.0 / rsi_len, adjust=False, min_periods=rsi_len).mean()
rs = (avg_gain / avg_loss.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan)
rsi = (100 - (100 / (1 + rs))).fillna(50)

# Trend regime
bull_trend = (ema_fast > ema_slow) & (close > ema_slow) & (rsi >= rsi_bull)
bear_trend = (ema_fast < ema_slow) & (close < ema_slow) & (rsi <= rsi_bear)

# Cross events
bull_cross = edge((ema_fast > ema_slow) & (ema_fast.shift(1) <= ema_slow.shift(1)))
bear_cross = edge((ema_fast < ema_slow) & (ema_fast.shift(1) >= ema_slow.shift(1)))

# Reversal hints using local pivots plus momentum recovery/failure
left = pivot_lookback
right = pivot_lookback

roll_low = low.rolling(window=left + right + 1, min_periods=left + right + 1).min()
roll_high = high.rolling(window=left + right + 1, min_periods=left + right + 1).max()

pivot_low_raw = (low == roll_low)
pivot_high_raw = (high == roll_high)

pivot_low = pivot_low_raw.shift(right, fill_value=False).astype(bool)
pivot_high = pivot_high_raw.shift(right, fill_value=False).astype(bool)

bull_reversal_setup = pivot_low & (close > ema_fast) & (rsi > 50) & (close > open_)
bear_reversal_setup = pivot_high & (close < ema_fast) & (rsi < 50) & (close < open_)

bull_reversal = edge(bull_reversal_setup)
bear_reversal = edge(bear_reversal_setup)

# Exhaustion / invalidation style visual warnings
long_warning = edge((close < ema_slow) & (rsi < 50) & bull_trend.shift(1, fill_value=False))
short_warning = edge((close > ema_slow) & (rsi > 50) & bear_trend.shift(1, fill_value=False))

# Plot preparation
ema_fast_plot = to_list_clean(ema_fast)
ema_slow_plot = to_list_clean(ema_slow)
ema_trend_plot = to_list_clean(ema_trend if show_trend_ema else pd.Series([None] * len(df), index=df.index))
upper_band_plot = to_list_clean(upper_band if show_atr_bands else pd.Series([None] * len(df), index=df.index))
lower_band_plot = to_list_clean(lower_band if show_atr_bands else pd.Series([None] * len(df), index=df.index))
rsi_plot = to_list_clean(rsi)

# Marker arrays
bull_cross_marks = [float(low.iloc[i] * 0.995) if bool(bull_cross.iloc[i]) and pd.notna(low.iloc[i]) else None for i in range(len(df))]
bear_cross_marks = [float(high.iloc[i] * 1.005) if bool(bear_cross.iloc[i]) and pd.notna(high.iloc[i]) else None for i in range(len(df))]
bull_reversal_marks = [float(low.iloc[i] * 0.992) if bool(bull_reversal.iloc[i]) and pd.notna(low.iloc[i]) else None for i in range(len(df))]
bear_reversal_marks = [float(high.iloc[i] * 1.008) if bool(bear_reversal.iloc[i]) and pd.notna(high.iloc[i]) else None for i in range(len(df))]
long_warning_marks = [float(high.iloc[i] * 1.01) if bool(long_warning.iloc[i]) and pd.notna(high.iloc[i]) else None for i in range(len(df))]
short_warning_marks = [float(low.iloc[i] * 0.99) if bool(short_warning.iloc[i]) and pd.notna(low.iloc[i]) else None for i in range(len(df))]

output = {
    'name': my_indicator_name,
    'plots': [
        {
            'name': 'EMA Fast',
            'data': ema_fast_plot,
            'color': '#00C2FF',
            'overlay': True,
            'type': 'line'
        },
        {
            'name': 'EMA Slow',
            'data': ema_slow_plot,
            'color': '#FF9800',
            'overlay': True,
            'type': 'line'
        },
        {
            'name': 'EMA Trend',
            'data': ema_trend_plot,
            'color': '#9C27B0',
            'overlay': True,
            'type': 'line'
        },
        {
            'name': 'ATR Upper',
            'data': upper_band_plot,
            'color': '#90CAF9',
            'overlay': True,
            'type': 'line'
        },
        {
            'name': 'ATR Lower',
            'data': lower_band_plot,
            'color': '#90CAF9',
            'overlay': True,
            'type': 'line'
        },
        {
            'name': 'RSI',
            'data': rsi_plot,
            'color': '#26A69A',
            'overlay': False,
            'type': 'line'
        }
    ],
    'signals': [
        {
            'type': 'buy',
            'text': 'Bull Trend Shift',
            'color': '#00E676',
            'data': bull_cross_marks
        },
        {
            'type': 'sell',
            'text': 'Bear Trend Shift',
            'color': '#FF5252',
            'data': bear_cross_marks
        },
        {
            'type': 'buy',
            'text': 'Bull Reversal Hint',
            'color': '#00C853',
            'data': bull_reversal_marks
        },
        {
            'type': 'sell',
            'text': 'Bear Reversal Hint',
            'color': '#D50000',
            'data': bear_reversal_marks
        },
        {
            'type': 'sell',
            'text': 'Long Trend Warning',
            'color': '#FF7043',
            'data': long_warning_marks
        },
        {
            'type': 'buy',
            'text': 'Short Trend Warning',
            'color': '#42A5F5',
            'data': short_warning_marks
        }
    ],
    'layers': [],
    'calculatedVars': {}
}
