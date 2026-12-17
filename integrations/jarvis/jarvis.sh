#!/usr/bin/env bash
# Jarvis HUD (Agentic OS V2) wired to QuantDinger and an Obsidian vault.
# Usage: jarvis.sh install <absolute vault path> | voice | start | stop | status
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
config="$here/.env.local"
state="$here/.cache"
pidfile="$state/metrics.pid"
# The patches are written against exactly this upstream commit.
upstream=https://github.com/ctskool/agentic-os-starter-v2
commit=756c883d29d7b53b9fc3c60cc39b506755c23f2c
AOS_DIR="${AOS_DIR:-$HOME/agentic-os}"
VAULT=""
# shellcheck source=/dev/null
[ -f "$config" ] && . "$config"

aos() { (cd "$AOS_DIR" && node aos.mjs "$@"); }
feeder_running() { [ -f "$pidfile" ] && ps -p "$(cat "$pidfile")" -o command= 2>/dev/null | grep -q "jarvis.sh feed"; }
need_install() { [ -n "$VAULT" ] || { echo "Run: $0 install <absolute vault path>" >&2; exit 1; }; }

start_feeder() {
  feeder_running && return
  mkdir -p "$state"
  nohup "$here/jarvis.sh" feed > "$state/metrics.log" 2>&1 < /dev/null &
  echo $! > "$pidfile"
}

apply_patches() {
  local patch
  for patch in "$here"/*.patch; do
    git -C "$AOS_DIR" apply --reverse --check "$patch" 2>/dev/null || git -C "$AOS_DIR" apply "$patch"
  done
}

add_buttons() {
  node - "$AOS_DIR/aos.mjs" "$repo/.claude/skills" <<'JS'
const {execFileSync} = require('node:child_process');
const [aos, skills] = process.argv.slice(2);
const run = (...args) => JSON.parse(execFileSync(process.execPath, [aos, 'dashboard', ...args], {encoding: 'utf8', cwd: require('node:path').dirname(aos)}));
const ids = [];
for (const [name, label] of [['qd-daily-review', 'QD 今日复盘'], ['qd-strategy-status', 'QD 策略状态']]) {
  const {revision} = run('list');
  ids.push(run('add', '--path', `${skills}/${name}/SKILL.md`, '--provider', 'claude', '--label', label, '--revision', revision).registeredId);
}
const {revision, selected} = run('list');
// First install: our two buttons plus workflows that need no account. Later: keep the user's choice.
const rest = (selected ?? ['deep-research-chase', 'weekly-review']).filter(id => !ids.includes(id));
run('select', '--skills', [...ids, ...rest].slice(0, 10).join(','), '--revision', revision);
JS
}

case "${1:-}" in
  install)
    vault="${2:-}"
    [[ "$vault" = /* && -d "$vault" ]] || { echo "Give the absolute path of an existing vault." >&2; exit 1; }
    for tool in git node npm python3 docker claude; do
      command -v "$tool" >/dev/null || { echo "Missing $tool." >&2; exit 1; }
    done
    if [ ! -d "$AOS_DIR" ]; then
      git clone "$upstream" "$AOS_DIR"
      git -C "$AOS_DIR" checkout --quiet "$commit"
    fi
    apply_patches
    # Without --voice, setup keeps whatever was chosen before (off on a new install).
    aos setup --vault "$vault" --provider claude --autostart no --rebuild
    printf 'VAULT=%q\nAOS_DIR=%q\n' "$vault" "$AOS_DIR" > "$config"
    VAULT="$vault"
    add_buttons
    start_feeder
    echo "HUD: http://127.0.0.1:3217  Trade page: http://127.0.0.1:3217/trade"
    ;;
  voice)
    need_install
    say -v '?' | grep -q '^Tingting ' || { echo "Add the Tingting voice in System Settings > Accessibility > Spoken Content." >&2; exit 1; }
    apply_patches
    node - "$VAULT/system/v2/profile.json" <<'JS'
const fs = require('node:fs'), file = process.argv[2];
const profile = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : {};
// Keep a language the user already picked.
profile.speechLanguage ||= 'zh';
// Words speech-to-text otherwise mishears, such as 复盘 as 副盘.
profile.voiceWords ||= ['复盘', '持仓', '模拟盘', '回测', 'QuantDinger'];
fs.writeFileSync(file, JSON.stringify(profile, null, 1));
JS
    aos stop
    aos setup --vault "$VAULT" --provider claude --voice yes --autostart no --rebuild
    start_feeder
    ;;
  start)
    need_install
    aos start
    start_feeder
    echo "HUD: http://127.0.0.1:3217  Trade page: http://127.0.0.1:3217/trade"
    ;;
  stop)
    need_install
    if feeder_running; then kill "$(cat "$pidfile")"; fi
    rm -f "$pidfile"
    aos stop
    ;;
  status)
    need_install
    if feeder_running; then echo "Metrics feed: running"; else echo "Metrics feed: stopped"; fi
    tail -n 2 "$state/metrics.log" 2>/dev/null || true
    aos status
    ;;
  feed) # internal: started by install/start
    need_install
    turn=0
    while true; do
      # The agents' debate changes by the minute; the metrics history needs one point every 5 minutes.
      if [ $((turn % 20)) -eq 0 ]; then
        "$here/metrics.py" "$VAULT" || echo "$(date) reading failed; retrying in 5 minutes"
        "$here/agents.py" "$VAULT" || echo "$(date) agent desk not read; retrying in 15 seconds"
        # In the background: the daily backtests take minutes, and a second copy exits at once.
        "$here/strategies.py" "$VAULT" &
      else
        "$here/agents.py" "$VAULT" 2>/dev/null || true
      fi
      turn=$((turn + 1))
      sleep 15
    done
    ;;
  *) sed -n '2,3p' "$0"; exit 1 ;;
esac
