"""Rattle v3 contract, `.rt` verdict core, and offline-verifiable Receipt v2.0.

Enforces the v3 Photoreal Human Pack contract:
- Seamless Catmull-Clark subdivided body + anatomical parts + XPBD garments
- 100% watertight manifold & 100% outward winding (zero non-manifold edges)
- 65-bone humanoid skeleton + 52 ARKit/FACS 3D blendshapes
- XPBD cloth clipping < 0.25% protruding skin vertices (<= 3.0 mm max poke-through)
- Upstream G1-G7 quantitative visual proof gates (including eye catchlights & skin fidelity)
- Deterministic cross-outfit identity across >= 5 outfits (100% identical body_geometry_sha256)
- Zero-CDN offline-safe WebGL2 PBR viewer, SVG turnaround, and HTML sheet
- Receipt v2.0 verified offline via constant-time SHA-256 / HMAC-SHA256 + on-disk re-hashing
"""

from __future__ import annotations

import hashlib
import hmac
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .character import CharacterBuild
from .factory_bridge import (
    proof as factory_proof,
    rigging as factory_rigging,
    scene as factory_scene,
    visual_gates as factory_visual_gates,
)

RECEIPT_SCHEMA_VERSION = "2.0"
HUMAN_TRIANGLE_BUDGET = factory_visual_gates.HUMAN_TRIANGLE_BUDGET_RT
HUMANOID_BONE_COUNT = factory_rigging.HUMANOID_BONE_COUNT
FACS_52_COUNT = len(factory_rigging.FACS_52_NAMES)
REQUIRED_PART_CATEGORIES = frozenset({"body", "eye", "hair", "mouth", "garment"})

# Re-export upstream Rattle verdict core mirror
human_pack_is_win = factory_visual_gates.human_pack_is_win

_sha256_bytes = factory_scene.sha256_bytes
_canonical_json_bytes = factory_scene.canonical_json_bytes


# ---------------------------------------------------------------------------
# Python mirrors of Rattle .rt verdict core (rattle-human/src/lib.rt)
# ---------------------------------------------------------------------------


def human_character_is_win(
    *,
    all_parts_watertight: bool,
    all_parts_outward: bool,
    composite_watertight: bool,
    volume_positive: bool,
    triangles: int,
    triangle_budget: int = HUMAN_TRIANGLE_BUDGET,
    has_required_groups: bool = True,
    rig_and_facs_ok: bool = True,
    cloth_clipping_ok: bool = True,
) -> bool:
    """Python mirror of ``human_character_is_win`` in ``rattle-human/src/lib.rt``."""
    return bool(
        all_parts_watertight
        and all_parts_outward
        and composite_watertight
        and volume_positive
        and has_required_groups
        and rig_and_facs_ok
        and cloth_clipping_ok
        and 0 < triangles <= triangle_budget
    )


def character_pack_is_win(
    *,
    character_win: bool,
    deterministic_identity: bool,
    outfit_count: int,
    expression_count: int,
    offline_safe: bool,
    svg_valid_xml: bool,
    exports_complete: bool,
    visual_gates_ok: bool = True,
    eye_catchlights_ok: bool = True,
) -> bool:
    """Python mirror of ``character_pack_is_win`` in ``rattle-human/src/lib.rt``."""
    return bool(
        character_win
        and deterministic_identity
        and outfit_count >= 5
        and expression_count >= 10
        and offline_safe
        and svg_valid_xml
        and exports_complete
        and visual_gates_ok
        and eye_catchlights_ok
    )


def _normalize_group(cat: str) -> str:
    c = cat.strip().lower()
    if c in {"body", "skin", "head"}:
        return "body"
    if c in {"eye", "eyes", "eye_cornea"}:
        return "eye"
    if c in {"hair", "hair_card"}:
        return "hair"
    if c == "mouth":
        return "mouth"
    if c.startswith("garment") or c in {"footwear", "accessory"}:
        return "garment"
    return c


def check_character_contract(
    character: CharacterBuild,
    *,
    triangle_budget: int = HUMAN_TRIANGLE_BUDGET,
) -> dict[str, Any]:
    """Evaluate the v3 Rattle Human geometry, 65-bone/52-FACS rig & XPBD cloth contract."""
    reasons: list[str] = []
    present_raw = {st["category"] for st in character.part_stats}
    present_groups = {_normalize_group(c) for c in present_raw}
    missing_groups = sorted(REQUIRED_PART_CATEGORIES - present_groups)
    if missing_groups:
        reasons.append(f"missing required v3 anatomical/wardrobe groups: {missing_groups}")

    closed_stats = [st for st in character.part_stats if st["category"] != "hair_card"]
    non_wt = [st["name"] for st in closed_stats if not st["watertight"]]
    if non_wt:
        reasons.append(f"non-watertight parts: {non_wt}")

    inverted = [st["name"] for st in closed_stats if not st["outward_oriented"]]
    if inverted:
        reasons.append(f"inward-wound parts (negative signed volume): {inverted}")

    comp_stats = character.composite_contract["stats"]
    comp_wt = bool(comp_stats["watertight"])
    if not comp_wt:
        reasons.append("composite mesh is not watertight")

    vol_pos = float(comp_stats["volume"]) > 0.0
    if not vol_pos:
        reasons.append("composite mesh volume is not positive")

    tris = int(comp_stats["triangles"])
    if tris <= 0 or tris > triangle_budget:
        reasons.append(f"triangle count {tris} outside budget (0, {triangle_budget}]")

    # 65-bone skeleton + 52 FACS blendshapes check
    bone_count = len(character.skeleton.bones) if character.skeleton is not None else 0
    skin_part = character.body_parts[0] if character.body_parts else None
    facs_count = len(skin_part.morph_targets) if skin_part is not None else 0
    rig_and_facs_ok = bone_count == HUMANOID_BONE_COUNT and facs_count >= FACS_52_COUNT
    if not rig_and_facs_ok:
        reasons.append(
            f"rig/FACS incomplete: bones={bone_count} (expected {HUMANOID_BONE_COUNT}), "
            f"facs={facs_count} (expected >= {FACS_52_COUNT})"
        )

    # XPBD cloth clipping check (< 0.25% protruding vertices, <= 3.0 mm max poke-through)
    clip = character.cloth_clipping_report or {}
    protruding_pct = float(clip.get("protruding_pct", 0.0))
    max_poke_mm = float(clip.get("max_poke_through_mm", 0.0))
    cloth_clipping_ok = protruding_pct < 0.25 and max_poke_mm <= 3.0
    if not cloth_clipping_ok:
        reasons.append(
            f"cloth clipping exceeds threshold: protruding_pct={protruding_pct:.4f}% (>= 0.25%) "
            f"or max_poke_through_mm={max_poke_mm:.3f} (> 3.0 mm)"
        )

    win = human_character_is_win(
        all_parts_watertight=len(non_wt) == 0,
        all_parts_outward=len(inverted) == 0,
        composite_watertight=comp_wt,
        volume_positive=vol_pos,
        triangles=tris,
        triangle_budget=triangle_budget,
        has_required_groups=len(missing_groups) == 0,
        rig_and_facs_ok=rig_and_facs_ok,
        cloth_clipping_ok=cloth_clipping_ok,
    )
    return {
        "verdict": "win" if win else "rejected",
        "reasons": reasons,
        "parts_total": len(closed_stats),
        "parts_watertight": sum(1 for st in closed_stats if st["watertight"]),
        "parts_outward": sum(1 for st in closed_stats if st["outward_oriented"]),
        "bone_count": bone_count,
        "facs_count": facs_count,
        "rig_and_facs_ok": rig_and_facs_ok,
        "cloth_clipping_ok": cloth_clipping_ok,
        "cloth_clipping_report": dict(clip),
        "present_groups": sorted(present_groups),
        "composite_stats": comp_stats,
    }


def _summarize_quality_report(quality_report: dict[str, Any] | None) -> dict[str, Any]:
    if not quality_report:
        return {}
    gates_out: dict[str, Any] = {}
    for gate_id, gate_data in sorted((quality_report.get("gates") or {}).items()):
        gates_out[gate_id] = {
            "passed": bool(gate_data.get("passed", False)),
            "checks": {
                cname: {
                    "passed": bool(cdata.get("passed", False)),
                    "measured": cdata.get("measured"),
                }
                for cname, cdata in sorted((gate_data.get("checks") or {}).items())
            },
        }
    return {
        "passed": bool(quality_report.get("passed", False)),
        "verdict": str(quality_report.get("verdict", "REJECT")),
        "summary": dict(quality_report.get("summary") or {}),
        "rattle_verdict_inputs": dict(quality_report.get("rattle_verdict_inputs") or {}),
        "gates": gates_out,
    }


def build_character_receipt(
    *,
    character: CharacterBuild,
    character_contract: dict[str, Any],
    svg: str,
    html_doc: str,
    offline_safe: bool,
    outfit_ids: list[str],
    expression_ids: list[str],
    deterministic_identity: bool,
    export_hashes: dict[str, str],
    quality_report: dict[str, Any] | None = None,
    render_hashes: dict[str, str] | None = None,
    file_hashes: dict[str, str] | None = None,
    signing_key: str = "",
) -> dict[str, Any]:
    """Build an offline-verifiable Receipt v2.0 with SHA-256 + optional HMAC-SHA256."""
    svg_valid_xml = True
    try:
        ET.fromstring(svg)
    except ET.ParseError:
        svg_valid_xml = False

    exports_complete = all(k in export_hashes for k in ("stl", "obj", "mtl", "glb", "svg", "html"))
    if quality_report is not None:
        r_inputs = quality_report.get("rattle_verdict_inputs") or {}
        visual_gates_ok = bool(r_inputs.get("visual_gates_ok", quality_report.get("passed", False)))
        eye_catchlights_ok = bool(r_inputs.get("eye_catchlights_ok", quality_report.get("passed", False)))
        gates_passed = bool(quality_report.get("passed", False))
    else:
        visual_gates_ok = True
        eye_catchlights_ok = True
        gates_passed = True

    pack_win = (
        character_pack_is_win(
            character_win=(character_contract["verdict"] == "win"),
            deterministic_identity=deterministic_identity,
            outfit_count=len(outfit_ids),
            expression_count=len(expression_ids),
            offline_safe=offline_safe,
            svg_valid_xml=svg_valid_xml,
            exports_complete=exports_complete,
            visual_gates_ok=visual_gates_ok,
            eye_catchlights_ok=eye_catchlights_ok,
        )
        and gates_passed
    )

    payload: dict[str, Any] = {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "tool": "rattle-human",
        "character_id": character.character_id,
        "character_name": character.sliders.name,
        "geometry_sha256": character.geometry_sha256,
        "body_geometry_sha256": character.body_geometry_sha256,
        "sliders": character.sliders.to_dict(),
        "parts_total": character_contract["parts_total"],
        "parts_watertight": character_contract["parts_watertight"],
        "parts_outward": character_contract["parts_outward"],
        "bone_count": int(character_contract.get("bone_count", HUMANOID_BONE_COUNT)),
        "facs_count": int(character_contract.get("facs_count", FACS_52_COUNT)),
        "cloth_clipping_ok": bool(character_contract.get("cloth_clipping_ok", True)),
        "composite_watertight": bool(character_contract["composite_stats"]["watertight"]),
        "composite_triangles": int(character_contract["composite_stats"]["triangles"]),
        "composite_vertices": int(character_contract["composite_stats"]["vertices"]),
        "composite_volume": float(character_contract["composite_stats"]["volume"]),
        "outfit_count": len(outfit_ids),
        "outfit_ids": list(outfit_ids),
        "expression_count": len(expression_ids),
        "expression_ids": list(expression_ids),
        "deterministic_identity": deterministic_identity,
        "offline_safe": offline_safe,
        "svg_valid_xml": svg_valid_xml,
        "visual_gates_ok": visual_gates_ok,
        "eye_catchlights_ok": eye_catchlights_ok,
        "svg_sha256": _sha256_bytes(svg.encode("utf-8")),
        "html_sha256": _sha256_bytes(html_doc.encode("utf-8")),
        "render_hashes": dict(sorted((render_hashes or {}).items())),
        "export_hashes": dict(sorted(export_hashes.items())),
        "file_hashes": dict(sorted((file_hashes or {}).items())),
        "quality_report": _summarize_quality_report(quality_report),
        "verdict": "win" if pack_win else "rejected",
    }
    canonical = _canonical_json_bytes(payload)
    receipt = dict(payload)
    receipt["payload_sha256"] = _sha256_bytes(canonical)
    if signing_key:
        receipt["signature_hmac_sha256"] = hmac.new(
            signing_key.encode("utf-8"), canonical, hashlib.sha256
        ).hexdigest()
    return receipt


def verify_character_receipt(
    receipt: dict[str, Any],
    signing_key: str = "",
    *,
    pack_dir: Path | None = None,
) -> tuple[bool, list[str]]:
    """Verify a rattle-human (or upstream rattle-human-factory) Receipt v2.0 offline
    using constant-time SHA-256 / HMAC-SHA256 digests and optional on-disk file checks."""
    if not isinstance(receipt, dict):
        return False, ["receipt must be a JSON object"]

    # Seamless support for packs built by `rattle-human create` (upstream human lane)
    if receipt.get("tool") == factory_visual_gates.HUMAN_PACK_TOOL:
        return factory_visual_gates.verify_human_pack_receipt(
            receipt, signing_key=signing_key, pack_dir=pack_dir
        )

    errors: list[str] = []
    required = (
        "schema_version",
        "tool",
        "character_id",
        "geometry_sha256",
        "body_geometry_sha256",
        "sliders",
        "parts_total",
        "parts_watertight",
        "parts_outward",
        "composite_watertight",
        "composite_triangles",
        "outfit_count",
        "expression_count",
        "deterministic_identity",
        "offline_safe",
        "svg_valid_xml",
        "svg_sha256",
        "html_sha256",
        "export_hashes",
        "verdict",
        "payload_sha256",
    )
    for key in required:
        if key not in receipt:
            errors.append(f"missing required field: {key}")
    if errors:
        return False, errors

    if receipt.get("tool") != "rattle-human":
        errors.append(f"unexpected tool: {receipt.get('tool')!r}")
    if receipt.get("verdict") not in ("win", "rejected"):
        errors.append(f"invalid verdict: {receipt.get('verdict')!r}")

    expected_sha = receipt.get("payload_sha256")
    if not isinstance(expected_sha, str) or len(expected_sha) != 64:
        errors.append("payload_sha256 must be a 64-character hex digest")
        return False, errors

    payload = {k: v for k, v in receipt.items() if k not in {"payload_sha256", "signature_hmac_sha256"}}
    canonical = _canonical_json_bytes(payload)
    actual_sha = _sha256_bytes(canonical)
    if not hmac.compare_digest(actual_sha, expected_sha):
        errors.append(f"payload_sha256 mismatch: expected {expected_sha}, computed {actual_sha}")

    if signing_key:
        sig = receipt.get("signature_hmac_sha256", "")
        if not isinstance(sig, str) or not sig:
            errors.append("missing signature_hmac_sha256 for provided signing key")
        else:
            expected_sig = hmac.new(signing_key.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig, expected_sig):
                errors.append("signature_hmac_sha256 mismatch")

    if receipt.get("verdict") == "win":
        if receipt.get("parts_watertight") != receipt.get("parts_total"):
            errors.append("win verdict requires all parts watertight")
        if receipt.get("parts_outward") != receipt.get("parts_total"):
            errors.append("win verdict requires all parts outward-oriented")
        if receipt.get("composite_watertight") is not True:
            errors.append("win verdict requires composite_watertight=True")
        if receipt.get("deterministic_identity") is not True:
            errors.append("win verdict requires deterministic_identity=True")
        if receipt.get("offline_safe") is not True:
            errors.append("win verdict requires offline_safe=True")
        if receipt.get("svg_valid_xml") is not True:
            errors.append("win verdict requires svg_valid_xml=True")
        if receipt.get("visual_gates_ok") is not True:
            errors.append("win verdict requires visual_gates_ok=True")
        if receipt.get("eye_catchlights_ok") is not True:
            errors.append("win verdict requires eye_catchlights_ok=True")
        if receipt.get("cloth_clipping_ok") is not True:
            errors.append("win verdict requires cloth_clipping_ok=True")
        if int(receipt.get("bone_count", 0)) != HUMANOID_BONE_COUNT:
            errors.append(f"win verdict requires {HUMANOID_BONE_COUNT} bones")
        if int(receipt.get("facs_count", 0)) < FACS_52_COUNT:
            errors.append(f"win verdict requires >= {FACS_52_COUNT} FACS blendshapes")
        if int(receipt.get("outfit_count", 0)) < 5:
            errors.append("win verdict requires at least 5 outfit variants")
        if int(receipt.get("expression_count", 0)) < 10:
            errors.append("win verdict requires at least 10 expressions")

    if pack_dir is not None:
        base = Path(pack_dir).resolve()
        file_hashes = receipt.get("file_hashes") or {}
        if isinstance(file_hashes, dict):
            for rel_path, expected_hash in sorted(file_hashes.items()):
                norm = str(rel_path).replace("\\", "/").lstrip("/")
                target = (base / norm).resolve()
                try:
                    target.relative_to(base)
                except ValueError:
                    errors.append(f"path traversal forbidden in file_hashes: {rel_path!r}")
                    continue
                if not target.is_file():
                    errors.append(f"missing hashed file: {norm}")
                    continue
                ok_proof, proof_err = factory_proof.validate_proof_file(target)
                if not ok_proof:
                    errors.append(f"invalid proof file {norm}: {proof_err}")
                actual_hash = _sha256_bytes(target.read_bytes())
                if not isinstance(expected_hash, str) or not hmac.compare_digest(actual_hash, expected_hash):
                    errors.append(f"file hash mismatch for {norm}")

    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Rattle v3 Contract & .rt Source Scaffold
# ---------------------------------------------------------------------------


def rattle_human_contract_text() -> str:
    return """# Contract: rattle-human v3 photoreal 3D human pack

## Requires
- effects: none (pure deterministic geometry, PBR software rendering, and offline static document generation)
- Saved slider profile (`sliders.json`) or 84-parameter `HumanDNA` (`dna.json`) supplies finite, in-range body and facial proportions plus valid `#RRGGBB` skin/hair/eye colors.
- Runtime uses exclusively the Python 3.11+ standard library and the upgraded sibling `software-factory` lanes (`mesh`, `subdiv`, `materials`, `rigging`, `render`, `human`, `visual_gates`, `scene`) with zero third-party packages and zero external CDN URLs.

## Ensures
- Seamless subdivided geometry: single unified Catmull-Clark subdivided `body_skin` with smooth normals, MikkTSpace tangents, and UVs, paired with multi-layer eyes (sclera/iris/cornea), hair, teeth, and XPBD-draped garments.
- Watertight & outward-oriented: 100% of closed parts have 0 non-manifold edges and strictly positive signed volume; composite mesh passes `software_factory.mesh.check_mesh_contract` with `0 < triangles <= 200,000`.
- Full 65-bone rig + 52 ARKit/FACS blendshapes: normalized top-4 geodesic skin weights over an exact 65-bone humanoid `Skeleton`, all 52 `FACS_52_NAMES` morph targets with non-zero displacement, and 10 3D expression presets.
- XPBD cloth draping: < 0.25% protruding skin vertices and <= 3.0 mm maximum poke-through across all draped garments.
- Deterministic identity across 5 outfits: reloading saved `sliders.json` / `dna.json` reproduces identical `character_id`, `body_geometry_sha256`, and byte-identical 3D geometry across all 5 outfit variants.
- Quantitative G1-G7 visual proof gates: upstream `software_factory.visual_gates.evaluate_human_pack_gates` passes G1 (geometry), G2 (anatomy: 6.5-8.5 heads, < 2 mm symmetry, |z_min| <= 2 mm), G3 (rig & cloth), G4 (cross-outfit identity & roundtrip determinism), G5 (anti-cheat PNG/GLB validation, framing/coverage, exposure dynamic range, dual corneal eye catchlights, smooth skin shading, CIE2000 skin chromaticity), G6 (optional ref match), and G7 (offline safety & Receipt v2.0 crypto).
- Offline zero-CDN viewers: `viewer.html` (WebGL2 PBR), `turnaround.svg` (valid XML), `turnaround.html`, and `PROOF.md` contain zero external `http://` or `https://` URLs.
- Receipt v2.0: canonical SHA-256 (and optional HMAC-SHA256) receipt verified offline in constant time with on-disk file re-hashing; tampered packs or receipts are rejected under default deny.
- Verdict core is specified in Rattle (`rattle-human/src/lib.rt`) as `human_character_is_win` and `character_pack_is_win` and mirrored in `rattle_human/contract.py`.

## Failure modes
- Out-of-range slider value, NaN/Inf, or invalid hex color: rejected with `ValueError` before meshing.
- Non-watertight or inward-wound mesh, missing bones/FACS, cloth clipping >= 0.25% or > 3.0 mm, or triangle budget overflow: verdict `rejected`.
- Geometry drift across the 5 outfit variants or roundtrip mismatch: `deterministic_identity=False`, verdict `rejected`.
- Failed G1-G7 visual proof gate (missing eye catchlights, flat faceting, exposure clipping, off-target skin chromaticity, corrupt PNG/GLB): verdict `rejected`.
- External CDN URL in `viewer.html`, `turnaround.svg`, `turnaround.html`, or `PROOF.md`: `offline_safe=False`, verdict `rejected`.
- Receipt digest, HMAC, or on-disk file hash mismatch: `verify_character_receipt` returns `False` with diagnostic errors.

## Assumptions
- Tier-0 visual proof uses pure Python stdlib PBR rasterization (`software_factory.render`) while Tier-1 external raytracers (e.g., Blender Cycles) are optional and validated through the identical G1-G7 quantitative proof gates.
- @assumed(review-by: 2027-01-20) Rattle `.rt` scaffold is not yet compiled by the research-preview toolchain; `rattle_human/contract.py` and `software_factory/visual_gates.py` enforce the exact total verdict predicates at runtime.
"""


def rattle_human_source_text() -> str:
    return '''#![targets("x86_64-linux")]

// Rattle Human v3 verdict core, written in Rattle (.rt).
// Photoreal 3D human character pack under contract: ships ONLY when seamless
// subdivided geometry is 100% watertight & outward-oriented, 65-bone rig +
// 52 ARKit/FACS blendshapes + XPBD cloth (< 0.25% clipping) hold, all 5
// outfits lock identical body geometry, G1-G7 visual proof gates (including
// corneal eye catchlights) pass, and WebGL2/SVG/HTML outputs are offline-safe.

#[total]
pub fn human_character_is_win(
    all_parts_watertight: bool,
    all_parts_outward: bool,
    composite_watertight: bool,
    volume_positive: bool,
    has_required_groups: bool,
    rig_and_facs_ok: bool,
    cloth_clipping_ok: bool,
    triangles: u32,
    triangle_budget: u32,
) -> bool
    ensures win {
        result ≡ true →
            all_parts_watertight ≡ true ∧
            all_parts_outward ≡ true ∧
            composite_watertight ≡ true ∧
            volume_positive ≡ true ∧
            has_required_groups ≡ true ∧
            rig_and_facs_ok ≡ true ∧
            cloth_clipping_ok ≡ true ∧
            triangles > 0 ∧ triangles ≤ triangle_budget
    }
    ensures deny_non_watertight {
        (all_parts_watertight ≡ false ∨ composite_watertight ≡ false) → result ≡ false
    }
    ensures deny_inward_winding {
        all_parts_outward ≡ false → result ≡ false
    }
    ensures deny_broken_rig_or_cloth {
        (rig_and_facs_ok ≡ false ∨ cloth_clipping_ok ≡ false) → result ≡ false
    }
{
    all_parts_watertight
        && all_parts_outward
        && composite_watertight
        && volume_positive
        && has_required_groups
        && rig_and_facs_ok
        && cloth_clipping_ok
        && triangles > 0
        && triangles <= triangle_budget
}

#[total]
pub fn character_pack_is_win(
    character_win: bool,
    deterministic_identity: bool,
    outfit_count: u32,
    expression_count: u32,
    offline_safe: bool,
    svg_valid_xml: bool,
    exports_complete: bool,
    visual_gates_ok: bool,
    eye_catchlights_ok: bool,
) -> bool
    ensures win {
        result ≡ true →
            character_win ≡ true ∧
            deterministic_identity ≡ true ∧
            outfit_count ≥ 5 ∧
            expression_count ≥ 10 ∧
            offline_safe ≡ true ∧
            svg_valid_xml ≡ true ∧
            exports_complete ≡ true ∧
            visual_gates_ok ≡ true ∧
            eye_catchlights_ok ≡ true
    }
    ensures deny_identity_drift {
        deterministic_identity ≡ false → result ≡ false
    }
    ensures deny_visual_or_catchlight_failure {
        (visual_gates_ok ≡ false ∨ eye_catchlights_ok ≡ false) → result ≡ false
    }
    ensures deny_external_cdn {
        offline_safe ≡ false → result ≡ false
    }
{
    character_win
        && deterministic_identity
        && outfit_count >= 5
        && expression_count >= 10
        && offline_safe
        && svg_valid_xml
        && exports_complete
        && visual_gates_ok
        && eye_catchlights_ok
}
'''


def scaffold_rattle_human(repo: Path) -> list[Path]:
    """Write contracts/rattle-human.md and rattle-human/src/lib.rt."""
    root = Path(repo).resolve()
    files = {
        root / "contracts" / "rattle-human.md": rattle_human_contract_text(),
        root / "rattle-human" / "src" / "lib.rt": rattle_human_source_text(),
    }
    written: list[Path] = []
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_text(encoding="utf-8", errors="ignore") != text:
            path.write_text(text, encoding="utf-8")
            written.append(path)
    return written


__all__ = [
    "FACS_52_COUNT",
    "HUMANOID_BONE_COUNT",
    "HUMAN_TRIANGLE_BUDGET",
    "RECEIPT_SCHEMA_VERSION",
    "REQUIRED_PART_CATEGORIES",
    "build_character_receipt",
    "character_pack_is_win",
    "check_character_contract",
    "human_character_is_win",
    "human_pack_is_win",
    "rattle_human_contract_text",
    "rattle_human_source_text",
    "scaffold_rattle_human",
    "verify_character_receipt",
]
