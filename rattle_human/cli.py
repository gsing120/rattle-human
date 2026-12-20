"""CLI for rattle-human: demo, build, pack, verify, scaffold, and probe-factory."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .character import (
    DEFAULT_OUTFITS,
    FaceProportions,
    HumanSliders,
    load_sliders,
    save_sliders,
)
from .contract import scaffold_rattle_human, verify_character_receipt
from .factory_bridge import probe_factory_lanes
from .pack import export_character_pack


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


def run_demo(out_dir: Path) -> dict[str, Any]:
    """Run the full end-to-end rattle-human CLI demo."""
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
    pack = export_character_pack(sliders, out_dir)

    # Re-export from the saved sliders.json into a second verification pass to confirm byte-identical STL & GLB
    reloaded = load_sliders(Path(pack["files"]["sliders"]))
    verify_dir = out_dir / "_consistency_check"
    pack2 = export_character_pack(reloaded, verify_dir)
    stl_identical = pack["receipt"]["export_hashes"]["stl"] == pack2["receipt"]["export_hashes"]["stl"]
    glb_identical = pack["receipt"]["export_hashes"]["glb"] == pack2["receipt"]["export_hashes"]["glb"]
    obj_identical = pack["receipt"]["export_hashes"]["obj"] == pack2["receipt"]["export_hashes"]["obj"]
    svg_identical = pack["receipt"]["export_hashes"]["svg"] == pack2["receipt"]["export_hashes"]["svg"]

    # Clean temporary second verification folder so demo output stays tidy
    import shutil
    shutil.rmtree(verify_dir, ignore_errors=True)

    return {
        "verdict": "win" if (pack["verdict"] == "win" and pack["receipt_verified"] and stl_identical and glb_identical and obj_identical and svg_identical) else "rejected",
        "character_id": pack["character_id"],
        "geometry_sha256": pack["geometry_sha256"],
        "same_person_byte_identical": {
            "stl": stl_identical,
            "obj": obj_identical,
            "glb": glb_identical,
            "svg": svg_identical,
        },
        "parts_total": pack["character_contract"]["parts_total"],
        "parts_watertight": pack["character_contract"]["parts_watertight"],
        "parts_outward": pack["character_contract"]["parts_outward"],
        "composite_stats": pack["character_contract"]["composite_stats"],
        "outfits_exported": len(pack["outfits"]),
        "expressions_on_sheet": pack["expression_count"],
        "offline_safe": pack["offline_safe"],
        "receipt_verified": pack["receipt_verified"],
        "out_dir": pack["out_dir"],
        "files": pack["files"],
        "factory_probe_summary": {
            "inverted_winding_primitives": factory_probe["inverted_winding_primitives"],
            "composite_volume_bug": factory_probe["composite_volume_bug"],
            "scene_routed_skill": factory_probe["scene_probe"]["routed_skill"],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="rattle-human",
        description="Parametric 3D human character consistency app on Rattle Mesh & Scene lanes.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_demo = sub.add_parser("demo", help="Run full end-to-end character pack demo and consistency verification")
    p_demo.add_argument("--out", type=str, default="demo_out", help="Output directory for demo artifacts")
    p_demo.add_argument("--json", action="store_true", help="Emit full JSON summary")

    p_pack = sub.add_parser("pack", help="Build and export a 5-outfit + 10-expression character pack")
    _add_slider_flags(p_pack)
    p_pack.add_argument("--outfit", type=str, default=DEFAULT_OUTFITS[0].id, choices=[o.id for o in DEFAULT_OUTFITS])
    p_pack.add_argument("--out", type=str, default="character_pack", help="Output directory")
    p_pack.add_argument("--signing-key", type=str, default="", help="Optional HMAC-SHA256 signing key")
    p_pack.add_argument("--json", action="store_true", help="Emit full JSON summary")

    p_save = sub.add_parser("save-sliders", help="Validate and save a slider profile JSON")
    _add_slider_flags(p_save)
    p_save.add_argument("--out", type=str, required=True, help="Destination sliders JSON path")

    p_verify = sub.add_parser("verify", help="Verify a saved receipt.json offline")
    p_verify.add_argument("receipt", type=str, help="Path to receipt.json")
    p_verify.add_argument("--signing-key", type=str, default="", help="Optional HMAC-SHA256 signing key")

    p_probe = sub.add_parser("probe-factory", help="Probe software-factory Mesh & Scene lanes as-is")
    p_probe.add_argument("--json", action="store_true", help="Emit full JSON report")

    p_scaf = sub.add_parser("scaffold", help="Write contracts/rattle-human.md and rattle-human/src/lib.rt")
    p_scaf.add_argument("--repo", type=str, default=".", help="Repository root")

    args = parser.parse_args(argv)

    if args.cmd == "demo":
        res = run_demo(Path(args.out))
        if args.json:
            print(json.dumps(res, indent=2, sort_keys=True))
        else:
            cs = res["composite_stats"]
            print(f"rattle-human demo: {res['verdict'].upper()}")
            print(f"  character_id    : {res['character_id']}")
            print(f"  geometry_sha256 : {res['geometry_sha256']}")
            print(f"  parts           : {res['parts_watertight']}/{res['parts_total']} watertight, {res['parts_outward']}/{res['parts_total']} outward")
            print(f"  composite mesh  : {cs['vertices']} verts, {cs['triangles']} tris, vol={cs['volume']} m3, bbox={cs['bbox']}, watertight={cs['watertight']}")
            print(f"  character pack  : {res['outfits_exported']} outfit variants + {res['expressions_on_sheet']} expression labels")
            print(f"  same-person cmp : {res['same_person_byte_identical']}")
            print(f"  offline-safe    : {res['offline_safe']} | receipt_verified={res['receipt_verified']}")
            print(f"  factory gaps    : inverted={res['factory_probe_summary']['inverted_winding_primitives']}, scene_route={res['factory_probe_summary']['scene_routed_skill']!r}")
            print(f"  output dir      : {res['out_dir']}")
        return 0 if res["verdict"] == "win" else 1

    if args.cmd == "pack":
        sliders = _sliders_from_args(args)
        res = export_character_pack(sliders, Path(args.out), primary_outfit=args.outfit, signing_key=args.signing_key)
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
        data = json.loads(Path(args.receipt).read_text(encoding="utf-8"))
        ok, errs = verify_character_receipt(data, signing_key=args.signing_key)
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
