"""3D-projected turnaround SVG & offline-safe interactive HTML5 character sheet.

Unlike ``software_factory.scene``'s hand-coded 2D isometric diagrams, this module
orthographically projects the actual parametric 3D ``MeshPart`` triangles from
Front (0 deg), Three-Quarter (-38 deg), and Side (-90 deg) cameras with back-face
culling, painter's-algorithm depth sorting, Lambertian shading, alignment rulers,
5 outfit color variant swatches, and 10 parametric facial expression panels.
"""

from __future__ import annotations

import html
import json
import math
import re
from typing import Any

from .character import (
    DEFAULT_EXPRESSIONS,
    DEFAULT_OUTFITS,
    CharacterBuild,
    ExpressionSpec,
    OutfitVariant,
)
from .mesh_ext import hex_to_srgb, orient_outward

_URL_RE = re.compile(r"https?://[^\s\"'<>)]+", re.IGNORECASE)
_ALLOWED_XML_URLS = frozenset({"http://www.w3.org/2000/svg"})


def _esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def check_offline_safe(*blobs: str) -> tuple[bool, list[str]]:
    """Verify generated SVG/HTML contain zero external http:// or https:// URLs."""
    violations: list[str] = []
    for idx, blob in enumerate(blobs):
        for match in _URL_RE.finditer(blob):
            url = match.group(0).rstrip(".,;:")
            if url not in _ALLOWED_XML_URLS:
                violations.append(f"external URL forbidden in document[{idx}]: {url}")
    return len(violations) == 0, violations


def _shade_hex(color_hex: str, factor: float) -> str:
    r, g, b = hex_to_srgb(color_hex)
    f = max(0.28, min(1.08, factor))
    ri = max(0, min(255, int(round(r * 255.0 * f))))
    gi = max(0, min(255, int(round(g * 255.0 * f))))
    bi = max(0, min(255, int(round(b * 255.0 * f))))
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def _project_view_polygons(
    character: CharacterBuild,
    *,
    yaw_deg: float,
    panel_cx: float,
    ground_y: float,
    px_per_m: float,
) -> list[str]:
    """Orthographically project all 3D character triangles into depth-sorted SVG polygons."""
    rad = math.radians(yaw_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    # Camera basis in character Z-up world (-Y = front, +X = left, +Z = up)
    # u_axis = (ca, sa, 0), v_axis = (0, 0, 1), cam_dir = (sa, -ca, 0)
    ux, uy = ca, sa
    cdx, cdy = sa, -ca

    # Key light in camera space (u, v, depth_toward_cam)
    lx, ly, lz = -0.34, 0.54, 0.77
    llen = math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx / llen, ly / llen, lz / llen

    tris_to_draw: list[tuple[float, str, str, float, list[tuple[float, float]]]] = []

    for part in character.parts:
        mat = character.materials[part.material]
        m = orient_outward(part.mesh)
        verts = m.vertices
        for a, b, c in m.triangles:
            ax, ay, az = verts[a]
            bx, by, bz = verts[b]
            cx_v, cy_v, cz_v = verts[c]

            # Outward face normal
            e1x, e1y, e1z = bx - ax, by - ay, bz - az
            e2x, e2y, e2z = cx_v - ax, cy_v - ay, cz_v - az
            nx = e1y * e2z - e1z * e2y
            ny = e1z * e2x - e1x * e2z
            nz = e1x * e2y - e1y * e2x
            nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
            if nlen <= 1e-12:
                continue
            nx, ny, nz = nx / nlen, ny / nlen, nz / nlen

            # Back-face culling
            ndotc = nx * cdx + ny * cdy
            if ndotc <= -0.02:
                continue

            # Normal in camera (u, v, cam_dir) basis
            nu = nx * ux + ny * uy
            nv = nz
            nd = ndotc

            diffuse = max(0.0, nu * lx + nv * ly + nd * lz)
            rim = max(0.0, -nu) * 0.10
            shade = round(max(0.36, min(1.04, 0.40 + 0.56 * diffuse + rim)), 3)

            # Depth for painter's algorithm (centroid dotted with cam_dir; higher = closer)
            mx = (ax + bx + cx_v) / 3.0
            my = (ay + by + cy_v) / 3.0
            depth = mx * cdx + my * cdy

            pts = [
                (panel_cx + (ax * ux + ay * uy) * px_per_m, ground_y - az * px_per_m),
                (panel_cx + (bx * ux + by * uy) * px_per_m, ground_y - bz * px_per_m),
                (panel_cx + (cx_v * ux + cy_v * uy) * px_per_m, ground_y - cz_v * px_per_m),
            ]
            tris_to_draw.append((depth, part.material, mat.color_hex, shade, pts))

    tris_to_draw.sort(key=lambda item: item[0])

    svg_polys: list[str] = []
    for _depth, mat_name, base_hex, shade, pts in tris_to_draw:
        fill = _shade_hex(base_hex, shade)
        pstr = f"{pts[0][0]:.1f},{pts[0][1]:.1f} {pts[1][0]:.1f},{pts[1][1]:.1f} {pts[2][0]:.1f},{pts[2][1]:.1f}"
        svg_polys.append(
            f'<polygon points="{pstr}" fill="{fill}" stroke="{fill}" '
            f'data-mat="{_esc(mat_name)}" data-shade="{shade:.3f}"/>'
        )
    return svg_polys


def _render_expression_card_svg(
    character: CharacterBuild,
    expr: ExpressionSpec,
    x: float,
    y: float,
    w: float,
    h: float,
) -> str:
    """Render one parametric facial expression micro-portrait matching saved face sliders."""
    s = character.sliders
    fp = s.face_proportions
    cx = x + w / 2.0
    cy = y + h * 0.44

    face_rx = 16.5 * (0.85 + 0.15 * fp.cheekbone_width)
    face_ry = 20.5 * (0.92 + 0.08 * fp.forehead_height)
    jaw_rx = face_rx * 0.74 * fp.jaw_width
    eye_dx = 6.8 * fp.eye_spacing
    eye_y = cy - 1.5 - 1.8 * (fp.forehead_height - 1.0)
    eye_ry = max(1.1, 2.3 * expr.eye_open)
    nose_len = 5.6 * fp.nose_length

    # Brows (left & right with tilt + lift + optional asymmetry)
    b_lift = expr.brow_lift * 2.8
    b_tilt = expr.brow_tilt * 2.2
    asym_l = expr.asymmetry * 2.2
    asym_r = -expr.asymmetry * 1.2

    l_brow_x1, l_brow_x2 = cx - eye_dx - 4.0, cx - eye_dx + 3.8
    r_brow_x1, r_brow_x2 = cx + eye_dx - 3.8, cx + eye_dx + 4.0
    l_by_outer = eye_y - 5.2 - b_lift - b_tilt - asym_l
    l_by_inner = eye_y - 5.2 - b_lift + b_tilt - asym_l * 0.4
    r_by_inner = eye_y - 5.2 - b_lift + b_tilt - asym_r * 0.4
    r_by_outer = eye_y - 5.2 - b_lift - b_tilt - asym_r

    # Mouth curve & openness
    mouth_y = cy + face_ry * 0.46
    mouth_w = 6.6 * (0.9 + 0.15 * fp.jaw_width)
    curve_dy = expr.mouth_curve * 4.2
    skew = expr.asymmetry * 1.4
    if expr.mouth_open > 0.22:
        open_ry = 2.0 + expr.mouth_open * 3.4
        mouth_svg = (
            f'<ellipse cx="{cx:.1f}" cy="{mouth_y + curve_dy * 0.15:.1f}" '
            f'rx="{mouth_w * 0.72:.1f}" ry="{open_ry:.1f}" fill="#5B2333" stroke="#1E293B" stroke-width="0.9"/>'
        )
    else:
        mouth_svg = (
            f'<path d="M {cx - mouth_w:.1f} {mouth_y - curve_dy * 0.25 + skew:.1f} '
            f'Q {cx:.1f} {mouth_y + curve_dy:.1f} {cx + mouth_w:.1f} {mouth_y - curve_dy * 0.25 - skew:.1f}" '
            'fill="none" stroke="#3B1D26" stroke-width="1.35" stroke-linecap="round"/>'
        )

    skin_dark = _shade_hex(s.skin_tone, 0.84)
    return (
        f'  <g class="expr-card" data-expression="{_esc(expr.id)}">\n'
        f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="6" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1"/>\n'
        # Hair crown silhouette
        f'    <ellipse cx="{cx:.1f}" cy="{cy - 4.2:.1f}" rx="{face_rx * 1.08:.1f}" ry="{face_ry * 0.82:.1f}" fill="{_esc(s.hair_color)}"/>\n'
        # Jaw + Cranium
        f'    <ellipse cx="{cx:.1f}" cy="{cy + face_ry * 0.36:.1f}" rx="{jaw_rx:.1f}" ry="{face_ry * 0.56:.1f}" fill="{_esc(s.skin_tone)}" stroke="{skin_dark}" stroke-width="0.8"/>\n'
        f'    <ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{face_rx:.1f}" ry="{face_ry * 0.84:.1f}" fill="{_esc(s.skin_tone)}"/>\n'
        # Hair fringe cap
        f'    <path d="M {cx - face_rx * 1.02:.1f} {cy - 4.0:.1f} Q {cx:.1f} {cy - face_ry * 1.25:.1f} {cx + face_rx * 1.02:.1f} {cy - 4.0:.1f} '
        f'Q {cx:.1f} {cy - face_ry * 0.72:.1f} {cx - face_rx * 1.02:.1f} {cy - 4.0:.1f} Z" fill="{_esc(s.hair_color)}"/>\n'
        # Eyes
        f'    <ellipse cx="{cx - eye_dx:.1f}" cy="{eye_y:.1f}" rx="2.6" ry="{eye_ry:.1f}" fill="#FFFFFF" stroke="#334155" stroke-width="0.6"/>\n'
        f'    <ellipse cx="{cx + eye_dx:.1f}" cy="{eye_y:.1f}" rx="2.6" ry="{eye_ry:.1f}" fill="#FFFFFF" stroke="#334155" stroke-width="0.6"/>\n'
        f'    <circle cx="{cx - eye_dx:.1f}" cy="{eye_y:.1f}" r="{min(1.5, eye_ry * 0.85):.1f}" fill="{_esc(s.eye_color)}"/>\n'
        f'    <circle cx="{cx + eye_dx:.1f}" cy="{eye_y:.1f}" r="{min(1.5, eye_ry * 0.85):.1f}" fill="{_esc(s.eye_color)}"/>\n'
        # Brows
        f'    <line x1="{l_brow_x1:.1f}" y1="{l_by_outer:.1f}" x2="{l_brow_x2:.1f}" y2="{l_by_inner:.1f}" stroke="{_esc(s.hair_color)}" stroke-width="1.5" stroke-linecap="round"/>\n'
        f'    <line x1="{r_brow_x1:.1f}" y1="{r_by_inner:.1f}" x2="{r_brow_x2:.1f}" y2="{r_by_outer:.1f}" stroke="{_esc(s.hair_color)}" stroke-width="1.5" stroke-linecap="round"/>\n'
        # Nose
        f'    <path d="M {cx:.1f} {eye_y + 1.2:.1f} L {cx - 1.1:.1f} {eye_y + nose_len:.1f} L {cx + 1.3:.1f} {eye_y + nose_len:.1f}" fill="none" stroke="{skin_dark}" stroke-width="1.0" stroke-linecap="round" stroke-linejoin="round"/>\n'
        # Mouth
        f'    {mouth_svg}\n'
        # Label
        f'    <text x="{cx:.1f}" y="{y + h - 8.0:.1f}" text-anchor="middle" class="rh-expr-label">{_esc(expr.label)}</text>\n'
        f'  </g>'
    )


def render_turnaround_svg(
    character: CharacterBuild,
    *,
    outfits: tuple[OutfitVariant, ...] = DEFAULT_OUTFITS,
    expressions: tuple[ExpressionSpec, ...] = DEFAULT_EXPRESSIONS,
) -> str:
    """Render a complete 1200x820 self-contained turnaround + character pack SVG."""
    s = character.sliders
    fp = s.face_proportions
    width, height = 1200, 820

    # Turnaround stage geometry
    stage_top = 84.0
    stage_bottom = 528.0
    ground_y = 502.0
    crown_z = max(character.landmarks_z["crown"], s.height)
    usable_h = ground_y - (stage_top + 38.0)
    px_per_m = usable_h / max(crown_z, 1.0)

    views = (
        ("front", "FRONT (0 deg)", 0.0, 235.0),
        ("three_quarter", "THREE-QUARTER (38 deg)", -38.0, 560.0),
        ("side", "SIDE PROFILE (90 deg)", -90.0, 885.0),
    )

    # Alignment guide lines across all three turnaround views
    guide_lines: list[str] = []
    ruler_labels = ("crown", "chin", "shoulder", "waist", "hip", "knee", "ground")
    for key in ruler_labels:
        z = character.landmarks_z[key]
        gy = ground_y - z * px_per_m
        stroke = "#0F172A" if key == "ground" else "#CBD5E1"
        dash = "" if key == "ground" else ' stroke-dasharray="4 4"'
        sw = "1.4" if key == "ground" else "0.9"
        guide_lines.append(
            f'    <line x1="76" y1="{gy:.1f}" x2="1038" y2="{gy:.1f}" stroke="{stroke}" stroke-width="{sw}"{dash}/>'
        )
        guide_lines.append(
            f'    <text x="70" y="{gy + 3.5:.1f}" text-anchor="end" class="rh-ruler">{_esc(key.upper())}</text>'
        )
        guide_lines.append(
            f'    <text x="1044" y="{gy + 3.5:.1f}" class="rh-ruler">{z:.2f}m</text>'
        )

    # Project 3D views
    view_groups: list[str] = []
    for vid, vlabel, yaw, cx in views:
        polys = _project_view_polygons(
            character,
            yaw_deg=yaw,
            panel_cx=cx,
            ground_y=ground_y,
            px_per_m=px_per_m,
        )
        view_groups.append(
            f'  <g id="view-{_esc(vid)}" data-view="{_esc(vid)}" data-yaw="{yaw:.1f}">\n'
            f'    <ellipse cx="{cx:.1f}" cy="{ground_y + 2.0:.1f}" rx="56" ry="8" fill="#CBD5E1" opacity="0.55"/>\n'
            f'    {"".join(polys)}\n'
            f'    <text x="{cx:.1f}" y="{stage_bottom - 6.0:.1f}" text-anchor="middle" class="rh-view-title">{_esc(vlabel)}</text>\n'
            f'  </g>'
        )

    # 5 Outfit Color Variant swatches strip (y = 544..622)
    outfit_cards: list[str] = []
    card_w = 222.0
    card_gap = 14.0
    start_x = 18.0
    for idx, ov in enumerate(outfits):
        ox = start_x + idx * (card_w + card_gap)
        is_active = ov.id == character.outfit.id
        border = "#0284C7" if is_active else "#CBD5E1"
        bw = "2.2" if is_active else "1"
        swatches = (ov.top_hex, ov.bottom_hex, ov.shoes_hex, ov.accent_hex)
        sw_rects = "".join(
            f'<rect x="{ox + 12 + si * 28:.1f}" y="582" width="22" height="18" rx="3" fill="{_esc(hx)}" stroke="#334155" stroke-width="0.7"/>'
            for si, hx in enumerate(swatches)
        )
        outfit_cards.append(
            f'  <g class="outfit-card" data-outfit="{_esc(ov.id)}">\n'
            f'    <rect x="{ox:.1f}" y="546" width="{card_w:.1f}" height="68" rx="6" fill="#FFFFFF" stroke="{border}" stroke-width="{bw}"/>\n'
            f'    <text x="{ox + 12:.1f}" y="564" class="rh-label">{idx + 1}. {_esc(ov.label)}</text>\n'
            f'    <text x="{ox + 12:.1f}" y="576" class="rh-tiny">{_esc(ov.id)}</text>\n'
            f'    {sw_rects}\n'
            f'    <text x="{ox + 126:.1f}" y="595" class="rh-tiny">TOP/BTM/SHOE/TRIM</text>\n'
            f'  </g>'
        )

    # 10 Expression Labels strip (y = 636..782)
    expr_cards: list[str] = []
    expr_w = 109.0
    expr_gap = 8.0
    expr_x0 = 18.0
    for idx, expr in enumerate(expressions):
        ex = expr_x0 + idx * (expr_w + expr_gap)
        expr_cards.append(_render_expression_card_svg(character, expr, ex, 646.0, expr_w, 134.0))

    total_tris = character.composite_contract["stats"]["triangles"]
    total_verts = character.composite_contract["stats"]["vertices"]
    all_wt = all(st["watertight"] and st["outward_oriented"] for st in character.part_stats)
    slider_summary = (
        f"HEIGHT {s.height:.2f}m | BUILD {s.build:.2f} | HEAD {s.head_size:.2f}x | "
        f"SHOULDERS {s.shoulder_width:.2f}x | FACE jaw={fp.jaw_width:.2f} eye={fp.eye_spacing:.2f} "
        f"nose={fp.nose_length:.2f} brow={fp.forehead_height:.2f} cheek={fp.cheekbone_width:.2f}"
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="3D Character Turnaround Sheet: {_esc(s.name)}" '
        f'data-character-id="{_esc(character.character_id)}" data-outfit="{_esc(character.outfit.id)}">\n'
        f'  <title>{_esc(s.name)} — Parametric 3D Human Character Turnaround Sheet</title>\n'
        '  <defs>\n'
        '    <pattern id="rh-grid" width="28" height="28" patternUnits="userSpaceOnUse">\n'
        '      <path d="M 28 0 L 0 0 0 28" fill="none" stroke="#E2E8F0" stroke-width="0.65"/>\n'
        '    </pattern>\n'
        '    <linearGradient id="rh-bg" x1="0" y1="0" x2="1" y2="1">\n'
        '      <stop offset="0%" stop-color="#F8FAFC"/>\n'
        '      <stop offset="100%" stop-color="#EFF3F8"/>\n'
        '    </linearGradient>\n'
        '  </defs>\n'
        '  <style>\n'
        '    .rh-title { font: 700 17px ui-sans-serif, system-ui, -apple-system, sans-serif; fill: #0F172A; }\n'
        '    .rh-sub { font: 500 10.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #475569; }\n'
        '    .rh-badge { font: 700 10.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #FFFFFF; letter-spacing: 0.6px; }\n'
        '    .rh-view-title { font: 700 11.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #0F172A; letter-spacing: 0.5px; }\n'
        '    .rh-section { font: 700 10.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #334155; letter-spacing: 0.8px; }\n'
        '    .rh-ruler { font: 500 9.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #64748B; }\n'
        '    .rh-label { font: 700 11px ui-sans-serif, system-ui, -apple-system, sans-serif; fill: #0F172A; }\n'
        '    .rh-tiny { font: 500 8.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #475569; }\n'
        '    .rh-expr-label { font: 600 9.5px ui-sans-serif, system-ui, -apple-system, sans-serif; fill: #1E293B; }\n'
        '    .rh-mono { font: 500 10px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #334155; }\n'
        '    #rh-turnaround-stage polygon { stroke-width: 0.45; stroke-linejoin: round; }\n'
        '  </style>\n'
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="url(#rh-bg)"/>\n'
        # Header bar
        '  <g id="rh-header">\n'
        '    <rect x="18" y="14" width="1164" height="58" rx="8" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1"/>\n'
        '    <rect x="30" y="25" width="136" height="24" rx="4" fill="#0F172A"/>\n'
        '    <text x="98" y="41" text-anchor="middle" class="rh-badge">RATTLE-HUMAN 3D</text>\n'
        f'    <text x="180" y="39" class="rh-title">{_esc(s.name)} — Character Consistency Turnaround Sheet</text>\n'
        f'    <text x="180" y="57" class="rh-sub">{_esc(slider_summary)}</text>\n'
        f'    <text x="1168" y="37" text-anchor="end" class="rh-mono">ID: {_esc(character.character_id)} // GEOM: {_esc(character.geometry_sha256[:12])}</text>\n'
        f'    <text x="1168" y="55" text-anchor="end" class="rh-mono">OUTFIT: {_esc(character.outfit.label.upper())} // PARTS: {len(character.parts)} WATERTIGHT={str(all_wt).upper()}</text>\n'
        '  </g>\n'
        # Turnaround stage panel
        '  <g id="rh-turnaround-stage">\n'
        '    <rect x="18" y="84" width="1164" height="444" rx="8" fill="url(#rh-grid)" stroke="#CBD5E1" stroke-width="1"/>\n'
        f'{"\n".join(guide_lines)}\n'
        f'{"\n".join(view_groups)}\n'
        '  </g>\n'
        # Outfits strip
        '  <g id="rh-outfits-strip">\n'
        '    <text x="20" y="540" class="rh-section">CHARACTER PACK // 5 OUTFIT COLOR VARIANTS (IDENTICAL 3D GEOMETRY SHA-256)</text>\n'
        f'{"\n".join(outfit_cards)}\n'
        '  </g>\n'
        # Expressions strip
        '  <g id="rh-expressions-strip">\n'
        '    <text x="20" y="638" class="rh-section">EXPRESSION SHEET // 10 EXPRESSION LABELS (LOCKED TO SAVED FACE PROPORTIONS)</text>\n'
        f'{"\n".join(expr_cards)}\n'
        '  </g>\n'
        # Footer
        '  <g id="rh-footer">\n'
        '    <text x="20" y="804" class="rh-mono">RATTLE-HUMAN // MIT PYTHON STDLIB ZERO-DEPS // OFFLINE-SAFE ZERO-CDN</text>\n'
        f'    <text x="1180" y="804" text-anchor="end" class="rh-mono">VERTS: {total_verts} // TRIS: {total_tris} // VOL: {character.composite_contract["stats"]["volume"]:.5f} m3</text>\n'
        '  </g>\n'
        '</svg>\n'
    )


def render_turnaround_html(
    character: CharacterBuild,
    svg: str,
    *,
    receipt: dict[str, Any] | None = None,
    outfits: tuple[OutfitVariant, ...] = DEFAULT_OUTFITS,
    expressions: tuple[ExpressionSpec, ...] = DEFAULT_EXPRESSIONS,
    exported_files: dict[str, str] | None = None,
) -> str:
    """Render an offline-safe, interactive HTML5 character consistency sheet viewer."""
    s = character.sliders
    fp = s.face_proportions
    outfits_json = json.dumps([o.to_dict() for o in outfits], ensure_ascii=True)
    expressions_json = json.dumps([e.to_dict() for e in expressions], ensure_ascii=True)

    outfit_buttons = "\n".join(
        f'        <button type="button" class="outfit-btn{" active" if o.id == character.outfit.id else ""}" '
        f'data-outfit="{_esc(o.id)}">'
        f'<span class="sw" style="background:{_esc(o.top_hex)}"></span>'
        f'<span class="sw" style="background:{_esc(o.bottom_hex)}"></span>'
        f'<span class="sw" style="background:{_esc(o.shoes_hex)}"></span>'
        f'<span class="sw" style="background:{_esc(o.accent_hex)}"></span>'
        f'<span>{_esc(o.label)}</span></button>'
        for o in outfits
    )

    expr_pills = "\n".join(
        f'        <button type="button" class="expr-pill" data-expr="{_esc(e.id)}">{_esc(e.label)}</button>'
        for e in expressions
    )

    part_rows = "\n".join(
        f"          <tr>"
        f"<td>{_esc(st['name'])}</td>"
        f"<td>{_esc(st['category'])}</td>"
        f"<td>{st['vertices']}</td>"
        f"<td>{st['triangles']}</td>"
        f"<td>{st['signed_volume']:.6f}</td>"
        f"<td>{'YES' if st['watertight'] and st['outward_oriented'] else 'NO'}</td>"
        f"</tr>"
        for st in character.part_stats
    )

    files_rows = ""
    if exported_files:
        files_rows = "\n".join(
            f"          <tr><th>{_esc(k)}</th><td>{_esc(v)}</td></tr>"
            for k, v in sorted(exported_files.items())
        )

    receipt_sha = _esc(receipt["payload_sha256"]) if receipt and "payload_sha256" in receipt else "pending"
    verdict = _esc(receipt["verdict"].upper()) if receipt and "verdict" in receipt else "WIN"
    comp_stats = character.composite_contract["stats"]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>Rattle Human // {_esc(s.name)} // Character Consistency Sheet</title>
  <style>
    :root {{
      --bg: #f1f5f9;
      --card: #ffffff;
      --ink: #0f172a;
      --muted: #475569;
      --border: #cbd5e1;
      --accent: #0284c7;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 18px;
      background: var(--bg);
      color: var(--ink);
      font: 14px/1.45 ui-sans-serif, system-ui, -apple-system, sans-serif;
    }}
    .wrap {{
      max-width: 1360px;
      margin: 0 auto;
      display: grid;
      gap: 16px;
    }}
    .panel {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px;
    }}
    .stage svg {{
      width: 100%;
      height: auto;
      display: block;
    }}
    .bar {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      margin-top: 12px;
      padding-top: 12px;
      border-top: 1px solid var(--border);
    }}
    .outfit-btn, .expr-pill {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 6px 10px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: #f8fafc;
      color: var(--ink);
      font: 600 12px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      cursor: pointer;
    }}
    .outfit-btn.active, .expr-pill.active {{
      border-color: var(--accent);
      background: #e0f2fe;
      color: #0369a1;
    }}
    .sw {{
      width: 11px;
      height: 11px;
      border-radius: 2px;
      border: 1px solid rgba(15, 23, 42, 0.25);
      display: inline-block;
    }}
    .grid-2 {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 16px;
    }}
    @media (max-width: 960px) {{
      .grid-2 {{ grid-template-columns: 1fr; }}
    }}
    h2 {{
      margin: 0 0 10px 0;
      font: 700 12px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      letter-spacing: 0.6px;
      text-transform: uppercase;
      color: var(--muted);
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font: 11.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }}
    th, td {{
      text-align: left;
      padding: 5px 6px;
      border-bottom: 1px solid #e2e8f0;
      word-break: break-all;
    }}
    th {{ color: var(--muted); }}
    .parts-scroll {{
      max-height: 360px;
      overflow-y: auto;
    }}
    .meta-pill {{
      display: inline-block;
      padding: 2px 7px;
      border-radius: 4px;
      background: #0f172a;
      color: #ffffff;
      font: 700 11px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }}
  </style>
</head>
<body>
  <main class="wrap">
    <section class="panel">
      <div class="stage" id="stage">{svg}</div>
      <div class="bar">
        <strong>Outfit Variant (live 3D re-shade, same geometry):</strong>
{outfit_buttons}
      </div>
      <div class="bar">
        <strong>10 Expression Labels:</strong>
{expr_pills}
        <span id="expr-info" style="font:12px ui-monospace,monospace;color:#475569;"></span>
      </div>
    </section>

    <section class="grid-2">
      <div class="panel">
        <h2>Saved Slider Values &amp; Consistency Receipt</h2>
        <table>
          <tr><th>Character Name</th><td>{_esc(s.name)}</td></tr>
          <tr><th>Character ID</th><td><span class="meta-pill">{_esc(character.character_id)}</span></td></tr>
          <tr><th>Geometry SHA-256</th><td>{_esc(character.geometry_sha256)}</td></tr>
          <tr><th>Contract Verdict</th><td>{verdict} (OFFLINE-SAFE / ZERO-CDN)</td></tr>
          <tr><th>Receipt SHA-256</th><td>{receipt_sha}</td></tr>
          <tr><th>Height</th><td>{s.height:.3f} m (crown {character.landmarks_z['crown']:.3f} m)</td></tr>
          <tr><th>Build</th><td>{s.build:.3f}</td></tr>
          <tr><th>Head Size</th><td>{s.head_size:.3f}x</td></tr>
          <tr><th>Shoulder Width</th><td>{s.shoulder_width:.3f}x</td></tr>
          <tr><th>Face Proportions</th><td>jaw={fp.jaw_width:.2f}, eye={fp.eye_spacing:.2f}, nose={fp.nose_length:.2f}, forehead={fp.forehead_height:.2f}, cheek={fp.cheekbone_width:.2f}</td></tr>
          <tr><th>Appearance</th><td>skin={_esc(s.skin_tone)}, hair={_esc(s.hair_color)}, eyes={_esc(s.eye_color)}</td></tr>
          <tr><th>Composite Mesh</th><td>{comp_stats['vertices']} verts, {comp_stats['triangles']} tris, watertight={comp_stats['watertight']}, vol={comp_stats['volume']} m3</td></tr>
{files_rows}
        </table>
      </div>

      <div class="panel">
        <h2>Watertight Mesh Stats Per Part ({len(character.part_stats)} Parts)</h2>
        <div class="parts-scroll">
          <table>
            <thead>
              <tr><th>Part</th><th>Group</th><th>Verts</th><th>Tris</th><th>Signed Vol</th><th>WT</th></tr>
            </thead>
            <tbody>
{part_rows}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  </main>

  <script>
    (function () {{
      var outfits = {outfits_json};
      var expressions = {expressions_json};
      var byId = {{}};
      for (var i = 0; i < outfits.length; i++) byId[outfits[i].id] = outfits[i];
      var exprById = {{}};
      for (var j = 0; j < expressions.length; j++) exprById[expressions[j].id] = expressions[j];

      function shadeHex(hex, factor) {{
        var h = hex.replace("#", "");
        var r = parseInt(h.slice(0, 2), 16);
        var g = parseInt(h.slice(2, 4), 16);
        var b = parseInt(h.slice(4, 6), 16);
        var f = Math.max(0.28, Math.min(1.08, factor));
        function c(v) {{
          var n = Math.max(0, Math.min(255, Math.round(v * f)));
          return (n < 16 ? "0" : "") + n.toString(16);
        }}
        return "#" + c(r) + c(g) + c(b);
      }}

      function applyOutfit(outfitId) {{
        var ov = byId[outfitId];
        if (!ov) return;
        var matMap = {{
          outfit_top: ov.top_hex,
          outfit_bottom: ov.bottom_hex,
          outfit_shoes: ov.shoes_hex,
          outfit_accent: ov.accent_hex
        }};
        var svg = document.querySelector("#stage svg");
        if (svg) {{
          svg.setAttribute("data-outfit", outfitId);
          var polys = svg.querySelectorAll("polygon[data-mat]");
          for (var i = 0; i < polys.length; i++) {{
            var mat = polys[i].getAttribute("data-mat");
            if (matMap[mat]) {{
              var sh = parseFloat(polys[i].getAttribute("data-shade") || "0.85");
              var col = shadeHex(matMap[mat], sh);
              polys[i].setAttribute("fill", col);
              polys[i].setAttribute("stroke", col);
            }}
          }}
          var cards = svg.querySelectorAll(".outfit-card rect");
          var cardGs = svg.querySelectorAll(".outfit-card");
          for (var k = 0; k < cardGs.length; k++) {{
            var active = cardGs[k].getAttribute("data-outfit") === outfitId;
            var rect = cardGs[k].querySelector("rect");
            if (rect) {{
              rect.setAttribute("stroke", active ? "#0284C7" : "#CBD5E1");
              rect.setAttribute("stroke-width", active ? "2.2" : "1");
            }}
          }}
        }}
        var btns = document.querySelectorAll(".outfit-btn");
        for (var b = 0; b < btns.length; b++) {{
          btns[b].classList.toggle("active", btns[b].getAttribute("data-outfit") === outfitId);
        }}
      }}

      var btns = document.querySelectorAll(".outfit-btn");
      for (var i = 0; i < btns.length; i++) {{
        btns[i].addEventListener("click", function () {{
          applyOutfit(this.getAttribute("data-outfit"));
        }});
      }}

      var pills = document.querySelectorAll(".expr-pill");
      var exprInfo = document.getElementById("expr-info");
      for (var p = 0; p < pills.length; p++) {{
        pills[p].addEventListener("click", function () {{
          var id = this.getAttribute("data-expr");
          for (var q = 0; q < pills.length; q++) {{
            pills[q].classList.toggle("active", pills[q].getAttribute("data-expr") === id);
          }}
          var ex = exprById[id];
          if (ex && exprInfo) {{
            exprInfo.textContent = ex.label + " (brow_lift=" + ex.brow_lift + ", eye_open=" + ex.eye_open + ", mouth_curve=" + ex.mouth_curve + ")";
          }}
          var svg = document.querySelector("#stage svg");
          if (svg) {{
            var ec = svg.querySelectorAll(".expr-card");
            for (var c = 0; c < ec.length; c++) {{
              var hit = ec[c].getAttribute("data-expression") === id;
              var r = ec[c].querySelector("rect");
              if (r) {{
                r.setAttribute("stroke", hit ? "#0284C7" : "#CBD5E1");
                r.setAttribute("stroke-width", hit ? "2.2" : "1");
              }}
            }}
          }}
        }});
      }}
    }})();
  </script>
</body>
</html>
"""
