"""Parametric 3D humanoid generator with saved sliders, outfits, and expressions.

Deterministic by construction: identical saved slider values always produce the
exact same 3D person (identical part geometry, vertex coordinates, triangle
topology, joint positions, and SHA-256 geometry fingerprint) across all 5 outfit
color variants and exports.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .factory_bridge import (
    Mesh,
    Vec,
    beveled_box_mesh,
    check_mesh_contract,
    cyl_mesh,
    sphere_mesh,
)
from .mesh_ext import (
    MaterialSpec,
    MeshPart,
    ellipsoid_mesh,
    elliptical_frustum_mesh,
    frustum_mesh,
    merge_parts,
    orient_outward,
    part_mesh_stats,
    rotate_mesh,
    translate_mesh,
)

SLIDER_SCHEMA_VERSION = "1.0"
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _validate_range(name: str, value: float, lo: float, hi: float) -> float:
    if not isinstance(value, (int, float)) or math.isnan(value) or math.isinf(value):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    val = float(value)
    if val < lo or val > hi:
        raise ValueError(f"{name} must be in [{lo}, {hi}], got {val}")
    return round(val, 6)


def _validate_hex(name: str, value: str) -> str:
    if not isinstance(value, str) or not _HEX_RE.match(value.strip()):
        raise ValueError(f"{name} must be a #RRGGBB hex color, got {value!r}")
    return value.strip().upper()


@dataclass(frozen=True)
class FaceProportions:
    """Saved facial proportion sliders controlling head & face consistency."""

    jaw_width: float = 0.96        # [0.75, 1.25]
    eye_spacing: float = 1.00      # [0.80, 1.20]
    nose_length: float = 1.00      # [0.75, 1.30]
    forehead_height: float = 1.00  # [0.80, 1.25]
    cheekbone_width: float = 1.02  # [0.80, 1.25]

    def __post_init__(self) -> None:
        object.__setattr__(self, "jaw_width", _validate_range("jaw_width", self.jaw_width, 0.75, 1.25))
        object.__setattr__(self, "eye_spacing", _validate_range("eye_spacing", self.eye_spacing, 0.80, 1.20))
        object.__setattr__(self, "nose_length", _validate_range("nose_length", self.nose_length, 0.75, 1.30))
        object.__setattr__(self, "forehead_height", _validate_range("forehead_height", self.forehead_height, 0.80, 1.25))
        object.__setattr__(self, "cheekbone_width", _validate_range("cheekbone_width", self.cheekbone_width, 0.80, 1.25))

    def to_dict(self) -> dict[str, float]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FaceProportions":
        if not isinstance(data, dict):
            raise ValueError("face_proportions must be an object")
        return cls(
            jaw_width=float(data.get("jaw_width", 0.96)),
            eye_spacing=float(data.get("eye_spacing", 1.00)),
            nose_length=float(data.get("nose_length", 1.00)),
            forehead_height=float(data.get("forehead_height", 1.00)),
            cheekbone_width=float(data.get("cheekbone_width", 1.02)),
        )


@dataclass(frozen=True)
class HumanSliders:
    """Saved character slider values defining a persistent 3D individual."""

    name: str = "Elena Vance"
    height: float = 1.74           # meters, [1.40, 2.15]
    build: float = 0.45            # 0.0 slender .. 1.0 broad, [0.0, 1.0]
    head_size: float = 1.00        # relative scale, [0.80, 1.25]
    shoulder_width: float = 1.00   # relative scale, [0.75, 1.35]
    face_proportions: FaceProportions = field(default_factory=FaceProportions)
    skin_tone: str = "#D8A482"
    hair_color: str = "#2B211B"
    eye_color: str = "#3A5F4B"
    schema_version: str = SLIDER_SCHEMA_VERSION

    def __post_init__(self) -> None:
        clean_name = " ".join(str(self.name).strip().split())
        if not clean_name:
            raise ValueError("name must be a non-empty string")
        object.__setattr__(self, "name", clean_name)
        object.__setattr__(self, "height", _validate_range("height", self.height, 1.40, 2.15))
        object.__setattr__(self, "build", _validate_range("build", self.build, 0.0, 1.0))
        object.__setattr__(self, "head_size", _validate_range("head_size", self.head_size, 0.80, 1.25))
        object.__setattr__(self, "shoulder_width", _validate_range("shoulder_width", self.shoulder_width, 0.75, 1.35))
        if isinstance(self.face_proportions, dict):
            object.__setattr__(self, "face_proportions", FaceProportions.from_dict(self.face_proportions))
        elif not isinstance(self.face_proportions, FaceProportions):
            raise ValueError("face_proportions must be a FaceProportions instance or dict")
        object.__setattr__(self, "skin_tone", _validate_hex("skin_tone", self.skin_tone))
        object.__setattr__(self, "hair_color", _validate_hex("hair_color", self.hair_color))
        object.__setattr__(self, "eye_color", _validate_hex("eye_color", self.eye_color))
        object.__setattr__(self, "schema_version", str(self.schema_version))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "name": self.name,
            "height": self.height,
            "build": self.build,
            "head_size": self.head_size,
            "shoulder_width": self.shoulder_width,
            "face_proportions": self.face_proportions.to_dict(),
            "skin_tone": self.skin_tone,
            "hair_color": self.hair_color,
            "eye_color": self.eye_color,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HumanSliders":
        if not isinstance(data, dict):
            raise ValueError("sliders JSON must be an object")
        fp = data.get("face_proportions")
        return cls(
            name=str(data.get("name", "Elena Vance")),
            height=float(data.get("height", 1.74)),
            build=float(data.get("build", 0.45)),
            head_size=float(data.get("head_size", 1.00)),
            shoulder_width=float(data.get("shoulder_width", 1.00)),
            face_proportions=FaceProportions.from_dict(fp) if fp is not None else FaceProportions(),
            skin_tone=str(data.get("skin_tone", "#D8A482")),
            hair_color=str(data.get("hair_color", "#2B211B")),
            eye_color=str(data.get("eye_color", "#3A5F4B")),
            schema_version=str(data.get("schema_version", SLIDER_SCHEMA_VERSION)),
        )


def save_sliders(sliders: HumanSliders, path: Path) -> Path:
    """Persist slider values deterministically to JSON."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = sliders.to_dict()
    payload["character_id"] = character_fingerprint(sliders)
    target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


def load_sliders(path: Path) -> HumanSliders:
    """Load saved slider values from JSON."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return HumanSliders.from_dict(raw)


def character_fingerprint(sliders: HumanSliders) -> str:
    """Deterministic 16-hex character identity ID derived from saved slider values."""
    canonical = json.dumps(sliders.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()[:16]


# ---------------------------------------------------------------------------
# 5 Outfit Color Variants & 10 Expression Labels
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OutfitVariant:
    id: str
    label: str
    description: str
    top_hex: str
    bottom_hex: str
    shoes_hex: str
    accent_hex: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


DEFAULT_OUTFITS: tuple[OutfitVariant, ...] = (
    OutfitVariant(
        id="casual_indigo",
        label="Everyday Indigo",
        description="Indigo overshirt, slate denim, white trainers, amber trim",
        top_hex="#355070",
        bottom_hex="#4A5568",
        shoes_hex="#E2E8F0",
        accent_hex="#D97706",
    ),
    OutfitVariant(
        id="studio_noir",
        label="Studio Noir",
        description="Charcoal blazer, obsidian trousers, matte boots, silver trim",
        top_hex="#262B33",
        bottom_hex="#14181F",
        shoes_hex="#0F172A",
        accent_hex="#94A3B8",
    ),
    OutfitVariant(
        id="field_olive",
        label="Field Utility",
        description="Olive utility jacket, khaki cargo pants, saddle boots, rust trim",
        top_hex="#4F6343",
        bottom_hex="#A39274",
        shoes_hex="#5C3D2E",
        accent_hex="#B45309",
    ),
    OutfitVariant(
        id="cobalt_runner",
        label="Cobalt Athletic",
        description="Cobalt performance jersey, graphite track pants, ice trainers, coral trim",
        top_hex="#1D4ED8",
        bottom_hex="#334155",
        shoes_hex="#F1F5F9",
        accent_hex="#F97316",
    ),
    OutfitVariant(
        id="crimson_formal",
        label="Crimson Editorial",
        description="Burgundy tailored coat, navy slacks, oxblood loafers, gold trim",
        top_hex="#7F1D1D",
        bottom_hex="#1E293B",
        shoes_hex="#450A0A",
        accent_hex="#CA8A04",
    ),
)

OUTFIT_BY_ID: dict[str, OutfitVariant] = {o.id: o for o in DEFAULT_OUTFITS}


@dataclass(frozen=True)
class ExpressionSpec:
    id: str
    label: str
    brow_tilt: float    # -1 furrowed .. +1 raised
    brow_lift: float    # -1 low .. +1 high
    eye_open: float     # 0.35 squinted .. 1.25 wide
    mouth_curve: float  # -1 frown .. +1 smile
    mouth_open: float   # 0.0 closed .. 1.0 open laugh/gasp
    asymmetry: float = 0.0  # -1..+1 brow/mouth skew

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


DEFAULT_EXPRESSIONS: tuple[ExpressionSpec, ...] = (
    ExpressionSpec("neutral",    "01 Neutral",    brow_tilt=0.0,  brow_lift=0.0,  eye_open=1.00, mouth_curve=0.05, mouth_open=0.00),
    ExpressionSpec("warm_smile", "02 Warm Smile", brow_tilt=0.1,  brow_lift=0.2,  eye_open=0.90, mouth_curve=0.65, mouth_open=0.10),
    ExpressionSpec("laughing",   "03 Laughing",   brow_tilt=0.2,  brow_lift=0.35, eye_open=0.65, mouth_curve=0.95, mouth_open=0.75),
    ExpressionSpec("focused",    "04 Focused",    brow_tilt=-0.35, brow_lift=-0.25, eye_open=0.80, mouth_curve=-0.05, mouth_open=0.00),
    ExpressionSpec("surprised",  "05 Surprised",  brow_tilt=0.25, brow_lift=0.85, eye_open=1.25, mouth_curve=0.00, mouth_open=0.85),
    ExpressionSpec("skeptical",  "06 Skeptical",  brow_tilt=-0.2, brow_lift=0.35, eye_open=0.85, mouth_curve=-0.15, mouth_open=0.00, asymmetry=0.85),
    ExpressionSpec("determined", "07 Determined", brow_tilt=-0.55, brow_lift=-0.3, eye_open=0.85, mouth_curve=-0.10, mouth_open=0.05),
    ExpressionSpec("sad",        "08 Sad",        brow_tilt=0.65, brow_lift=-0.1, eye_open=0.75, mouth_curve=-0.65, mouth_open=0.05),
    ExpressionSpec("angry",      "09 Angry",      brow_tilt=-0.85, brow_lift=-0.45, eye_open=0.78, mouth_curve=-0.75, mouth_open=0.30),
    ExpressionSpec("tired",      "10 Tired",      brow_tilt=0.2,  brow_lift=-0.35, eye_open=0.45, mouth_curve=-0.25, mouth_open=0.15),
)


# ---------------------------------------------------------------------------
# Limb orientation helper (SO(3) Rodrigues alignment along segment p0 -> p1)
# ---------------------------------------------------------------------------

def _align_z_mesh_between(mesh: Mesh, p0: Vec, p1: Vec) -> Mesh:
    """Rotate a Z-centered mesh to align +Z along (p1 - p0) and place at midpoint."""
    dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length <= 1e-9:
        return translate_mesh(mesh, p0[0], p0[1], p0[2])
    ux, uy, uz = dx / length, dy / length, dz / length
    mx, my, mz = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0, (p0[2] + p1[2]) / 2.0

    verts: list[Vec] = []
    if uz > 0.999999:
        verts = [(x + mx, y + my, z + mz) for x, y, z in mesh.vertices]
    elif uz < -0.999999:
        # 180 deg rotation around X (det = +1)
        verts = [(x + mx, -y + my, -z + mz) for x, y, z in mesh.vertices]
    else:
        s = math.sqrt(ux * ux + uy * uy)
        kx, ky = -uy / s, ux / s
        c = uz
        one_minus_c = 1.0 - c
        for x, y, z in mesh.vertices:
            # k x v where k = (kx, ky, 0)
            cx_v = ky * z
            cy_v = -kx * z
            cz_v = kx * y - ky * x
            k_dot_v = kx * x + ky * y
            rx = x * c + cx_v * s + kx * k_dot_v * one_minus_c
            ry = y * c + cy_v * s + ky * k_dot_v * one_minus_c
            rz = z * c + cz_v * s
            verts.append((rx + mx, ry + my, rz + mz))
    return Mesh(vertices=verts, triangles=list(mesh.triangles), kind=mesh.kind, dims=mesh.dims)


def _limb_segment(p0: Vec, p1: Vec, r_start: float, r_end: float, segments: int = 16) -> Mesh:
    dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    raw = frustum_mesh(r_start, r_end, length, segments=segments)
    return _align_z_mesh_between(raw, p0, p1)


def _joint_sphere(center: Vec, radius: float, segments: int = 12) -> Mesh:
    """Watertight outward-oriented spherical joint built from factory ``sphere_mesh``."""
    s = orient_outward(sphere_mesh(radius, segments=segments))
    return translate_mesh(s, center[0], center[1], center[2])


# ---------------------------------------------------------------------------
# Character assembly container & builder
# ---------------------------------------------------------------------------

@dataclass
class CharacterBuild:
    sliders: HumanSliders
    outfit: OutfitVariant
    character_id: str
    geometry_sha256: str
    parts: list[MeshPart]
    materials: dict[str, MaterialSpec]
    joints: dict[str, dict[str, Any]]
    composite: Mesh
    part_stats: list[dict[str, Any]]
    composite_contract: dict[str, Any]
    landmarks_z: dict[str, float]


def build_materials(sliders: HumanSliders, outfit: OutfitVariant) -> dict[str, MaterialSpec]:
    return {
        "skin": MaterialSpec("skin", sliders.skin_tone, roughness=0.68, metallic=0.0),
        "hair": MaterialSpec("hair", sliders.hair_color, roughness=0.78, metallic=0.0),
        "eye": MaterialSpec("eye", sliders.eye_color, roughness=0.22, metallic=0.0),
        "outfit_top": MaterialSpec("outfit_top", outfit.top_hex, roughness=0.80, metallic=0.0),
        "outfit_bottom": MaterialSpec("outfit_bottom", outfit.bottom_hex, roughness=0.84, metallic=0.0),
        "outfit_shoes": MaterialSpec("outfit_shoes", outfit.shoes_hex, roughness=0.58, metallic=0.05),
        "outfit_accent": MaterialSpec("outfit_accent", outfit.accent_hex, roughness=0.45, metallic=0.18),
    }


def geometry_fingerprint(parts: list[MeshPart]) -> str:
    """Compute a deterministic SHA-256 over all part names, vertex coords, and triangles.

    Independent of outfit colors: changing outfits must preserve the exact same
    ``geometry_sha256`` (proving the exact same 3D person every time).
    """
    h = hashlib.sha256()
    for part in parts:
        h.update(part.name.encode("utf-8"))
        h.update(b":")
        h.update(part.category.encode("utf-8"))
        h.update(b"\n")
        for x, y, z in part.mesh.vertices:
            h.update(f"{x:.6f},{y:.6f},{z:.6f};".encode("ascii"))
        for a, b, c in part.mesh.triangles:
            h.update(f"{a},{b},{c};".encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


def build_character(
    sliders: HumanSliders | None = None,
    outfit: OutfitVariant | str | None = None,
) -> CharacterBuild:
    """Build a watertight multi-part parametric 3D human from saved sliders & outfit."""
    s = sliders if sliders is not None else HumanSliders()
    if outfit is None:
        chosen_outfit = DEFAULT_OUTFITS[0]
    elif isinstance(outfit, str):
        if outfit not in OUTFIT_BY_ID:
            raise ValueError(f"unknown outfit {outfit!r}; expected one of {tuple(OUTFIT_BY_ID)}")
        chosen_outfit = OUTFIT_BY_ID[outfit]
    else:
        chosen_outfit = outfit

    H = s.height
    fp = s.face_proportions
    girth = 0.78 + 0.44 * s.build  # 0.78 (slender) .. 1.22 (broad)
    limb_girth = 0.82 + 0.36 * s.build

    # Vertical anatomical landmarks (Z-up, soles at z = 0.0)
    foot_h = 0.044 * H
    z_ankle = foot_h + 0.008 * H
    z_knee = 0.285 * H
    z_hip = 0.515 * H
    z_pelvis_bot = 0.495 * H
    z_pelvis_top = 0.585 * H
    z_waist_top = 0.665 * H
    z_chest_top = 0.825 * H
    z_shoulder = 0.812 * H
    z_neck_base = 0.822 * H
    z_neck_top = 0.876 * H

    # Head dimensions driven by head_size & face_proportions
    head_rz = 0.062 * H * s.head_size * (0.92 + 0.08 * fp.forehead_height)
    head_rx = 0.044 * H * s.head_size * (0.85 + 0.15 * fp.cheekbone_width)
    head_ry = 0.052 * H * s.head_size
    z_head_center = z_neck_top + head_rz * 0.94

    # Lateral landmarks
    shoulder_x = 0.118 * H * s.shoulder_width * (0.90 + 0.20 * s.build)
    hip_x = 0.056 * H * (0.90 + 0.20 * s.build)
    knee_x = hip_x * 0.96
    ankle_x = hip_x * 0.92

    # Arm kinematics (natural A-pose angled outward so arms stay clear of torso)
    arm_out_rad = math.radians(11.5 + 3.5 * s.build)
    upper_arm_len = 0.172 * H
    forearm_len = 0.152 * H
    hand_len = 0.095 * H

    sh_l: Vec = (shoulder_x, 0.0, z_shoulder)
    sh_r: Vec = (-shoulder_x, 0.0, z_shoulder)
    el_l: Vec = (
        shoulder_x + upper_arm_len * math.sin(arm_out_rad),
        0.008 * H,
        z_shoulder - upper_arm_len * math.cos(arm_out_rad),
    )
    el_r: Vec = (-el_l[0], el_l[1], el_l[2])
    wr_l: Vec = (
        el_l[0] + forearm_len * math.sin(arm_out_rad * 0.85),
        -0.012 * H,
        el_l[2] - forearm_len * math.cos(arm_out_rad * 0.85),
    )
    wr_r: Vec = (-wr_l[0], wr_l[1], wr_l[2])

    hip_l: Vec = (hip_x, 0.0, z_hip)
    hip_r: Vec = (-hip_x, 0.0, z_hip)
    kn_l: Vec = (knee_x, -0.004 * H, z_knee)
    kn_r: Vec = (-kn_l[0], kn_l[1], kn_l[2])
    an_l: Vec = (ankle_x, 0.004 * H, z_ankle)
    an_r: Vec = (-an_l[0], an_l[1], an_l[2])

    neck_base_pt: Vec = (0.0, 0.0, z_neck_base)
    neck_top_pt: Vec = (0.0, -0.003 * H, z_neck_top)

    joints: dict[str, dict[str, Any]] = {
        "pelvis": {"pos": [0.0, 0.0, round(z_hip, 5)], "parent": None},
        "waist": {"pos": [0.0, 0.0, round((z_pelvis_top + z_waist_top) / 2.0, 5)], "parent": "pelvis"},
        "chest": {"pos": [0.0, 0.0, round((z_waist_top + z_chest_top) / 2.0, 5)], "parent": "waist"},
        "neck_base": {"pos": [round(c, 5) for c in neck_base_pt], "parent": "chest"},
        "neck_top": {"pos": [round(c, 5) for c in neck_top_pt], "parent": "neck_base"},
        "head": {"pos": [0.0, 0.0, round(z_head_center, 5)], "parent": "neck_top"},
        "shoulder_l": {"pos": [round(c, 5) for c in sh_l], "parent": "chest"},
        "elbow_l": {"pos": [round(c, 5) for c in el_l], "parent": "shoulder_l"},
        "wrist_l": {"pos": [round(c, 5) for c in wr_l], "parent": "elbow_l"},
        "shoulder_r": {"pos": [round(c, 5) for c in sh_r], "parent": "chest"},
        "elbow_r": {"pos": [round(c, 5) for c in el_r], "parent": "shoulder_r"},
        "wrist_r": {"pos": [round(c, 5) for c in wr_r], "parent": "elbow_r"},
        "hip_l": {"pos": [round(c, 5) for c in hip_l], "parent": "pelvis"},
        "knee_l": {"pos": [round(c, 5) for c in kn_l], "parent": "hip_l"},
        "ankle_l": {"pos": [round(c, 5) for c in an_l], "parent": "knee_l"},
        "hip_r": {"pos": [round(c, 5) for c in hip_r], "parent": "pelvis"},
        "knee_r": {"pos": [round(c, 5) for c in kn_r], "parent": "hip_r"},
        "ankle_r": {"pos": [round(c, 5) for c in an_r], "parent": "knee_r"},
    }

    parts: list[MeshPart] = []

    # ---- HEAD & FACE (11 watertight parts) ----
    # 1. Cranium
    cranium = translate_mesh(
        ellipsoid_mesh(head_rx, head_ry, head_rz, segments=20),
        0.0,
        0.0,
        z_head_center,
    )
    parts.append(MeshPart("head_cranium", "head", "skin", cranium))

    # 2. Jaw / lower face driven by jaw_width
    jaw_rx = head_rx * 0.72 * fp.jaw_width
    jaw_ry = head_ry * 0.72
    jaw_rz = head_rz * 0.48
    jaw = translate_mesh(
        ellipsoid_mesh(jaw_rx, jaw_ry, jaw_rz, segments=16),
        0.0,
        -head_ry * 0.24,
        z_head_center - head_rz * 0.56,
    )
    parts.append(MeshPart("head_jaw", "head", "skin", jaw))

    # 3. Hair volume cap sitting slightly above and behind cranium
    hair = translate_mesh(
        ellipsoid_mesh(head_rx * 1.07, head_ry * 1.06, head_rz * 0.76, segments=18),
        0.0,
        head_ry * 0.14,
        z_head_center + head_rz * 0.34,
    )
    parts.append(MeshPart("head_hair", "head", "hair", hair))

    # 4. Nose driven by nose_length (pointed forward toward -Y)
    nose_h = head_rz * 0.36 * fp.nose_length
    nose_r_base = head_rx * 0.16
    nose_r_tip = head_rx * 0.08
    nose_raw = frustum_mesh(nose_r_base, nose_r_tip, nose_h, segments=12)
    nose_rot = rotate_mesh(nose_raw, rx_deg=72.0)
    nose = translate_mesh(
        nose_rot,
        0.0,
        -head_ry * 0.96,
        z_head_center - head_rz * 0.08,
    )
    parts.append(MeshPart("face_nose", "head", "skin", nose))

    # 5-6. Eyes driven by eye_spacing
    eye_x = head_rx * 0.37 * fp.eye_spacing
    eye_y = -head_ry * 0.87
    eye_z = z_head_center + head_rz * (0.12 - 0.08 * (fp.forehead_height - 1.0))
    eye_r = head_rx * 0.145
    parts.append(MeshPart("face_eye_l", "head", "eye", translate_mesh(ellipsoid_mesh(eye_r * 1.15, eye_r * 0.75, eye_r * 0.85, segments=12), eye_x, eye_y, eye_z)))
    parts.append(MeshPart("face_eye_r", "head", "eye", translate_mesh(ellipsoid_mesh(eye_r * 1.15, eye_r * 0.75, eye_r * 0.85, segments=12), -eye_x, eye_y, eye_z)))

    # 7-8. Brows driven by forehead_height & eye_spacing
    brow_w = head_rx * 0.32
    brow_d = head_ry * 0.11
    brow_h = head_rz * 0.065
    brow_z = eye_z + head_rz * 0.18 * (0.9 + 0.1 * fp.forehead_height)
    brow_y = -head_ry * 0.90
    brow_l = translate_mesh(orient_outward(beveled_box_mesh(brow_w, brow_d, brow_h, brow_h * 0.25)), eye_x, brow_y, brow_z)
    brow_r = translate_mesh(orient_outward(beveled_box_mesh(brow_w, brow_d, brow_h, brow_h * 0.25)), -eye_x, brow_y, brow_z)
    parts.append(MeshPart("face_brow_l", "head", "hair", brow_l))
    parts.append(MeshPart("face_brow_r", "head", "hair", brow_r))

    # 9-10. Ears
    ear_rx = head_rx * 0.14
    ear_ry = head_ry * 0.22
    ear_rz = head_rz * 0.26
    parts.append(MeshPart("face_ear_l", "head", "skin", translate_mesh(ellipsoid_mesh(ear_rx, ear_ry, ear_rz, segments=12), head_rx * 0.98, 0.0, z_head_center - head_rz * 0.05)))
    parts.append(MeshPart("face_ear_r", "head", "skin", translate_mesh(ellipsoid_mesh(ear_rx, ear_ry, ear_rz, segments=12), -head_rx * 0.98, 0.0, z_head_center - head_rz * 0.05)))

    # 11. Neck
    neck_r_bot = 0.032 * H * limb_girth
    neck_r_top = 0.028 * H * limb_girth * (0.90 + 0.10 * s.head_size)
    parts.append(MeshPart("neck", "head", "skin", _limb_segment(neck_base_pt, neck_top_pt, neck_r_bot, neck_r_top, segments=16)))

    # ---- TORSO (5 watertight parts) ----
    chest_rx_top = shoulder_x * 0.92
    chest_ry_top = 0.062 * H * girth
    waist_rx = 0.074 * H * girth
    waist_ry = 0.052 * H * girth
    pelvis_rx = 0.092 * H * girth
    pelvis_ry = 0.063 * H * girth

    chest_h = z_chest_top - z_waist_top
    torso_chest = translate_mesh(
        elliptical_frustum_mesh(waist_rx, waist_ry, chest_rx_top, chest_ry_top, chest_h, segments=20),
        0.0,
        0.0,
        (z_waist_top + z_chest_top) / 2.0,
    )
    parts.append(MeshPart("torso_chest", "torso", "outfit_top", torso_chest))

    waist_h = z_waist_top - z_pelvis_top
    torso_waist = translate_mesh(
        elliptical_frustum_mesh(pelvis_rx * 0.94, pelvis_ry * 0.94, waist_rx, waist_ry, waist_h, segments=20),
        0.0,
        0.0,
        (z_pelvis_top + z_waist_top) / 2.0,
    )
    parts.append(MeshPart("torso_waist", "torso", "outfit_top", torso_waist))

    pelvis_h = z_pelvis_top - z_pelvis_bot
    torso_pelvis = translate_mesh(
        elliptical_frustum_mesh(pelvis_rx * 0.86, pelvis_ry * 0.88, pelvis_rx, pelvis_ry, pelvis_h, segments=20),
        0.0,
        0.0,
        (z_pelvis_bot + z_pelvis_top) / 2.0,
    )
    parts.append(MeshPart("torso_pelvis", "torso", "outfit_bottom", torso_pelvis))

    # Accent collar & belt (uses factory cyl_mesh + elliptical_frustum_mesh)
    collar = translate_mesh(
        orient_outward(cyl_mesh(neck_r_bot * 1.24, 0.018 * H, segments=18)),
        0.0,
        0.0,
        z_chest_top + 0.004 * H,
    )
    parts.append(MeshPart("outfit_collar", "torso", "outfit_accent", collar))

    belt = translate_mesh(
        elliptical_frustum_mesh(pelvis_rx * 0.98, pelvis_ry * 0.98, pelvis_rx * 0.98, pelvis_ry * 0.98, 0.022 * H, segments=20),
        0.0,
        0.0,
        z_pelvis_top + 0.006 * H,
    )
    parts.append(MeshPart("outfit_belt", "torso", "outfit_accent", belt))

    # ---- JOINTS (13 watertight spherical joints) ----
    r_sh = 0.031 * H * limb_girth
    r_el = 0.024 * H * limb_girth
    r_wr = 0.018 * H * limb_girth
    r_hip = 0.044 * H * limb_girth
    r_kn = 0.032 * H * limb_girth
    r_an = 0.023 * H * limb_girth

    parts.append(MeshPart("joint_neck", "joints", "skin", _joint_sphere(neck_top_pt, neck_r_top * 0.95, segments=12)))
    parts.append(MeshPart("joint_shoulder_l", "joints", "outfit_top", _joint_sphere(sh_l, r_sh, segments=14)))
    parts.append(MeshPart("joint_shoulder_r", "joints", "outfit_top", _joint_sphere(sh_r, r_sh, segments=14)))
    parts.append(MeshPart("joint_elbow_l", "joints", "outfit_top", _joint_sphere(el_l, r_el, segments=12)))
    parts.append(MeshPart("joint_elbow_r", "joints", "outfit_top", _joint_sphere(el_r, r_el, segments=12)))
    parts.append(MeshPart("joint_wrist_l", "joints", "skin", _joint_sphere(wr_l, r_wr, segments=12)))
    parts.append(MeshPart("joint_wrist_r", "joints", "skin", _joint_sphere(wr_r, r_wr, segments=12)))
    parts.append(MeshPart("joint_hip_l", "joints", "outfit_bottom", _joint_sphere(hip_l, r_hip, segments=14)))
    parts.append(MeshPart("joint_hip_r", "joints", "outfit_bottom", _joint_sphere(hip_r, r_hip, segments=14)))
    parts.append(MeshPart("joint_knee_l", "joints", "outfit_bottom", _joint_sphere(kn_l, r_kn, segments=12)))
    parts.append(MeshPart("joint_knee_r", "joints", "outfit_bottom", _joint_sphere(kn_r, r_kn, segments=12)))
    parts.append(MeshPart("joint_ankle_l", "joints", "outfit_shoes", _joint_sphere(an_l, r_an, segments=12)))
    parts.append(MeshPart("joint_ankle_r", "joints", "outfit_shoes", _joint_sphere(an_r, r_an, segments=12)))

    # ---- ARMS & HANDS (6 watertight parts) ----
    parts.append(MeshPart("arm_upper_l", "arms", "outfit_top", _limb_segment(sh_l, el_l, r_sh * 0.92, r_el * 0.94, segments=16)))
    parts.append(MeshPart("arm_upper_r", "arms", "outfit_top", _limb_segment(sh_r, el_r, r_sh * 0.92, r_el * 0.94, segments=16)))
    parts.append(MeshPart("arm_forearm_l", "arms", "outfit_top", _limb_segment(el_l, wr_l, r_el * 0.92, r_wr * 0.92, segments=16)))
    parts.append(MeshPart("arm_forearm_r", "arms", "outfit_top", _limb_segment(el_r, wr_r, r_el * 0.92, r_wr * 0.92, segments=16)))

    hand_w = 0.022 * H * limb_girth
    hand_d = 0.044 * H * limb_girth
    hand_base = orient_outward(beveled_box_mesh(hand_w, hand_d, hand_len, hand_w * 0.25))
    hand_l_mesh = translate_mesh(
        rotate_mesh(hand_base, ry_deg=math.degrees(arm_out_rad * 0.65)),
        wr_l[0] + hand_len * 0.45 * math.sin(arm_out_rad * 0.65),
        wr_l[1] - 0.004 * H,
        wr_l[2] - hand_len * 0.48 * math.cos(arm_out_rad * 0.65),
    )
    hand_r_mesh = translate_mesh(
        rotate_mesh(hand_base, ry_deg=-math.degrees(arm_out_rad * 0.65)),
        wr_r[0] - hand_len * 0.45 * math.sin(arm_out_rad * 0.65),
        wr_r[1] - 0.004 * H,
        wr_r[2] - hand_len * 0.48 * math.cos(arm_out_rad * 0.65),
    )
    parts.append(MeshPart("hand_l", "arms", "skin", hand_l_mesh))
    parts.append(MeshPart("hand_r", "arms", "skin", hand_r_mesh))

    # ---- LEGS & FEET (6 watertight parts) ----
    parts.append(MeshPart("leg_thigh_l", "legs", "outfit_bottom", _limb_segment(hip_l, kn_l, r_hip * 1.02, r_kn * 1.04, segments=16)))
    parts.append(MeshPart("leg_thigh_r", "legs", "outfit_bottom", _limb_segment(hip_r, kn_r, r_hip * 1.02, r_kn * 1.04, segments=16)))
    parts.append(MeshPart("leg_calf_l", "legs", "outfit_bottom", _limb_segment(kn_l, an_l, r_kn * 0.98, r_an * 0.92, segments=16)))
    parts.append(MeshPart("leg_calf_r", "legs", "outfit_bottom", _limb_segment(kn_r, an_r, r_kn * 0.98, r_an * 0.92, segments=16)))

    foot_w = 0.052 * H * limb_girth
    foot_l_dim = 0.148 * H
    foot_base = orient_outward(beveled_box_mesh(foot_w, foot_l_dim, foot_h, foot_h * 0.22))
    # Place feet resting cleanly on ground plane z = 0.0, toes pointing forward (-Y)
    foot_l_mesh = translate_mesh(foot_base, an_l[0], -foot_l_dim * 0.28, foot_h / 2.0)
    foot_r_mesh = translate_mesh(foot_base, an_r[0], -foot_l_dim * 0.28, foot_h / 2.0)
    parts.append(MeshPart("foot_l", "legs", "outfit_shoes", foot_l_mesh))
    parts.append(MeshPart("foot_r", "legs", "outfit_shoes", foot_r_mesh))

    materials = build_materials(s, chosen_outfit)
    p_stats = [part_mesh_stats(p) for p in parts]
    composite = merge_parts(parts, kind=f"rattle-human-{character_fingerprint(s)}")
    comp_contract = check_mesh_contract(composite)

    crown_z = max(st["bounds_max"][2] for st in p_stats)
    landmarks_z = {
        "ground": 0.0,
        "ankle": round(z_ankle, 4),
        "knee": round(z_knee, 4),
        "hip": round(z_hip, 4),
        "waist": round(z_pelvis_top, 4),
        "shoulder": round(z_shoulder, 4),
        "chin": round(z_head_center - head_rz * 0.98, 4),
        "crown": round(crown_z, 4),
    }

    return CharacterBuild(
        sliders=s,
        outfit=chosen_outfit,
        character_id=character_fingerprint(s),
        geometry_sha256=geometry_fingerprint(parts),
        parts=parts,
        materials=materials,
        joints=joints,
        composite=composite,
        part_stats=p_stats,
        composite_contract=comp_contract,
        landmarks_z=landmarks_z,
    )
