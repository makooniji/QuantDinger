---
name: qd-strategy-status
description: Report what the local QuantDinger strategies are doing right now - running state, positions, paper P&L, today's fills and problems. Use when the user asks for 策略状态, 持仓, 模拟盘盈亏 or whether a strategy is still running. Read-only.
---

# QuantDinger strategy status

1. Run `../../../integrations/jarvis/qd_data.sh` (relative to this file). It only reads.
2. Answer in Chinese, at most ten lines:
   - BTC price and today's move (`BTC day` line, Beijing calendar day).
   - Each running strategy: position, cumulative P&L, fills today.
     Cumulative P&L = `cash_balance - initial_cash + unrealized_pnl`; no account row means 0.
   - Stopped strategies only if they traded today.
   - Warnings, errors or unhealthy containers, if any.

Boundaries: do not place orders, start, stop or edit strategies, or change settings. If the script
fails or Docker is down, say so and give no numbers. Do not present short-term paper profit as proof
that a strategy works.
