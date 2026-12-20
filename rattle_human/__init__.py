"""rattle-human: Parametric 3D human character consistency app in Rattle.

Built on the software-factory Mesh and Scene lanes using Python 3.11+ standard
library only (MIT license, zero third-party dependencies).
"""

from __future__ import annotations

__version__ = "0.1.0"

from .character import (
    DEFAULT_EXPRESSIONS,
    DEFAULT_OUTFITS,
    FaceProportions,
    HumanSliders,
    OutfitVariant,
    build_character,
    character_fingerprint,
    geometry_fingerprint,
    load_sliders,
    save_sliders,
)
from .contract import (
    check_character_contract,
    scaffold_rattle_human,
    verify_character_receipt,
)
from .factory_bridge import probe_factory_lanes

__all__ = [
    "__version__",
    "DEFAULT_EXPRESSIONS",
    "DEFAULT_OUTFITS",
    "FaceProportions",
    "HumanSliders",
    "OutfitVariant",
    "build_character",
    "character_fingerprint",
    "check_character_contract",
    "geometry_fingerprint",
    "load_sliders",
    "probe_factory_lanes",
    "save_sliders",
    "scaffold_rattle_human",
    "verify_character_receipt",
]
