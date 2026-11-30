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
def to_dxf(result: dict, unit: str, path: str) -> None:
    import ezdxf

    k = _u(unit)
    doc = ezdxf.new("R2010", setup=True)
    doc.units = {"m": 6, "cm": 5, "mm": 4}.get(unit, 6)
    doc.header["$INSUNITS"] = DXF_INSUNITS.get(unit, 6)
    mn, mx = plan_extent(result)
    span = float(max(mx - mn)) * k
    th = max(span * 0.022, 0.01 * k)
    for name, color in (("NF_WALLS", 7), ("NF_CORNERS", 1), ("NF_DIMENSIONS", 3), ("NF_TEXT", 4), ("NF_FRAME", 8)):
        doc.layers.add(name, color=color)
    msp = doc.modelspace()
    dec = DECIMALS.get(unit, 3)
    for room in result["rooms"]:
        poly = [(x * k, y * k) for x, y in room["polygon"]]
        msp.add_lwpolyline(poly, close=True, dxfattribs={"layer": "NF_WALLS", "lineweight": 50})
        for c in room["corners"]:
            msp.add_circle((c["x"] * k, c["y"] * k), th * 0.35, dxfattribs={"layer": "NF_CORNERS"})
            msp.add_text(f"C{c['id']}", height=th * 0.7, dxfattribs={"layer": "NF_TEXT"}).set_placement(
                (c["x"] * k + th * 0.5, c["y"] * k + th * 0.5))
        for a, b, out, L, wid in _dims(room, 0):
            off = max(span * 0.06, 0.4 * k)
            # ezdxf aligned dimensions place the dimension line to the LEFT of p1->p2 for positive distance
            dist = -off  # outward is to the right of a CCW edge
            dim = msp.add_aligned_dim(p1=tuple(a * k), p2=tuple(b * k), distance=dist, dimstyle="EZDXF",
                                      override={"dimtxt": th, "dimasz": th * 0.7, "dimdec": dec, "dimexe": th * 0.5,
                                                "dimexo": th * 0.3, "dimclrt": 3},
                                      dxfattribs={"layer": "NF_DIMENSIONS"})
            dim.render()
        cx, cy = np.array(room.get("label_point") or np.mean(np.array(room["polygon"]), axis=0)) * k
        msp.add_text(f"ROOM {room['id']}  {room['area'] / TO_METRES[unit] ** 2:.{dec}f} {unit}2",
                     height=th * 1.1, dxfattribs={"layer": "NF_TEXT"}).set_placement((cx, cy), align=_ALIGN_CENTER())
        msp.add_text(f"CEILING H = {_fmtlen(result['ceiling_height'], unit)}", height=th * 0.8,
                     dxfattribs={"layer": "NF_TEXT"}).set_placement((cx, cy - th * 2), align=_ALIGN_CENTER())
    msp.add_text(f"{APP_NAME} - generated {datetime.now():%Y-%m-%d %H:%M} - units: {unit}", height=th * 0.6,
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
    w.writerow(["record", "room", "id", "x", "y", "z", "x2", "y2", "value", "unit", "notes"])
    r3 = lambda v: round(v * k, dec)  # noqa: E731
    for room in result["rooms"]:
        for c in room["corners"]:
            w.writerow(["corner", room["id"], c["id"], r3(c["x"]), r3(c["y"]), r3(c["z_floor"]), "", "",
                        round(c["interior_angle_deg"], 2), unit, f"interior angle deg; {c['type']}; ceiling z={r3(c['z_ceiling'])}"])
        for e in room["walls"]:
            w.writerow(["wall", room["id"], e["id"], r3(e["start"][0]), r3(e["start"][1]), 0, r3(e["end"][0]), r3(e["end"][1]),
                        r3(e["length"]), unit, f"orientation_deg={e['orientation_deg']:.2f}; detected_plane={e['detected_plane']}; support={e['support_coverage']:.2f}"])
        w.writerow(["summary", room["id"], "area", "", "", "", "", "", round(room["area"] * k * k, dec), f"{unit}^2", ""])
        w.writerow(["summary", room["id"], "perimeter", "", "", "", "", "", r3(room["perimeter"]), unit, ""])
        w.writerow(["summary", room["id"], "room_length", "", "", "", "", "", r3(room["length"]), unit, "long side of minimum-area rectangle"])
        w.writerow(["summary", room["id"], "room_width", "", "", "", "", "", r3(room["width"]), unit, "short side of minimum-area rectangle"])
    w.writerow(["summary", "", "ceiling_height", "", "", "", "", "", r3(result["ceiling_height"]), unit,
                "detected" if result["ceiling"]["detected"] else "estimated (ceiling plane not detected)"])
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
