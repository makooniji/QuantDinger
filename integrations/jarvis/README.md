# Jarvis HUD for QuantDinger

Connects [Agentic OS V2](https://github.com/ctskool/agentic-os-starter-v2) (MIT, third-party) to a local
QuantDinger stack and an existing Obsidian vault. Everything here only reads from QuantDinger, except
the strategy lab buttons, which can approve or reject an idea; approval only starts simulation.

```bash
integrations/jarvis/jarvis.sh install "/absolute/path/to/vault"   # once; safe to repeat
integrations/jarvis/jarvis.sh voice                               # optional: Chinese voice, macOS only
integrations/jarvis/jarvis.sh start | stop | status
```

Needs Node.js 22+, Docker with the QuantDinger stack running, and a signed-in `claude` CLI. The HUD opens at
<http://127.0.0.1:3217>, and its trade page at <http://127.0.0.1:3217/trade>: where strategy ideas come from, the lab's funnel,
ideas that wait for your decision, and a daily backtest of every running simulated strategy. In Obsidian, enable **Agentic OS V2** under Community plugins once.

| File | Purpose |
| --- | --- |
| `jarvis.sh` | Install, start and stop the HUD and the metrics feed. Start-at-login stays off. |
| `metrics.py` | Every 5 minutes, writes BTC price, paper P&L, open BTC and running strategies to the vault's `system/metrics/metrics.csv`. Test: `metrics.py --self-test`. |
| `agents.py` | Every 15 seconds, mirrors the [agent desk and strategy lab](../../backend_api_python/app/services/multi_agent/README.md) to the HUD, saves finished rounds and batches as notes, and passes on decisions made on the HUD. Test: `agents.py --self-test`. |
| `strategies.py` | Once a day, backtests the running simulated strategies in the backtest worker for the trade page. Saves nothing in QuantDinger. Test: `strategies.py --self-test`. |
| `hud-quantdinger.patch` | Shows those readings in the HUD's left panel instead of YouTube and Instagram counts, and adds the two agent panels and the trade page. |
| `speech-zh.patch` | Adds Mandarin to the voice service: Whisper listens, the macOS voice Tingting speaks. |
| `qd_data.sh` | Read-only data snapshot used by the two skills below. |

The HUD buttons run the project skills `qd-daily-review` and `qd-strategy-status` in `.claude/skills/`.

`voice` needs Python 3.10-3.13 and downloads about 2 GB. Speech is processed on this computer; the transcript goes to Claude
like any typed request. Press Control-Option-J to talk and allow the microphone when asked. For another language, set
`speechLanguage` in the vault's `system/v2/profile.json` (`en`, `es`, `fr`, `it`, `pt`, `zh`) and run `voice` again.

After editing one of the skills, run `install` again: the HUD refuses a skill whose file changed.

Agentic OS is pinned to one commit, because the patch must match it. Its own `update` command refuses a patched checkout.
