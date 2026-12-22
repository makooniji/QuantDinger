#!/usr/bin/env bash
# Jarvis HUD (Agentic OS V2) wired to QuantDinger and an Obsidian vault.
# Usage: jarvis.sh install <absolute vault path> | voice | start | stop | status
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
config="$here/.env.local"
state="$here/.cache"
pidfile="$state/metrics.pid"  # the host feed of earlier versions; stopped on sight
# The patches are written against exactly this upstream commit.
upstream=https://github.com/ctskool/agentic-os-starter-v2
commit=756c883d29d7b53b9fc3c60cc39b506755c23f2c
AOS_DIR="${AOS_DIR:-$HOME/agentic-os}"
VAULT=""
# shellcheck source=/dev/null
[ -f "$config" ] && . "$config"

aos() { (cd "$AOS_DIR" && node aos.mjs "$@"); }
feeder_running() { [ -f "$pidfile" ] && ps -p "$(cat "$pidfile")" -o command= 2>/dev/null | grep -q "jarvis.sh feed"; }
stop_old_feeder() { if feeder_running; then kill "$(cat "$pidfile")"; fi; rm -f "$pidfile"; }

# QuantDinger's agents worker writes the HUD's data into the vault once JARVIS_VAULT is set in the project .env.
connect_quantdinger() {
  local env="$repo/.env"
  [ -f "$env" ] || { echo "No $env: set up QuantDinger first." >&2; exit 1; }
  local new
  new="$(mktemp)"  # readable by its owner only, like .env itself
  VAULT="$VAULT" awk '/^JARVIS_VAULT=/ { print "JARVIS_VAULT=" ENVIRON["VAULT"]; found = 1; next } { print }
    END { if (!found) print "\nJARVIS_VAULT=" ENVIRON["VAULT"] }' "$env" > "$new"
  # Written in place: running containers mount this very file, and a replaced one leaves them with a dead mount.
  if ! cmp -s "$new" "$env"; then
    cat "$new" > "$env" || { echo "Could not write $env. Its full new content is in $new." >&2; exit 1; }
  fi
  rm -f "$new"
  echo "Now run in $repo: docker compose up -d agents-worker celery-beat"
}
hud_running() {
  aos status 2>/dev/null | python3 -c 'import json, sys
services = (json.load(sys.stdin).get("supervisor") or {}).get("services") or []
sys.exit(not any(s["id"] == "jarvis" and s["phase"] == "online" for s in services))' 2>/dev/null
}
need_install() { [ -n "$VAULT" ] || { echo "Run: $0 install <absolute vault path>" >&2; exit 1; }; }


# An install made with an earlier version of a patch has that version taken out first. If the new one
# then does not fit, the earlier one is put back.
apply_patches() {
  local patch name old rev
  old="$(mktemp)"
  for patch in "$here"/*.patch; do
    name="integrations/jarvis/$(basename "$patch")"
    git -C "$AOS_DIR" apply --reverse --check "$patch" 2>/dev/null && continue
    if git -C "$AOS_DIR" apply "$patch" 2>/dev/null; then continue; fi
    for rev in $(git -C "$repo" log --format=%H -- "$name"); do
      git -C "$repo" show "$rev:$name" > "$old" 2>/dev/null || continue
      if git -C "$AOS_DIR" apply --reverse --check "$old" 2>/dev/null; then
        git -C "$AOS_DIR" apply --reverse "$old"
        git -C "$AOS_DIR" apply "$patch" && continue 2
        git -C "$AOS_DIR" apply "$old"  # put the working version back
        break
      fi
    done
    rm -f "$old"
    echo "$name does not fit $AOS_DIR. Nothing was changed there by it. See 'Upgrade' in $here/README.md." >&2
    return 1
  done
  rm -f "$old"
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
    was_running=no
    if hud_running; then was_running=yes; fi
    apply_patches
    # Without --voice, setup keeps whatever was chosen before (off on a new install).
    aos setup --vault "$vault" --provider claude --autostart yes --rebuild
    printf 'VAULT=%q\nAOS_DIR=%q\n' "$vault" "$AOS_DIR" > "$config"
    VAULT="$vault"
    add_buttons
    stop_old_feeder
    connect_quantdinger
    # Setup builds the new version but leaves a running HUD on the old one.
    if [ "$was_running" = yes ]; then
      aos stop || { echo "The new version is built, but the old HUD still runs. Finish its open tasks, then run: $0 stop && $0 start" >&2; exit 1; }
      aos start
    fi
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
    aos setup --vault "$VAULT" --provider claude --voice yes --autostart yes --rebuild
    ;;
  start)
    need_install
    stop_old_feeder
    aos start
    echo "HUD: http://127.0.0.1:3217  Trade page: http://127.0.0.1:3217/trade"
    ;;
  stop)
    need_install
    stop_old_feeder
    aos stop
    ;;
  status)
    need_install
    echo "QuantDinger data, last written: $(date -r "$VAULT/system/metrics/multi-agent.json" 2>/dev/null || echo never)"
    aos status
    ;;
  *) sed -n '2,3p' "$0"; exit 1 ;;
esac
