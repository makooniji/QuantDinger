# Agent desk, strategy lab and entry signals (paper only)

Optional jobs for one user's BTC/USDT research. The debate design is inspired by
[TradingAgents](https://github.com/TauricResearch/TradingAgents); no code is taken from it.

## Turn it on

1. Configure at least one AI channel:
   - **System Settings → AI Models & Billing** (stored in PostgreSQL `qd_ai_meter_config`; takes effect immediately in `agents-worker` without restarting the container), and/or
   - Run `claude setup-token` on a computer signed in to Claude and set `CLAUDE_CODE_OAUTH_TOKEN=<the token>` in the project-root `.env`.
2. In the project-root `.env`, set `COMPOSE_PROFILES=agents` and `MULTI_AGENT_ENABLED=true`. `MULTI_AGENT_USER_ID` picks the owning user (default 1).
   Optional `MULTI_AGENT_LLM_MODE` controls channel routing:
   - `auto` (default): use Claude CLI when `CLAUDE_CODE_OAUTH_TOKEN` is set, and automatically fall back to System Settings `LLMService` if Claude is unconfigured, hits a rate/quota limit, or fails.
   - `llm_only`: always use System Settings `LLMService`.
   - `claude_only`: only use Claude CLI without fallback.
   Optional schedule controls (hot-reloaded from `.env` or passed via `docker-compose.yml` to `agents-worker`):
   - `MULTI_AGENT_DESK_HOURS_BJ`: comma-separated Beijing-time hours for scheduled 4h desk debates (for example `8,20` runs only on the 08:00 and 20:00 BJ 4h bars; empty keeps every 4h bar). Non-scheduled hours still run desk stop-loss/drawdown checks, entry watch, signals, market alerts, and the 08:00 daily report.
   - `MULTI_AGENT_LAB_ENABLED`: `true` (default) or `false`. Setting `false` cleanly pauses nightly 02:00 automatic lab proposals without errors or failure notices, while keeping all code and manual triggers intact.
3. Run `docker compose up -d --build`. The page is **Agent Desk** in the web menu.

Without either a Claude token or a configured System Settings AI channel, only the paper stop-loss and drawdown checks run. To turn it off, set `MULTI_AGENT_ENABLED=false`
and recreate the stack. `docker-compose.ghcr.yml` does not include the worker, because the published image has no Claude CLI.

## How it runs

| Task | Schedule | Work |
| --- | --- | --- |
| `quantdinger.tasks.agent_desk_tick` | 5 minutes | One debate per 4-hour candle (at most 3 tries), otherwise the exit checks |
| `quantdinger.tasks.agent_lab_tick` | 1 minute | Tests one unfinished idea, or proposes a batch once per night between 02:00 and 06:00; see [Usage limits](#usage-limits) |
| `quantdinger.tasks.agent_notice_tick` | 1 minute | Refreshes the [entry watch](#entry-watch), tells the owner once about each new event, then reads the [market readings](#market-readings) that are due; see [Notices](#notices) |
| `quantdinger.tasks.agent_signal_tick` | 1 minute | Offers each new opening fill of a running simulated strategy for a decision, with Claude's view; see [Entry signals](#entry-signals) |
| `quantdinger.tasks.agent_hud_tick` | 15 seconds | Only with `JARVIS_VAULT`: mirrors the desk, the lab and readings every 5 minutes into the Jarvis vault, and passes on decisions made on the HUD; writes a weekly note under `QuantDinger/周报/` |
| `quantdinger.tasks.agent_hud_backtests` | 10 minutes | Only with `JARVIS_VAULT`: backtests each running simulated strategy once a day for the HUD's trade page, saving nothing in QuantDinger |

`agents-worker` consumes them from the `agents` queue. The HUD side is in [integrations/jarvis](../../../../integrations/jarvis/README.md). State is in the `qd_agent_desk_*` and `qd_strategy_lab_*` tables; a
PostgreSQL advisory lock keeps ticks from overlapping, and an interrupted idea is tested again.

To run a desk debate on demand: `docker exec quantdinger-agents-worker python -m app.commands.multi_agent desk`.
To propose a lab batch now: `docker exec quantdinger-agents-worker python -m app.commands.multi_agent propose 6`.

## Desk

1. A technical analyst and a news and sentiment analyst report.
2. A bull and a bear open without seeing each other, then rebut each other.
3. A risk officer caps the position; the portfolio manager rates Buy, Overweight, Hold, Underweight or Sell, knowing how
   its earlier ratings turned out.
4. The code turns the rating into a trade on a 1,000 USDT paper account, with fees and slippage.

Limits live in the code, not in prompts: long or flat, at most 50% in BTC, 5% stop-loss, no added exposure after losing 3%
in a UTC day, and a permanent halt at 12% drawdown. The account is separate from strategies, and the desk has no order path.

News is one 24-hour timeline merged from the RSS feeds in `FEEDS`, in the style of [Folo](https://github.com/RSSNext/Folo).
A feed that fails, or has had nothing new for a week, is skipped, reported to the analyst and named on the HUD's trade page. Agents get no tools and no platform secrets, because headlines
are untrusted text. Model decisions cannot be backtested honestly, since the model may already know past prices; judge the
desk on its forward record against holding BTC.

### Market readings

`market.py` reads two public sources without a key. The news analyst and the risk officer get them as risk context.

| Reading | Source | Read every | Out of date after |
| --- | --- | --- | --- |
| Daily net flow of the US spot BTC ETFs, and the last 5 trading days | [Farside](https://farside.co.uk/btc/) | 30 minutes | 5 days, or 6 hours without a good read |
| Funding, open interest and its 24-hour change, long/short account ratio, 24-hour liquidations | Gate BTC_USDT perpetual, this exchange only | 5 minutes | 2 hours, or 1 hour without a good read |

- Each reading carries its source, its time and `ok`, `stale` or `missing`. Nothing is filled in. A day that some fund has not
  reported yet is skipped, and a page whose funds do not add up to its total is refused. If Farside changes its page, the
  reading goes stale instead of wrong.
- They live in the Redis cache, so a restart of Redis shows `missing` until the next read.
- They only warn. The code uses them for no trade: the risk officer can only lower the cap, and the portfolio manager is told
  that these figures never justify more exposure on their own. That last part is an instruction to a model, not a check in code.
- Market-wide liquidations are not covered: no free source without a key was found.

## Strategy lab

1. **Propose.** Claude reads recent arXiv and GitHub entries and its own past results, then writes one signal function per
   idea. A fixed template owns the market, size, costs (0.1% fee, 0.05% slippage per side) and stop.
2. **Judge.** An idea must make money in both 2021-2022 and 2023-2024, beat holding BTC for the risk taken, and survive its
   parameters moving by 20%. Survivors get one look at the data since 2025. That bar rises with every idea that had a look,
   because the best of many worthless ideas looks good by luck.
3. **Improve.** The next batch sees past results, but never the numbers of the final test.

Nothing starts by itself. Approving an idea starts it in simulated `signal` mode with 1,000 USDT; there is no way to start
live trading from here. Most batches should produce nothing. Only the paper record after approval is a truly unseen test.

### Usage limits

When Claude answers with a usage limit, the batch waits for the reset time in the message, or 30 minutes if there is none, and
tries again. It stops after four tries, or when the next try would be after 06:00; then the next night starts fresh. Other
errors are not retried. The HUD shows the reason, the time and the next try.

## Entry signals

1. **Find.** Each new opening fill of a running simulated strategy becomes a signal. Fills older than 30 minutes are skipped.
2. **Check.** Claude gets the market, the strategy's record, the desk's last view and the news. It answers "enter" or "wait"
   with a reason. Without Claude, or if the call fails, the signal still goes out marked as not analysed.
3. **Tell.** You get a notice in the web app's bell and, if your profile has Telegram, a Telegram message. The Jarvis HUD
   reads it aloud. `JARVIS_TRADE_URL` sets the link in the message.
4. **Decide.** You can approve or reject on the Jarvis trade page within 15 minutes. An approval opens the same position
   in a separate paper book (`qd_agent_signals`) at the current price. The position closes when the strategy closes its
   own. If the strategy has already closed it, the signal is marked missed.

The strategies keep trading their own simulation regardless of the decision. The book shows what following your
approvals earns. Nothing here places a live order; going live is a separate, manual step per strategy.

## Entry watch

The HUD's trade page shows, for each running simulated strategy: flat or held, the trend direction, which entry conditions are
met, and the price at which the next candle's close would trigger a trade. Trend reversal strategies come first.

`watch.py` runs the strategy's own code in the usual sandbox, on closed candles only, once per candle. It works on a copy
with added log lines for the conditions, and finds the trigger by judging made-up next candles up to 10% away. It uses no
Claude calls, stores no orders and leaves the running strategy alone. If the conditions disagree with the strategy's own
decision they are hidden, and if nothing can be worked out the page says why. Not covered: strategies with several symbols or
schedules, and strategies whose private state is not saved.

A trigger is where one candle would have to close, not a forecast. Live stops act on ticks, not on candle closes.

## Notices

Every notice goes to the web app's bell and, if the profile's default channels include Telegram, to Telegram. Each event has
one row in `qd_agent_notices`, written before sending, so a restart never repeats it. The row keeps what each channel
answered. A failed send is shown, not tried again.

| Event | When |
| --- | --- |
| Entry signal | Each new opening of a running simulated strategy, once |
| Trend | The direction a strategy computes has turned; at most once an hour per strategy |
| Close or stop | Each simulated exit |
| Strategy error | The same error of a strategy at most once in 6 hours |
| Outage | No price for 3 minutes or no heartbeat for 5, in one notice for all strategies; one more when all are back |
| Desk | The rating changed or the paper account traded; a repeated rating stays silent |
| Major news | At most 2 items per round that the desk's news analyst picks in the call it makes anyway; the headline is the feed's own |
| Market extreme | ETF net flow of 500 million USD or more in a day; funding of 0.05% or more per 8 hours; open interest changed 10% in 24 hours; 30 million USD of longs or shorts liquidated in 24 hours |
| Daily report | 08:00 Beijing time, also without trades: positions, profit, missing conditions, desk and lab |
| Lab | The night's batch failed for good, or an idea passed the final test |

Major news and market extremes together are limited to 5 a day (Beijing time). An ETF day is told once, funding on one side once
in 7 days, the other extremes once in 2 days per direction, and a headline once in 30 days. The analyst also sees the news of
the last 3 days so that it does not pick a story again under another headline. News waits for the next desk round, up to 4 hours.

A strategy with its own notification channels already tells you about its fills. For an exit, this job reads which channels
worked and only uses the others. An opening gives two messages: the strategy's fill, and the entry signal that asks for your
decision. Error, trend, outage, market and daily checks are plain code without Claude calls.

The HUD home page speaks new notices in voice mode, except the daily report. The trade page shows the channels that are on,
the latest notices with each channel's result, and why there is no entry signal now. Tokens and chat ids never reach the vault.
