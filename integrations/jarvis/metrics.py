#!/usr/bin/env python3
"""Append QuantDinger readings to an Agentic OS vault's metrics.csv. Read-only towards QuantDinger."""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HEADER = "timestamp,source,metric,value,status,error"
SOURCE = "quantdinger"
KEEP = 96  # points kept per metric; the HUD draws the last 24

SQL = """
select json_build_object(
  'strategies_running', count(*),
  'paper_pnl', coalesce(sum(coalesce(a.cash_balance - a.initial_cash, 0) + coalesce(p.pnl, 0)), 0),
  'btc_position', coalesce(sum(p.btc), 0))
from qd_strategies_trading s
left join qd_strategy_virtual_accounts a on a.strategy_id = s.id
left join (select strategy_id, sum(unrealized_pnl) pnl,
                  sum(case when symbol like 'BTC/%' then case when side = 'short' then -size else size end end) btc
           from qd_strategy_virtual_positions group by 1) p on p.strategy_id = s.id
where s.status = 'running' and s.execution_mode = 'signal'
"""

PRICE = """
from app.data_sources.factory import DataSourceFactory
print('PRICE', DataSourceFactory.get_kline('Crypto', 'BTC/USDT', '1m', 2)[-1]['close'])
"""


def merge(text, readings, stamp):
    """Return the CSV with new readings added and our own old rows trimmed; other rows stay as they are."""
    rows = [line for line in text.splitlines()[1:] if line.strip()]
    rows += [f"{stamp},{SOURCE},{name},{value},ok," for name, value in readings.items()]
    seen, kept = {}, []
    for row in reversed(rows):
        cols = row.split(",")
        if len(cols) > 2 and cols[1] == SOURCE:
            seen[cols[2]] = seen.get(cols[2], 0) + 1
            if seen[cols[2]] > KEEP:
                continue
        kept.append(row)
    return "\n".join([HEADER, *reversed(kept)]) + "\n"


def run(args, stdin):
    return subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=60, check=True).stdout


def collect():
    psql = 'psql -X -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
    readings = json.loads(run(["docker", "exec", "-i", "quantdinger-db", "sh", "-c", psql], SQL))
    out = run(["docker", "exec", "-i", "-e", "PYTHONPATH=/app", "-w", "/app", "quantdinger-backend", "python", "-"], PRICE)
    readings["btc_price"] = float(next(line for line in out.splitlines() if line.startswith("PRICE ")).split()[1])
    return readings


def main(vault):
    path = Path(vault) / "system" / "metrics" / "metrics.csv"
    readings = collect()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = merge(path.read_text(encoding="utf-8") if path.exists() else HEADER, readings, stamp)
    # Replace atomically: the HUD and Obsidian read this file at any moment.
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".metrics-", delete=False) as tmp:
        tmp.write(text)
    os.chmod(tmp.name, 0o644)
    os.replace(tmp.name, path)
    print(stamp, readings)


def self_test():
    text = f"{HEADER}\n2026-01-01T00:00:00Z,youtube,subscribers,5,ok,\n"
    for i in range(KEEP + 3):
        text = merge(text, {"btc_price": i, "paper_pnl": -i}, f"t{i}")
    lines = text.splitlines()
    assert lines[0] == HEADER and "youtube,subscribers,5" in lines[1]
    prices = [line for line in lines if ",btc_price," in line]
    assert len(prices) == KEEP and prices[0].startswith("t3,") and prices[-1] == f"t{KEEP + 2},{SOURCE},btc_price,{KEEP + 2},ok,"
    print("metrics.py self-test OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
    elif len(sys.argv) == 2:
        main(sys.argv[1])
    else:
        sys.exit("Usage: metrics.py <vault> | --self-test")
