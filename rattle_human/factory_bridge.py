"""Bridge to the upgraded software-factory lanes (v3).

Imports and re-exports the upstream pure-stdlib ``software_factory`` modules
directly (zero duplicated mesh/subdiv/GLB/rigging/render workarounds in
``rattle-human``):

- ``software_factory.mesh`` (fixed outward ``sphere_mesh``, primitives, transforms,
  ``MeshPart``, ``MaterialSpec``, ``export_obj_with_mtl``, ``export_glb``)
- ``software_factory.scene`` (public ``check_offline_safe``, ``register_scene_skill``,
  ``project_mesh_svg``, receipt helpers)
- ``software_factory.subdiv`` (Catmull-Clark semi-sharp creases, Loop subdiv,
  seamless human quad cage, smooth normals, MikkTSpace tangents)
- ``software_factory.materials`` (biophysical skin chromophores, ``PBRMaterial``,
  stdlib PNG codec, procedural skin/eye/hair/fabric texture bakers)
- ``software_factory.rigging`` (65-bone humanoid skeleton, geodesic skinning,
  DQS + PSD, 52 ARKit/FACS blendshapes, 10 expression presets)
- ``software_factory.render`` (calibrated studio cameras, 3-point ``LightRig``,
  pure-stdlib PBR rasterizer, offline zero-CDN WebGL2 PBR HTML5 viewer)
- ``software_factory.human`` (84-param ``HumanDNA``, NLP compiler, XPBD cloth
  drape, ``build_human_model``, ``build_photoreal_human_pack``)
- ``software_factory.visual_gates`` (G1-G7 quantitative proof gates, Rattle
  ``.rt`` verdict mirror, Receipt v2.0, ``PROOF.md``)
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
    repo_root = Path(__file__).resolve().parents[1]
    candidates.append(repo_root.parent / "software-factory")
    candidates.append(Path.home() / "workspace" / "software-factory")

    for path in candidates:
        sf_dir = path / "software_factory"
        if (sf_dir / "mesh.py").is_file() and (sf_dir / "scene.py").is_file():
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

# Import and re-export all upgraded upstream software_factory lanes
from software_factory import human  # noqa: E402
from software_factory import materials  # noqa: E402
from software_factory import mesh  # noqa: E402
from software_factory import proof  # noqa: E402
from software_factory import render  # noqa: E402
from software_factory import rigging  # noqa: E402
from software_factory import scene  # noqa: E402
from software_factory import subdiv  # noqa: E402
from software_factory import visual_gates  # noqa: E402

# Backward-compatible module aliases
factory_mesh = mesh
factory_scene = scene
factory_subdiv = subdiv
factory_materials = materials
factory_rigging = rigging
factory_render = render
factory_human = human
factory_visual_gates = visual_gates

# Re-export key mesh symbols directly from upstream software_factory.mesh
Mesh = mesh.Mesh
Vec = mesh.Vec
Tri = mesh.Tri
MeshPart = mesh.MeshPart
MaterialSpec = mesh.MaterialSpec
box_mesh = mesh.box_mesh
beveled_box_mesh = mesh.beveled_box_mesh
shell_box_mesh = mesh.shell_box_mesh
cyl_mesh = mesh.cyl_mesh
sphere_mesh = mesh.sphere_mesh
cone_mesh = mesh.cone_mesh
ellipsoid_mesh = mesh.ellipsoid_mesh
frustum_mesh = mesh.frustum_mesh
elliptical_frustum_mesh = mesh.elliptical_frustum_mesh
capsule_mesh = mesh.capsule_mesh
signed_volume = mesh.signed_volume
orient_outward = mesh.orient_outward
count_non_manifold_edges = mesh.count_non_manifold_edges
translate_mesh = mesh.translate_mesh
scale_mesh = mesh.scale_mesh
rotate_mesh = mesh.rotate_mesh
mirror_mesh = mesh.mirror_mesh
part_mesh_stats = mesh.part_mesh_stats
merge_parts = mesh.merge_parts
compute_vertex_normals = mesh.compute_vertex_normals
export_stl = mesh.export_stl
export_obj = mesh.export_obj
export_obj_with_mtl = mesh.export_obj_with_mtl
export_glb = mesh.export_glb
mesh_stats = mesh.mesh_stats
check_mesh_contract = mesh.check_mesh_contract
eval_pipe = mesh.eval_pipe
model_doctor = mesh.model_doctor
hex_to_srgb = mesh.hex_to_srgb
srgb_to_hex = mesh.srgb_to_hex


def probe_factory_lanes() -> dict[str, Any]:
    """Probe the upgraded upstream ``software_factory`` lanes and verify fixes & capabilities."""
    primitives = {
        "box": box_mesh(1.0, 1.0, 1.0),
        "beveled_box": beveled_box_mesh(1.0, 1.0, 1.0, 0.1),
        "shell_box": shell_box_mesh(1.0, 1.0, 1.0, 0.1),
        "cyl": cyl_mesh(0.5, 1.0, 24),
        "sphere": sphere_mesh(0.5, 24),
        "cone": cone_mesh(0.5, 1.0, 24),
        "ellipsoid": ellipsoid_mesh(0.4, 0.5, 0.6, 20),
        "frustum": frustum_mesh(0.5, 0.3, 1.0, 24),
        "elliptical_frustum": elliptical_frustum_mesh(0.5, 0.4, 0.3, 0.25, 1.0, 24),
        "capsule": capsule_mesh(0.25, 0.8, 20, 6),
    }
    primitive_report: dict[str, Any] = {}
    inverted_primitives: list[str] = []
    for name, m in primitives.items():
        st = mesh_stats(m)
        sv = round(signed_volume(m), 6)
        chk = check_mesh_contract(m)
        outward = sv > 0.0
        if not outward:
            inverted_primitives.append(name)
        primitive_report[name] = {
            "vertices": st["vertices"],
            "triangles": st["triangles"],
            "watertight": st["watertight"],
            "reported_volume": st["volume"],
            "signed_volume": sv,
            "outward_oriented": outward,
            "contract_verdict": chk["verdict"],
        }

    # Verify composite cyl + sphere has zero volume loss (Bug M-1 fixed upstream!)
    cyl = cyl_mesh(0.5, 1.0, 24)
    sph = sphere_mesh(0.5, 24)
    raw_composite = Mesh(kind="raw-probe")
    raw_composite.add(cyl, (0.0, 0.0, 0.0))
    raw_composite.add(sph, (0.0, 0.0, 1.0))
    expected_sum = round(abs(signed_volume(cyl)) + abs(signed_volume(sph)), 6)
    actual_raw_vol = mesh_stats(raw_composite)["volume"]
    volume_lost = round(expected_sum - actual_raw_vol, 6)

    # Verify check_mesh_contract actively rejects intentionally inward-wound meshes
    inverted_sphere = Mesh(
        vertices=list(sph.vertices),
        triangles=[(a, c, b) for a, b, c in sph.triangles],
        kind="inverted-sphere-probe",
        dims=sph.dims,
    )
    inverted_chk = check_mesh_contract(inverted_sphere)
    inward_rejection_enforced = bool(
        signed_volume(inverted_sphere) < 0.0 and inverted_chk["verdict"] == "rejected"
    )

    # Probe upstream v3 capabilities across all upgraded lanes
    upstream_capabilities = {
        "subdiv": bool(
            callable(getattr(subdiv, "catmull_clark_subdivide", None))
            and callable(getattr(subdiv, "build_seamless_human_cage", None))
            and callable(getattr(subdiv, "compute_mikktspace_tangents", None))
        ),
        "materials": bool(
            hasattr(materials, "PBRMaterial")
            and callable(getattr(materials, "bake_skin_texture_set", None))
            and callable(getattr(materials, "encode_png_rgba", None))
        ),
        "rigging_65_facs_52": bool(
            getattr(rigging, "HUMANOID_BONE_COUNT", 0) == 65
            and len(getattr(rigging, "FACS_52_NAMES", ())) == 52
            and callable(getattr(rigging, "build_humanoid_skeleton", None))
            and callable(getattr(rigging, "apply_pose_dqs", None))
        ),
        "render_pbr_webgl2": bool(
            callable(getattr(render, "render_parts_to_png", None))
            and callable(getattr(render, "build_webgl2_pbr_viewer", None))
        ),
        "human_lane": bool(
            callable(getattr(human, "build_human_model", None))
            and callable(getattr(human, "build_photoreal_human_pack", None))
            and callable(getattr(human, "compile_sentence_to_dna", None))
        ),
        "visual_gates": bool(
            callable(getattr(visual_gates, "evaluate_human_pack_gates", None))
            and callable(getattr(visual_gates, "render_human_proof_md", None))
            and callable(getattr(visual_gates, "run_adversarial_human_gate_suite", None))
        ),
        "export_glb": bool(callable(getattr(mesh, "export_glb", None))),
    }

    # Probe scene lane public APIs
    prompt = "Parametric 3D human character turnaround sheet with front, side, and three-quarter views"
    routed_skill = scene.route_skill(prompt)
    scene_res = scene.render_scene(prompt)

    return {
        "factory_root": str(FACTORY_ROOT),
        "mesh_doctor": model_doctor(),
        "human_doctor": human.human_doctor(),
        "primitives": primitive_report,
        "inverted_winding_primitives": inverted_primitives,
        "composite_volume_bug": {
            "expected_volume_sum": expected_sum,
            "actual_as_is_volume": actual_raw_vol,
            "volume_lost": volume_lost,
        },
        "inward_rejection_enforced": inward_rejection_enforced,
        "upstream_capabilities": upstream_capabilities,
        "scene_probe": {
            "prompt": prompt,
            "available_skills": list(scene.SCENE_SKILLS),
            "routed_skill": routed_skill,
            "verdict": scene_res["verdict"],
            "offline_safe": scene_res["offline_safe"],
            "check_offline_safe_public": callable(getattr(scene, "check_offline_safe", None)),
            "register_scene_skill_public": callable(getattr(scene, "register_scene_skill", None)),
            "project_mesh_svg_public": callable(getattr(scene, "project_mesh_svg", None)),
        },
    }


__all__ = [
    "FACTORY_ROOT",
    "MaterialSpec",
    "Mesh",
    "MeshPart",
    "Tri",
    "Vec",
    "beveled_box_mesh",
    "box_mesh",
    "capsule_mesh",
    "check_mesh_contract",
    "compute_vertex_normals",
    "cone_mesh",
    "count_non_manifold_edges",
    "cyl_mesh",
    "ellipsoid_mesh",
    "elliptical_frustum_mesh",
    "eval_pipe",
    "export_glb",
    "export_obj",
    "export_obj_with_mtl",
    "export_stl",
    "factory_human",
    "factory_materials",
    "factory_mesh",
    "factory_render",
    "factory_rigging",
    "factory_scene",
    "factory_subdiv",
    "factory_visual_gates",
    "frustum_mesh",
    "hex_to_srgb",
    "human",
    "locate_software_factory",
    "materials",
    "merge_parts",
    "mesh",
    "mesh_stats",
    "mirror_mesh",
    "model_doctor",
    "orient_outward",
    "part_mesh_stats",
    "probe_factory_lanes",
    "proof",
    "render",
    "rigging",
    "rotate_mesh",
    "scale_mesh",
    "scene",
    "shell_box_mesh",
    "signed_volume",
    "sphere_mesh",
    "srgb_to_hex",
    "subdiv",
    "translate_mesh",
    "visual_gates",
]
