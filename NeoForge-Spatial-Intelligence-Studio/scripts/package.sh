#!/usr/bin/env bash
# Builds the release archive  ../NeoForge_Spatial_Intelligence_Studio.zip  (frontend pre-built, no venv / node_modules).
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NAME="$(basename "$ROOT")"
OUT="${1:-$ROOT/../NeoForge_Spatial_Intelligence_Studio.zip}"
if command -v npm >/dev/null 2>&1; then
  echo "==> Building frontend"; (cd "$ROOT/frontend" && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npm run build)
fi
[ -f "$ROOT/frontend/dist/index.html" ] || { echo "frontend/dist missing"; exit 1; }
chmod +x "$ROOT"/*.sh "$ROOT"/scripts/*.sh
rm -f "$OUT"
cd "$ROOT/.."
python3 - "$NAME" "$OUT" <<'PY'
import os, sys, zipfile
name, out = sys.argv[1], os.path.abspath(sys.argv[2])
skip_dirs = {".venv", "node_modules", "__pycache__", ".pytest_cache", ".vite", "wheels", ".git"}
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for root, dirs, files in os.walk(name):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for f in files:
            if f.endswith((".pyc", ".log")): continue
            p = os.path.join(root, f); info = zipfile.ZipInfo.from_file(p, p)
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(p, "rb") as fh: z.writestr(info, fh.read())
print("wrote", out, f"{os.path.getsize(out)/1e6:.1f} MB")
PY
