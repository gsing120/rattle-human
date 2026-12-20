"""Character Pack exporter: 3D exports (OBJ+MTL, STL, GLB), 5 outfits, 10 expressions, turnaround SVG/HTML, and receipt."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .character import (
    DEFAULT_EXPRESSIONS,
    DEFAULT_OUTFITS,
    CharacterBuild,
    HumanSliders,
    OutfitVariant,
    build_character,
    load_sliders,
    save_sliders,
)
from .contract import (
    build_character_receipt,
    check_character_contract,
    verify_character_receipt,
)
from .factory_bridge import export_stl
from .mesh_ext import export_glb, export_obj_with_mtl
from .turnaround import (
    check_offline_safe,
    render_turnaround_html,
    render_turnaround_svg,
)


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export_character_pack(
    sliders: HumanSliders,
    out_dir: Path,
    *,
    primary_outfit: str = "casual_indigo",
    outfits: tuple[OutfitVariant, ...] = DEFAULT_OUTFITS,
    signing_key: str = "",
) -> dict[str, Any]:
    """Export a complete verified character pack from saved slider values.

    Produces:
    - ``sliders.json``: persisted character slider values
    - ``character.stl``: binary STL exported via factory ``software_factory.mesh.export_stl``
    - ``character.obj`` + ``character.mtl``: multi-part OBJ with smooth normals and materials
    - ``character.glb``: binary glTF 2.0 multi-part colored 3D model
    - ``outfits/<id>.glb``, ``outfits/<id>.obj``, ``outfits/<id>.mtl`` for all 5 outfit color variants
    - ``turnaround.svg``: 3D-projected Front / Three-Quarter / Side turnaround + 5 outfits + 10 expressions
    - ``turnaround.html``: offline-safe interactive HTML5 sheet viewer
    - ``mesh_stats.json``: per-part + composite watertight mesh statistics & joint hierarchy
    - ``receipt.json``: offline-verifiable SHA-256 receipt
    """
    target = Path(out_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    outfits_dir = target / "outfits"
    outfits_dir.mkdir(parents=True, exist_ok=True)

    # Persist sliders and immediately reload to prove round-trip identity ("same person every time")
    sliders_path = save_sliders(sliders, target / "sliders.json")
    reloaded_sliders = load_sliders(sliders_path)

    primary = build_character(sliders, outfit=primary_outfit)
    reloaded = build_character(reloaded_sliders, outfit=primary_outfit)
    deterministic_identity = (
        primary.character_id == reloaded.character_id
        and primary.geometry_sha256 == reloaded.geometry_sha256
    )

    # Export primary 3D assets (STL via factory lane, OBJ+MTL & GLB via local mesh_ext)
    stl_path = export_stl(primary.composite, target / "character.stl")
    obj_path, mtl_path = export_obj_with_mtl(primary.parts, primary.materials, target / "character.obj")
    glb_path = export_glb(
        primary.parts,
        primary.materials,
        target / "character.glb",
        extras={
            "character_id": primary.character_id,
            "character_name": primary.sliders.name,
            "geometry_sha256": primary.geometry_sha256,
            "outfit_id": primary.outfit.id,
            "sliders": primary.sliders.to_dict(),
        },
    )

    # Export all 5 outfit color variants and verify geometry SHA-256 never drifts
    outfit_records: list[dict[str, Any]] = []
    export_hashes: dict[str, str] = {
        "sliders": _file_sha256(sliders_path),
        "stl": _file_sha256(stl_path),
        "obj": _file_sha256(obj_path),
        "mtl": _file_sha256(mtl_path),
        "glb": _file_sha256(glb_path),
    }

    for ov in outfits:
        variant_build = build_character(reloaded_sliders, outfit=ov)
        if variant_build.geometry_sha256 != primary.geometry_sha256:
            deterministic_identity = False
        v_glb = export_glb(
            variant_build.parts,
            variant_build.materials,
            outfits_dir / f"{ov.id}.glb",
            extras={
                "character_id": variant_build.character_id,
                "character_name": variant_build.sliders.name,
                "geometry_sha256": variant_build.geometry_sha256,
                "outfit_id": ov.id,
            },
        )
        v_obj, v_mtl = export_obj_with_mtl(
            variant_build.parts,
            variant_build.materials,
            outfits_dir / f"{ov.id}.obj",
        )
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
            "geometry_matches_primary": variant_build.geometry_sha256 == primary.geometry_sha256,
            "files": {
                "glb": str(v_glb.relative_to(target)),
                "obj": str(v_obj.relative_to(target)),
                "mtl": str(v_mtl.relative_to(target)),
            },
        })

    # Render turnaround SVG (Front / Three-Quarter / Side + 5 outfits + 10 expressions)
    svg = render_turnaround_svg(primary, outfits=outfits, expressions=DEFAULT_EXPRESSIONS)
    svg_path = target / "turnaround.svg"
    svg_path.write_text(svg, encoding="utf-8")
    export_hashes["svg"] = _file_sha256(svg_path)

    # Check character contract & write preliminary HTML -> check offline safety -> build final receipt -> finalize HTML
    char_contract = check_character_contract(primary)
    rel_files = {
        "sliders": "sliders.json",
        "stl": "character.stl",
        "obj": "character.obj",
        "mtl": "character.mtl",
        "glb": "character.glb",
        "svg": "turnaround.svg",
        "html": "turnaround.html",
        "mesh_stats": "mesh_stats.json",
        "receipt": "receipt.json",
    }

    prelim_html = render_turnaround_html(
        primary,
        svg,
        receipt=None,
        outfits=outfits,
        expressions=DEFAULT_EXPRESSIONS,
        exported_files=rel_files,
    )
    offline_safe, offline_violations = check_offline_safe(svg, prelim_html)

    # Write final HTML first with placeholder receipt, or compute receipt on final HTML deterministically:
    # We keep receipt independent of its own hash by computing receipt with final HTML hash after embedding
    # deterministic summary (no circular self-hash): embed character_id + geometry_sha256 + verdict in HTML!
    html_doc = render_turnaround_html(
        primary,
        svg,
        receipt={"verdict": char_contract["verdict"], "payload_sha256": primary.geometry_sha256},
        outfits=outfits,
        expressions=DEFAULT_EXPRESSIONS,
        exported_files=rel_files,
    )
    offline_safe, offline_violations = check_offline_safe(svg, html_doc)
    html_path = target / "turnaround.html"
    html_path.write_text(html_doc, encoding="utf-8")
    export_hashes["html"] = _file_sha256(html_path)

    # Write per-part mesh stats + joints JSON
    stats_doc = {
        "character_id": primary.character_id,
        "character_name": primary.sliders.name,
        "geometry_sha256": primary.geometry_sha256,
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
        signing_key=signing_key,
    )
    receipt_ok, receipt_errors = verify_character_receipt(receipt, signing_key=signing_key)
    receipt_path = target / "receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    return {
        "verdict": receipt["verdict"],
        "character_id": primary.character_id,
        "geometry_sha256": primary.geometry_sha256,
        "deterministic_identity": deterministic_identity,
        "offline_safe": offline_safe,
        "offline_violations": offline_violations,
        "receipt_verified": receipt_ok,
        "receipt_errors": receipt_errors,
        "character_contract": char_contract,
        "outfits": outfit_records,
        "expression_count": len(DEFAULT_EXPRESSIONS),
        "out_dir": str(target),
        "files": {k: str(target / v) for k, v in rel_files.items()},
        "receipt": receipt,
    }
