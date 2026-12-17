my_indicator_name = "MACD + KDJ Signal"
my_indicator_description = "Buy when MACD histogram > 0 and DIF > DEA; exit when K, D, J are all above 80."

# @param macd_fast int 12 MACD fast EMA period
# @param macd_slow int 26 MACD slow EMA period
# @param macd_signal int 9 MACD signal EMA period
# @param kdj_n int 9 KDJ lookback period
# @param kdj_k_smooth int 3 K smoothing period
# @param kdj_d_smooth int 3 D smoothing period
# @param overbought float 80 Overbought threshold

df = df.copy()

macd_fast = int(params.get('macd_fast', 12))
macd_slow = int(params.get('macd_slow', 26))
macd_signal = int(params.get('macd_signal', 9))
kdj_n = int(params.get('kdj_n', 9))
kdj_k_smooth = int(params.get('kdj_k_smooth', 3))
kdj_d_smooth = int(params.get('kdj_d_smooth', 3))
overbought = float(params.get('overbought', 80))

close = df['close'].astype(float)
high = df['high'].astype(float)
low = df['low'].astype(float)

dif = close.ewm(span=macd_fast, adjust=False).mean() - close.ewm(span=macd_slow, adjust=False).mean()
dea = dif.ewm(span=macd_signal, adjust=False).mean()
macd_hist = (dif - dea) * 2.0

lowest_low = low.rolling(window=kdj_n, min_periods=kdj_n).min()
highest_high = high.rolling(window=kdj_n, min_periods=kdj_n).max()
range_hl = (highest_high - lowest_low).replace(0, np.nan)
rsv = ((close - lowest_low) / range_hl * 100.0).fillna(50.0)

alpha_k = 1.0 / max(kdj_k_smooth, 1)
alpha_d = 1.0 / max(kdj_d_smooth, 1)
k = rsv.ewm(alpha=alpha_k, adjust=False).mean()
d = k.ewm(alpha=alpha_d, adjust=False).mean()
j = 3.0 * k - 2.0 * d

buy_condition = (macd_hist > 0) & (dif > dea)
sell_condition = (k > overbought) & (d > overbought) & (j > overbought)

buy_signal = buy_condition.fillna(False) & ~buy_condition.shift(1).fillna(False)
sell_signal = sell_condition.fillna(False) & ~sell_condition.shift(1).fillna(False)

buy_marks = [low.iloc[i] * 0.995 if bool(buy_signal.iloc[i]) else None for i in range(len(df))]
sell_marks = [high.iloc[i] * 1.005 if bool(sell_signal.iloc[i]) else None for i in range(len(df))]

def series_to_list(series):
    clean = series.replace([np.inf, -np.inf], np.nan)
    return [None if pd.isna(v) else float(v) for v in clean]

output = {
    'name': my_indicator_name,
    'plots': [
       
    ],
    'signals': [
        {'type': 'buy', 'text': 'Long Entry', 'data': buy_marks, 'color': '#52c41a'},
        {'type': 'sell', 'text': 'Long Exit', 'data': sell_marks, 'color': '#ff4d4f'}
    ],
    'layers': []
}
