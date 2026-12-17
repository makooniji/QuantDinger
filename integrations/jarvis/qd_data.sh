#!/bin/bash
# Read-only snapshot for the qd-* skills. "Today" is the Beijing calendar day; DB times are UTC.
set -euo pipefail
date '+NOW %F %T %z'
docker exec -i quantdinger-db sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
BEGIN READ ONLY;
\set day_start '(date_trunc(''day'', now() at time zone ''Asia/Shanghai'') - interval ''8 hours'')'
\echo == strategies
select s.id, s.strategy_name, s.status, s.execution_mode, a.initial_cash, a.cash_balance, a.realized_pnl, a.total_commission
from qd_strategies_trading s left join qd_strategy_virtual_accounts a on a.strategy_id = s.id order by s.id;
\echo == positions
select strategy_id, symbol, side, size, entry_price, current_price, unrealized_pnl, updated_at + interval '8 hours' as updated_bj
from qd_strategy_virtual_positions where size <> 0 order by strategy_id;
\echo == fills today
select strategy_id, type, price, amount, commission, profit, close_reason, created_at + interval '8 hours' as time_bj
from qd_strategy_virtual_trades where created_at >= :day_start order by id;
\echo == problems today
select strategy_id, level, count(*), left(max(message), 160) as sample
from qd_strategy_logs where timestamp >= :day_start and lower(level) in ('warning','error','critical') group by 1, 2;
COMMIT;
SQL
echo "== containers not healthy"
docker ps -a --filter name=quantdinger --format '{{.Names}} {{.Status}}' | grep -v '(healthy)' | grep -v 'Exited (0)' || echo none
docker exec -i -e PYTHONPATH=/app -w /app quantdinger-backend python - 2>/dev/null <<'PY' | grep '^BTC'
from datetime import datetime, timedelta, timezone
from app.data_sources.factory import DataSourceFactory
bj = timezone(timedelta(hours=8))
today = datetime.now(bj).date()
bars = [b for b in DataSourceFactory.get_kline('Crypto', 'BTC/USDT', '1H', 30)
        if datetime.fromtimestamp(int(b['time']), bj).date() == today]
print('BTC day open', bars[0]['open'], 'high', max(float(b['high']) for b in bars),
      'low', min(float(b['low']) for b in bars), 'last', bars[-1]['close'], 'hours', len(bars))
PY
