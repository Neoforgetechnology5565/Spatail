"""Room geometry exports: DXF, SVG, PNG, CSV, PLY and HTML report."""
from __future__ import annotations

import base64
import csv
import io
import math
from datetime import datetime

import numpy as np

from ...config import APP_NAME
from ...reports import build_report, kv, table
from ...units import DECIMALS, DXF_INSUNITS, TO_METRES

WALL_PALETTE = [(56, 189, 248), (251, 146, 60), (167, 139, 250), (52, 211, 153), (244, 114, 182), (250, 204, 21),
                (96, 165, 250), (248, 113, 113), (45, 212, 191), (163, 230, 53)]


def label_color(label: int) -> tuple[int, int, int]:
    if label == 0:
        return (110, 118, 130)
    if label == 1:
        return (74, 85, 104)
    if label == 2:
        return (148, 163, 184)
    if label == 3:
        return (217, 119, 6)
    return WALL_PALETTE[(label - 10 - 1) % len(WALL_PALETTE)]


def _u(unit: str) -> float:
    return 1.0 / TO_METRES[unit]


def _fmtlen(v_m: float, unit: str) -> str:
    return f"{v_m / TO_METRES[unit]:.{DECIMALS.get(unit, 3)}f} {unit}"


def _dims(room: dict, offset_m: float):
    """Dimension primitives (p1, p2, outward unit vector, text length) per wall."""
    out = []
    for e in room["walls"]:
        a, b = np.array(e["start"]), np.array(e["end"])
        d = (b - a) / max(np.linalg.norm(b - a), 1e-9)
        out.append((a, b, np.array([d[1], -d[0]]), e["length"], e["id"]))
    return out


def plan_extent(result: dict):
    allv = np.vstack([np.array(r["polygon"]) for r in result["rooms"]])
    return allv.min(0), allv.max(0)


# ------------------------------------------------------------------------------------------- DXF
DXF_LAYERS = {
    "NF_WALLS_OBSERVED": (7, "CONTINUOUS", "Wall stretches observed in the scan"),
    "NF_WALLS_INFERRED": (30, "DASHED", "Wall stretches inferred / extrapolated (not observed)"),
    "NF_WALLS_INTERIOR": (5, "CONTINUOUS", "Interior walls / partitions"),
    "NF_ROOM_OUTLINE": (8, "CONTINUOUS", "Closed room boundary polyline"),
    "NF_CORNERS": (1, "CONTINUOUS", "Room corner markers"),
    "NF_JUNCTIONS": (6, "CONTINUOUS", "Internal wall junctions"),
    "NF_DIMENSIONS": (3, "CONTINUOUS", "Wall length dimensions"),
    "NF_TEXT": (4, "CONTINUOUS", "Labels and notes"),
    "NF_UNCERTAINTY": (9, "CONTINUOUS", "Corner position uncertainty annotations"),
    "NF_CEILING_3D": (2, "CONTINUOUS", "3-D wall-to-ceiling intersection lines at ceiling elevation"),
    "NF_FRAME": (8, "CONTINUOUS", "Title block"),
}


def to_dxf(result: dict, unit: str, path: str) -> None:
    import ezdxf

    k = _u(unit)
    doc = ezdxf.new("R2010", setup=True)
    doc.units = {"m": 6, "cm": 5, "mm": 4}.get(unit, 6)
    doc.header["$INSUNITS"] = DXF_INSUNITS.get(unit, 6)
    mn, mx = plan_extent(result)
    span = float(max(mx - mn)) * k
    th = max(span * 0.022, 0.01 * k)
    for name, (color, lt, _desc) in DXF_LAYERS.items():
        doc.layers.add(name, color=color, linetype=lt)
    msp = doc.modelspace()
    dec = DECIMALS.get(unit, 3)
    H = result["ceiling_height"]
    for room in result["rooms"]:
        msp.add_lwpolyline([(x * k, y * k) for x, y in room["polygon"]], close=True, dxfattribs={"layer": "NF_ROOM_OUTLINE"})
        for e in room["walls"]:
            a, b = np.array(e["start"]), np.array(e["end"])
            L = e["length"]
            d = (b - a) / max(L, 1e-9)
            for rng, layer in ((e["observed_ranges"], "NF_WALLS_OBSERVED"), (e["inferred_ranges"], "NF_WALLS_INFERRED")):
                for u0, u1 in rng:
                    msp.add_line(tuple((a + d * u0) * k), tuple((a + d * u1) * k), dxfattribs={"layer": layer, "lineweight": 50})
            if not e["observed_ranges"] and not e["inferred_ranges"]:
                msp.add_line(tuple(a * k), tuple(b * k), dxfattribs={"layer": "NF_WALLS_INFERRED", "lineweight": 50})
            ci = e["ceiling_intersection"]
            msp.add_line((ci["start"][0] * k, ci["start"][1] * k, H * k), (ci["end"][0] * k, ci["end"][1] * k, H * k), dxfattribs={"layer": "NF_CEILING_3D"})
            off = max(span * 0.06, 0.4 * k)
            txt = "<>" if e["status"] == "measured" else "<> (EST)"
            dim = msp.add_aligned_dim(p1=tuple(a * k), p2=tuple(b * k), distance=-off, dimstyle="EZDXF", text=txt,
                                      override={"dimtxt": th, "dimasz": th * 0.7, "dimdec": dec, "dimexe": th * 0.5, "dimexo": th * 0.3, "dimclrt": 3},
                                      dxfattribs={"layer": "NF_DIMENSIONS"})
            dim.render()
        for c in room["corners"]:
            msp.add_circle((c["x"] * k, c["y"] * k), th * 0.35, dxfattribs={"layer": "NF_CORNERS"})
            msp.add_text(f"C{c['id']}", height=th * 0.7, dxfattribs={"layer": "NF_TEXT"}).set_placement((c["x"] * k + th * 0.5, c["y"] * k + th * 0.5))
            msp.add_text(f"+/-{c['uncertainty_mm'] / TO_METRES['mm'] * TO_METRES['mm'] * 1.0:.0f}mm{' EST' if c['inferred'] else ''}", height=th * 0.45,
                         dxfattribs={"layer": "NF_UNCERTAINTY"}).set_placement((c["x"] * k + th * 0.5, c["y"] * k - th * 1.0))
        for w in room.get("interior_walls", []):
            msp.add_line(tuple(np.array(w["start"]) * k), tuple(np.array(w["end"]) * k), dxfattribs={"layer": "NF_WALLS_INTERIOR", "lineweight": 35})
            mid = (np.array(w["start"]) + np.array(w["end"])) / 2 * k
            msp.add_text(f"INT-{w['id']} {w['length'] / TO_METRES[unit]:.{dec}f}", height=th * 0.6, dxfattribs={"layer": "NF_TEXT"}).set_placement(tuple(mid))
        for j in room.get("junction_corners", []):
            msp.add_circle((j["x"] * k, j["y"] * k), th * 0.3, dxfattribs={"layer": "NF_JUNCTIONS"})
        cx, cy = np.array(room.get("label_point") or np.mean(np.array(room["polygon"]), axis=0)) * k
        msp.add_text(f"ROOM {room['id']}  {room['area'] / TO_METRES[unit] ** 2:.{dec}f} {unit}2", height=th * 1.1, dxfattribs={"layer": "NF_TEXT"}).set_placement((cx, cy), align=_ALIGN_CENTER())
        el = result["elevations"]
        note = ("CEILING H = " + _fmtlen(result["ceiling_height"], unit) + (" MEASURED" if el["height"]["measured"] else " ESTIMATED")
                + f" (+/-{el['height']['uncertainty_mm']:.0f}mm statistical)")
        msp.add_text(note, height=th * 0.8, dxfattribs={"layer": "NF_TEXT"}).set_placement((cx, cy - th * 2), align=_ALIGN_CENTER())
    msp.add_text(f"{APP_NAME} - generated {datetime.now():%Y-%m-%d %H:%M} - units: {unit} - dashed = inferred (not observed). "
                 f"Accuracy target +/-{result['params']['accuracy_target_mm']:.0f}mm: NOT validated", height=th * 0.55,
                 dxfattribs={"layer": "NF_FRAME"}).set_placement((mn[0] * k, mn[1] * k - span * 0.18 - th * 3))
    doc.saveas(path)


def _ALIGN_CENTER():
    from ezdxf.enums import TextEntityAlignment

    return TextEntityAlignment.MIDDLE_CENTER


# ------------------------------------------------------------------------------------------- SVG
def _layout(result: dict, width_px: int = 1100, margin: int = 130):
    mn, mx = plan_extent(result)
    sz = mx - mn
    s = (width_px - 2 * margin) / max(sz[0], 1e-6)
    s = min(s, (width_px * 0.75 - 2 * margin) / max(sz[1], 1e-6))
    W = int(sz[0] * s + 2 * margin)
    H = int(sz[1] * s + 2 * margin + 60)

    def tf(p):
        return (margin + (p[0] - mn[0]) * s, margin + (mx[1] - p[1]) * s)

    return s, W, H, tf


def _text_angle(a_px, b_px):
    ang = math.degrees(math.atan2(b_px[1] - a_px[1], b_px[0] - a_px[0]))
    if ang > 90:
        ang -= 180
    if ang < -90:
        ang += 180
    return ang


def to_svg(result: dict, unit: str) -> str:
    s, W, H, tf = _layout(result)
    out = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}' "
           f"font-family='Arial, Helvetica, sans-serif'>",
           f"<rect width='{W}' height='{H}' fill='#ffffff'/>"]
    off = 0.55
    for room in result["rooms"]:
        pts = " ".join(f"{tf(p)[0]:.1f},{tf(p)[1]:.1f}" for p in room["polygon"])
        out.append(f"<polygon points='{pts}' fill='#eef6fb' stroke='#0f172a' stroke-width='4' stroke-linejoin='miter'/>")
        for e in room["walls"]:
            a_, b_ = np.array(e["start"]), np.array(e["end"])
            d_ = (b_ - a_) / max(e["length"], 1e-9)
            for u0, u1 in e["inferred_ranges"]:
                p0, p1 = tf(a_ + d_ * u0), tf(a_ + d_ * u1)
                out.append(f"<line x1='{p0[0]:.1f}' y1='{p0[1]:.1f}' x2='{p1[0]:.1f}' y2='{p1[1]:.1f}' stroke='#f59e0b' stroke-width='5' stroke-dasharray='10 7'/>")
        for w in room.get("interior_walls", []):
            p0, p1 = tf(w["start"]), tf(w["end"])
            out.append(f"<line x1='{p0[0]:.1f}' y1='{p0[1]:.1f}' x2='{p1[0]:.1f}' y2='{p1[1]:.1f}' stroke='#1d4ed8' stroke-width='4'/>")
        for j in room.get("junction_corners", []):
            q = tf((j["x"], j["y"]))
            out.append(f"<rect x='{q[0] - 5:.1f}' y='{q[1] - 5:.1f}' width='10' height='10' fill='#7c3aed'/>")
        for a, b, o, L, wid in _dims(room, 0):
            a1, b1 = a + o * off, b + o * off
            pa, pb, qa, qb = tf(a), tf(b), tf(a1), tf(b1)
            ext = tf(a + o * (off + 0.12)), tf(b + o * (off + 0.12))
            out.append(f"<line x1='{pa[0]:.1f}' y1='{pa[1]:.1f}' x2='{ext[0][0]:.1f}' y2='{ext[0][1]:.1f}' stroke='#64748b' stroke-width='0.8'/>")
            out.append(f"<line x1='{pb[0]:.1f}' y1='{pb[1]:.1f}' x2='{ext[1][0]:.1f}' y2='{ext[1][1]:.1f}' stroke='#64748b' stroke-width='0.8'/>")
            out.append(f"<line x1='{qa[0]:.1f}' y1='{qa[1]:.1f}' x2='{qb[0]:.1f}' y2='{qb[1]:.1f}' stroke='#0369a1' stroke-width='1.2'/>")
            for q in (qa, qb):
                out.append(f"<circle cx='{q[0]:.1f}' cy='{q[1]:.1f}' r='2.8' fill='#0369a1'/>")
            mid = ((qa[0] + qb[0]) / 2, (qa[1] + qb[1]) / 2)
            ang = _text_angle(qa, qb)
            out.append(f"<text x='{mid[0]:.1f}' y='{mid[1] - 5:.1f}' font-size='13' fill='#0c4a6e' text-anchor='middle' "
                       f"transform='rotate({ang:.1f} {mid[0]:.1f} {mid[1]:.1f})'>{_fmtlen(L, unit)}</text>")
        for c in room["corners"]:
            q = tf((c["x"], c["y"]))
            out.append(f"<circle cx='{q[0]:.1f}' cy='{q[1]:.1f}' r='5' fill='#ef4444' stroke='#fff' stroke-width='1.5'/>")
            out.append(f"<text x='{q[0] + 8:.1f}' y='{q[1] - 8:.1f}' font-size='11' fill='#b91c1c'>C{c['id']}</text>")
        cx, cy = tf(room.get("label_point") or np.mean(np.array(room["polygon"]), axis=0))
        a_txt = f"{room['area'] / TO_METRES[unit] ** 2:.{DECIMALS.get(unit, 3) if unit == 'm' else 0}f} {unit}²"
        out.append(f"<text x='{cx:.1f}' y='{cy:.1f}' font-size='16' font-weight='bold' fill='#0f172a' text-anchor='middle'>Room {room['id']}</text>")
        out.append(f"<text x='{cx:.1f}' y='{cy + 20:.1f}' font-size='13' fill='#334155' text-anchor='middle'>{a_txt}</text>")
    sm = result["summary"]
    out.append(f"<text x='24' y='{H - 52}' font-size='11' fill='#b45309'>Dashed orange = inferred / not observed · blue = interior wall · ceiling height {'MEASURED' if result['elevations']['height']['measured'] else 'ESTIMATED'} · accuracy target not validated</text>")
    out.append(f"<text x='24' y='{H - 36}' font-size='13' fill='#0f172a' font-weight='bold'>{APP_NAME} — Dimensioned floor plan</text>")
    out.append(f"<text x='24' y='{H - 18}' font-size='11' fill='#475569'>Ceiling height {_fmtlen(sm['ceiling_height'], unit)} · "
               f"Room {_fmtlen(sm['length'], unit)} × {_fmtlen(sm['width'], unit)} · Units: {unit} · {datetime.now():%Y-%m-%d}</text>")
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------------------------------------------- PNG
def to_png(result: dict, unit: str, path: str) -> None:
    from PIL import Image, ImageDraw, ImageFont

    SS = 2
    s, W, H, tf = _layout(result)
    s *= SS
    W, H = W * SS, H * SS
    mn, mx = plan_extent(result)
    margin = 130 * SS

    def T(p):
        return (margin + (p[0] - mn[0]) * s, margin + (mx[1] - p[1]) * s)

    img = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(img)

    def font(sz):
        try:
            return ImageFont.truetype("DejaVuSans.ttf", sz * SS)
        except Exception:  # noqa: BLE001
            try:
                return ImageFont.load_default(size=sz * SS)
            except TypeError:
                return ImageFont.load_default()

    def rotated_text(xy, text, ang, f, fill):
        tmp = Image.new("RGBA", (int(len(text) * 12 * SS + 20), int(26 * SS)), (0, 0, 0, 0))
        ImageDraw.Draw(tmp).text((tmp.width / 2, tmp.height / 2), text, font=f, fill=fill, anchor="mm")
        tmp = tmp.rotate(-ang, expand=True, resample=Image.BICUBIC)
        img.paste(tmp, (int(xy[0] - tmp.width / 2), int(xy[1] - tmp.height / 2)), tmp)

    for room in result["rooms"]:
        poly = [T(p) for p in room["polygon"]]
        dr.polygon(poly, fill=(238, 246, 251), outline=(15, 23, 42))
        dr.line(poly + [poly[0]], fill=(15, 23, 42), width=4 * SS, joint="curve")
        for e in room["walls"]:
            a_, b_ = np.array(e["start"]), np.array(e["end"])
            d_ = (b_ - a_) / max(e["length"], 1e-9)
            for u0, u1 in e["inferred_ranges"]:
                n_ = max(2, int((u1 - u0) / 0.12))
                for kk in range(0, n_, 2):
                    p0, p1 = T(a_ + d_ * (u0 + (u1 - u0) * kk / n_)), T(a_ + d_ * (u0 + (u1 - u0) * min(kk + 1, n_) / n_))
                    dr.line([p0, p1], fill=(245, 158, 11), width=5 * SS)
        for w in room.get("interior_walls", []):
            dr.line([T(w["start"]), T(w["end"])], fill=(29, 78, 216), width=4 * SS)
        for j in room.get("junction_corners", []):
            q = T((j["x"], j["y"]))
            dr.rectangle([q[0] - 5 * SS, q[1] - 5 * SS, q[0] + 5 * SS, q[1] + 5 * SS], fill=(124, 58, 237))
        for a, b, o, L, wid in _dims(room, 0):
            off = 0.55
            pa, pb = T(a), T(b)
            qa, qb = T(a + o * off), T(b + o * off)
            ea, eb = T(a + o * (off + 0.12)), T(b + o * (off + 0.12))
            dr.line([pa, ea], fill=(100, 116, 139), width=SS)
            dr.line([pb, eb], fill=(100, 116, 139), width=SS)
            dr.line([qa, qb], fill=(3, 105, 161), width=SS * 2)
            for q in (qa, qb):
                dr.ellipse([q[0] - 3 * SS, q[1] - 3 * SS, q[0] + 3 * SS, q[1] + 3 * SS], fill=(3, 105, 161))
            mid = ((qa[0] + qb[0]) / 2, (qa[1] + qb[1]) / 2)
            ang = _text_angle(qa, qb)
            nrm = np.array([math.sin(math.radians(ang)), -math.cos(math.radians(ang))]) * 10 * SS
            rotated_text((mid[0] + nrm[0], mid[1] + nrm[1]), _fmtlen(L, unit), ang, font(13), (12, 74, 110))
        for c in room["corners"]:
            q = T((c["x"], c["y"]))
            dr.ellipse([q[0] - 5 * SS, q[1] - 5 * SS, q[0] + 5 * SS, q[1] + 5 * SS], fill=(239, 68, 68), outline="white", width=SS)
            dr.text((q[0] + 8 * SS, q[1] - 16 * SS), f"C{c['id']}", font=font(11), fill=(185, 28, 28))
        cx, cy = T(room.get("label_point") or np.mean(np.array(room["polygon"]), axis=0))
        dr.text((cx, cy), f"Room {room['id']}", font=font(16), fill=(15, 23, 42), anchor="mm")
        dr.text((cx, cy + 22 * SS), f"{room['area'] / TO_METRES[unit] ** 2:.{2 if unit == 'm' else 0}f} {unit}²",
                font=font(13), fill=(51, 65, 85), anchor="mm")
    sm = result["summary"]
    dr.text((24 * SS, H - 62 * SS), "Dashed orange = inferred (not observed) | blue = interior wall | height "
            + ("MEASURED" if result["elevations"]["height"]["measured"] else "ESTIMATED") + " | accuracy target not validated", font=font(11), fill=(180, 83, 9))
    dr.text((24 * SS, H - 44 * SS), f"{APP_NAME} - Dimensioned floor plan", font=font(13), fill=(15, 23, 42))
    dr.text((24 * SS, H - 24 * SS), f"Ceiling height {_fmtlen(sm['ceiling_height'], unit)}  |  Room {_fmtlen(sm['length'], unit)} x "
            f"{_fmtlen(sm['width'], unit)}  |  Units: {unit}  |  {datetime.now():%Y-%m-%d}", font=font(11), fill=(71, 85, 105))
    img = img.resize((W // SS, H // SS), Image.LANCZOS)
    img.save(path, "PNG", dpi=(200, 200))


# ------------------------------------------------------------------------------------------- CSV / PLY / report
def to_csv(result: dict, unit: str) -> str:
    k = _u(unit)
    dec = DECIMALS.get(unit, 3) + 1
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["record", "room", "id", "x", "y", "z", "x2", "y2", "value", "unit", "uncertainty_mm_1sigma", "status", "notes"])
    r3 = lambda v: round(v * k, dec)  # noqa: E731
    for room in result["rooms"]:
        for c in room["corners"]:
            w.writerow(["corner", room["id"], c["id"], r3(c["x"]), r3(c["y"]), r3(c["z_floor"]), "", "", round(c["interior_angle_deg"], 2), unit,
                        round(c["uncertainty_mm"], 1), "inferred" if c["inferred"] else "observed", f"interior angle deg; {c['angle_class']}; ceiling z={r3(c['z_ceiling'])}"])
        for e in room["walls"]:
            w.writerow(["wall", room["id"], e["id"], r3(e["start"][0]), r3(e["start"][1]), 0, r3(e["end"][0]), r3(e["end"][1]), r3(e["length"]), unit,
                        round(e["uncertainty_mm"], 1), e["status"], f"orientation_deg={e['orientation_deg']:.2f}; observed={e['observed_fraction'] * 100:.0f}%; plane_rms_mm={e['plane_rms_mm']}"])
        for iw in room.get("interior_walls", []):
            w.writerow(["interior_wall", room["id"], iw["id"], r3(iw["start"][0]), r3(iw["start"][1]), 0, r3(iw["end"][0]), r3(iw["end"][1]), r3(iw["length"]), unit, "", "observed", iw["note"]])
        for j in room.get("junction_corners", []):
            w.writerow(["junction", room["id"], j["id"], r3(j["x"]), r3(j["y"]), 0, "", "", "", unit, round(j["uncertainty_mm"], 1), "inferred" if j["inferred"] else "observed", f"interior wall {j['interior_wall']} meets W{j['boundary_wall']}"])
        w.writerow(["summary", room["id"], "area", "", "", "", "", "", round(room["area"] * k * k, dec), f"{unit}^2", "", "", ""])
        w.writerow(["summary", room["id"], "perimeter", "", "", "", "", "", r3(room["perimeter"]), unit, "", "", ""])
        w.writerow(["summary", room["id"], "room_length", "", "", "", "", "", r3(room["length"]), unit, "", "", "long side of minimum-area rectangle"])
        w.writerow(["summary", room["id"], "room_width", "", "", "", "", "", r3(room["width"]), unit, "", "", "short side of minimum-area rectangle"])
    h = result["elevations"]["height"]
    w.writerow(["summary", "", "ceiling_height", "", "", "", "", "", r3(result["ceiling_height"]), unit, round(h["uncertainty_mm"], 1), "measured" if h["measured"] else "estimated", h["basis"]])
    w.writerow(["summary", "", "ceiling_elevation_scan_z", "", "", "", "", "", r3(result["elevations"]["ceiling"]["elevation_scan_m"]), unit, round(result["elevations"]["ceiling"]["uncertainty_mm"], 1),
                result["elevations"]["ceiling"]["source"], "Z in the input file's up-axis (after unit scaling, tilt-levelled)"])
    return buf.getvalue()


def to_ply(pts: np.ndarray, labels: np.ndarray, path: str) -> None:
    cols = np.array([label_color(int(l)) for l in range(256)], np.uint8)[labels]
    n = len(pts)
    header = ("ply\nformat binary_little_endian 1.0\ncomment NeoForge segmented point cloud (label colours)\n"
              f"element vertex {n}\nproperty float x\nproperty float y\nproperty float z\n"
              "property uchar red\nproperty uchar green\nproperty uchar blue\nproperty uchar label\nend_header\n")
    rec = np.empty(n, dtype=[("p", "<f4", 3), ("c", "u1", 3), ("l", "u1")])
    rec["p"], rec["c"], rec["l"] = pts.astype("<f4"), cols, labels
    with open(path, "wb") as f:
        f.write(header.encode())
        f.write(rec.tobytes())


def to_report(result: dict, unit: str, png_path: str | None, job_name: str) -> str:
    sm, st = result["summary"], result["stats"]
    L = lambda v: _fmtlen(v, unit)  # noqa: E731
    secs = [("Summary", kv([
        ("Rooms detected", sm["room_count"]), ("Primary room shape", sm["shape"]),
        ("Room length × width", f"{L(sm['length'])} × {L(sm['width'])}"),
        ("Floor area", f"{sm['area'] / TO_METRES[unit] ** 2:.3f} {unit}²"), ("Perimeter", L(sm["perimeter"])),
        ("Ceiling height", L(sm["ceiling_height"]) + ("" if result["ceiling"]["detected"] else "  (estimated)")),
        ("Walls / corners", f"{sm['wall_count']} / {sm['corner_count']}")]))]
    if png_path:
        secs.append(("Dimensioned floor plan", f"<img src='data:image/png;base64,{base64.b64encode(open(png_path, 'rb').read()).decode()}'/>"))
    for room in result["rooms"]:
        secs.append((f"Room {room['id']} - walls", table(
            ["Wall", "Start (x,y)", "End (x,y)", f"Length ({unit})", "Orientation°", "Plane fitted", "Support"],
            [[e["id"], f"{e['start'][0] / TO_METRES[unit]:.3f}, {e['start'][1] / TO_METRES[unit]:.3f}",
              f"{e['end'][0] / TO_METRES[unit]:.3f}, {e['end'][1] / TO_METRES[unit]:.3f}",
              round(e["length"] / TO_METRES[unit], DECIMALS.get(unit, 3)), round(e["orientation_deg"], 2),
              "yes" if e["detected_plane"] else "inferred", f"{e['support_coverage'] * 100:.0f}%"] for e in room["walls"]])))
        secs.append((f"Room {room['id']} - corners", table(
            ["Corner", "x", "y", "Interior angle°", "Type"],
            [[c["id"], round(c["x"] / TO_METRES[unit], 4), round(c["y"] / TO_METRES[unit], 4), round(c["interior_angle_deg"], 2), c["type"]]
             for c in room["corners"]])))
    secs.append(("Processing", kv([
        ("Engine", st["engine"]), ("Raw points", st["points_raw"]), ("After voxel filter", st["points_after_voxel"]),
        ("After outlier removal", st["points_clean"]), ("Voxel size used (m)", st["voxel_used"]),
        ("Planes found", st["planes_found"]), ("Up axis", result["orientation"]["up_axis"]),
        ("Tilt corrected (deg)", result["orientation"]["tilt_corrected_deg"]),
        ("Yaw alignment (deg)", result["orientation"]["yaw_alignment_deg"]),
        ("Floor plane RMS (m)", result["floor"]["rms"] if result["floor"]["rms"] is not None else "n/a"),
        ("Ceiling plane RMS (m)", result["ceiling"]["rms"] if result["ceiling"]["rms"] is not None else "n/a"),
        ("Duration (s)", result["duration_s"])])))
    secs.append(("Notes", "<div class='note'>Coordinates are in the reconstructed plan frame: origin at the lower-left of the footprint, "
                          "X/Y horizontal, floor at Z = 0. The raw-to-plan transform is stored in the JSON export. "
                          "Dimensions are as accurate as the scan; verify against physical reference measurements in the Validation Center.</div>"))
    return build_report(f"Room Geometry Report - {job_name}", result["meta"].get("filename", ""), secs, result["warnings"])


# ------------------------------------------------------------------------------------------- JSON (schema v2) + PDF
SCHEMA_VERSION = "2.0"
REQUIRED_TOP = ["schema_version", "software", "project", "input", "processing_parameters", "coordinate_system", "elevations", "ceiling", "room_geometry",
                "walls", "interior_walls", "corners", "junction_corners", "reliability", "technical_assessment", "accuracy_target", "warnings"]


def to_json_v2(result: dict, project: dict | None = None, job: dict | None = None, unit: str = "m") -> dict:
    """Structured, self-describing export. All lengths in metres (`*_mm` duplicates provided for convenience)."""
    from ...config import APP_VERSION

    rooms = result["rooms"]
    walls, corners, interior, junc = [], [], [], []
    for r in rooms:
        for e in r["walls"]:
            walls.append({"room": r["id"], "id": f"W{e['id']}", "kind": e["kind"], "start_m": e["start"], "end_m": e["end"], "length_m": e["length"], "length_mm": e["length"] * 1000,
                          "orientation_deg": e["orientation_deg"], "diagonal": e["diagonal"], "status": e["status"], "observed_fraction": e["observed_fraction"],
                          "observed_ranges_m": e["observed_ranges"], "inferred_ranges_m": e["inferred_ranges"], "uncertainty_mm_1sigma": e["uncertainty_mm"],
                          "confidence": e["confidence"], "plane": {"fitted": e["detected_plane"], "inliers": e["plane_inliers"], "rms_mm": e["plane_rms_mm"], "density_pts_m2": e["density_pts_m2"],
                                                                      "surface_completeness": e["surface_completeness"], "z_bottom_m": e["z_bottom"], "z_top_m": e["z_top"]},
                          "wall_ceiling_intersection": e["ceiling_intersection"]})
        for c in r["corners"]:
            corners.append({"room": r["id"], "id": f"C{c['id']}", "kind": c["kind"], "x_m": c["x"], "y_m": c["y"], "x_mm": c["x"] * 1000, "y_mm": c["y"] * 1000, "z_floor_m": 0.0,
                            "z_ceiling_m": c["z_ceiling"], "interior_angle_deg": c["interior_angle_deg"], "type": c["type"], "angle_class": c["angle_class"],
                            "uncertainty_mm_1sigma": c["uncertainty_mm"], "reliability": c["reliability"], "inferred": c["inferred"], "extrapolation_m": c["extrapolation_m"]})
        for w in r["interior_walls"]:
            interior.append({"room": r["id"], "id": f"INT{w['id']}", **{k: w[k] for k in ("start", "end", "length", "orientation_deg", "observed_ranges", "plane_rms_mm", "confidence", "note")}})
        for j in r["junction_corners"]:
            junc.append({"room": r["id"], **j})
    doc = {
        "schema_version": SCHEMA_VERSION,
        "software": {"name": APP_NAME, "version": APP_VERSION, "exported": datetime.now().isoformat(timespec="seconds")},
        "project": {"name": (project or {}).get("name"), "project_id": (project or {}).get("id"), "job_id": (job or {}).get("id"), "module": "room"},
        "input": {"file": result["meta"].get("filename"), "format": result["meta"].get("format"), "points": result["meta"].get("point_count"), "bbox_size_input_units": result["meta"].get("bbox_size"),
                  "up_axis": result["orientation"]["up_axis"], "input_unit": result["params"]["input_unit"]},
        "processing_parameters": result["params"],
        "coordinate_system": {"length_unit": "m", "export_unit_hint": unit, "frame": "plan: X/Y horizontal, origin at lower-left of footprint; Z=0 at the floor reference",
                              "raw_to_plan_transform_4x4": result["orientation"]["transform_raw_to_plan"], "yaw_alignment_deg": result["orientation"]["yaw_alignment_deg"],
                              "tilt_corrected_deg": result["orientation"]["tilt_corrected_deg"]},
        "elevations": result["elevations"],
        "ceiling": result["ceiling"],
        "room_geometry": [{"room": r["id"], "polygon_m": r["polygon"], "area_m2": r["area"], "perimeter_m": r["perimeter"], "length_m": r["length"], "width_m": r["width"],
                           "shape": r["shape"], "ceiling_height_m": result["ceiling_height"], "ceiling_height_mm": result["ceiling_height"] * 1000} for r in rooms],
        "walls": walls, "interior_walls": interior, "corners": corners, "junction_corners": junc,
        "rejected_planes": result["rejected_planes"],
        "reliability": result["reliability"], "technical_assessment": result["technical_assessment"],
        "accuracy_target": {"target_mm": result["params"]["accuracy_target_mm"], "status": "not_validated",
                            "statement": result["technical_assessment"]["accuracy_target"]["statement"]},
        "consistency": result.get("consistency"),
        "warnings": result["warnings"],
        "processing": {"engine": result["stats"]["engine"], "duration_s": result["duration_s"], "stats": result["stats"]},
    }
    return doc


def validate_json_v2(doc: dict) -> list[str]:
    """Structural self-check used by the tests and before export; returns a list of problems (empty = valid)."""
    import json

    errs = [f"missing key '{k}'" for k in REQUIRED_TOP if k not in doc]
    try:
        json.dumps(doc, allow_nan=False)
    except ValueError as exc:
        errs.append(f"non-finite number: {exc}")
    for w in doc.get("walls", []):
        for k in ("id", "start_m", "end_m", "length_m", "uncertainty_mm_1sigma", "status", "confidence"):
            if k not in w:
                errs.append(f"wall {w.get('id')} missing '{k}'")
    for c in doc.get("corners", []):
        for k in ("id", "x_m", "y_m", "interior_angle_deg", "uncertainty_mm_1sigma"):
            if k not in c:
                errs.append(f"corner {c.get('id')} missing '{k}'")
    return errs


def to_pdf(result: dict, unit: str, path: str, project_name: str = "", job_name: str = "") -> None:
    """Human-readable technical assessment report (PDF, reportlab)."""
    import tempfile

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ta, rel, el = result["technical_assessment"], result["reliability"], result["elevations"]
    ss = getSampleStyleSheet()
    H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=17, textColor=colors.HexColor("#0f172a"), spaceAfter=4)
    H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11.5, textColor=colors.HexColor("#0369a1"), spaceBefore=10, spaceAfter=4)
    B = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9, leading=12)
    SM = ParagraphStyle("sm", parent=B, fontSize=7.8, textColor=colors.HexColor("#475569"))
    P_ = lambda t, st=B: Paragraph(str(t).replace("&", "&amp;").replace("<", "&lt;"), st)  # noqa: E731

    def tbl(data, widths=None, head=True):
        t = Table(data, colWidths=widths, repeatRows=1 if head else 0)
        st = [("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
        if head:
            st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
        t.setStyle(TableStyle(st))
        return t

    L = lambda v: f"{v / TO_METRES[unit]:.{DECIMALS.get(unit, 3)}f}"  # noqa: E731
    story = [P_("NeoForge Spatial Intelligence Studio", SM), P_("Room Geometry - Technical Assessment (Stage 1: Preliminary Reconstruction)", H1),
             P_(f"Project: {project_name or '-'}   |   Job: {job_name or '-'}   |   Input: {result['meta'].get('filename', '')}   |   Generated {datetime.now():%Y-%m-%d %H:%M}   |   Units: {unit}", SM), Spacer(1, 6)]
    tf = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tf.close()
    to_png(result, unit, tf.name)
    story += [Image(tf.name, width=170 * mm, height=170 * mm * 0.78, kind="proportional")]
    story += [P_("1. Summary of the reconstructed room", H2), P_(ta["summary"])]
    story += [tbl([["Walls", "Corners", "Interior walls", "Ceiling height", "Height basis", "Reliability"],
                   [ta["wall_count"], ta["corner_count"], ta["interior_wall_count"], f"{L(result['ceiling_height'])} {unit}", "MEASURED" if el["height"]["measured"] else "ESTIMATED",
                    f"{rel['level'].upper()} ({rel['score']:.2f})"]])]
    story += [P_("2-3. Detected walls and corners", H2)]
    wr = [["Wall", f"Length ({unit})", "±1σ (mm)", "Orient. °", "Status", "Observed", "Conf."]]
    for w in ta["wall_measurements"]:
        wr.append([w["wall"], L(w["length_m"]), f"{w['uncertainty_mm']:.1f}", f"{w['orientation_deg']:.1f}", w["status"], f"{w['observed_fraction'] * 100:.0f}%", f"{w['confidence']:.2f}"])
    story += [tbl(wr)]
    cr = [["Corner", f"X ({unit})", f"Y ({unit})", "Angle °", "Class", "±1σ (mm)", "Reliab."]]
    for r in result["rooms"]:
        for c in r["corners"]:
            cr.append([f"C{c['id']}", L(c["x"]), L(c["y"]), f"{c['interior_angle_deg']:.1f}", c["angle_class"], f"{c['uncertainty_mm']:.1f}", f"{c['reliability']:.2f}"])
    story += [Spacer(1, 6), tbl(cr)]
    story += [P_("4. Ceiling", H2), P_(f"Ceiling {'detected as a plane' if result['ceiling']['detected'] else 'NOT detected'}; elevation (scan Z) {result['ceiling']['elevation_scan_m']:.3f} m ({el['ceiling']['source']}); "
                                      f"height above floor reference {result['ceiling_height']:.3f} m; floor reference source: {el['floor']['source']} "
                                      f"({'measured' if el['floor']['measured'] else 'estimated'}, ±{el['floor']['uncertainty_mm']:.0f} mm); height uncertainty ±{el['height']['uncertainty_mm']:.0f} mm (1σ, statistical).")]
    story += [P_("5-6. Geometry completeness and data reliability", H2)]
    m = rel["metrics"]
    fm = lambda v, f="{:.1f}": "-" if v is None else f.format(v)  # noqa: E731
    story += [tbl([["Metric", "Value"],
                   ["Raw / cleaned points", f"{m['point_density']['raw_points']:,} / {m['point_density']['cleaned_points']:,}"],
                   ["Median wall density (pts/m²)", fm(m["point_density"]["wall_density_pts_m2_median"], "{:.0f}")],
                   ["Wall surface completeness (mean / min)", f"{fm((m['missing_data']['wall_surface_completeness_mean'] or 0) * 100, '{:.0f}')}% / {fm((m['missing_data']['wall_surface_completeness_min'] or 0) * 100, '{:.0f}')}%"],
                   ["Ceiling coverage of footprint", fm((m["missing_data"]["ceiling_coverage"] or 0) * 100, "{:.0f}") + "%"],
                   ["Wall plane residual RMS median / max (mm)", f"{fm(m['noise']['wall_rms_mm_median'])} / {fm(m['noise']['wall_rms_mm_max'])}"],
                   ["Outliers removed", f"{m['outliers']['removed_points']:,} ({m['outliers']['fraction'] * 100:.1f}%)"],
                   ["Confidence: walls / corners / ceiling", f"{m['confidence']['walls_mean']:.2f} / {m['confidence']['corners_mean']:.2f} / {m['confidence']['ceiling']:.2f}"]], [95 * mm, 75 * mm])]
    story += [P_("7. Potential measurement anomalies", H2)]
    if rel["anomalies"]:
        ar = [["Severity", "Finding", "Recommendation"]] + [[a["severity"].upper(), P_(a["message"], SM), P_(a["recommendation"], SM)] for a in rel["anomalies"]]
        story += [tbl(ar, [18 * mm, 80 * mm, 72 * mm])]
    else:
        story += [P_("No anomalies were flagged by the automatic checks.")]
    story += [P_("8. Confidence and uncertainty", H2), P_(rel["note"]), P_("Wall-length uncertainties are statistical 1σ values propagated from plane-fit residuals, observed extent and extrapolation; they do not include systematic scanner or registration error.")]
    story += [P_("9. Limitations caused by missing or occluded data", H2)] + [P_("• " + x) for x in ta["limitations"]]
    story += [P_("10. Technical conclusions", H2)] + [P_("• " + x) for x in ta["conclusions"]]
    story += [P_("11. Recommendations for improving scan quality", H2)] + [P_("• " + x) for x in ta["recommendations"]]
    story += [P_("Accuracy target status", H2), P_(ta["accuracy_target"]["statement"])]
    SimpleDocTemplate(path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=14 * mm, bottomMargin=14 * mm, title="NeoForge Room Technical Assessment").build(story)
    import os

    os.unlink(tf.name)
