#!/usr/bin/env bash
# Build the Tauri (Rust) desktop app for this machine.
# Usage: scripts/build_desktop.sh [extra `tauri build` arguments]
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

for tool in cargo npm; do
  command -v "$tool" >/dev/null || {
    echo "Missing $tool. Install Rust from https://rustup.rs and Node.js 22+ first." >&2
    exit 1
  }
done

# Compiled into the app: where it runs `docker compose up -d` if the stack is down.
export QD_COMPOSE_DIR="${QD_COMPOSE_DIR:-$root}"

cd "$root/QuantDinger-Desktop"
npm ci
npm run tauri build -- "$@"

echo "Bundles: ${CARGO_TARGET_DIR:-$PWD/src-tauri/target}/release/bundle"
