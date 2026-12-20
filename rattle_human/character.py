"""Parametric 3D Photoreal Human Builder (v3) backed directly by ``software_factory.human``.

Preserves ergonomic ``HumanSliders`` / ``FaceProportions`` / ``OutfitVariant`` /
``ExpressionSpec`` APIs while delegating all seamless Catmull-Clark geometry,
multi-layer eyes, hair, 65-bone geodesic rigging, 52 ARKit/FACS blendshapes,
XPBD cloth draping, and biophysical PBR material/texture baking to upstream
``software_factory.human.build_human_model``.

Deterministic by construction: identical saved slider values always produce the
exact same 3D person (identical ``character_id``, ``body_geometry_sha256``,
65-bone skeleton, 52 FACS targets, and vertex/triangle topology) across all 5
XPBD-draped outfit variants.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import struct
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .factory_bridge import (
    Mesh,
    MeshPart,
    check_mesh_contract,
    human as factory_human,
    materials as factory_materials,
    part_mesh_stats,
    rigging as factory_rigging,
)

HumanDNA = factory_human.HumanDNA
GarmentOutfitSpec = factory_human.GarmentOutfitSpec
HumanBuild = factory_human.HumanBuild
PBRMaterial = factory_materials.PBRMaterial
Skeleton = factory_rigging.Skeleton

SLIDER_SCHEMA_VERSION = "2.0"
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

_WEAVE_MAP: dict[str, str] = {
    "denim": "denim",
    "wool": "wool",
    "twill": "twill",
    "suiting": "wool",
    "tech_knit": "knit",
    "knit": "knit",
    "cotton": "cotton",
    "silk": "silk",
    "leather": "leather",
}


def _validate_range(name: str, value: float, lo: float, hi: float) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or math.isnan(value) or math.isinf(value):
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
    height: float = 1.74           # meters, [1.45, 2.10]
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
    canonical = json.dumps(
        sliders.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()[:16]


def geometry_fingerprint(parts: list[MeshPart]) -> str:
    """Deterministic SHA-256 over the primary body geometry (matching upstream ``body_geometry_sha256``)."""
    skin_parts = [p for p in parts if p.name == "body_skin"]
    target_parts = skin_parts if skin_parts else parts
    buf = bytearray()
    for part in target_parts:
        for vx, vy, vz in part.mesh.vertices:
            buf.extend(struct.pack("<3f", float(vx), float(vy), float(vz)))
        for a, b, c in part.mesh.triangles:
            buf.extend(struct.pack("<3I", int(a), int(b), int(c)))
    return hashlib.sha256(bytes(buf)).hexdigest()


# ---------------------------------------------------------------------------
# 5 Layered Clothing Outfit Variants & 10 Expression Specs (matching rigging.EXPRESSION_PRESETS)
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
    under_hex: str = "#ECE8E1"
    lapel_hex: str = "#22344D"
    sole_hex: str = "#D5CBB8"
    buckle_hex: str = "#C7A355"
    top_pattern: str = "denim"
    bottom_pattern: str = "denim"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


DEFAULT_OUTFITS: tuple[OutfitVariant, ...] = (
    OutfitVariant(
        id="casual_indigo",
        label="Everyday Indigo",
        description="Indigo denim overshirt, ivory crew tee, slate selvedge jeans, white leather trainers, cognac belt",
        top_hex="#334E6E",
        bottom_hex="#3D4759",
        shoes_hex="#E8ECF1",
        accent_hex="#9A5B2F",
        under_hex="#EFECE6",
        lapel_hex="#253A54",
        sole_hex="#CFC4B0",
        buckle_hex="#C8A254",
        top_pattern="denim",
        bottom_pattern="denim",
    ),
    OutfitVariant(
        id="studio_noir",
        label="Studio Noir",
        description="Charcoal wool blazer, crisp ice shirt, obsidian tailored slacks, matte leather boots, silver hardware",
        top_hex="#272D37",
        bottom_hex="#161A23",
        shoes_hex="#151921",
        accent_hex="#363E4B",
        under_hex="#DCE2EC",
        lapel_hex="#1D222B",
        sole_hex="#0B0E14",
        buckle_hex="#B4BECB",
        top_pattern="wool",
        bottom_pattern="suiting",
    ),
    OutfitVariant(
        id="field_olive",
        label="Field Utility",
        description="Olive twill field jacket, sand henley, khaki cargo trousers, saddle leather boots, bronze trim",
        top_hex="#4D5F41",
        bottom_hex="#9A8A6E",
        shoes_hex="#5A3A29",
        accent_hex="#8E4E22",
        under_hex="#DFD3C0",
        lapel_hex="#3B4A31",
        sole_hex="#2A1E18",
        buckle_hex="#B98743",
        top_pattern="twill",
        bottom_pattern="twill",
    ),
    OutfitVariant(
        id="cobalt_runner",
        label="Cobalt Athletic",
        description="Cobalt technical knit jacket, heather base layer, graphite tapered joggers, ice trainers, coral trim",
        top_hex="#1F4BB8",
        bottom_hex="#313D4F",
        shoes_hex="#EDF1F7",
        accent_hex="#F06424",
        under_hex="#DCE6F5",
        lapel_hex="#16368A",
        sole_hex="#29313E",
        buckle_hex="#E2E8F0",
        top_pattern="tech_knit",
        bottom_pattern="tech_knit",
    ),
    OutfitVariant(
        id="crimson_formal",
        label="Crimson Editorial",
        description="Burgundy tailored overcoat, ivory silk-finish shirt, midnight navy slacks, oxblood loafers, gold trim",
        top_hex="#761E29",
        bottom_hex="#1C273B",
        shoes_hex="#421016",
        accent_hex="#B68A2C",
        under_hex="#F2ECE2",
        lapel_hex="#53141D",
        sole_hex="#1A0C0F",
        buckle_hex="#D4A63B",
        top_pattern="wool",
        bottom_pattern="suiting",
    ),
)

OUTFIT_BY_ID: dict[str, OutfitVariant] = {o.id: o for o in DEFAULT_OUTFITS}

_OUTFIT_DRAPE_DEFAULTS: dict[str, tuple[str, float, float, float, float]] = {
    # id -> (style, clearance_m, collar_height_frac, sleeve_frac, hem_drop)
    "casual_indigo": ("casual_jacket", 0.011, 0.36, 0.86, 0.028),
    "studio_noir": ("blazer_turtleneck", 0.011, 0.52, 0.90, 0.036),
    "field_olive": ("field_parka", 0.013, 0.40, 0.88, 0.046),
    "cobalt_runner": ("studio_knit", 0.010, 0.38, 0.86, 0.025),
    "crimson_formal": ("formal_coat", 0.012, 0.44, 0.90, 0.052),
}


@dataclass(frozen=True)
class ExpressionSpec:
    id: str
    label: str
    brow_tilt: float
    brow_lift: float
    eye_open: float
    mouth_curve: float
    mouth_open: float
    asymmetry: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


DEFAULT_EXPRESSIONS: tuple[ExpressionSpec, ...] = (
    ExpressionSpec("neutral",    "01 Neutral",    brow_tilt=0.0,   brow_lift=0.0,   eye_open=1.00, mouth_curve=0.05,  mouth_open=0.00),
    ExpressionSpec("warm_smile", "02 Warm Smile", brow_tilt=0.1,   brow_lift=0.2,   eye_open=0.90, mouth_curve=0.65,  mouth_open=0.10),
    ExpressionSpec("laughing",   "03 Laughing",   brow_tilt=0.2,   brow_lift=0.35,  eye_open=0.65, mouth_curve=0.95,  mouth_open=0.75),
    ExpressionSpec("focused",    "04 Focused",    brow_tilt=-0.35, brow_lift=-0.25, eye_open=0.80, mouth_curve=-0.05, mouth_open=0.00),
    ExpressionSpec("surprised",  "05 Surprised",  brow_tilt=0.25,  brow_lift=0.85,  eye_open=1.25, mouth_curve=0.00,  mouth_open=0.85),
    ExpressionSpec("skeptical",  "06 Skeptical",  brow_tilt=-0.2,  brow_lift=0.35,  eye_open=0.85, mouth_curve=-0.15, mouth_open=0.00, asymmetry=0.85),
    ExpressionSpec("determined", "07 Determined", brow_tilt=-0.55, brow_lift=-0.3,  eye_open=0.85, mouth_curve=-0.10, mouth_open=0.05),
    ExpressionSpec("sad",        "08 Sad",        brow_tilt=0.65,  brow_lift=-0.1,  eye_open=0.75, mouth_curve=-0.65, mouth_open=0.05),
    ExpressionSpec("angry",      "09 Angry",      brow_tilt=-0.85, brow_lift=-0.45, eye_open=0.78, mouth_curve=-0.75, mouth_open=0.30),
    ExpressionSpec("tired",      "10 Tired",      brow_tilt=0.2,   brow_lift=-0.35, eye_open=0.45, mouth_curve=-0.25, mouth_open=0.15),
)


def _resolve_outfit(outfit: str | OutfitVariant) -> OutfitVariant:
    if isinstance(outfit, OutfitVariant):
        return outfit
    if outfit not in OUTFIT_BY_ID:
        raise ValueError(f"unknown outfit {outfit!r}; choose from {sorted(OUTFIT_BY_ID)}")
    return OUTFIT_BY_ID[outfit]


def outfit_variant_to_garment_spec(outfit: str | OutfitVariant) -> GarmentOutfitSpec:
    """Convert a ``rattle_human.OutfitVariant`` to upstream ``software_factory.human.GarmentOutfitSpec``."""
    ov = _resolve_outfit(outfit)
    style, clearance_m, collar_frac, sleeve_frac, hem_drop = _OUTFIT_DRAPE_DEFAULTS.get(
        ov.id, ("casual_jacket", 0.011, 0.38, 0.88, 0.032)
    )
    return GarmentOutfitSpec(
        outfit_id=ov.id,
        label=ov.label,
        style=style,
        top_hex=ov.top_hex,
        accent_hex=ov.accent_hex,
        bottom_hex=ov.bottom_hex,
        shoe_hex=ov.shoes_hex,
        top_weave=_WEAVE_MAP.get(ov.top_pattern, "wool"),
        bottom_weave=_WEAVE_MAP.get(ov.bottom_pattern, "twill"),
        shoe_weave="leather",
        clearance_m=clearance_m,
        collar_height_frac=collar_frac,
        sleeve_frac=sleeve_frac,
        hem_drop=hem_drop,
    )


def sliders_to_human_dna(
    sliders: HumanSliders,
    *,
    outfit: str | OutfitVariant = "casual_indigo",
) -> HumanDNA:
    """Convert parametric ``HumanSliders`` into an upstream 84-parameter ``HumanDNA``.

    Maps every body and ``FaceProportions`` slider (`height`, `build`, `head_size`,
    `shoulder_width`, `jaw_width`, `eye_spacing`, `nose_length`, `forehead_height`,
    `cheekbone_width`) and biophysical skin chromophores so every slider measurably
    shapes the seamless Catmull-Clark 3D mesh and ``body_geometry_sha256``.
    """
    ov = _resolve_outfit(outfit)
    fp = sliders.face_proportions
    chromo = factory_materials.hex_to_chromophores(sliders.skin_tone)

    # Couple eye_spacing subtly to orbital eye_depth and forehead_height to brow_ridge
    # so every FaceProportions slider measurably sculpts the seamless head cage as well
    # as eye/brow anchor positions, while staying strictly inside anatomical bounds.
    eye_depth = round(1.0 + 0.25 * (fp.eye_spacing - 1.0), 4)
    brow_ridge = round(1.0 + 0.35 * (fp.forehead_height - 1.0), 4)
    style = _OUTFIT_DRAPE_DEFAULTS.get(ov.id, ("casual_jacket",))[0]

    return HumanDNA(
        name=sliders.name,
        height=sliders.height,
        build=sliders.build,
        head_size=sliders.head_size,
        shoulder_width=sliders.shoulder_width,
        jaw_width=fp.jaw_width,
        cheekbone_width=fp.cheekbone_width,
        nose_length=fp.nose_length,
        eye_spacing=fp.eye_spacing,
        eye_depth=eye_depth,
        forehead_height=fp.forehead_height,
        brow_ridge=brow_ridge,
        skin_hex=sliders.skin_tone,
        melanin=chromo["melanin"],
        hemoglobin=chromo["hemoglobin"],
        carotenoid=chromo["carotenoid"],
        eye_hex=sliders.eye_color,
        hair_hex=sliders.hair_color,
        hair_style="textured_bob",
        primary_outfit_style=style,
        primary_top_hex=ov.top_hex,
        primary_bottom_hex=ov.bottom_hex,
        primary_shoe_hex=ov.shoes_hex,
        primary_accent_hex=ov.accent_hex,
        primary_weave=_WEAVE_MAP.get(ov.top_pattern, "denim"),
        pose="hero_portrait",
        expression="warm_smile",
        lighting_preset="rembrandt",
        camera_focal_mm=85.0,
    )


def _joints_from_skeleton_and_anchors(
    skeleton: Skeleton,
    anchors: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Build deterministic joint dictionary from the 65-bone skeleton + anatomical aliases."""
    joints: dict[str, dict[str, Any]] = {}
    for b in skeleton.bones:
        joints[b.name] = {
            "parent": b.parent,
            "pos": [round(b.head[0], 5), round(b.head[1], 5), round(b.head[2], 5)],
            "tail": [round(b.tail[0], 5), round(b.tail[1], 5), round(b.tail[2], 5)],
        }
    # Ergonomic aliases for anatomical queries (e.g., joints["shoulder_l"]["pos"])
    alias_parents = {
        "shoulder_l": "clavicle_l",
        "shoulder_r": "clavicle_r",
        "elbow_l": "upper_arm_l",
        "elbow_r": "upper_arm_r",
        "wrist_l": "forearm_l",
        "wrist_r": "forearm_r",
        "hip_l": "hips_l",
        "hip_r": "hips_r",
        "knee_l": "thigh_l",
        "knee_r": "thigh_r",
        "ankle_l": "shin_l",
        "ankle_r": "shin_r",
    }
    for alias, parent in alias_parents.items():
        if alias not in joints and alias in anchors:
            pt = anchors[alias]
            if isinstance(pt, (tuple, list)) and len(pt) >= 3:
                joints[alias] = {
                    "parent": parent,
                    "pos": [round(float(pt[0]), 5), round(float(pt[1]), 5), round(float(pt[2]), 5)],
                }
    return joints


@dataclass
class CharacterBuild:
    """Complete v3 Photoreal Human build backed by ``software_factory.human.HumanBuild``."""

    sliders: HumanSliders
    dna: HumanDNA
    outfit: OutfitVariant
    outfit_spec: GarmentOutfitSpec
    character_id: str
    geometry_sha256: str
    body_geometry_sha256: str
    parts: list[MeshPart]
    body_parts: list[MeshPart]
    garment_parts: list[MeshPart]
    materials: dict[str, PBRMaterial]
    textures: dict[str, bytes]
    skeleton: Skeleton
    joints: dict[str, dict[str, Any]]
    landmarks_z: dict[str, float]
    anchors: dict[str, Any]
    metadata: dict[str, Any]
    cloth_clipping_report: dict[str, Any]
    part_stats: list[dict[str, Any]]
    composite: Mesh
    composite_contract: dict[str, Any]
    human_build: HumanBuild


def build_character(
    sliders: HumanSliders | None = None,
    *,
    outfit: str | OutfitVariant = "casual_indigo",
    subdiv_level: int = 1,
    texture_res: int = 128,
    bake_textures: bool = True,
    shared_body: CharacterBuild | HumanBuild | None = None,
) -> CharacterBuild:
    """Build a deterministic v3 Photoreal Human via ``software_factory.human.build_human_model``.

    Pass ``shared_body=<primary CharacterBuild>`` when building additional outfits so
    body geometry, 65-bone skeleton, 52 FACS targets, and body textures are reused
    verbatim for 100% byte-identical cross-outfit identity.
    """
    sl = sliders or HumanSliders()
    ov = _resolve_outfit(outfit)
    outfit_spec = outfit_variant_to_garment_spec(ov)
    dna = sliders_to_human_dna(sl, outfit=ov)

    upstream_shared = (
        shared_body.human_build
        if isinstance(shared_body, CharacterBuild)
        else shared_body
    )
    hb = factory_human.build_human_model(
        dna,
        outfit=outfit_spec,
        subdiv_level=subdiv_level,
        texture_res=texture_res,
        bake_textures=bake_textures,
        shared_body=upstream_shared,
    )

    part_stats = [part_mesh_stats(p) for p in hb.parts]
    composite_contract = check_mesh_contract(hb.composite)
    landmarks_z = dict(hb.metadata.get("landmarks_z", {}))
    anchors = dict(hb.metadata.get("anchors", {}))
    joints = _joints_from_skeleton_and_anchors(hb.skeleton, anchors)

    return CharacterBuild(
        sliders=sl,
        dna=dna,
        outfit=ov,
        outfit_spec=outfit_spec,
        character_id=character_fingerprint(sl),
        geometry_sha256=hb.body_geometry_sha256,
        body_geometry_sha256=hb.body_geometry_sha256,
        parts=hb.parts,
        body_parts=hb.body_parts,
        garment_parts=hb.garment_parts,
        materials=hb.materials,
        textures=hb.textures,
        skeleton=hb.skeleton,
        joints=joints,
        landmarks_z=landmarks_z,
        anchors=anchors,
        metadata=hb.metadata,
        cloth_clipping_report=hb.cloth_clipping_report,
        part_stats=part_stats,
        composite=hb.composite,
        composite_contract=composite_contract,
        human_build=hb,
    )


__all__ = [
    "CharacterBuild",
    "DEFAULT_EXPRESSIONS",
    "DEFAULT_OUTFITS",
    "ExpressionSpec",
    "FaceProportions",
    "GarmentOutfitSpec",
    "HumanBuild",
    "HumanDNA",
    "HumanSliders",
    "OUTFIT_BY_ID",
    "OutfitVariant",
    "PBRMaterial",
    "SLIDER_SCHEMA_VERSION",
    "Skeleton",
    "build_character",
    "character_fingerprint",
    "geometry_fingerprint",
    "load_sliders",
    "outfit_variant_to_garment_spec",
    "save_sliders",
    "sliders_to_human_dna",
]
