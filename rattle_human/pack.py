"""v3 Photoreal Character Pack exporter & one-sentence pack bridge.

Produces a complete verified v3 Photoreal Human Pack on top of upstream
``software_factory`` lanes:
- ``sliders.json`` + ``dna.json`` (roundtrip-reloaded for deterministic identity)
- ``character.stl``, ``character.obj``, ``character.mtl``, ``character.glb``
  (rigged 65-bone + 52-FACS + UVs + MikkTSpace tangents + embedded PBR textures)
- ``outfits/<id>.glb``, ``outfits/<id>.obj``, ``outfits/<id>.mtl`` (5 XPBD outfits,
  100% identical ``body_geometry_sha256``)
- ``textures/*.png`` (baked skin/eye/hair/fabric PBR maps)
- ``renders/hero_portrait_85mm.png``, ``renders/turnaround_sheet.png``,
  ``renders/eye_skin_closeup.png``, ``renders/expressions_10x.png``,
  ``renders/outfits_5x.png`` (via upstream ``software_factory.render``)
- ``viewer.html`` (offline zero-CDN WebGL2 PBR interactive 3D viewer)
- ``turnaround.svg`` + ``turnaround.html`` (offline-safe 3D-projected turnaround)
- ``mesh_stats.json``, ``quality_report.json`` (upstream G1-G7 gates),
  ``PROOF.md``, and signed Receipt v2.0 ``receipt.json``.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import time
from pathlib import Path
from typing import Any

from .character import (
    DEFAULT_EXPRESSIONS,
    DEFAULT_OUTFITS,
    CharacterBuild,
    HumanSliders,
    OutfitVariant,
    build_character,
    character_fingerprint,
    load_sliders,
    save_sliders,
)
from .contract import (
    HUMAN_TRIANGLE_BUDGET,
    build_character_receipt,
    check_character_contract,
    verify_character_receipt,
)
from .factory_bridge import (
    export_glb,
    export_obj_with_mtl,
    export_stl,
    hex_to_srgb,
    human as factory_human,
    materials as factory_materials,
    orient_outward,
    render as factory_render,
    rigging as factory_rigging,
    subdiv as factory_subdiv,
    translate_mesh,
    visual_gates as factory_visual_gates,
)
from .turnaround import (
    check_offline_safe,
    render_turnaround_html,
    render_turnaround_svg,
    render_webgl2_viewer,
)


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _compute_portrait_rois(
    character: CharacterBuild,
    cam: Any,
    light_preset: str,
) -> tuple[dict[str, tuple[int, int, int, int]], tuple[int, int, int, int]]:
    """Project 3D cornea spheres and smooth key-lit forehead skin ROI into portrait pixels."""
    anc = character.anchors
    lm = character.landmarks_z

    cornea_l = anc.get("cornea_l", anc["eye_l"])
    cornea_r = anc.get("cornea_r", anc["eye_r"])
    cornea_rad = float(anc.get("cornea_radius", float(anc["eye_radius"]) * 0.72))

    def _pad_box(b: tuple[int, int, int, int], pad: int = 3) -> tuple[int, int, int, int]:
        return (
            max(0, b[0] - pad),
            max(0, b[1] - pad),
            min(cam.width, b[2] + pad),
            min(cam.height, b[3] + pad),
        )

    box_l = _pad_box(factory_render.project_sphere_bbox(cornea_l, cornea_rad * 1.15, cam), pad=3)
    box_r = _pad_box(factory_render.project_sphere_bbox(cornea_r, cornea_rad * 1.15, cam), pad=3)
    eye_boxes = {"left": box_l, "right": box_r}

    head_c = anc["head_center"]
    z_brow = float(lm["brow"])
    z_crown = float(lm["crown"])
    eye_x = abs(float(anc["eye_l"][0]))
    nose_y = float(anc["nose_tip"][1])

    if light_preset == "butterfly":
        x_lo, x_hi = -eye_x * 0.85, eye_x * 0.85
    else:
        x_lo, x_hi = -eye_x * 1.05, eye_x * 0.25

    z_roi_lo = z_brow + 0.14 * (z_crown - z_brow)
    z_roi_hi = z_brow + 0.42 * (z_crown - z_brow)
    y_forehead = float(head_c[1]) - abs(float(head_c[1]) - nose_y) * 0.72

    pts = [
        factory_render.project_point((x_lo, y_forehead, z_roi_lo), cam),
        factory_render.project_point((x_hi, y_forehead, z_roi_lo), cam),
        factory_render.project_point((x_lo, y_forehead, z_roi_hi), cam),
        factory_render.project_point((x_hi, y_forehead, z_roi_hi), cam),
    ]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    sx0 = max(0, int(math.floor(min(xs))))
    sx1 = min(cam.width, int(math.ceil(max(xs))))
    sy0 = max(0, int(math.floor(min(ys))))
    sy1 = min(cam.height, int(math.ceil(max(ys))))
    if sx1 - sx0 < 14:
        mid_x = (sx0 + sx1) // 2
        sx0, sx1 = max(0, mid_x - 8), min(cam.width, mid_x + 8)
    if sy1 - sy0 < 10:
        mid_y = (sy0 + sy1) // 2
        sy0, sy1 = max(0, mid_y - 6), min(cam.height, mid_y + 6)
    return eye_boxes, (sx0, sy0, sx1, sy1)


def _render_turnaround_png(
    character: CharacterBuild,
    lights: Any,
    out_path: Path,
    *,
    ortho_scale_mul: float = 1.0,
) -> bytearray:
    """Render 4 aligned orthographic turnaround views into ``out_path`` and return fg mask."""
    tile_w, tile_h = 136, 264
    cams = factory_render.make_turnaround_cameras(character.dna.height, width=tile_w, height_px=tile_h)
    if abs(ortho_scale_mul - 1.0) > 1e-4:
        cams = [
            factory_render.CameraSpec(
                name=c.name,
                projection=c.projection,
                position=c.position,
                target=c.target,
                up=c.up,
                ortho_height=c.ortho_height * ortho_scale_mul,
                width=c.width,
                height=c.height,
            )
            for c in cams
        ]
    tiles: list[tuple[int, int, bytes]] = []
    masks: list[bytearray] = []
    for cam in cams:
        rgba, mask, _ = factory_render.render_parts_to_rgba(
            character.parts,
            character.materials,
            cam,
            lights=lights,
            shadows=True,
            textures=character.textures,
        )
        tiles.append((tile_w, tile_h, rgba))
        masks.append(mask)

    pad = 4
    sw, sh, sheet_rgba = factory_render.compose_image_grid(tiles, cols=4, rows=1, pad=pad)
    sheet_mask = bytearray(sw * sh)
    for idx, m in enumerate(masks):
        ox = pad + idx * (tile_w + pad)
        oy = pad
        for ty in range(tile_h):
            dst = (oy + ty) * sw + ox
            src = ty * tile_w
            sheet_mask[dst : dst + tile_w] = m[src : src + tile_w]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(factory_materials.encode_png_rgba(sw, sh, sheet_rgba))
    return sheet_mask


def _render_expressions_png(
    character: CharacterBuild,
    lights: Any,
    out_path: Path,
) -> None:
    """Render 10 real 3D FACS-deformed portraits via ``rigging.apply_pose_dqs`` into a 5x2 grid."""
    expr_names = [e.id for e in DEFAULT_EXPRESSIONS]
    tile_w, tile_h = 112, 112
    anc = character.anchors
    cam = factory_render.make_portrait_camera(
        anc["head_center"],
        float(anc["head_radius"]),
        focal_mm=character.dna.camera_focal_mm,
        width=tile_w,
        height=tile_h,
        name="expr_tile",
    )
    portrait_names = {
        "body_skin",
        "eye_sclera_l", "eye_sclera_r",
        "eye_iris_l", "eye_iris_r",
        "eye_cornea_l", "eye_cornea_r",
        "eyebrow_l", "eyebrow_r",
        "eyelash_l", "eyelash_r",
        "teeth_upper", "teeth_lower",
        "hair_volume", "hair_lock_l", "hair_lock_r", "hair_ponytail",
        "facial_hair_beard", "facial_hair_mustache",
        "garment_collar", "garment_top",
    }
    portrait_parts = [p for p in character.parts if p.name in portrait_names]
    tiles: list[tuple[int, int, bytes]] = []
    for ename in expr_names:
        weights = dict(factory_rigging.EXPRESSION_PRESETS.get(ename, {}))
        pose = factory_rigging.PoseSpec(name=ename, facs_weights=weights)
        posed = factory_rigging.apply_pose_dqs(portrait_parts, character.skeleton, pose, ground_z=0.0)
        rgba, _, _ = factory_render.render_parts_to_rgba(
            posed,
            character.materials,
            cam,
            lights=lights,
            shadows=False,
            textures=character.textures,
        )
        tiles.append((tile_w, tile_h, rgba))

    cols = min(5, len(tiles))
    rows = (len(tiles) + cols - 1) // cols
    sw, sh, sheet_rgba = factory_render.compose_image_grid(tiles, cols=cols, rows=rows, pad=4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(factory_materials.encode_png_rgba(sw, sh, sheet_rgba))


def _render_outfits_png(
    outfit_builds: list[CharacterBuild],
    lights: Any,
    out_path: Path,
) -> None:
    """Render all 5 XPBD-draped outfits side-by-side into a 5x1 full-body strip."""
    tile_w, tile_h = 120, 200
    cam = factory_render.make_turnaround_cameras(
        outfit_builds[0].dna.height, width=tile_w, height_px=tile_h
    )[0]
    tiles: list[tuple[int, int, bytes]] = []
    for ob in outfit_builds:
        rgba, _, _ = factory_render.render_parts_to_rgba(
            ob.parts,
            ob.materials,
            cam,
            lights=lights,
            shadows=False,
            textures=ob.textures,
        )
        tiles.append((tile_w, tile_h, rgba))

    sw, sh, sheet_rgba = factory_render.compose_image_grid(tiles, cols=len(tiles), rows=1, pad=4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(factory_materials.encode_png_rgba(sw, sh, sheet_rgba))


def export_character_pack(
    sliders: HumanSliders,
    out_dir: Path,
    *,
    primary_outfit: str = "casual_indigo",
    outfits: tuple[OutfitVariant, ...] = DEFAULT_OUTFITS,
    subdiv_level: int = 1,
    texture_res: int = 128,
    signing_key: str = "",
) -> dict[str, Any]:
    """Export a complete v3 Photoreal Human Pack verified against upstream G1-G7 visual gates."""
    t_start = time.perf_counter()
    target = Path(out_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    outfits_dir = target / "outfits"
    textures_dir = target / "textures"
    renders_dir = target / "renders"
    outfits_dir.mkdir(parents=True, exist_ok=True)
    textures_dir.mkdir(parents=True, exist_ok=True)
    renders_dir.mkdir(parents=True, exist_ok=True)

    # 1. Persist sliders.json & dna.json and reload to prove round-trip identity
    sliders_path = save_sliders(sliders, target / "sliders.json")
    reloaded_sliders = load_sliders(sliders_path)

    primary = build_character(
        sliders,
        outfit=primary_outfit,
        subdiv_level=subdiv_level,
        texture_res=texture_res,
        bake_textures=True,
    )
    dna_path = factory_human.save_dna(primary.dna, target / "dna.json")
    reloaded_dna = factory_human.load_dna(dna_path)

    # Fast exact round-trip verification on reloaded sliders & dna.json -> identical character_id + body geometry SHA-256
    rt_cage, _ = factory_subdiv.build_seamless_human_cage(
        height=reloaded_dna.height,
        build=reloaded_dna.build,
        head_size=reloaded_dna.head_size,
        shoulder_width=reloaded_dna.shoulder_width,
        face_params={
            "jaw_width": reloaded_dna.jaw_width,
            "cheekbone_width": reloaded_dna.cheekbone_width,
            "nose_length": reloaded_dna.nose_length,
            "nose_width": reloaded_dna.nose_width,
            "chin_protrusion": reloaded_dna.chin_protrusion,
            "mouth_width": reloaded_dna.mouth_width,
            "lip_fullness": 0.5 * (reloaded_dna.lip_fullness_upper + reloaded_dna.lip_fullness_lower),
            "brow_ridge": reloaded_dna.brow_ridge,
            "eye_depth": reloaded_dna.eye_depth,
            "ear_size": reloaded_dna.ear_size,
        },
        age=reloaded_dna.age,
    )
    rt_poly = factory_subdiv.catmull_clark_subdivide(
        rt_cage, levels=max(0, int(subdiv_level)), return_poly=True
    )
    rt_mesh, _ = factory_subdiv.poly_to_mesh(rt_poly, split_uv_seams=False)
    rt_zmin = min(v[2] for v in rt_mesh.vertices)
    if abs(rt_zmin) > 1e-9:
        rt_mesh = translate_mesh(rt_mesh, 0.0, 0.0, -rt_zmin)
    rt_mesh = orient_outward(rt_mesh)
    rt_buf = bytearray()
    for vx, vy, vz in rt_mesh.vertices:
        rt_buf.extend(struct.pack("<3f", float(vx), float(vy), float(vz)))
    for a, b, c in rt_mesh.triangles:
        rt_buf.extend(struct.pack("<3I", int(a), int(b), int(c)))
    rt_body_sha = hashlib.sha256(bytes(rt_buf)).hexdigest()
    deterministic_identity = (
        primary.character_id == character_fingerprint(reloaded_sliders)
        and primary.body_geometry_sha256 == rt_body_sha
        and reloaded_dna.character_id == primary.dna.character_id
    )

    # 2. Save baked PBR textures
    texture_files: list[Path] = []
    for tname, tbytes in sorted(primary.textures.items()):
        tp = textures_dir / f"{tname}.png"
        tp.write_bytes(tbytes)
        texture_files.append(tp)

    # 3. Export primary 3D assets (STL, OBJ+MTL, rigged/FACS/textured GLB)
    stl_path = export_stl(primary.composite, target / "character.stl")
    obj_path, mtl_path = export_obj_with_mtl(primary.parts, primary.materials, target / "character.obj")
    glb_path = export_glb(
        primary.parts,
        primary.materials,
        target / "character.glb",
        skeleton=primary.skeleton,
        textures=primary.textures,
        extras={
            "character_id": primary.character_id,
            "character_name": primary.sliders.name,
            "geometry_sha256": primary.geometry_sha256,
            "body_geometry_sha256": primary.body_geometry_sha256,
            "outfit_id": primary.outfit.id,
            "sliders": primary.sliders.to_dict(),
        },
    )

    # 4. Build & export all 5 XPBD-draped outfit variants sharing immutable body geometry
    outfit_records: list[dict[str, Any]] = []
    outfit_builds: list[CharacterBuild] = []
    outfit_body_shas: dict[str, str] = {}
    hashed_paths: list[Path] = [
        sliders_path,
        dna_path,
        stl_path,
        obj_path,
        mtl_path,
        glb_path,
        *texture_files,
    ]
    export_hashes: dict[str, str] = {
        "sliders": _file_sha256(sliders_path),
        "dna": _file_sha256(dna_path),
        "stl": _file_sha256(stl_path),
        "obj": _file_sha256(obj_path),
        "mtl": _file_sha256(mtl_path),
        "glb": _file_sha256(glb_path),
    }

    for ov in outfits:
        if ov.id == primary.outfit.id:
            variant_build = primary
        else:
            variant_build = build_character(
                reloaded_sliders,
                outfit=ov,
                subdiv_level=subdiv_level,
                texture_res=texture_res,
                bake_textures=False,
                shared_body=primary,
            )
        outfit_builds.append(variant_build)
        outfit_body_shas[ov.id] = variant_build.body_geometry_sha256
        if variant_build.body_geometry_sha256 != primary.body_geometry_sha256:
            deterministic_identity = False

        v_glb = export_glb(
            variant_build.parts,
            variant_build.materials,
            outfits_dir / f"{ov.id}.glb",
            skeleton=variant_build.skeleton,
            textures=primary.textures if ov.id == primary.outfit.id else None,
            extras={
                "character_id": variant_build.character_id,
                "character_name": variant_build.sliders.name,
                "geometry_sha256": variant_build.geometry_sha256,
                "body_geometry_sha256": variant_build.body_geometry_sha256,
                "outfit_id": ov.id,
            },
        )
        v_obj, v_mtl = export_obj_with_mtl(
            variant_build.parts,
            variant_build.materials,
            outfits_dir / f"{ov.id}.obj",
        )
        hashed_paths.extend([v_glb, v_obj, v_mtl])
        export_hashes[f"outfit_{ov.id}_glb"] = _file_sha256(v_glb)
        export_hashes[f"outfit_{ov.id}_obj"] = _file_sha256(v_obj)
        export_hashes[f"outfit_{ov.id}_mtl"] = _file_sha256(v_mtl)
        outfit_records.append({
            "id": ov.id,
            "label": ov.label,
            "description": ov.description,
            "colors": {
                "top": ov.top_hex,
                "bottom": ov.bottom_hex,
                "shoes": ov.shoes_hex,
                "accent": ov.accent_hex,
            },
            "geometry_sha256": variant_build.geometry_sha256,
            "body_geometry_sha256": variant_build.body_geometry_sha256,
            "geometry_matches_primary": variant_build.body_geometry_sha256 == primary.body_geometry_sha256,
            "cloth_clipping_report": variant_build.cloth_clipping_report,
            "files": {
                "glb": str(v_glb.relative_to(target)),
                "obj": str(v_obj.relative_to(target)),
                "mtl": str(v_mtl.relative_to(target)),
            },
        })

    # 5. Render 5 studio PBR proof PNGs + evaluate G1-G7 visual gates (with deterministic auto-heal)
    anc = primary.anchors
    head_center = anc["head_center"]
    head_radius = float(anc["head_radius"])

    sr, sg, sb = hex_to_srgb(primary.dna.skin_hex)
    skin_luma_01 = 0.2126 * sr + 0.7152 * sg + 0.0722 * sb
    init_ev = -0.35 if skin_luma_01 > 0.72 else 0.0
    lights = factory_render.LightRig(preset=primary.dna.lighting_preset, hdri_exposure_ev=init_ev)

    portrait_cam = factory_render.make_portrait_camera(
        head_center,
        head_radius,
        focal_mm=primary.dna.camera_focal_mm,
        width=384,
        height=384,
        name="hero_portrait_85mm",
    )
    eye_cam = factory_render.make_eye_closeup_camera(
        anc["eye_l"],
        anc["eye_r"],
        float(anc["eye_radius"]),
        width=256,
        height=192,
        name="eye_skin_closeup",
    )

    hero_path = renders_dir / "hero_portrait_85mm.png"
    turnaround_png_path = renders_dir / "turnaround_sheet.png"
    eye_closeup_path = renders_dir / "eye_skin_closeup.png"
    expr_sheet_path = renders_dir / "expressions_10x.png"
    outfits_sheet_path = renders_dir / "outfits_5x.png"

    factory_render.render_parts_to_png(
        primary.parts,
        primary.materials,
        eye_cam,
        eye_closeup_path,
        lights=lights,
        shadows=True,
        textures=primary.textures,
    )
    _render_expressions_png(primary, lights, expr_sheet_path)
    _render_outfits_png(outfit_builds, lights, outfits_sheet_path)

    # Render offline-safe SVG turnaround, HTML sheet, and WebGL2 PBR viewer
    svg = render_turnaround_svg(primary, outfits=outfits, expressions=DEFAULT_EXPRESSIONS)
    svg_path = target / "turnaround.svg"
    svg_path.write_text(svg, encoding="utf-8")
    export_hashes["svg"] = _file_sha256(svg_path)
    hashed_paths.append(svg_path)

    char_contract = check_character_contract(primary)
    rel_files = {
        "sliders": "sliders.json",
        "dna": "dna.json",
        "stl": "character.stl",
        "obj": "character.obj",
        "mtl": "character.mtl",
        "glb": "character.glb",
        "viewer": "viewer.html",
        "svg": "turnaround.svg",
        "html": "turnaround.html",
        "mesh_stats": "mesh_stats.json",
        "quality_report": "quality_report.json",
        "proof": "PROOF.md",
        "receipt": "receipt.json",
    }

    html_doc = render_turnaround_html(
        primary,
        svg,
        receipt={"verdict": char_contract["verdict"], "payload_sha256": primary.body_geometry_sha256},
        outfits=outfits,
        expressions=DEFAULT_EXPRESSIONS,
        exported_files=rel_files,
    )
    html_path = target / "turnaround.html"
    html_path.write_text(html_doc, encoding="utf-8")
    export_hashes["html"] = _file_sha256(html_path)
    hashed_paths.append(html_path)

    viewer_html = render_webgl2_viewer(
        primary,
        outfits=outfits,
        expressions=DEFAULT_EXPRESSIONS,
        glb_filename="character.glb",
    )
    viewer_path = target / "viewer.html"
    viewer_path.write_text(viewer_html, encoding="utf-8")
    export_hashes["viewer"] = _file_sha256(viewer_path)
    hashed_paths.append(viewer_path)

    ortho_scale_mul = 1.0
    turnaround_mask = bytearray()
    quality_report: dict[str, Any] = {}
    for attempt in range(3):
        hero_rgba, hero_mask, _ = factory_render.render_parts_to_rgba(
            primary.parts,
            primary.materials,
            portrait_cam,
            lights=lights,
            shadows=True,
            textures=primary.textures,
        )
        hero_path.write_bytes(
            factory_materials.encode_png_rgba(portrait_cam.width, portrait_cam.height, hero_rgba)
        )
        if attempt == 0 or abs(ortho_scale_mul - 1.0) > 1e-4:
            turnaround_mask = _render_turnaround_png(
                primary, lights, turnaround_png_path, ortho_scale_mul=ortho_scale_mul
            )

        eye_boxes, skin_roi = _compute_portrait_rois(primary, portrait_cam, lights.preset)

        quality_report = factory_visual_gates.evaluate_human_pack_gates(
            parts=primary.parts,
            metadata=primary.metadata,
            skin_part=primary.body_parts[0],
            skeleton=primary.skeleton,
            garment_parts=primary.garment_parts,
            expression_count=len(DEFAULT_EXPRESSIONS),
            cloth_clipping_report=primary.cloth_clipping_report,
            primary_body_sha=primary.body_geometry_sha256,
            outfit_body_shas=outfit_body_shas,
            roundtrip_match=deterministic_identity,
            min_outfits=min(5, len(outfit_builds)),
            portrait_png=hero_path,
            turnaround_png=turnaround_png_path,
            eye_boxes=eye_boxes,
            skin_roi=skin_roi,
            target_skin_hex=primary.dna.skin_hex,
            portrait_fg_mask=hero_mask,
            turnaround_fg_mask=turnaround_mask,
            glb_path=glb_path,
            extra_proof_paths=[eye_closeup_path, expr_sheet_path, outfits_sheet_path],
            documents=[viewer_html, svg, html_doc],
            receipt=None,
            triangle_budget=HUMAN_TRIANGLE_BUDGET,
        )
        if quality_report["passed"] or attempt >= 2:
            break

        failed = {(p["gate"], p["check"]): p for p in quality_report["failure_packets"]}
        healed = False
        if ("G5_visual_proof", "framing_and_coverage") in failed:
            fm = failed[("G5_visual_proof", "framing_and_coverage")]["measured"] or {}
            p_cov = float(fm.get("portrait_fg_pct") or 50.0)
            top_cov = float(fm.get("top_row_fg_pct") or 0.0)
            t_cov = fm.get("turnaround_fg_pct")
            px, py, pz = portrait_cam.position
            tx, ty, tz = portrait_cam.target
            if top_cov >= 5.0 or p_cov > 78.0:
                portrait_cam = factory_render.CameraSpec(
                    name=portrait_cam.name,
                    projection="perspective",
                    position=(px, ty + (py - ty) * 1.14, pz + 0.015),
                    target=(tx, ty, tz + 0.010),
                    focal_mm=portrait_cam.focal_mm,
                    width=portrait_cam.width,
                    height=portrait_cam.height,
                )
                healed = True
            elif p_cov < 35.0:
                portrait_cam = factory_render.CameraSpec(
                    name=portrait_cam.name,
                    projection="perspective",
                    position=(px, ty + (py - ty) * 0.85, pz),
                    target=(tx, ty, tz),
                    focal_mm=portrait_cam.focal_mm,
                    width=portrait_cam.width,
                    height=portrait_cam.height,
                )
                healed = True
            if t_cov is not None and float(t_cov) < 20.0:
                ortho_scale_mul *= 0.88
                healed = True
            elif t_cov is not None and float(t_cov) > 65.0:
                ortho_scale_mul *= 1.15
                healed = True
        if ("G5_visual_proof", "exposure_dynamic_range") in failed:
            em = failed[("G5_visual_proof", "exposure_dynamic_range")]["measured"] or {}
            ev = lights.hdri_exposure_ev
            k_i, f_i, r_i = lights.key_intensity, lights.fill_intensity, lights.rim_intensity
            if float(em.get("clip_white_pct") or 0.0) >= 1.5:
                ev -= 0.25
                healed = True
            if float(em.get("clip_black_pct") or 0.0) >= 2.0:
                f_i *= 1.20
                ev += 0.18
                healed = True
            if float(em.get("std_luma") or 30.0) < 28.0:
                k_i *= 1.25
                r_i *= 1.22
                f_i *= 0.82
                healed = True
            lights = factory_render.LightRig(
                preset=lights.preset,
                hdri_exposure_ev=ev,
                key_intensity=k_i,
                fill_intensity=f_i,
                rim_intensity=r_i,
                shadow_softness=lights.shadow_softness,
            )
        if ("G5_visual_proof", "skin_chromaticity") in failed:
            cm = failed[("G5_visual_proof", "skin_chromaticity")]["measured"] or {}
            meas_lab = cm.get("measured_lab") or [50.0, 10.0, 10.0]
            targ_lab = factory_materials.srgb_to_lab(*hex_to_srgb(primary.dna.skin_hex))
            new_ev = lights.hdri_exposure_ev + (-0.45 if float(meas_lab[0]) > targ_lab[0] + 3.0 else 0.30)
            lights = factory_render.LightRig(
                preset=lights.preset,
                hdri_exposure_ev=new_ev,
                key_intensity=lights.key_intensity,
                fill_intensity=lights.fill_intensity,
                rim_intensity=lights.rim_intensity,
                shadow_softness=lights.shadow_softness,
            )
            healed = True
        if ("G5_visual_proof", "eye_catchlight_proof") in failed:
            lights = factory_render.LightRig(
                preset=lights.preset,
                hdri_exposure_ev=lights.hdri_exposure_ev,
                key_intensity=lights.key_intensity * 1.18,
                fill_intensity=lights.fill_intensity * 1.10,
                rim_intensity=lights.rim_intensity,
                shadow_softness=lights.shadow_softness,
            )
            for part in primary.parts:
                if part.category == "eye_cornea":
                    part.mesh = orient_outward(translate_mesh(part.mesh, 0.0, -0.0018, 0.0))
                    part.normals = factory_subdiv.compute_smooth_normals(part.mesh, crease_angle_deg=65.0)
            healed = True
        if not healed:
            break

    render_paths = {
        "hero_portrait_85mm": hero_path,
        "turnaround_sheet": turnaround_png_path,
        "eye_skin_closeup": eye_closeup_path,
        "expressions_10x": expr_sheet_path,
        "outfits_5x": outfits_sheet_path,
    }
    render_hashes = {k: _file_sha256(p) for k, p in render_paths.items()}
    for k, h in render_hashes.items():
        export_hashes[f"render_{k}"] = h
    hashed_paths.extend(render_paths.values())

    # 6. Write mesh_stats.json
    stats_doc = {
        "character_id": primary.character_id,
        "character_name": primary.sliders.name,
        "geometry_sha256": primary.geometry_sha256,
        "body_geometry_sha256": primary.body_geometry_sha256,
        "bone_count": len(primary.skeleton.bones),
        "facs_count": len(primary.body_parts[0].morph_targets) if primary.body_parts else 0,
        "cloth_clipping_report": primary.cloth_clipping_report,
        "landmarks_z": primary.landmarks_z,
        "joints": primary.joints,
        "composite": primary.composite_contract,
        "part_count": len(primary.part_stats),
        "parts": primary.part_stats,
        "outfits": outfit_records,
        "expressions": [e.to_dict() for e in DEFAULT_EXPRESSIONS],
    }
    stats_path = target / "mesh_stats.json"
    stats_path.write_text(json.dumps(stats_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    export_hashes["mesh_stats"] = _file_sha256(stats_path)
    hashed_paths.append(stats_path)

    file_hashes: dict[str, str] = {}
    for fp in hashed_paths:
        rel = fp.resolve().relative_to(target).as_posix()
        file_hashes[rel] = _file_sha256(fp)

    offline_safe, offline_violations = check_offline_safe(svg, html_doc, viewer_html)

    # 7. Build Receipt v2.0, render PROOF.md, write quality_report.json, and verify offline!
    receipt = build_character_receipt(
        character=primary,
        character_contract=char_contract,
        svg=svg,
        html_doc=html_doc,
        offline_safe=offline_safe,
        outfit_ids=[o.id for o in outfits],
        expression_ids=[e.id for e in DEFAULT_EXPRESSIONS],
        deterministic_identity=deterministic_identity,
        export_hashes=export_hashes,
        quality_report=quality_report,
        render_hashes=render_hashes,
        file_hashes=file_hashes,
        signing_key=signing_key,
    )
    receipt_path = target / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    pack_meta = {
        "pack_id": f"rattle-human-{primary.character_id}",
        "name": primary.sliders.name,
        "character_id": primary.character_id,
        "body_geometry_sha256": primary.body_geometry_sha256,
        "render_backend": "tier0-stdlib-pbr",
        "subdiv_level": int(subdiv_level),
        "texture_res": int(texture_res),
        "outfits_count": len(outfit_builds),
        "expressions_count": len(DEFAULT_EXPRESSIONS),
        "triangles": int(quality_report["summary"]["triangles"]),
    }
    render_rel_paths = {
        "Hero Portrait (85mm Studio)": "renders/hero_portrait_85mm.png",
        "4-View Orthographic Turnaround": "renders/turnaround_sheet.png",
        "Eye & Skin Macro Closeup": "renders/eye_skin_closeup.png",
        "10x 3D FACS Expressions": "renders/expressions_10x.png",
        "5x XPBD Draped Outfits": "renders/outfits_5x.png",
    }
    proof_md = factory_visual_gates.render_human_proof_md(
        pack_meta,
        quality_report,
        receipt,
        render_rel_paths=render_rel_paths,
    )
    proof_path = target / "PROOF.md"
    proof_path.write_text(proof_md, encoding="utf-8")

    offline_safe, offline_violations = check_offline_safe(svg, html_doc, viewer_html, proof_md)
    receipt_ok, receipt_errors = verify_character_receipt(
        receipt, signing_key=signing_key, pack_dir=target
    )

    quality_report_path = target / "quality_report.json"
    quality_report_path.write_text(
        json.dumps(quality_report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    total_s = round(time.perf_counter() - t_start, 4)
    verdict = (
        "win"
        if (
            receipt["verdict"] == "win"
            and quality_report["passed"]
            and offline_safe
            and receipt_ok
        )
        else "rejected"
    )

    files_map: dict[str, Any] = {k: str(target / v) for k, v in rel_files.items()}
    files_map["renders"] = {k: str(p) for k, p in render_paths.items()}
    files_map["textures"] = [str(p) for p in texture_files]

    return {
        "verdict": verdict,
        "character_id": primary.character_id,
        "geometry_sha256": primary.geometry_sha256,
        "body_geometry_sha256": primary.body_geometry_sha256,
        "deterministic_identity": deterministic_identity,
        "offline_safe": offline_safe,
        "offline_violations": offline_violations,
        "receipt_verified": receipt_ok,
        "receipt_errors": receipt_errors,
        "character_contract": char_contract,
        "quality_report": quality_report,
        "outfits": outfit_records,
        "expression_count": len(DEFAULT_EXPRESSIONS),
        "render_hashes": render_hashes,
        "elapsed_s": total_s,
        "out_dir": str(target),
        "files": files_map,
        "receipt": receipt,
    }


def export_sentence_pack(
    sentence: str,
    out_dir: Path,
    *,
    subdiv_level: int = 1,
    texture_res: int = 128,
    outfits: int = 5,
    expressions: int = 10,
    signing_key: str = "",
    auto_heal: bool = True,
) -> dict[str, Any]:
    """Generate a complete v3 Photoreal Human Pack from a single natural-language sentence
    via upstream ``software_factory.human.build_photoreal_human_pack``."""
    return factory_human.build_photoreal_human_pack(
        sentence,
        out_dir=Path(out_dir).resolve(),
        subdiv_level=subdiv_level,
        texture_res=texture_res,
        outfits=outfits,
        expressions=expressions,
        signing_key=signing_key,
        auto_heal=auto_heal,
    )


__all__ = [
    "export_character_pack",
    "export_sentence_pack",
]
