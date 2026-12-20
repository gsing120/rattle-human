"""Thin re-export module delegating directly to upstream ``software_factory.mesh``
and ``software_factory.subdiv``.

Zero duplicated mesh, subdivision, tangent, or GLB implementations live here;
every symbol is imported directly from the upgraded ``software-factory`` lanes.
"""

from __future__ import annotations

from .factory_bridge import (
    MaterialSpec,
    MeshPart,
    capsule_mesh,
    compute_vertex_normals,
    count_non_manifold_edges,
    ellipsoid_mesh,
    elliptical_frustum_mesh,
    export_glb,
    export_obj_with_mtl,
    frustum_mesh,
    hex_to_srgb,
    merge_parts,
    mirror_mesh,
    orient_outward,
    part_mesh_stats,
    rotate_mesh,
    scale_mesh,
    signed_volume,
    srgb_to_hex,
    subdiv as _subdiv,
    translate_mesh,
)

PolyMesh = _subdiv.PolyMesh
loft_poly_mesh = _subdiv.loft_poly_mesh
catmull_clark_step = _subdiv.catmull_clark_step
catmull_clark_subdivide = _subdiv.catmull_clark_subdivide
loop_subdivide = _subdiv.loop_subdivide
poly_to_tri_mesh = _subdiv.poly_to_tri_mesh
poly_to_mesh = _subdiv.poly_to_mesh
compute_smooth_normals = _subdiv.compute_smooth_normals
compute_mikktspace_tangents = _subdiv.compute_mikktspace_tangents

__all__ = [
    "MaterialSpec",
    "MeshPart",
    "PolyMesh",
    "capsule_mesh",
    "catmull_clark_step",
    "catmull_clark_subdivide",
    "compute_mikktspace_tangents",
    "compute_smooth_normals",
    "compute_vertex_normals",
    "count_non_manifold_edges",
    "ellipsoid_mesh",
    "elliptical_frustum_mesh",
    "export_glb",
    "export_obj_with_mtl",
    "frustum_mesh",
    "hex_to_srgb",
    "loft_poly_mesh",
    "loop_subdivide",
    "merge_parts",
    "mirror_mesh",
    "orient_outward",
    "part_mesh_stats",
    "poly_to_mesh",
    "poly_to_tri_mesh",
    "rotate_mesh",
    "scale_mesh",
    "signed_volume",
    "srgb_to_hex",
    "translate_mesh",
]
