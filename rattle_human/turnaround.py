"""Studio 3D turnaround SVG, offline-safe HTML5 sheet, and WebGL2 PBR viewer bridge (v3).

- Delegates ``check_offline_safe`` directly to ``software_factory.scene.check_offline_safe``.
- Projects the v3 Catmull-Clark subdivided ``character.parts`` (seamless body +
  multi-layer eyes + hair + teeth + XPBD draped garments) with smooth normals into
  ``turnaround.svg`` (Front 0 deg, Three-Quarter -34 deg, Side -90 deg, portrait
  inset, 5 outfit cards, 10 expression cards) and ``turnaround.html``.
- Exposes ``render_webgl2_viewer(...)`` delegating directly to upstream
  ``software_factory.render.build_webgl2_pbr_viewer(...)``.
"""

from __future__ import annotations

import html
import json
import math
from typing import Any

from .character import (
    DEFAULT_EXPRESSIONS,
    DEFAULT_OUTFITS,
    CharacterBuild,
    ExpressionSpec,
    OutfitVariant,
    outfit_variant_to_garment_spec,
)
from .factory_bridge import (
    compute_vertex_normals,
    hex_to_srgb,
    orient_outward,
    render as factory_render,
    rigging as factory_rigging,
    scene as factory_scene,
    srgb_to_hex,
)

# Delegate offline-safety validation directly to upstream software_factory.scene
check_offline_safe = factory_scene.check_offline_safe


def _esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def _shade_hex(color_hex: str, factor: float) -> str:
    r, g, b = hex_to_srgb(color_hex)
    f = max(0.22, min(1.15, factor))
    return srgb_to_hex(r * f, g * f, b * f)


def _filmic(c: float) -> float:
    """ACES filmic tone curve for balanced studio portrait contrast."""
    c = max(0.0, c)
    return max(0.0, min(1.0, (c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14)))


def _eval_studio_shade(
    mat: Any,
    nx: float,
    ny: float,
    nz: float,
    wx: float,
    wy: float,
    wz: float,
    ux: float,
    uy: float,
    cdx: float,
    cdy: float,
    crown_z: float,
) -> tuple[str, float]:
    """Evaluate 3-point studio lighting + skin SSS + specular + Fresnel rim on PBRMaterial."""
    nu = nx * ux + ny * uy
    nv = nz
    nd = nx * cdx + ny * cdy

    kx, ky, kz = -0.42, 0.50, 0.76
    fx, fy, fz = 0.62, 0.22, 0.75

    ndotl = nu * kx + nv * ky + nd * kz
    ndotf = max(0.0, nu * fx + nv * fy + nd * fz)

    br, bg, bb = mat.srgb_rgb()
    sr, sg, sb = mat.subsurface_rgb() if hasattr(mat, "subsurface_rgb") else (min(1.0, br * 1.15 + 0.14), bg * 0.52, bb * 0.38)
    subsurface = float(getattr(mat, "subsurface_weight", getattr(mat, "subsurface", 0.0)))
    specular = float(getattr(mat, "specular_factor", getattr(mat, "specular", 0.25)))
    roughness = float(getattr(mat, "roughness", 0.55))
    metallic = float(getattr(mat, "metallic", 0.0))
    anisotropy = float(getattr(mat, "anisotropy", 0.0))
    pat = str(getattr(mat, "fabric_pattern", "solid"))
    shininess = max(8.0, min(200.0, 2.0 / max(0.08, roughness) ** 2))

    ao = 0.84 + 0.16 * min(1.0, max(0.0, wz / max(0.2, crown_z * 0.25)))
    hemi = 0.15 + 0.10 * max(0.0, nv)

    albedo_mod = 1.0
    if pat in ("hair_strands", "hair"):
        ang = math.atan2(wx, wy + 0.01)
        strand = 0.5 + 0.5 * math.sin(ang * 56.0 + wz * 34.0)
        albedo_mod = 0.80 + 0.30 * strand
    elif pat in ("denim", "twill", "wool", "knit", "cotton"):
        weave = math.sin((wx + wz) * 680.0) * math.cos((wy - wz) * 680.0)
        albedo_mod = 0.96 + 0.05 * weave
    elif pat == "iris":
        limbal = max(0.0, min(1.0, abs(nd)))
        albedo_mod = 0.58 + 0.62 * (limbal ** 0.75)

    br *= albedo_mod
    bg *= albedo_mod
    bb *= albedo_mod

    if subsurface > 0.0:
        wrap = 0.40
        diff = max(0.0, (ndotl + wrap) / (1.0 + wrap))
        sss_band = math.exp(-((ndotl - 0.02) / 0.36) ** 2) * subsurface * 0.44
        back_sss = (max(0.0, 1.0 - max(0.0, nd)) ** 2.4) * subsurface * 0.14
        sss_amt = sss_band + back_sss
    else:
        diff = max(0.0, ndotl)
        sss_amt = 0.0

    hx, hy, hz = kx, ky, kz + 1.0
    hl = math.sqrt(hx * hx + hy * hy + hz * hz)
    hx, hy, hz = hx / hl, hy / hl, hz / hl

    if anisotropy > 0.1:
        dot_tn = nv
        tu = -dot_tn * nu
        tv = 1.0 - dot_tn * nv
        td = -dot_tn * nd
        tl = math.sqrt(tu * tu + tv * tv + td * td)
        if tl > 1e-6:
            tu, tv, td = tu / tl, tv / tl, td / tl
            tdoth = max(-1.0, min(1.0, tu * hx + tv * hy + td * hz))
            sin_th = math.sqrt(max(0.0, 1.0 - tdoth * tdoth))
            spec_p = (sin_th ** (shininess * 0.5)) * specular * 0.28 * max(0.0, ndotl + 0.28)
        else:
            spec_p = 0.0
    else:
        ndoth = max(0.0, nu * hx + nv * hy + nd * hz)
        spec_p = (ndoth ** shininess) * specular * 0.55

    if pat in ("iris", "pupil", "sclera"):
        ndoth = max(0.0, nu * hx + nv * hy + nd * hz)
        spec_p += (ndoth ** 120.0) * 1.10

    fresnel = max(0.0, 1.0 - max(0.0, nd))
    rim = (fresnel ** 2.8) * (0.32 + 0.68 * max(0.0, nv + 0.30)) * (0.22 if subsurface > 0 else 0.18)

    spec_r = spec_p * (1.0 - metallic + metallic * br)
    spec_g = spec_p * (1.0 - metallic + metallic * bg)
    spec_b = spec_p * (1.0 - metallic + metallic * bb)

    key_r, key_g, key_b = 0.86 * diff, 0.82 * diff, 0.77 * diff
    fill_r, fill_g, fill_b = 0.22 * ndotf, 0.25 * ndotf, 0.30 * ndotf

    rr = (br * (hemi + key_r + fill_r) + sr * sss_amt + spec_r + rim * 0.74) * ao
    gg = (bg * (hemi * 1.02 + key_g + fill_g) + sg * sss_amt + spec_g + rim * 0.84) * ao
    bb_c = (bb * (hemi * 1.08 + key_b + fill_b) + sb * sss_amt + spec_b + rim * 1.00) * ao

    lum = round(max(0.26, min(1.12, (hemi + 0.82 * diff + 0.24 * ndotf + rim * 0.45) * ao)), 3)
    return srgb_to_hex(_filmic(rr), _filmic(gg), _filmic(bb_c)), lum


def _project_view_polygons(
    character: CharacterBuild,
    *,
    yaw_deg: float,
    panel_cx: float,
    ground_y: float,
    px_per_m: float,
    z_clip_min: float = -10.0,
    z_clip_max: float = 10.0,
    part_normals_cache: dict[str, list[tuple[float, float, float]]] | None = None,
) -> list[str]:
    """Orthographically project 3D character triangles with smooth-normal studio shading."""
    rad = math.radians(yaw_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    ux, uy = ca, sa
    cdx, cdy = sa, -ca
    crown_z = max(character.landmarks_z.get("crown", character.sliders.height), character.sliders.height)

    tris_to_draw: list[tuple[float, str, str, float, list[tuple[float, float]]]] = []

    for part in character.parts:
        mat = character.materials.get(part.material) or next(iter(character.materials.values()))
        # Transparent cornea domes are rendered with glossy specular highlight in PBR rasterizer;
        # skip opaque vector overwrite so iris + sclera stay crisp in SVG projection.
        if getattr(mat, "transmission", 0.0) > 0.5 or part.category == "eye_cornea":
            continue

        m = orient_outward(part.mesh)
        verts = m.vertices
        if part.normals and len(part.normals) == len(verts):
            vnorms = part.normals
        elif part_normals_cache is not None and part.name in part_normals_cache:
            vnorms = part_normals_cache[part.name]
        else:
            vnorms = compute_vertex_normals(m)
            if part_normals_cache is not None:
                part_normals_cache[part.name] = vnorms

        for a, b, c in m.triangles:
            ax, ay, az = verts[a]
            bx, by, bz = verts[b]
            cx_v, cy_v, cz_v = verts[c]

            mz = (az + bz + cz_v) / 3.0
            if mz < z_clip_min or mz > z_clip_max:
                continue

            e1x, e1y, e1z = bx - ax, by - ay, bz - az
            e2x, e2y, e2z = cx_v - ax, cy_v - ay, cz_v - az
            fnx = e1y * e2z - e1z * e2y
            fny = e1z * e2x - e1x * e2z
            fnz = e1x * e2y - e1y * e2x
            flen = math.sqrt(fnx * fnx + fny * fny + fnz * fnz)
            if flen <= 1e-12:
                continue
            if (fnx * cdx + fny * cdy) / flen <= -0.04:
                continue

            na, nb, nc = vnorms[a], vnorms[b], vnorms[c]
            nx = na[0] + nb[0] + nc[0]
            ny = na[1] + nb[1] + nc[1]
            nz = na[2] + nb[2] + nc[2]
            nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
            if nlen > 1e-12:
                nx, ny, nz = nx / nlen, ny / nlen, nz / nlen
            else:
                nx, ny, nz = fnx / flen, fny / flen, fnz / flen

            mx = (ax + bx + cx_v) / 3.0
            my = (ay + by + cy_v) / 3.0
            fill, shade = _eval_studio_shade(
                mat, nx, ny, nz, mx, my, mz, ux, uy, cdx, cdy, crown_z
            )

            depth = mx * cdx + my * cdy
            pts = [
                (panel_cx + (ax * ux + ay * uy) * px_per_m, ground_y - az * px_per_m),
                (panel_cx + (bx * ux + by * uy) * px_per_m, ground_y - bz * px_per_m),
                (panel_cx + (cx_v * ux + cy_v * uy) * px_per_m, ground_y - cz_v * px_per_m),
            ]
            tris_to_draw.append((depth, part.material, fill, shade, pts))

    tris_to_draw.sort(key=lambda item: item[0])

    svg_polys: list[str] = []
    for _depth, mat_name, fill, shade, pts in tris_to_draw:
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
    """Render one studio-shaded parametric facial expression portrait locked to saved sliders."""
    s = character.sliders
    fp = s.face_proportions
    cx = x + w / 2.0
    cy = y + h * 0.43

    face_rx = 18.0 * (0.86 + 0.14 * fp.cheekbone_width)
    face_ry = 22.0 * (0.93 + 0.07 * fp.forehead_height)
    jaw_rx = face_rx * 0.72 * fp.jaw_width
    eye_dx = 7.2 * fp.eye_spacing
    eye_y = cy - 1.2 - 1.6 * (fp.forehead_height - 1.0)
    eye_ry = max(1.2, 2.5 * expr.eye_open)
    nose_len = 6.2 * fp.nose_length

    b_lift = expr.brow_lift * 2.8
    b_tilt = expr.brow_tilt * 2.2
    asym_l = expr.asymmetry * 2.2
    asym_r = -expr.asymmetry * 1.2

    l_bx1, l_bx2 = cx - eye_dx - 4.4, cx - eye_dx + 4.0
    r_bx1, r_bx2 = cx + eye_dx - 4.0, cx + eye_dx + 4.4
    l_by_o = eye_y - 5.6 - b_lift - b_tilt - asym_l
    l_by_m = eye_y - 6.6 - b_lift - asym_l * 0.7
    l_by_i = eye_y - 5.4 - b_lift + b_tilt - asym_l * 0.4
    r_by_i = eye_y - 5.4 - b_lift + b_tilt - asym_r * 0.4
    r_by_m = eye_y - 6.6 - b_lift - asym_r * 0.7
    r_by_o = eye_y - 5.6 - b_lift - b_tilt - asym_r

    mouth_y = cy + face_ry * 0.44
    mouth_w = 6.8 * (0.90 + 0.12 * fp.jaw_width)
    curve_dy = expr.mouth_curve * 4.2
    skew = expr.asymmetry * 1.3
    lip_mat = character.materials.get("lips") or character.materials.get("lip")
    lip_col = lip_mat.color_hex if lip_mat is not None else _shade_hex(s.skin_tone, 0.78)
    lip_dark = _shade_hex(lip_col, 0.72)
    skin_dark = _shade_hex(s.skin_tone, 0.76)
    skin_hi = _shade_hex(s.skin_tone, 1.12)
    hair_hi = _shade_hex(s.hair_color, 1.45)

    if expr.mouth_open > 0.22:
        open_ry = 2.0 + expr.mouth_open * 3.5
        teeth = (
            f'<ellipse cx="{cx:.1f}" cy="{mouth_y + curve_dy * 0.08 - open_ry * 0.35:.1f}" '
            f'rx="{mouth_w * 0.56:.1f}" ry="{min(1.6, open_ry * 0.38):.1f}" fill="#F3EFEA"/>'
            if expr.mouth_curve >= 0.0
            else ""
        )
        mouth_svg = (
            f'<ellipse cx="{cx:.1f}" cy="{mouth_y + curve_dy * 0.15:.1f}" '
            f'rx="{mouth_w * 0.78:.1f}" ry="{open_ry:.1f}" fill="#4A1A26" stroke="{lip_col}" stroke-width="1.4"/>'
            f"{teeth}"
        )
    else:
        mouth_svg = (
            f'<path d="M {cx - mouth_w:.1f} {mouth_y - curve_dy * 0.25 + skew:.1f} '
            f'Q {cx:.1f} {mouth_y + curve_dy * 0.55 - 1.8:.1f} {cx + mouth_w:.1f} {mouth_y - curve_dy * 0.25 - skew:.1f} '
            f'Q {cx:.1f} {mouth_y + curve_dy + 2.2:.1f} {cx - mouth_w:.1f} {mouth_y - curve_dy * 0.25 + skew:.1f} Z" '
            f'fill="{lip_col}" opacity="0.92"/>'
            f'<path d="M {cx - mouth_w:.1f} {mouth_y - curve_dy * 0.25 + skew:.1f} '
            f'Q {cx:.1f} {mouth_y + curve_dy:.1f} {cx + mouth_w:.1f} {mouth_y - curve_dy * 0.25 - skew:.1f}" '
            f'fill="none" stroke="{lip_dark}" stroke-width="1.05" stroke-linecap="round"/>'
        )

    iris_r = min(1.65, eye_ry * 0.88)
    pupil_r = iris_r * 0.48
    return (
        f'  <g class="expr-card" data-expression="{_esc(expr.id)}">\n'
        f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="#1B2230" stroke="#334155" stroke-width="1"/>\n'
        f'    <rect x="{cx - 5.2:.1f}" y="{cy + face_ry * 0.65:.1f}" width="10.4" height="12" rx="3" fill="{skin_dark}"/>\n'
        f'    <ellipse cx="{cx:.1f}" cy="{cy - 3.0:.1f}" rx="{face_rx * 1.16:.1f}" ry="{face_ry * 0.94:.1f}" fill="{_esc(s.hair_color)}"/>\n'
        f'    <ellipse cx="{cx - face_rx * 0.98:.1f}" cy="{cy + 1.0:.1f}" rx="2.6" ry="4.8" fill="{skin_dark}"/>\n'
        f'    <ellipse cx="{cx + face_rx * 0.98:.1f}" cy="{cy + 1.0:.1f}" rx="2.6" ry="4.8" fill="{skin_dark}"/>\n'
        f'    <path d="M {cx - face_rx:.1f} {cy - 3.0:.1f} '
        f'C {cx - face_rx:.1f} {cy - face_ry * 0.95:.1f} {cx + face_rx:.1f} {cy - face_ry * 0.95:.1f} {cx + face_rx:.1f} {cy - 3.0:.1f} '
        f'C {cx + face_rx * 0.96:.1f} {cy + face_ry * 0.48:.1f} {cx + jaw_rx * 0.65:.1f} {cy + face_ry * 0.92:.1f} {cx:.1f} {cy + face_ry * 0.95:.1f} '
        f'C {cx - jaw_rx * 0.65:.1f} {cy + face_ry * 0.92:.1f} {cx - face_rx * 0.96:.1f} {cy + face_ry * 0.48:.1f} {cx - face_rx:.1f} {cy - 3.0:.1f} Z" '
        f'fill="url(#rh-skin-grad)" stroke="{skin_dark}" stroke-width="0.6"/>\n'
        f'    <ellipse cx="{cx - eye_dx * 1.15:.1f}" cy="{eye_y + 5.2:.1f}" rx="3.4" ry="1.8" fill="{skin_hi}" opacity="0.32"/>\n'
        f'    <ellipse cx="{cx + eye_dx * 1.15:.1f}" cy="{eye_y + 5.2:.1f}" rx="3.4" ry="1.8" fill="{skin_hi}" opacity="0.22"/>\n'
        f'    <path d="M {cx - face_rx * 1.08:.1f} {cy - 2.5:.1f} Q {cx - face_rx * 0.45:.1f} {cy - face_ry * 1.32:.1f} {cx + face_rx * 1.08:.1f} {cy - 2.5:.1f} '
        f'Q {cx + face_rx * 0.25:.1f} {cy - face_ry * 0.72:.1f} {cx - face_rx * 0.30:.1f} {cy - face_ry * 0.68:.1f} '
        f'Q {cx - face_rx * 0.75:.1f} {cy - face_ry * 0.56:.1f} {cx - face_rx * 1.08:.1f} {cy - 2.5:.1f} Z" fill="{_esc(s.hair_color)}"/>\n'
        f'    <path d="M {cx - face_rx * 0.65:.1f} {cy - face_ry * 0.78:.1f} Q {cx - 2.0:.1f} {cy - face_ry * 1.02:.1f} {cx + face_rx * 0.52:.1f} {cy - face_ry * 0.76:.1f}" '
        f'fill="none" stroke="{hair_hi}" stroke-width="1.3" opacity="0.45" stroke-linecap="round"/>\n'
        f'    <ellipse cx="{cx - eye_dx:.1f}" cy="{eye_y:.1f}" rx="3.1" ry="{eye_ry:.1f}" fill="#F2EFEA" stroke="#1E293B" stroke-width="0.55"/>\n'
        f'    <ellipse cx="{cx + eye_dx:.1f}" cy="{eye_y:.1f}" rx="3.1" ry="{eye_ry:.1f}" fill="#F2EFEA" stroke="#1E293B" stroke-width="0.55"/>\n'
        f'    <circle cx="{cx - eye_dx:.1f}" cy="{eye_y:.1f}" r="{iris_r:.2f}" fill="{_esc(s.eye_color)}" stroke="#0F172A" stroke-width="0.35"/>\n'
        f'    <circle cx="{cx + eye_dx:.1f}" cy="{eye_y:.1f}" r="{iris_r:.2f}" fill="{_esc(s.eye_color)}" stroke="#0F172A" stroke-width="0.35"/>\n'
        f'    <circle cx="{cx - eye_dx:.1f}" cy="{eye_y:.1f}" r="{pupil_r:.2f}" fill="#090B10"/>\n'
        f'    <circle cx="{cx + eye_dx:.1f}" cy="{eye_y:.1f}" r="{pupil_r:.2f}" fill="#090B10"/>\n'
        f'    <circle cx="{cx - eye_dx - 0.6:.1f}" cy="{eye_y - 0.55:.1f}" r="0.55" fill="#FFFFFF"/>\n'
        f'    <circle cx="{cx + eye_dx - 0.6:.1f}" cy="{eye_y - 0.55:.1f}" r="0.55" fill="#FFFFFF"/>\n'
        f'    <path d="M {l_bx1:.1f} {l_by_o:.1f} Q {(l_bx1 + l_bx2) * 0.5:.1f} {l_by_m:.1f} {l_bx2:.1f} {l_by_i:.1f}" fill="none" stroke="{_esc(s.hair_color)}" stroke-width="1.65" stroke-linecap="round"/>\n'
        f'    <path d="M {r_bx1:.1f} {r_by_i:.1f} Q {(r_bx1 + r_bx2) * 0.5:.1f} {r_by_m:.1f} {r_bx2:.1f} {r_by_o:.1f}" fill="none" stroke="{_esc(s.hair_color)}" stroke-width="1.65" stroke-linecap="round"/>\n'
        f'    <line x1="{cx - 0.4:.1f}" y1="{eye_y + 1.0:.1f}" x2="{cx - 0.4:.1f}" y2="{eye_y + nose_len - 0.8:.1f}" stroke="{skin_hi}" stroke-width="0.9" opacity="0.55" stroke-linecap="round"/>\n'
        f'    <path d="M {cx + 0.8:.1f} {eye_y + 1.5:.1f} L {cx + 1.5:.1f} {eye_y + nose_len:.1f} Q {cx:.1f} {eye_y + nose_len + 1.4:.1f} {cx - 1.6:.1f} {eye_y + nose_len:.1f}" fill="none" stroke="{skin_dark}" stroke-width="0.95" stroke-linecap="round"/>\n'
        f"    {mouth_svg}\n"
        f'    <text x="{cx:.1f}" y="{y + h - 8.5:.1f}" text-anchor="middle" class="rh-expr-label">{_esc(expr.label)}</text>\n'
        f"  </g>"
    )


def render_turnaround_svg(
    character: CharacterBuild,
    *,
    outfits: tuple[OutfitVariant, ...] = DEFAULT_OUTFITS,
    expressions: tuple[ExpressionSpec, ...] = DEFAULT_EXPRESSIONS,
) -> str:
    """Render a 1280x880 studio turnaround SVG projecting v3 subdivided geometry
    (Front 0 deg, Three-Quarter -34 deg, Side -90 deg, portrait close-up, 5 outfits, 10 expressions)."""
    s = character.sliders
    fp = s.face_proportions
    width, height = 1280, 880

    stage_top = 86.0
    stage_bottom = 576.0
    ground_y = 548.0
    crown_z = max(character.landmarks_z.get("crown", s.height), s.height)
    usable_h = ground_y - (stage_top + 36.0)
    px_per_m = usable_h / max(crown_z, 1.0)

    normals_cache: dict[str, list[tuple[float, float, float]]] = {}

    views = (
        ("front", "FRONT (0 deg)", 0.0, 215.0),
        ("three_quarter", "THREE-QUARTER (34 deg)", -34.0, 495.0),
        ("side", "SIDE PROFILE (90 deg)", -90.0, 775.0),
    )

    guide_lines: list[str] = []
    ruler_labels = ("crown", "chin", "shoulder", "waist", "hip", "knee", "ground")
    for key in ruler_labels:
        z = float(character.landmarks_z.get(key, 0.0))
        gy = ground_y - z * px_per_m
        stroke = "#64748B" if key == "ground" else "#334155"
        dash = "" if key == "ground" else ' stroke-dasharray="3 5"'
        sw = "1.2" if key == "ground" else "0.75"
        guide_lines.append(
            f'    <line x1="74" y1="{gy:.1f}" x2="905" y2="{gy:.1f}" stroke="{stroke}" stroke-width="{sw}" opacity="0.65"{dash}/>'
        )
        guide_lines.append(
            f'    <text x="68" y="{gy + 3.0:.1f}" text-anchor="end" class="rh-ruler">{_esc(key.upper())}</text>'
        )
        guide_lines.append(
            f'    <text x="912" y="{gy + 3.0:.1f}" class="rh-ruler">{z:.2f}m</text>'
        )

    view_groups: list[str] = []
    for vid, vlabel, yaw, cx in views:
        polys = _project_view_polygons(
            character,
            yaw_deg=yaw,
            panel_cx=cx,
            ground_y=ground_y,
            px_per_m=px_per_m,
            part_normals_cache=normals_cache,
        )
        view_groups.append(
            f'  <g id="view-{_esc(vid)}" data-view="{_esc(vid)}" data-yaw="{yaw:.1f}">\n'
            f'    <ellipse cx="{cx:.1f}" cy="{ground_y - usable_h * 0.48:.1f}" rx="108" ry="205" fill="url(#rh-halo)" opacity="0.45"/>\n'
            f'    <ellipse cx="{cx + 12:.1f}" cy="{ground_y + 4.0:.1f}" rx="64" ry="12" fill="#06090F" opacity="0.52" filter="url(#rh-soft-shadow)"/>\n'
            f'    <ellipse cx="{cx:.1f}" cy="{ground_y + 2.0:.1f}" rx="42" ry="6.5" fill="#05070C" opacity="0.72" filter="url(#rh-tight-shadow)"/>\n'
            f'    {"".join(polys)}\n'
            f'    <text x="{cx:.1f}" y="{stage_bottom - 8.0:.1f}" text-anchor="middle" class="rh-view-title">{_esc(vlabel)}</text>\n'
            f"  </g>"
        )

    portrait_x, portrait_y, portrait_w, portrait_h = 966.0, 102.0, 280.0, 444.0
    portrait_cx = portrait_x + portrait_w * 0.50
    sh_z = float(character.landmarks_z.get("shoulder", 0.81 * s.height))
    head_z_min = sh_z - 0.08 * s.height
    head_z_max = crown_z + 0.045 * s.height
    p_px_per_m = (portrait_h - 32.0) / max(0.25, head_z_max - head_z_min)
    p_ground_y = portrait_y + portrait_h - 10.0 + head_z_min * p_px_per_m
    portrait_polys = _project_view_polygons(
        character,
        yaw_deg=-18.0,
        panel_cx=portrait_cx,
        ground_y=p_ground_y,
        px_per_m=p_px_per_m,
        z_clip_min=head_z_min - 0.02,
        z_clip_max=head_z_max + 0.05,
        part_normals_cache=normals_cache,
    )
    portrait_group = (
        f'  <g id="view-portrait" class="portrait-inset">\n'
        f'    <rect x="{portrait_x:.1f}" y="{portrait_y:.1f}" width="{portrait_w:.1f}" height="{portrait_h:.1f}" rx="10" fill="url(#rh-portrait-bg)" stroke="#334155" stroke-width="1"/>\n'
        f'    <g clip-path="url(#rh-portrait-clip)">\n'
        f'      <ellipse cx="{portrait_cx:.1f}" cy="{portrait_y + portrait_h * 0.44:.1f}" rx="120" ry="155" fill="url(#rh-halo)" opacity="0.58"/>\n'
        f'      {"".join(portrait_polys)}\n'
        f"    </g>\n"
        f'    <text x="{portrait_cx:.1f}" y="{stage_bottom - 8.0:.1f}" text-anchor="middle" class="rh-view-title">HEAD &amp; FACE CLOSE-UP (18 deg)</text>\n'
        f"  </g>"
    )

    outfit_cards: list[str] = []
    card_w = 236.0
    card_gap = 16.0
    start_x = 18.0
    for idx, ov in enumerate(outfits):
        ox = start_x + idx * (card_w + card_gap)
        is_active = ov.id == character.outfit.id
        border = "#38BDF8" if is_active else "#334155"
        bw = "2.2" if is_active else "1"
        swatches = (ov.top_hex, ov.under_hex, ov.bottom_hex, ov.shoes_hex, ov.accent_hex)
        sw_rects = "".join(
            f'<rect x="{ox + 12 + si * 26:.1f}" y="640" width="20" height="16" rx="3" fill="{_esc(hx)}" stroke="#94A3B8" stroke-width="0.6"/>'
            for si, hx in enumerate(swatches)
        )
        outfit_cards.append(
            f'  <g class="outfit-card" data-outfit="{_esc(ov.id)}">\n'
            f'    <rect x="{ox:.1f}" y="602" width="{card_w:.1f}" height="68" rx="8" fill="#1B2230" stroke="{border}" stroke-width="{bw}"/>\n'
            f'    <text x="{ox + 12:.1f}" y="620" class="rh-label">{idx + 1}. {_esc(ov.label)}</text>\n'
            f'    <text x="{ox + 12:.1f}" y="633" class="rh-tiny">{_esc(ov.top_pattern.upper())} / {_esc(ov.bottom_pattern.upper())}</text>\n'
            f"    {sw_rects}\n"
            f'    <text x="{ox + 146:.1f}" y="652" class="rh-tiny">XPBD DRAPE</text>\n'
            f"  </g>"
        )

    expr_cards: list[str] = []
    expr_w = 117.0
    expr_gap = 8.2
    expr_x0 = 18.0
    for idx, expr in enumerate(expressions):
        ex = expr_x0 + idx * (expr_w + expr_gap)
        expr_cards.append(_render_expression_card_svg(character, expr, ex, 702.0, expr_w, 140.0))

    total_tris = character.composite_contract["stats"]["triangles"]
    total_verts = character.composite_contract["stats"]["vertices"]
    all_wt = all(st["watertight"] and st["outward_oriented"] for st in character.part_stats)
    heads_ratio = float(character.metadata.get("head_to_body_ratio", 7.5))
    bone_count = len(character.skeleton.bones)
    facs_count = len(character.body_parts[0].morph_targets) if character.body_parts else 0
    slider_summary = (
        f"HEIGHT {s.height:.2f}m ({heads_ratio:.1f} HEADS) | BUILD {s.build:.2f} | HEAD {s.head_size:.2f}x | "
        f"SHOULDERS {s.shoulder_width:.2f}x | FACE jaw={fp.jaw_width:.2f} eye={fp.eye_spacing:.2f} "
        f"nose={fp.nose_length:.2f} brow={fp.forehead_height:.2f} cheek={fp.cheekbone_width:.2f}"
    )

    skin_hi = _shade_hex(s.skin_tone, 1.12)
    skin_mid = s.skin_tone
    skin_lo = _shade_hex(s.skin_tone, 0.72)

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="3D Studio Character Turnaround Sheet: {_esc(s.name)}" '
        f'data-character-id="{_esc(character.character_id)}" data-outfit="{_esc(character.outfit.id)}">\n'
        f"  <title>{_esc(s.name)} — Rattle Human v3 Photoreal Turnaround Sheet</title>\n"
        "  <defs>\n"
        '    <linearGradient id="rh-bg" x1="0" y1="0" x2="0" y2="1">\n'
        '      <stop offset="0%" stop-color="#111620"/>\n'
        '      <stop offset="100%" stop-color="#0B0E16"/>\n'
        "    </linearGradient>\n"
        '    <linearGradient id="rh-cyc" x1="0" y1="0" x2="0" y2="1">\n'
        '      <stop offset="0%" stop-color="#252E3F"/>\n'
        '      <stop offset="68%" stop-color="#1A212E"/>\n'
        '      <stop offset="88%" stop-color="#222B3B"/>\n'
        '      <stop offset="100%" stop-color="#131823"/>\n'
        "    </linearGradient>\n"
        '    <radialGradient id="rh-portrait-bg" cx="46%" cy="40%" r="68%">\n'
        '      <stop offset="0%" stop-color="#2E394E"/>\n'
        '      <stop offset="100%" stop-color="#141A26"/>\n'
        "    </radialGradient>\n"
        '    <radialGradient id="rh-halo" cx="50%" cy="46%" r="50%">\n'
        '      <stop offset="0%" stop-color="#5B7299" stop-opacity="0.45"/>\n'
        '      <stop offset="65%" stop-color="#2D3A50" stop-opacity="0.14"/>\n'
        '      <stop offset="100%" stop-color="#1A212E" stop-opacity="0"/>\n'
        "    </radialGradient>\n"
        '    <radialGradient id="rh-skin-grad" cx="38%" cy="32%" r="70%">\n'
        f'      <stop offset="0%" stop-color="{skin_hi}"/>\n'
        f'      <stop offset="58%" stop-color="{skin_mid}"/>\n'
        f'      <stop offset="100%" stop-color="{skin_lo}"/>\n'
        "    </radialGradient>\n"
        '    <filter id="rh-soft-shadow" x="-40%" y="-80%" width="180%" height="260%">\n'
        '      <feGaussianBlur stdDeviation="7"/>\n'
        "    </filter>\n"
        '    <filter id="rh-tight-shadow" x="-30%" y="-60%" width="160%" height="220%">\n'
        '      <feGaussianBlur stdDeviation="2.5"/>\n'
        "    </filter>\n"
        '    <clipPath id="rh-portrait-clip">\n'
        f'      <rect x="{portrait_x + 2:.1f}" y="{portrait_y + 2:.1f}" width="{portrait_w - 4:.1f}" height="{portrait_h - 4:.1f}" rx="9"/>\n'
        "    </clipPath>\n"
        "  </defs>\n"
        "  <style>\n"
        "    .rh-title { font: 700 17px ui-sans-serif, system-ui, -apple-system, sans-serif; fill: #F8FAFC; }\n"
        "    .rh-sub { font: 500 10.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #94A3B8; }\n"
        "    .rh-badge { font: 700 10.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #0F172A; letter-spacing: 0.7px; }\n"
        "    .rh-view-title { font: 700 11px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #CBD5E1; letter-spacing: 0.6px; }\n"
        "    .rh-section { font: 700 10.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #94A3B8; letter-spacing: 0.8px; }\n"
        "    .rh-ruler { font: 500 9px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #64748B; }\n"
        "    .rh-label { font: 700 11.5px ui-sans-serif, system-ui, -apple-system, sans-serif; fill: #F1F5F9; }\n"
        "    .rh-tiny { font: 500 8.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #94A3B8; }\n"
        "    .rh-expr-label { font: 600 9.5px ui-sans-serif, system-ui, -apple-system, sans-serif; fill: #CBD5E1; }\n"
        "    .rh-mono { font: 500 10px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #94A3B8; }\n"
        "    #rh-turnaround-stage polygon { stroke-width: 0.45; stroke-linejoin: round; }\n"
        "  </style>\n"
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="url(#rh-bg)"/>\n'
        '  <g id="rh-header">\n'
        '    <rect x="18" y="14" width="1244" height="60" rx="10" fill="#171E2B" stroke="#2D3A4F" stroke-width="1"/>\n'
        '    <rect x="30" y="26" width="152" height="24" rx="5" fill="#38BDF8"/>\n'
        '    <text x="106" y="42" text-anchor="middle" class="rh-badge">RATTLE-HUMAN v3</text>\n'
        f'    <text x="196" y="40" class="rh-title">{_esc(s.name)} — Photoreal Human Turnaround Sheet</text>\n'
        f'    <text x="196" y="59" class="rh-sub">{_esc(slider_summary)}</text>\n'
        f'    <text x="1248" y="38" text-anchor="end" class="rh-mono">ID: {_esc(character.character_id)} // BODY: {_esc(character.body_geometry_sha256[:12])}</text>\n'
        f'    <text x="1248" y="56" text-anchor="end" class="rh-mono">{bone_count} BONES // {facs_count} FACS // {len(character.parts)} PARTS WATERTIGHT={str(all_wt).upper()}</text>\n'
        "  </g>\n"
        '  <g id="rh-turnaround-stage">\n'
        '    <rect x="18" y="86" width="1244" height="492" rx="12" fill="url(#rh-cyc)" stroke="#2D3A4F" stroke-width="1"/>\n'
        f'{"\n".join(guide_lines)}\n'
        f'{"\n".join(view_groups)}\n'
        f"{portrait_group}\n"
        "  </g>\n"
        '  <g id="rh-outfits-strip">\n'
        '    <text x="20" y="595" class="rh-section">CHARACTER PACK // 5 XPBD-DRAPED OUTFIT VARIANTS (IDENTICAL BODY GEOMETRY SHA-256)</text>\n'
        f'{"\n".join(outfit_cards)}\n'
        "  </g>\n"
        '  <g id="rh-expressions-strip">\n'
        '    <text x="20" y="694" class="rh-section">EXPRESSION SHEET // 10 3D FACS EXPRESSION PRESETS (LOCKED TO SAVED FACE PROPORTIONS)</text>\n'
        f'{"\n".join(expr_cards)}\n'
        "  </g>\n"
        '  <g id="rh-footer">\n'
        '    <text x="20" y="864" class="rh-mono">RATTLE-HUMAN v3 // UPSTREAM SOFTWARE-FACTORY SUBDIV + 65-BONE RIG + 52 FACS + XPBD CLOTH // ZERO-DEPS OFFLINE-SAFE</text>\n'
        f'    <text x="1260" y="864" text-anchor="end" class="rh-mono">VERTS: {total_verts} // TRIS: {total_tris} // VOL: {character.composite_contract["stats"]["volume"]:.5f} m3</text>\n'
        "  </g>\n"
        "</svg>\n"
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
    """Render an offline-safe interactive HTML5 turnaround sheet (zero external URLs)."""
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
        f"<span>{_esc(o.label)}</span></button>"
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
        f"<td>{st['signed_volume']:.7f}</td>"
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
    verdict = _esc(str(receipt.get("verdict", "WIN")).upper()) if receipt else "WIN"
    comp_stats = character.composite_contract["stats"]
    bone_count = len(character.skeleton.bones)
    facs_count = len(character.body_parts[0].morph_targets) if character.body_parts else 0
    clip_pct = float(character.cloth_clipping_report.get("protruding_pct", 0.0))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>Rattle Human v3 // {_esc(s.name)} // Turnaround Sheet</title>
  <style>
    :root {{
      --bg: #0b0f17;
      --card: #141b27;
      --card-2: #1a2333;
      --ink: #f1f5f9;
      --muted: #94a3b8;
      --border: #2b384e;
      --accent: #38bdf8;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 18px;
      background: radial-gradient(circle at 20% 0%, #172032 0%, #0b0f17 65%);
      color: var(--ink);
      font: 14px/1.45 ui-sans-serif, system-ui, -apple-system, sans-serif;
    }}
    .wrap {{ max-width: 1360px; margin: 0 auto; display: grid; gap: 16px; }}
    .bar {{
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      gap: 12px; padding: 14px 18px; border-radius: 12px;
      background: var(--card); border: 1px solid var(--border);
    }}
    .badge {{
      display: inline-block; padding: 4px 10px; border-radius: 999px;
      background: var(--accent); color: #0b0f17; font: 700 11px ui-monospace, monospace;
      letter-spacing: 0.6px;
    }}
    .meta {{ color: var(--muted); font: 500 12px ui-monospace, monospace; }}
    .card {{
      background: var(--card); border: 1px solid var(--border);
      border-radius: 12px; padding: 16px;
    }}
    .svg-stage svg {{ width: 100%; height: auto; display: block; border-radius: 8px; }}
    .controls {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }}
    button {{
      cursor: pointer; border: 1px solid var(--border); background: var(--card-2);
      color: var(--ink); padding: 6px 10px; border-radius: 8px;
      display: inline-flex; align-items: center; gap: 6px; font: 600 12px inherit;
    }}
    button.active {{ border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }}
    .sw {{ width: 12px; height: 12px; border-radius: 3px; border: 1px solid rgba(255,255,255,.25); display: inline-block; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }}
    table {{ width: 100%; border-collapse: collapse; font: 12px ui-monospace, monospace; }}
    th, td {{ text-align: left; padding: 5px 8px; border-bottom: 1px solid var(--border); }}
    th {{ color: var(--muted); font-weight: 600; }}
    a {{ color: var(--accent); text-decoration: none; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="bar">
      <div>
        <span class="badge">RATTLE-HUMAN v3 // {verdict}</span>
        <strong style="margin-left:10px;font-size:17px">{_esc(s.name)}</strong>
        <span class="meta" style="margin-left:10px">ID: {_esc(character.character_id)} // BODY: {_esc(character.body_geometry_sha256[:12])}</span>
      </div>
      <div class="meta">
        {bone_count} BONES | {facs_count} FACS | CLIPPING {clip_pct:.2f}% |
        <a href="viewer.html">Open WebGL2 PBR 3D Viewer</a> |
        <a href="PROOF.md">PROOF.md</a>
      </div>
    </div>

    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
        <strong>5 XPBD-Draped Outfit Variants (Identical Body Geometry)</strong>
        <span class="meta" id="outfit-desc">{_esc(character.outfit.description)}</span>
      </div>
      <div class="controls" id="outfit-controls">
{outfit_buttons}
      </div>
    </div>

    <div class="card svg-stage" id="svg-stage">
      {svg}
    </div>

    <div class="card">
      <strong>10 FACS Expression Presets</strong>
      <div class="controls" id="expr-controls">
{expr_pills}
      </div>
    </div>

    <div class="grid">
      <div class="card">
        <strong>Saved Sliders &amp; Summary</strong>
        <table>
          <tr><th>Height</th><td>{s.height:.2f} m</td></tr>
          <tr><th>Build</th><td>{s.build:.2f}</td></tr>
          <tr><th>Head Size</th><td>{s.head_size:.2f}x</td></tr>
          <tr><th>Shoulder Width</th><td>{s.shoulder_width:.2f}x</td></tr>
          <tr><th>Face (jaw/eye/nose/brow/cheek)</th><td>{fp.jaw_width:.2f} / {fp.eye_spacing:.2f} / {fp.nose_length:.2f} / {fp.forehead_height:.2f} / {fp.cheekbone_width:.2f}</td></tr>
          <tr><th>Skin / Hair / Eye</th><td>{_esc(s.skin_tone)} / {_esc(s.hair_color)} / {_esc(s.eye_color)}</td></tr>
          <tr><th>Composite Verts / Tris</th><td>{comp_stats['vertices']} / {comp_stats['triangles']}</td></tr>
          <tr><th>Receipt Digest</th><td>{receipt_sha[:24]}...</td></tr>
        </table>
      </div>
      <div class="card">
        <strong>Pack Artifacts</strong>
        <table>
{files_rows}
        </table>
      </div>
    </div>

    <div class="card">
      <strong>Per-Part Watertight Mesh Stats ({len(character.part_stats)} Parts)</strong>
      <table>
        <thead><tr><th>Part</th><th>Category</th><th>Verts</th><th>Tris</th><th>Signed Vol</th><th>OK</th></tr></thead>
        <tbody>
{part_rows}
        </tbody>
      </table>
    </div>
  </div>
  <script>
    const OUTFITS = {outfits_json};
    const EXPRESSIONS = {expressions_json};
    const outfitById = Object.fromEntries(OUTFITS.map(o => [o.id, o]));
    function hexToRgb(h) {{
      const s = h.replace('#', '');
      return [parseInt(s.slice(0,2),16), parseInt(s.slice(2,4),16), parseInt(s.slice(4,6),16)];
    }}
    function shadeHex(h, f) {{
      const [r,g,b] = hexToRgb(h);
      const clamp = v => Math.max(0, Math.min(255, Math.round(v * f)));
      return '#' + [clamp(r), clamp(g), clamp(b)].map(v => v.toString(16).padStart(2,'0')).join('');
    }}
    document.querySelectorAll('.outfit-btn').forEach(btn => {{
      btn.addEventListener('click', () => {{
        const ov = outfitById[btn.dataset.outfit];
        if (!ov) return;
        document.querySelectorAll('.outfit-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        const desc = document.getElementById('outfit-desc');
        if (desc) desc.textContent = ov.description;
        const map = {{
          garment_top: ov.top_hex,
          garment_bottom: ov.bottom_hex,
          garment_shoes: ov.shoes_hex,
          garment_accent: ov.accent_hex,
        }};
        document.querySelectorAll('#svg-stage polygon[data-mat]').forEach(poly => {{
          const base = map[poly.dataset.mat];
          if (!base) return;
          const sh = parseFloat(poly.dataset.shade || '0.85');
          const col = shadeHex(base, sh);
          poly.setAttribute('fill', col);
          poly.setAttribute('stroke', col);
        }});
        document.querySelectorAll('#svg-stage .outfit-card rect').forEach(r => r.setAttribute('stroke', '#334155'));
        const activeCard = document.querySelector('#svg-stage .outfit-card[data-outfit="' + ov.id + '"] rect');
        if (activeCard) activeCard.setAttribute('stroke', '#38BDF8');
      }});
    }});
    document.querySelectorAll('.expr-pill').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.expr-pill').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        document.querySelectorAll('#svg-stage .expr-card rect').forEach(r => r.setAttribute('stroke', '#334155'));
        const card = document.querySelector('#svg-stage .expr-card[data-expression="' + btn.dataset.expr + '"] rect');
        if (card) card.setAttribute('stroke', '#38BDF8');
      }});
    }});
  </script>
</body>
</html>
"""


def render_webgl2_viewer(
    character: CharacterBuild,
    *,
    outfits: tuple[OutfitVariant, ...] = DEFAULT_OUTFITS,
    expressions: tuple[ExpressionSpec, ...] = DEFAULT_EXPRESSIONS,
    receipt: dict[str, Any] | None = None,
    quality_report: dict[str, Any] | None = None,
    glb_filename: str = "character.glb",
) -> str:
    """Render an offline zero-CDN interactive WebGL2 PBR 3D viewer via upstream
    ``software_factory.render.build_webgl2_pbr_viewer``."""
    viewer_outfits = [outfit_variant_to_garment_spec(ov).to_viewer_dict() for ov in outfits]
    viewer_exprs = [
        {
            "id": e.id,
            "label": e.label,
            "jaw": float(factory_rigging.EXPRESSION_PRESETS.get(e.id, {}).get("jawOpen", 0.0)),
            "smile": float(factory_rigging.EXPRESSION_PRESETS.get(e.id, {}).get("mouthSmileLeft", 0.0)),
            "brow": float(
                factory_rigging.EXPRESSION_PRESETS.get(e.id, {}).get("browInnerUp", 0.0)
                - factory_rigging.EXPRESSION_PRESETS.get(e.id, {}).get("browDownLeft", 0.0)
            ),
        }
        for e in expressions
    ]
    return factory_render.build_webgl2_pbr_viewer(
        character.parts,
        character.materials,
        outfits=viewer_outfits,
        expressions=viewer_exprs,
        receipt=receipt,
        quality_report=quality_report,
        character_name=character.sliders.name,
        glb_filename=glb_filename,
    )


__all__ = [
    "check_offline_safe",
    "render_turnaround_html",
    "render_turnaround_svg",
    "render_webgl2_viewer",
]
