"""Bridge to the software-factory Mesh and Scene lanes (used as-is first).

Loads ``software_factory.mesh`` and ``software_factory.scene`` directly from
the factory checkout (``~/workspace/software-factory`` by default or
``SOFTWARE_FACTORY_DIR``) without modifying the factory repository.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any


def locate_software_factory() -> Path:
    """Locate the sibling software-factory repository."""
    candidates: list[Path] = []
    env_dir = os.environ.get("SOFTWARE_FACTORY_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir).expanduser())
    # Sibling directory: ~/workspace/rattle-human -> ~/workspace/software-factory
    repo_root = Path(__file__).resolve().parents[1]
    candidates.append(repo_root.parent / "software-factory")
    candidates.append(Path.home() / "workspace" / "software-factory")

    for path in candidates:
        if (path / "software_factory" / "mesh.py").is_file() and (path / "software_factory" / "scene.py").is_file():
            return path.resolve()
    raise RuntimeError(
        "Could not locate software-factory (expected software_factory/mesh.py and scene.py). "
        "Set SOFTWARE_FACTORY_DIR or place software-factory alongside rattle-human."
    )


def _ensure_factory_on_path() -> Path:
    factory_root = locate_software_factory()
    factory_str = str(factory_root)
    if factory_str not in sys.path:
        sys.path.insert(0, factory_str)
    return factory_root


FACTORY_ROOT: Path = _ensure_factory_on_path()

from software_factory import mesh as factory_mesh  # noqa: E402
from software_factory import scene as factory_scene  # noqa: E402

# Re-export as-is factory Mesh lane symbols
Mesh = factory_mesh.Mesh
Vec = factory_mesh.Vec
Tri = factory_mesh.Tri
box_mesh = factory_mesh.box_mesh
beveled_box_mesh = factory_mesh.beveled_box_mesh
shell_box_mesh = factory_mesh.shell_box_mesh
cyl_mesh = factory_mesh.cyl_mesh
sphere_mesh = factory_mesh.sphere_mesh
cone_mesh = factory_mesh.cone_mesh
mesh_stats = factory_mesh.mesh_stats
check_mesh_contract = factory_mesh.check_mesh_contract
export_stl = factory_mesh.export_stl
export_obj = factory_mesh.export_obj
eval_pipe = factory_mesh.eval_pipe
model_doctor = factory_mesh.model_doctor


def _signed_volume_raw(mesh: Mesh) -> float:
    vol = 0.0
    for a, b, c in mesh.triangles:
        ax, ay, az = mesh.vertices[a]
        bx, by, bz = mesh.vertices[b]
        cx, cy, cz = mesh.vertices[c]
        vol += (
            ax * (by * cz - bz * cy)
            - ay * (bx * cz - bz * cx)
            + az * (bx * cy - by * cx)
        ) / 6.0
    return vol


def probe_factory_lanes() -> dict[str, Any]:
    """Probe software_factory.mesh and software_factory.scene as-is to surface concrete gaps."""
    primitives = {
        "box": box_mesh(1.0, 1.0, 1.0),
        "beveled_box": beveled_box_mesh(1.0, 1.0, 1.0, 0.1),
        "shell_box": shell_box_mesh(1.0, 1.0, 1.0, 0.1),
        "cyl": cyl_mesh(0.5, 1.0, 24),
        "sphere": sphere_mesh(0.5, 24),
        "cone": cone_mesh(0.5, 1.0, 24),
    }
    primitive_report: dict[str, Any] = {}
    inverted_primitives: list[str] = []
    for name, m in primitives.items():
        st = mesh_stats(m)
        sv = round(_signed_volume_raw(m), 6)
        chk = check_mesh_contract(m)
        if sv < 0:
            inverted_primitives.append(name)
        primitive_report[name] = {
            "vertices": st["vertices"],
            "triangles": st["triangles"],
            "watertight": st["watertight"],
            "reported_volume": st["volume"],
            "signed_volume": sv,
            "outward_oriented": sv > 0,
            "contract_verdict": chk["verdict"],
        }

    # Test composite volume cancellation bug when combining sphere + cyl directly as-is
    raw_composite = Mesh(kind="raw-probe")
    raw_composite.add(cyl_mesh(0.5, 1.0, 24), (0.0, 0.0, 0.0))
    raw_composite.add(sphere_mesh(0.5, 24), (0.0, 0.0, 1.0))
    expected_sum = round(abs(_signed_volume_raw(cyl_mesh(0.5, 1.0, 24))) + abs(_signed_volume_raw(sphere_mesh(0.5, 24))), 6)
    actual_raw_vol = mesh_stats(raw_composite)["volume"]

    # Test scene lane as-is with a humanoid character prompt
    prompt = "Parametric 3D human character turnaround sheet with front, side, and three-quarter views"
    routed_skill = factory_scene.route_skill(prompt)
    scene_res = factory_scene.render_scene(prompt)

    return {
        "factory_root": str(FACTORY_ROOT),
        "mesh_doctor": model_doctor(),
        "primitives": primitive_report,
        "inverted_winding_primitives": inverted_primitives,
        "composite_volume_bug": {
            "expected_volume_sum": expected_sum,
            "actual_as_is_volume": actual_raw_vol,
            "volume_lost": round(expected_sum - actual_raw_vol, 6),
        },
        "scene_probe": {
            "prompt": prompt,
            "available_skills": list(factory_scene.SCENE_SKILLS),
            "routed_skill": routed_skill,
            "has_humanoid_or_turnaround_skill": routed_skill in ("human", "humanoid", "turnaround", "character"),
            "verdict": scene_res["verdict"],
            "offline_safe": scene_res["offline_safe"],
        },
    }
