#!/usr/bin/env bash
# One-time setup without launching: checks system packages, builds the venv, installs dependencies and
# (optionally) creates desktop shortcuts.  Usage: ./install.sh [--shortcut]
set -e
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"
chmod +x Launch_NeoForge.sh Stop_NeoForge.sh install_desktop_shortcut.sh scripts/*.sh 2>/dev/null || true
./Launch_NeoForge.sh --install-only
if [ "${1:-}" = "--shortcut" ]; then ./install_desktop_shortcut.sh; fi
