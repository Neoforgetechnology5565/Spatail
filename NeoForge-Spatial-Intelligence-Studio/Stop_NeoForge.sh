#!/usr/bin/env bash
# Stops a running NeoForge engine started by Launch_NeoForge.sh
HOME_DIR="${NEOFORGE_HOME:-$HOME/.neoforge}"
if [ -f "$HOME_DIR/server.pid" ] && kill -0 "$(cat "$HOME_DIR/server.pid")" 2>/dev/null; then
  kill "$(cat "$HOME_DIR/server.pid")" && echo "NeoForge engine stopped."
  rm -f "$HOME_DIR/server.pid" "$HOME_DIR/server.port"
else echo "NeoForge is not running."; fi
