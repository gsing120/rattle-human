"""Rattle contract, .rt verdict core, and offline-verifiable character receipts.

Mirrors the software-factory Rattle contract pattern (``contracts/rattle-human.md``
and ``rattle-human/src/lib.rt``) with constant-time SHA-256 / HMAC-SHA256
verification.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .character import CharacterBuild

RECEIPT_SCHEMA_VERSION = "1.0"
HUMAN_TRIANGLE_BUDGET = 200_000
REQUIRED_PART_CATEGORIES = frozenset({"head", "torso", "arms", "legs", "joints"})


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


# ---------------------------------------------------------------------------
# Python mirror of Rattle .rt verdict core (rattle-human/src/lib.rt)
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
) -> bool:
    """Python mirror of ``human_character_is_win`` in ``rattle-human/src/lib.rt``."""
    return bool(
        all_parts_watertight
        and all_parts_outward
        and composite_watertight
        and volume_positive
        and has_required_groups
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
    )


def check_character_contract(
    character: CharacterBuild,
    *,
    triangle_budget: int = HUMAN_TRIANGLE_BUDGET,
) -> dict[str, Any]:
    """Evaluate the Rattle Human mesh & anatomy contract on a built character."""
    reasons: list[str] = []
    present_groups = {st["category"] for st in character.part_stats}
    missing_groups = sorted(REQUIRED_PART_CATEGORIES - present_groups)
    if missing_groups:
        reasons.append(f"missing required anatomical groups: {missing_groups}")

    non_wt = [st["name"] for st in character.part_stats if not st["watertight"]]
    if non_wt:
        reasons.append(f"non-watertight parts: {non_wt}")

    inverted = [st["name"] for st in character.part_stats if not st["outward_oriented"]]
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

    win = human_character_is_win(
        all_parts_watertight=len(non_wt) == 0,
        all_parts_outward=len(inverted) == 0,
        composite_watertight=comp_wt,
        volume_positive=vol_pos,
        triangles=tris,
        triangle_budget=triangle_budget,
        has_required_groups=len(missing_groups) == 0,
    )
    return {
        "verdict": "win" if win else "rejected",
        "reasons": reasons,
        "parts_total": len(character.part_stats),
        "parts_watertight": sum(1 for st in character.part_stats if st["watertight"]),
        "parts_outward": sum(1 for st in character.part_stats if st["outward_oriented"]),
        "present_groups": sorted(present_groups),
        "composite_stats": comp_stats,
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
    signing_key: str = "",
) -> dict[str, Any]:
    """Build an offline-verifiable SHA-256 (and optional HMAC-SHA256) character receipt."""
    svg_valid_xml = True
    try:
        ET.fromstring(svg)
    except ET.ParseError:
        svg_valid_xml = False

    exports_complete = all(k in export_hashes for k in ("stl", "obj", "mtl", "glb", "svg", "html"))
    pack_win = character_pack_is_win(
        character_win=(character_contract["verdict"] == "win"),
        deterministic_identity=deterministic_identity,
        outfit_count=len(outfit_ids),
        expression_count=len(expression_ids),
        offline_safe=offline_safe,
        svg_valid_xml=svg_valid_xml,
        exports_complete=exports_complete,
    )
    payload: dict[str, Any] = {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "tool": "rattle-human",
        "character_id": character.character_id,
        "character_name": character.sliders.name,
        "geometry_sha256": character.geometry_sha256,
        "sliders": character.sliders.to_dict(),
        "parts_total": character_contract["parts_total"],
        "parts_watertight": character_contract["parts_watertight"],
        "parts_outward": character_contract["parts_outward"],
        "composite_watertight": bool(character_contract["composite_stats"]["watertight"]),
        "composite_triangles": int(character_contract["composite_stats"]["triangles"]),
        "composite_vertices": int(character_contract["composite_stats"]["vertices"]),
        "composite_volume": float(character_contract["composite_stats"]["volume"]),
        "outfit_count": len(outfit_ids),
        "outfit_ids": outfit_ids,
        "expression_count": len(expression_ids),
        "expression_ids": expression_ids,
        "deterministic_identity": deterministic_identity,
        "offline_safe": offline_safe,
        "svg_valid_xml": svg_valid_xml,
        "svg_sha256": _sha256_bytes(svg.encode("utf-8")),
        "html_sha256": _sha256_bytes(html_doc.encode("utf-8")),
        "export_hashes": dict(sorted(export_hashes.items())),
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


def verify_character_receipt(receipt: dict[str, Any], signing_key: str = "") -> tuple[bool, list[str]]:
    """Verify a rattle-human receipt completely offline using constant-time digests."""
    if not isinstance(receipt, dict):
        return False, ["receipt must be a JSON object"]

    errors: list[str] = []
    required = (
        "schema_version",
        "tool",
        "character_id",
        "geometry_sha256",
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
        if int(receipt.get("outfit_count", 0)) < 5:
            errors.append("win verdict requires at least 5 outfit color variants")
        if int(receipt.get("expression_count", 0)) < 10:
            errors.append("win verdict requires at least 10 expression labels")

    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Rattle Contract & .rt Source Scaffold
# ---------------------------------------------------------------------------

def rattle_human_contract_text() -> str:
    return """# Contract: rattle-human parametric 3D character consistency

## Requires
- effects: none (pure deterministic geometry and offline static document generation)
- Saved slider profile supplies finite, in-range values for height, build, head_size, shoulder_width, and face_proportions (jaw_width, eye_spacing, nose_length, forehead_height, cheekbone_width), plus valid #RRGGBB skin/hair/eye hex colors.
- Runtime uses exclusively the Python 3.11+ standard library and the sibling software-factory Mesh/Scene lanes with zero third-party packages and zero external CDN URLs.

## Ensures
- Same person every time: loading the same saved slider JSON always yields the exact same character_id, geometry_sha256, joint coordinates, vertex positions, triangle topology, and byte-identical STL, OBJ/MTL, GLB, SVG, and HTML outputs.
- Anatomical completeness: the generated character includes all five required body groups (head, torso, arms, legs, joints).
- Per-part watertightness: every individual body part is watertight manifold (every edge shared by exactly 2 triangles) with strictly positive signed volume (outward-oriented normals), correcting the inward-winding defect found in factory sphere_mesh.
- Composite contract: the merged composite Mesh passes software_factory.mesh.check_mesh_contract with watertight=True, positive volume, and triangles <= 200,000.
- Character pack consistency: all 5 outfit color variants share the exact same geometry_sha256 while varying only material colors, and all 10 expression labels appear on the turnaround sheet locked to the character's saved face_proportions.
- Turnaround sheet: front (0 deg), three-quarter (38 deg), and side (90 deg) views are orthographically projected from the real 3D part meshes into valid XML SVG and an interactive offline-safe HTML5 viewer containing zero external http:// or https:// URLs.
- Offline receipt: every pack emits a canonical SHA-256 receipt verified in constant time; tampered receipts are rejected under default deny.
- The verdict core is written in Rattle (rattle-human/src/lib.rt) and mirrored in rattle_human/contract.py.

## Failure modes
- Out-of-range slider value, NaN/Inf, or invalid hex color: rejected with ValueError before meshing.
- Non-watertight or inward-wound part, zero volume, or triangle budget overflow: verdict rejected.
- Geometry drift across outfit variants (mismatched geometry_sha256): deterministic_identity=False, pack verdict rejected.
- External CDN URL in SVG or HTML: offline_safe=False, pack verdict rejected.
- Receipt digest or HMAC mismatch: verify_character_receipt returns False with diagnostic errors.

## Assumptions
- Built-in geometry uses parametric articulated anatomical primitives (ellipsoids, elliptical frustums, beveled boxes, spherical joints) rather than high-poly subdivided skin sculpting or skeletal skinning weights.
- @assumed(review-by: 2027-01-20) Rattle .rt scaffold is not yet compiled by the research-preview toolchain; rattle_human/contract.py mirrors the exact total verdict predicate.
"""


def rattle_human_source_text() -> str:
    return '''#![targets("x86_64-linux")]

// Rattle Human verdict core, written in Rattle (.rt).
// Parametric 3D human character consistency under contract: a character pack
// ships only when every body part is watertight and outward-oriented, all 5
// outfit variants preserve identical 3D geometry (same person every time),
// all 10 expression labels are rendered, and SVG/HTML sheets are offline-safe.

#[total]
pub fn human_character_is_win(
    all_parts_watertight: bool,
    all_parts_outward: bool,
    composite_watertight: bool,
    volume_positive: bool,
    has_required_groups: bool,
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
            triangles > 0 ∧ triangles ≤ triangle_budget
    }
    ensures deny_non_watertight {
        (all_parts_watertight ≡ false ∨ composite_watertight ≡ false) → result ≡ false
    }
    ensures deny_inward_winding {
        all_parts_outward ≡ false → result ≡ false
    }
{
    all_parts_watertight
        && all_parts_outward
        && composite_watertight
        && volume_positive
        && has_required_groups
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
) -> bool
    ensures win {
        result ≡ true →
            character_win ≡ true ∧
            deterministic_identity ≡ true ∧
            outfit_count ≥ 5 ∧
            expression_count ≥ 10 ∧
            offline_safe ≡ true ∧
            svg_valid_xml ≡ true ∧
            exports_complete ≡ true
    }
    ensures deny_identity_drift {
        deterministic_identity ≡ false → result ≡ false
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
