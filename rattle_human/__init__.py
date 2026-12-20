"""rattle-human (v3): Photoreal 3D Human Pack built cleanly on upgraded software-factory lanes.

Python 3.11+ standard library only (MIT license, zero third-party dependencies,
zero external CDN URLs, zero duplicated mesh/subdiv/GLB workarounds).
"""

from __future__ import annotations

__version__ = "0.3.0"

from .character import (
    DEFAULT_EXPRESSIONS,
    DEFAULT_OUTFITS,
    CharacterBuild,
    ExpressionSpec,
    FaceProportions,
    HumanDNA,
    HumanSliders,
    OutfitVariant,
    build_character,
    character_fingerprint,
    geometry_fingerprint,
    load_sliders,
    save_sliders,
    sliders_to_human_dna,
)
from .contract import (
    character_pack_is_win,
    check_character_contract,
    human_character_is_win,
    human_pack_is_win,
    scaffold_rattle_human,
    verify_character_receipt,
)
from .factory_bridge import probe_factory_lanes
from .mesh_ext import (
    PolyMesh,
    catmull_clark_subdivide,
    compute_mikktspace_tangents,
    compute_smooth_normals,
    compute_vertex_normals,
    loft_poly_mesh,
    loop_subdivide,
)
from .pack import export_character_pack, export_sentence_pack
from .turnaround import (
    check_offline_safe,
    render_turnaround_html,
    render_turnaround_svg,
    render_webgl2_viewer,
)

__all__ = [
    "__version__",
    "CharacterBuild",
    "DEFAULT_EXPRESSIONS",
    "DEFAULT_OUTFITS",
    "ExpressionSpec",
    "FaceProportions",
    "HumanDNA",
    "HumanSliders",
    "OutfitVariant",
    "PolyMesh",
    "build_character",
    "catmull_clark_subdivide",
    "character_fingerprint",
    "character_pack_is_win",
    "check_character_contract",
    "check_offline_safe",
    "compute_mikktspace_tangents",
    "compute_smooth_normals",
    "compute_vertex_normals",
    "export_character_pack",
    "export_sentence_pack",
    "geometry_fingerprint",
    "human_character_is_win",
    "human_pack_is_win",
    "load_sliders",
    "loft_poly_mesh",
    "loop_subdivide",
    "probe_factory_lanes",
    "render_turnaround_html",
    "render_turnaround_svg",
    "render_webgl2_viewer",
    "save_sliders",
    "scaffold_rattle_human",
    "sliders_to_human_dna",
    "verify_character_receipt",
]
