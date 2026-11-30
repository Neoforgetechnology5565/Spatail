"""NeoForge Spatial Intelligence Studio - local API server + static frontend host."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import router
from .config import APP_NAME, APP_VERSION

app = FastAPI(title=APP_NAME, version=APP_VERSION, docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?", allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def api_key_guard(request: Request, call_next):
    """Optional access key (env NEOFORGE_API_KEY). Local-only by default; the key protects shared machines."""
    key = os.environ.get("NEOFORGE_API_KEY")
    p = request.url.path
    if key and p.startswith("/api/") and p not in ("/api/health", "/api/system") and request.method != "OPTIONS":
        if request.headers.get("x-api-key") != key and request.query_params.get("key") != key:
            return JSONResponse({"detail": "Invalid or missing API key"}, status_code=401)
    return await call_next(request)


app.include_router(router)


def _frontend_dir() -> Path | None:
    env = os.environ.get("NEOFORGE_FRONTEND")
    cands = [Path(env)] if env else []
    here = Path(__file__).resolve()
    cands += [here.parents[2] / "frontend" / "dist", here.parents[1] / "frontend_dist"]
    for c in cands:
        if (c / "index.html").exists():
            return c
    return None


_fe = _frontend_dir()
if _fe:
    app.mount("/assets", StaticFiles(directory=_fe / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = (_fe / path).resolve()
        if path and f.is_file() and str(f).startswith(str(_fe.resolve())):
            return FileResponse(f)
        return FileResponse(_fe / "index.html")
else:

    @app.get("/", include_in_schema=False)
    def no_frontend():
        return JSONResponse({"message": f"{APP_NAME} API is running. Frontend build not found (run `npm run build` in frontend/). API docs at /api/docs"})
