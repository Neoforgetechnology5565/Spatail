#!/usr/bin/env bash
# =====================================================================================
#  NeoForge Spatial Intelligence Studio - one-click launcher (Ubuntu 22.04+)
#  Double-click (choose "Run" / "Run in Terminal") or run:  ./Launch_NeoForge.sh
#  Options:  --no-browser   --port N   --stop   --reinstall   --install-only   --help
#  1) checks OS + system packages  2) creates/activates the Python venv  3) installs missing
#  dependencies  4) starts the local processing engine  5) serves the frontend  6) opens the UI.
#  Everything runs locally. Internet is only needed for the very first dependency install.
# =====================================================================================
set -u
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOME_DIR="${NEOFORGE_HOME:-$HOME/.neoforge}"
VENV="$APP_DIR/.venv"
LOG_DIR="$HOME_DIR/logs"; PID_FILE="$HOME_DIR/server.pid"; PORT_FILE="$HOME_DIR/server.port"
PORT="${NEOFORGE_PORT:-8765}"; OPEN_BROWSER=1; REINSTALL=0; INSTALL_ONLY=0
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/launcher.log"

say()  { printf '\033[1;36m[NeoForge]\033[0m %s\n' "$*"; echo "[$(date +%T)] $*" >> "$LOG"; }
warn() { printf '\033[1;33m[NeoForge] WARNING:\033[0m %s\n' "$*"; echo "[$(date +%T)] WARN $*" >> "$LOG"; }
die()  {
  printf '\033[1;31m[NeoForge] ERROR:\033[0m %s\n' "$*" >&2; echo "[$(date +%T)] ERROR $*" >> "$LOG"
  if command -v zenity >/dev/null 2>&1 && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then zenity --error --title="NeoForge" --no-markup --text="$*" 2>/dev/null; 
  elif command -v notify-send >/dev/null 2>&1; then notify-send "NeoForge error" "$*" 2>/dev/null; fi
  # keep the terminal window open when double-clicked
  if [ ! -t 0 ] || [ -z "${TERM:-}" ]; then :; else read -r -p "Press Enter to close..." _ || true; fi
  exit 1
}

while [ $# -gt 0 ]; do
  case "$1" in
    --no-browser) OPEN_BROWSER=0 ;;
    --port) PORT="$2"; shift ;;
    --reinstall) REINSTALL=1 ;;
    --install-only) INSTALL_ONLY=1 ;;
    --stop) exec "$APP_DIR/Stop_NeoForge.sh" ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) warn "Unknown option $1" ;;
  esac; shift
done

# ---------------------------------------------------------------- 1. operating system
say "Checking operating system..."
[ "$(uname -s)" = "Linux" ] || die "NeoForge targets Linux (Ubuntu 22.04). Detected: $(uname -s)."
if [ -r /etc/os-release ]; then
  . /etc/os-release
  if [ "${ID:-}" = "ubuntu" ] && [ "${VERSION_ID:-}" = "22.04" ]; then say "Ubuntu 22.04 detected."
  else warn "Tested on Ubuntu 22.04; you are on ${PRETTY_NAME:-unknown Linux}. Continuing."; fi
fi
[ "$(uname -m)" = "x86_64" ] || warn "Architecture $(uname -m): Open3D wheels are only published for x86_64 (and some aarch64 builds). Installation may fail."

# ---------------------------------------------------------------- 2. already running? (single instance)
if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE" 2>/dev/null)" 2>/dev/null && [ -f "$PORT_FILE" ]; then
  P="$(cat "$PORT_FILE")"
  if curl -fs "http://127.0.0.1:$P/api/health" >/dev/null 2>&1; then
    say "NeoForge is already running on port $P."
    [ "$OPEN_BROWSER" = 1 ] && { xdg-open "http://127.0.0.1:$P" >/dev/null 2>&1 || true; }
    exit 0
  fi
fi

# ---------------------------------------------------------------- 3. system dependencies
say "Checking system dependencies..."
PY=""
for c in python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if (3,10)<=sys.version_info[:2]<(3,13) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
MISSING_APT=()
[ -n "$PY" ] || MISSING_APT+=(python3 python3-venv python3-pip)
if [ -n "$PY" ] && ! "$PY" -c 'import venv, ensurepip' 2>/dev/null; then MISSING_APT+=(python3-venv); fi
command -v curl >/dev/null 2>&1 || MISSING_APT+=(curl)
have_lib() { ldconfig -p 2>/dev/null | grep -q "$1"; }
have_lib "libGL.so.1"   || MISSING_APT+=(libgl1)
have_lib "libEGL.so.1"  || MISSING_APT+=(libegl1)
have_lib "libgomp.so.1" || MISSING_APT+=(libgomp1)
if [ ${#MISSING_APT[@]} -gt 0 ]; then
  UNIQ=($(printf '%s\n' "${MISSING_APT[@]}" | sort -u))
  warn "Missing system packages: ${UNIQ[*]}"
  CMD="apt-get update && apt-get install -y ${UNIQ[*]}"
  if [ "$(id -u)" = 0 ]; then bash -c "$CMD" >>"$LOG" 2>&1
  elif sudo -n true 2>/dev/null; then sudo bash -c "$CMD" >>"$LOG" 2>&1
  elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v pkexec >/dev/null 2>&1; then say "Requesting administrator permission to install: ${UNIQ[*]}"; pkexec bash -c "$CMD" >>"$LOG" 2>&1
  elif [ -t 0 ]; then say "Administrator password needed to install: ${UNIQ[*]}"; sudo bash -c "$CMD"; fi
  # re-check
  [ -n "$PY" ] || for c in python3.12 python3.11 python3.10 python3; do command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if (3,10)<=sys.version_info[:2]<(3,13) else 1)' 2>/dev/null && PY="$c" && break; done
  [ -n "$PY" ] || die "Python 3.10-3.12 is required. Run:  sudo apt install python3 python3-venv python3-pip"
  "$PY" -c 'import venv, ensurepip' 2>/dev/null || die "python3-venv is missing. Run:  sudo apt install python3-venv"
  for l in libGL.so.1 libEGL.so.1 libgomp.so.1; do have_lib "$l" || die "System library $l is missing. Run:  sudo apt install libgl1 libegl1 libgomp1"; done
fi
say "System dependencies OK (using $($PY --version 2>&1))."

# ---------------------------------------------------------------- 4. virtual environment + python packages
REQ="$APP_DIR/backend/requirements.txt"
STAMP="$VENV/.neoforge_requirements.sha"
REQ_SHA="$(sha256sum "$REQ" | cut -d' ' -f1)-$($PY -c 'import sys;print(sys.version_info[:2])')"
[ "$REINSTALL" = 1 ] && rm -rf "$VENV"
if [ ! -x "$VENV/bin/python" ]; then say "Creating Python virtual environment (first run only)..."; "$PY" -m venv "$VENV" >>"$LOG" 2>&1 || die "Could not create the virtual environment (see $LOG)."; fi
# shellcheck disable=SC1091
. "$VENV/bin/activate"
if [ ! -f "$STAMP" ] || [ "$(cat "$STAMP")" != "$REQ_SHA" ]; then
  say "Installing Python dependencies (first run: ~1-2 GB download, several minutes)..."
  PIPARGS=(--disable-pip-version-check)
  [ -d "$APP_DIR/wheels" ] && PIPARGS+=(--no-index --find-links "$APP_DIR/wheels") && say "Using offline wheel cache in ./wheels"
  python -m pip install "${PIPARGS[@]}" --upgrade pip wheel >>"$LOG" 2>&1 || true
  if python -m pip install "${PIPARGS[@]}" -r "$REQ" 2>&1 | tee -a "$LOG" | grep -E '^(Collecting|Successfully|ERROR)' | sed 's/^/    /'; [ "${PIPESTATUS[0]}" -ne 0 ]; then
    die "Dependency installation failed. Check your internet connection (first run only) - details in $LOG"
  fi
  echo "$REQ_SHA" > "$STAMP"
else say "Python dependencies already installed."; fi
python - <<'PYEOF' || die "Installed Python packages cannot be imported (see $LOG). Try: ./Launch_NeoForge.sh --reinstall"
import numpy, scipy, cv2, sklearn, ezdxf, laspy, fastapi, uvicorn, open3d  # noqa
PYEOF

# ---------------------------------------------------------------- 5. frontend
if [ ! -f "$APP_DIR/frontend/dist/index.html" ]; then
  if command -v npm >/dev/null 2>&1; then
    say "Building the frontend (npm)..."; (cd "$APP_DIR/frontend" && npm ci --no-audit --no-fund >>"$LOG" 2>&1 && npm run build >>"$LOG" 2>&1) || die "Frontend build failed (see $LOG)."
  else die "frontend/dist is missing and Node.js is not installed. Re-download the release ZIP (it ships a pre-built frontend)."; fi
fi

[ "$INSTALL_ONLY" = 1 ] && { say "Installation complete. Start NeoForge with ./Launch_NeoForge.sh"; exit 0; }

# ---------------------------------------------------------------- 6. start backend
port_free() { ! (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
for i in $(seq 0 20); do if port_free "$PORT"; then break; fi; PORT=$((PORT+1)); done
export NEOFORGE_SAMPLES="$APP_DIR/samples" NEOFORGE_FRONTEND="$APP_DIR/frontend/dist" PYTHONUNBUFFERED=1
cd "$APP_DIR/backend"
say "Starting the local processing engine on port $PORT..."
python -m neoforge "$PORT" >"$LOG_DIR/server.log" 2>&1 &
SERVER_PID=$!
echo "$SERVER_PID" > "$PID_FILE"; echo "$PORT" > "$PORT_FILE"
cleanup() { kill "$SERVER_PID" 2>/dev/null; rm -f "$PID_FILE" "$PORT_FILE"; }
trap cleanup EXIT INT TERM
for i in $(seq 1 90); do
  curl -fs "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1 && break
  kill -0 "$SERVER_PID" 2>/dev/null || die "The engine stopped unexpectedly. See $LOG_DIR/server.log"
  sleep 1
done
curl -fs "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1 || die "The engine did not become ready within 90 s. See $LOG_DIR/server.log"
URL="http://127.0.0.1:$PORT"
say "NeoForge is ready at $URL   (data folder: ${NEOFORGE_DATA_DIR:-$HOME/NeoForge_Data})"

# ---------------------------------------------------------------- 7. open the UI
APP_BROWSER=""
if [ "$OPEN_BROWSER" = 1 ]; then
  for b in chromium chromium-browser google-chrome google-chrome-stable microsoft-edge brave-browser; do command -v "$b" >/dev/null 2>&1 && APP_BROWSER="$b" && break; done
  if [ -n "$APP_BROWSER" ]; then
    say "Opening desktop window ($APP_BROWSER --app)."
    "$APP_BROWSER" --app="$URL" --user-data-dir="$HOME_DIR/browser-profile" --no-first-run --window-size=1600,950 >/dev/null 2>&1 &
    BROWSER_PID=$!
  else
    say "Opening your default browser."; xdg-open "$URL" >/dev/null 2>&1 || warn "Could not open a browser automatically. Open $URL manually."
  fi
fi
if [ -n "$APP_BROWSER" ] && [ "${BROWSER_PID:-}" != "" ]; then
  sleep 4
  if kill -0 "$BROWSER_PID" 2>/dev/null; then say "Close the NeoForge window to stop the engine (or press Ctrl+C)."; wait "$BROWSER_PID" 2>/dev/null; say "Window closed - shutting down."; exit 0; fi
fi
say "Engine running. Press Ctrl+C here (or run ./Stop_NeoForge.sh) to stop it."
wait "$SERVER_PID"
