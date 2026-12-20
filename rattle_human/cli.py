"""CLI for rattle-human (v3): demo, create, pack, save-sliders, verify, probe-factory, scaffold."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from .character import (
    DEFAULT_OUTFITS,
    FaceProportions,
    HumanSliders,
    build_character,
    load_sliders,
    save_sliders,
)
from .contract import scaffold_rattle_human, verify_character_receipt
from .factory_bridge import (
    export_glb,
    export_obj_with_mtl,
    export_stl,
    probe_factory_lanes,
)
from .pack import export_character_pack, export_sentence_pack
from .turnaround import render_turnaround_svg


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sliders_from_args(args: argparse.Namespace) -> HumanSliders:
    if getattr(args, "sliders", None):
        return load_sliders(Path(args.sliders))
    fp = FaceProportions(
        jaw_width=args.jaw_width,
        eye_spacing=args.eye_spacing,
        nose_length=args.nose_length,
        forehead_height=args.forehead_height,
        cheekbone_width=args.cheekbone_width,
    )
    return HumanSliders(
        name=args.name,
        height=args.height,
        build=args.build,
        head_size=args.head_size,
        shoulder_width=args.shoulder_width,
        face_proportions=fp,
        skin_tone=args.skin_tone,
        hair_color=args.hair_color,
        eye_color=args.eye_color,
    )


def _add_slider_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--sliders", type=str, default="", help="Path to a saved sliders JSON file")
    parser.add_argument("--name", type=str, default="Elena Vance", help="Character name")
    parser.add_argument("--height", type=float, default=1.74, help="Height in meters [1.40, 2.15]")
    parser.add_argument("--build", type=float, default=0.45, help="Body build [0.0 slender .. 1.0 broad]")
    parser.add_argument("--head-size", type=float, default=1.00, help="Relative head scale [0.80, 1.25]")
    parser.add_argument("--shoulder-width", type=float, default=1.00, help="Relative shoulder width [0.75, 1.35]")
    parser.add_argument("--jaw-width", type=float, default=0.96, help="Face jaw width [0.75, 1.25]")
    parser.add_argument("--eye-spacing", type=float, default=1.00, help="Face eye spacing [0.80, 1.20]")
    parser.add_argument("--nose-length", type=float, default=1.00, help="Face nose length [0.75, 1.30]")
    parser.add_argument("--forehead-height", type=float, default=1.00, help="Face forehead height [0.80, 1.25]")
    parser.add_argument("--cheekbone-width", type=float, default=1.02, help="Face cheekbone width [0.80, 1.25]")
    parser.add_argument("--skin-tone", type=str, default="#D8A482", help="Skin hex color (#RRGGBB)")
    parser.add_argument("--hair-color", type=str, default="#2B211B", help="Hair hex color (#RRGGBB)")
    parser.add_argument("--eye-color", type=str, default="#3A5F4B", help="Eye hex color (#RRGGBB)")


def run_demo(
    out_dir: Path,
    *,
    subdiv_level: int = 1,
    texture_res: int = 128,
) -> dict[str, Any]:
    """Run the full end-to-end v3 Photoreal Human Pack demo and reload determinism check."""
    factory_probe = probe_factory_lanes()
    sliders = HumanSliders(
        name="Elena Vance",
        height=1.74,
        build=0.45,
        head_size=1.00,
        shoulder_width=1.02,
        face_proportions=FaceProportions(
            jaw_width=0.96,
            eye_spacing=1.00,
            nose_length=1.02,
            forehead_height=1.00,
            cheekbone_width=1.03,
        ),
        skin_tone="#D8A482",
        hair_color="#2B211B",
        eye_color="#3A5F4B",
    )
    pack = export_character_pack(
        sliders,
        out_dir,
        subdiv_level=subdiv_level,
        texture_res=texture_res,
    )

    # Fast reload determinism verification: reload sliders.json -> rebuild 3D assets & SVG
    # without duplicating the full 5-sheet PBR rasterization pass.
    reloaded_sliders = load_sliders(Path(pack["files"]["sliders"]))
    rebuilt = build_character(
        reloaded_sliders,
        outfit="casual_indigo",
        subdiv_level=subdiv_level,
        texture_res=texture_res,
        bake_textures=True,
    )
    with tempfile.TemporaryDirectory(prefix="rattle_human_det_") as tmp:
        td = Path(tmp)
        stl2 = export_stl(rebuilt.composite, td / "character.stl")
        obj2, _ = export_obj_with_mtl(rebuilt.parts, rebuilt.materials, td / "character.obj")
        glb2 = export_glb(
            rebuilt.parts,
            rebuilt.materials,
            td / "character.glb",
            skeleton=rebuilt.skeleton,
            textures=rebuilt.textures,
            extras={
                "character_id": rebuilt.character_id,
                "character_name": rebuilt.sliders.name,
                "geometry_sha256": rebuilt.geometry_sha256,
                "body_geometry_sha256": rebuilt.body_geometry_sha256,
                "outfit_id": rebuilt.outfit.id,
                "sliders": rebuilt.sliders.to_dict(),
            },
        )
        svg2 = render_turnaround_svg(rebuilt)

        exp = pack["receipt"]["export_hashes"]
        stl_identical = exp["stl"] == _sha256_file(stl2)
        obj_identical = exp["obj"] == _sha256_file(obj2)
        glb_identical = exp["glb"] == _sha256_file(glb2)
        svg_identical = exp["svg"] == hashlib.sha256(svg2.encode("utf-8")).hexdigest()
        geom_identical = rebuilt.body_geometry_sha256 == pack["body_geometry_sha256"]

    all_det = geom_identical and stl_identical and obj_identical and glb_identical and svg_identical
    verdict = "win" if (pack["verdict"] == "win" and pack["receipt_verified"] and all_det) else "rejected"

    return {
        "verdict": verdict,
        "character_id": pack["character_id"],
        "geometry_sha256": pack["geometry_sha256"],
        "body_geometry_sha256": pack["body_geometry_sha256"],
        "same_person_byte_identical": {
            "body_geometry": geom_identical,
            "stl": stl_identical,
            "obj": obj_identical,
            "glb": glb_identical,
            "svg": svg_identical,
        },
        "parts_total": pack["character_contract"]["parts_total"],
        "parts_watertight": pack["character_contract"]["parts_watertight"],
        "parts_outward": pack["character_contract"]["parts_outward"],
        "bone_count": pack["character_contract"]["bone_count"],
        "facs_count": pack["character_contract"]["facs_count"],
        "cloth_clipping_report": pack["character_contract"]["cloth_clipping_report"],
        "composite_stats": pack["character_contract"]["composite_stats"],
        "quality_summary": pack["quality_report"]["summary"],
        "outfits_exported": len(pack["outfits"]),
        "expressions_on_sheet": pack["expression_count"],
        "offline_safe": pack["offline_safe"],
        "receipt_verified": pack["receipt_verified"],
        "elapsed_s": pack["elapsed_s"],
        "out_dir": pack["out_dir"],
        "files": pack["files"],
        "factory_probe_summary": {
            "inverted_winding_primitives": factory_probe["inverted_winding_primitives"],
            "composite_volume_bug": factory_probe["composite_volume_bug"],
            "inward_rejection_enforced": factory_probe["inward_rejection_enforced"],
            "upstream_capabilities": factory_probe["upstream_capabilities"],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="rattle-human",
        description="v3 Photoreal 3D human character pack built on upgraded software-factory lanes.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_demo = sub.add_parser("demo", help="Run full end-to-end v3 Photoreal Human Pack demo")
    p_demo.add_argument("--out", type=str, default="demo_out", help="Output directory for demo artifacts")
    p_demo.add_argument("--subdiv-level", type=int, default=1, help="Catmull-Clark subdivision level")
    p_demo.add_argument("--texture-res", type=int, default=128, help="Procedural PBR texture resolution")
    p_demo.add_argument("--json", action="store_true", help="Emit full JSON summary")

    p_create = sub.add_parser("create", help="Create a complete v3 Photoreal Human Pack from one sentence")
    p_create.add_argument("sentence", type=str, help="Natural-language human character description")
    p_create.add_argument("--out", type=str, required=True, help="Output directory")
    p_create.add_argument("--subdiv-level", type=int, default=1, help="Catmull-Clark subdivision level")
    p_create.add_argument("--texture-res", type=int, default=128, help="Procedural PBR texture resolution")
    p_create.add_argument("--signing-key", type=str, default="", help="Optional HMAC-SHA256 signing key")
    p_create.add_argument("--json", action="store_true", help="Emit full JSON summary")

    p_pack = sub.add_parser("pack", help="Build and export a v3 5-outfit + 10-expression character pack")
    _add_slider_flags(p_pack)
    p_pack.add_argument("--outfit", type=str, default=DEFAULT_OUTFITS[0].id, choices=[o.id for o in DEFAULT_OUTFITS])
    p_pack.add_argument("--subdiv-level", type=int, default=1, help="Catmull-Clark subdivision level")
    p_pack.add_argument("--texture-res", type=int, default=128, help="Procedural PBR texture resolution")
    p_pack.add_argument("--out", type=str, default="character_pack", help="Output directory")
    p_pack.add_argument("--signing-key", type=str, default="", help="Optional HMAC-SHA256 signing key")
    p_pack.add_argument("--json", action="store_true", help="Emit full JSON summary")

    p_save = sub.add_parser("save-sliders", help="Validate and save a slider profile JSON")
    _add_slider_flags(p_save)
    p_save.add_argument("--out", type=str, required=True, help="Destination sliders JSON path")

    p_verify = sub.add_parser("verify", help="Verify a saved receipt.json (and pack files) offline")
    p_verify.add_argument("receipt", type=str, help="Path to receipt.json")
    p_verify.add_argument("--signing-key", type=str, default="", help="Optional HMAC-SHA256 signing key")
    p_verify.add_argument("--no-file-check", action="store_true", help="Skip on-disk file hash verification")

    p_probe = sub.add_parser("probe-factory", help="Probe upgraded software-factory lanes & capabilities")
    p_probe.add_argument("--json", action="store_true", help="Emit full JSON report")

    p_scaf = sub.add_parser("scaffold", help="Write contracts/rattle-human.md and rattle-human/src/lib.rt")
    p_scaf.add_argument("--repo", type=str, default=".", help="Repository root")

    args = parser.parse_args(argv)

    if args.cmd == "demo":
        res = run_demo(
            Path(args.out),
            subdiv_level=args.subdiv_level,
            texture_res=args.texture_res,
        )
        if args.json:
            print(json.dumps(res, indent=2, sort_keys=True))
        else:
            cs = res["composite_stats"]
            qs = res["quality_summary"]
            print(f"rattle-human v3 demo: {res['verdict'].upper()} ({res['elapsed_s']:.2f}s)")
            print(f"  character_id    : {res['character_id']}")
            print(f"  body_sha256     : {res['body_geometry_sha256']}")
            print(f"  parts           : {res['parts_watertight']}/{res['parts_total']} watertight, {res['parts_outward']}/{res['parts_total']} outward")
            print(f"  rig & facs      : {res['bone_count']} bones, {res['facs_count']} FACS blendshapes, cloth clipping={res['cloth_clipping_report'].get('protruding_pct', 0.0):.2f}%")
            print(f"  composite mesh  : {cs['vertices']} verts, {cs['triangles']} tris, vol={cs['volume']} m3, watertight={cs['watertight']}")
            print(f"  visual gates    : {qs['passed_checks']}/{qs['total_checks']} G1-G7 checks passed")
            print(f"  character pack  : {res['outfits_exported']} XPBD outfits + {res['expressions_on_sheet']} FACS expressions + 5 PBR renders + WebGL2 viewer")
            print(f"  same-person cmp : {res['same_person_byte_identical']}")
            print(f"  offline-safe    : {res['offline_safe']} | receipt_verified={res['receipt_verified']}")
            print(f"  factory probe   : inverted={res['factory_probe_summary']['inverted_winding_primitives']}, vol_lost={res['factory_probe_summary']['composite_volume_bug']['volume_lost']}, inward_rejected={res['factory_probe_summary']['inward_rejection_enforced']}")
            print(f"  output dir      : {res['out_dir']}")
        return 0 if res["verdict"] == "win" else 1

    if args.cmd == "create":
        res = export_sentence_pack(
            args.sentence,
            Path(args.out),
            subdiv_level=args.subdiv_level,
            texture_res=args.texture_res,
            signing_key=args.signing_key,
        )
        if args.json:
            print(json.dumps(res, indent=2, sort_keys=True))
        else:
            qs = res["quality_report"]["summary"]
            print(
                f"rattle-human create: {res['verdict'].upper()} ({res['character_id']}) "
                f"[{qs['passed_checks']}/{qs['total_checks']} G1-G7] -> {res['out_dir']}"
            )
        return 0 if res["verdict"] == "win" else 1

    if args.cmd == "pack":
        sliders = _sliders_from_args(args)
        res = export_character_pack(
            sliders,
            Path(args.out),
            primary_outfit=args.outfit,
            subdiv_level=args.subdiv_level,
            texture_res=args.texture_res,
            signing_key=args.signing_key,
        )
        if args.json:
            print(json.dumps(res, indent=2, sort_keys=True))
        else:
            print(f"rattle-human pack: {res['verdict'].upper()} ({res['character_id']}) -> {res['out_dir']}")
        return 0 if res["verdict"] == "win" else 1

    if args.cmd == "save-sliders":
        sliders = _sliders_from_args(args)
        path = save_sliders(sliders, Path(args.out))
        print(f"Saved sliders to {path}")
        return 0

    if args.cmd == "verify":
        receipt_path = Path(args.receipt).resolve()
        data = json.loads(receipt_path.read_text(encoding="utf-8"))
        pack_dir = None if args.no_file_check else receipt_path.parent
        ok, errs = verify_character_receipt(data, signing_key=args.signing_key, pack_dir=pack_dir)
        print(json.dumps({"verified": ok, "errors": errs}, indent=2))
        return 0 if ok else 1

    if args.cmd == "probe-factory":
        report = probe_factory_lanes()
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0

    if args.cmd == "scaffold":
        written = scaffold_rattle_human(Path(args.repo))
        print(json.dumps({"written": [str(p) for p in written]}, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
