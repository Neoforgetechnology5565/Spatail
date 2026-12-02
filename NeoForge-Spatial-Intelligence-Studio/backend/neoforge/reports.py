"""Shared HTML report builder (self-contained, printable)."""
from __future__ import annotations

import datetime as dt
import html

from .config import APP_NAME, APP_VENDOR, APP_VERSION

CSS = """
body{font-family:Inter,Segoe UI,Arial,sans-serif;background:#fff;color:#111827;margin:0}
.wrap{max-width:980px;margin:0 auto;padding:32px}
header{border-bottom:3px solid #0ea5e9;padding-bottom:12px;margin-bottom:24px}
h1{font-size:22px;margin:0}h2{font-size:15px;margin:26px 0 8px;color:#0369a1;text-transform:uppercase;letter-spacing:.06em}
.sub{color:#6b7280;font-size:12px}table{border-collapse:collapse;width:100%;font-size:12px;margin:6px 0}
th,td{border:1px solid #e5e7eb;padding:5px 8px;text-align:left}th{background:#f3f4f6}
td.num{text-align:right;font-variant-numeric:tabular-nums}.kv td:first-child{width:38%;color:#4b5563}
.warn{background:#fffbeb;border:1px solid #fcd34d;padding:8px 12px;font-size:12px;margin:6px 0;border-radius:6px}
.note{background:#f0f9ff;border:1px solid #bae6fd;padding:8px 12px;font-size:12px;border-radius:6px}
img{max-width:100%;border:1px solid #e5e7eb;border-radius:6px}footer{margin-top:32px;color:#9ca3af;font-size:11px}
@media print{.wrap{padding:0}}
"""


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.4g}" if abs(v) < 1e-3 or abs(v) >= 1e5 else f"{v:.4f}".rstrip("0").rstrip(".")
    return html.escape(str(v))


def table(headers: list[str], rows: list[list]) -> str:
    th = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td class='{'num' if isinstance(c, (int, float)) else ''}'>{_fmt(c)}</td>" for c in r) + "</tr>"
        for r in rows
    )
    return f"<table><tr>{th}</tr>{body}</table>"


def kv(rows: list[tuple]) -> str:
    return "<table class='kv'>" + "".join(f"<tr><td>{html.escape(str(k))}</td><td>{_fmt(v)}</td></tr>" for k, v in rows) + "</table>"


def build_report(title: str, subtitle: str, sections: list[tuple[str, str]], warnings: list[str] | None = None) -> str:
    warn = "".join(f"<div class='warn'>⚠ {html.escape(w)}</div>" for w in (warnings or []))
    secs = "".join(f"<h2>{html.escape(h)}</h2>{body}" for h, body in sections)
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title><style>{CSS}</style></head>"
        f"<body><div class='wrap'><header><div class='sub'>{APP_VENDOR} · {APP_NAME} v{APP_VERSION}</div>"
        f"<h1>{html.escape(title)}</h1><div class='sub'>{html.escape(subtitle)} · generated {stamp}</div></header>"
        f"{warn}{secs}<footer>All figures are computed from the supplied data by the local processing engine. "
        f"Quality scores are heuristic indicators, not measured accuracy; accuracy is only reported in validation "
        f"reports where reference measurements were supplied.</footer></div></body></html>"
    )
