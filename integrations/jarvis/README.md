# Jarvis HUD for QuantDinger

Connects [Agentic OS V2](https://github.com/ctskool/agentic-os-starter-v2) (MIT, third-party) to a local
QuantDinger stack and an existing Obsidian vault. The HUD and voice run on this computer; QuantDinger's agents worker keeps
the vault's QuantDinger data current. That feed only reads, except the strategy lab buttons, which can approve or reject an
idea; approval only starts simulation.

```bash
integrations/jarvis/jarvis.sh install "/absolute/path/to/vault"   # once; safe to repeat
integrations/jarvis/jarvis.sh voice                               # optional: Chinese voice, macOS only
integrations/jarvis/jarvis.sh start | stop | status
```

Needs Node.js 22+, a signed-in `claude` CLI, and the QuantDinger stack with the
[agents worker](../../backend_api_python/app/services/multi_agent/README.md) turned on. `install` sets `JARVIS_VAULT` in the
project `.env` and turns on start at login (`node aos.mjs autostart off` in the Agentic OS folder turns it off again); then
run `docker compose up -d agents-worker celery-beat` so the worker mounts the vault. The HUD opens at
<http://127.0.0.1:3217>, and its trade page at <http://127.0.0.1:3217/trade>: where strategy ideas come from, the lab's funnel,
ideas and entry signals that wait for your decision, what each running strategy still
waits for before it enters, [BTC risk readings](../../backend_api_python/app/services/multi_agent/README.md#market-readings) with their time, the state of your notices, and a daily backtest of every running simulated strategy. In voice mode the HUD home page reads new entry signals and [notices](../../backend_api_python/app/services/multi_agent/README.md#notices) aloud. In Obsidian, enable **Agentic OS V2** under Community plugins once.

| File | Purpose |
| --- | --- |
| `jarvis.sh` | Install, start, stop and check the HUD. |
| `hud-quantdinger.patch` | Shows those readings in the HUD's left panel instead of YouTube and Instagram counts, and adds the two agent panels and the trade page. |
| `speech-zh.patch` | Adds Mandarin to the voice service: Whisper listens, the macOS voice Tingting speaks. |
| `qd_data.sh` | Read-only data snapshot used by the two skills below. |

The HUD buttons run the project skills `qd-daily-review` and `qd-strategy-status` in `.claude/skills/`.

`voice` needs Python 3.10-3.13 and downloads about 2 GB. Speech is processed on this computer; the transcript goes to Claude
like any typed request. Press Control-Option-J to talk and allow the microphone when asked. For another language, set
`speechLanguage` in the vault's `system/v2/profile.json` (`en`, `es`, `fr`, `it`, `pt`, `zh`) and run `voice` again.

After editing one of the skills, run `install` again: the HUD refuses a skill whose file changed.

## Upgrade

After pulling a new QuantDinger version, run `install` with the same vault path. It takes the installed version of each patch
out of `AOS_DIR` (default `~/agentic-os`), using this repository's history, applies the new one, and rebuilds the HUD. A HUD
that was running is restarted; if it has an open task, `install` says so and leaves it running on the old version. Vault notes
and the chosen buttons stay. The project `.env` is only written when `JARVIS_VAULT` changes, and in place, so running containers
keep their mount of it.

If it says that a patch does not fit, that folder has other edits and the patch was left as it was. Then:

1. Save the edits: `git -C ~/agentic-os diff > ~/agentic-os-edits.patch`, and list new files with `git -C ~/agentic-os status --short`.
2. Stop the HUD with `jarvis.sh stop` and move the folder: `mv ~/agentic-os ~/agentic-os.old`.
3. Run `install` again for a clean copy, and `voice` if you use it. Apply your own edits by hand.
4. To go back, stop the HUD, swap the folders and run `jarvis.sh start`. Delete the old folder once the new HUD works.

A shallow clone lacks the history: run `git fetch --unshallow` first.

Agentic OS is pinned to one commit, because the patch must match it. Its own `update` command refuses a patched checkout.
