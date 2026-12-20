"""Minimal local additions on top of software_factory.mesh (candidates to upstream).

Every function in this module corresponds to a concrete factory gap documented in
``GAPS.md``:
1. Winding verification & outward orientation (works around factory ``sphere_mesh`` inverted winding).
2. Primitives: ``ellipsoid_mesh``, ``frustum_mesh``, ``elliptical_frustum_mesh``.
3. Python-API transforms: ``translate_mesh``, ``scale_mesh``, ``rotate_mesh``, ``mirror_mesh``.
4. Named multi-part containers (``MeshPart``, ``MaterialSpec``) & per-part watertight stats.
5. Exports: multi-part OBJ + MTL with normals, and binary glTF 2.0 (``.glb``) with PBR colors.
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .factory_bridge import (
    Mesh,
    Tri,
    Vec,
    check_mesh_contract,
    mesh_stats,
    sphere_mesh,
)


# ---------------------------------------------------------------------------
# Winding & orientation helpers
# ---------------------------------------------------------------------------

def signed_volume(mesh: Mesh) -> float:
    """Compute signed volume of a closed triangle mesh (positive = outward normals)."""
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


def orient_outward(mesh: Mesh) -> Mesh:
    """Return a copy of ``mesh`` guaranteed to have positive outward triangle winding."""
    verts = list(mesh.vertices)
    if signed_volume(mesh) < 0.0:
        tris = [(a, c, b) for a, b, c in mesh.triangles]
    else:
        tris = list(mesh.triangles)
    return Mesh(vertices=verts, triangles=tris, kind=mesh.kind, dims=mesh.dims)


def count_non_manifold_edges(mesh: Mesh) -> int:
    """Count edges not shared by exactly 2 triangles."""
    edges: dict[tuple[int, int], int] = {}
    for a, b, c in mesh.triangles:
        for u, v in ((a, b), (b, c), (c, a)):
            key = (min(u, v), max(u, v))
            edges[key] = edges.get(key, 0) + 1
    return sum(1 for count in edges.values() if count != 2)


# ---------------------------------------------------------------------------
# Transform helpers (missing from software_factory.mesh Python API)
# ---------------------------------------------------------------------------

def translate_mesh(mesh: Mesh, dx: float, dy: float, dz: float) -> Mesh:
    return Mesh(
        vertices=[(x + dx, y + dy, z + dz) for x, y, z in mesh.vertices],
        triangles=list(mesh.triangles),
        kind=mesh.kind,
        dims=mesh.dims,
    )


def scale_mesh(mesh: Mesh, sx: float, sy: float, sz: float) -> Mesh:
    """Scale mesh along (x, y, z), flipping winding if reflection (negative determinant)."""
    verts = [(x * sx, y * sy, z * sz) for x, y, z in mesh.vertices]
    if sx * sy * sz < 0.0:
        tris = [(a, c, b) for a, b, c in mesh.triangles]
    else:
        tris = list(mesh.triangles)
    return Mesh(vertices=verts, triangles=tris, kind=mesh.kind, dims=mesh.dims)


def rotate_mesh(mesh: Mesh, rx_deg: float = 0.0, ry_deg: float = 0.0, rz_deg: float = 0.0) -> Mesh:
    """Rotate mesh around X, then Y, then Z axes (angles in degrees)."""
    rx = math.radians(rx_deg)
    ry = math.radians(ry_deg)
    rz = math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    out: list[Vec] = []
    for x, y, z in mesh.vertices:
        if rx_deg:
            y, z = y * cx - z * sx, y * sx + z * cx
        if ry_deg:
            x, z = x * cy + z * sy, -x * sy + z * cy
        if rz_deg:
            x, y = x * cz - y * sz, x * sz + y * cz
        out.append((x, y, z))
    return Mesh(vertices=out, triangles=list(mesh.triangles), kind=mesh.kind, dims=mesh.dims)


def mirror_mesh(mesh: Mesh, axis: str = "x") -> Mesh:
    """Mirror mesh across the plane perpendicular to ``axis`` ('x', 'y', or 'z')."""
    ax = axis.lower()
    if ax == "x":
        return scale_mesh(mesh, -1.0, 1.0, 1.0)
    if ax == "y":
        return scale_mesh(mesh, 1.0, -1.0, 1.0)
    if ax == "z":
        return scale_mesh(mesh, 1.0, 1.0, -1.0)
    raise ValueError(f"axis must be 'x', 'y', or 'z', got {axis!r}")


# ---------------------------------------------------------------------------
# Additional watertight primitives (candidates to upstream to software_factory.mesh)
# ---------------------------------------------------------------------------

def ellipsoid_mesh(rx: float, ry: float, rz: float, segments: int = 20) -> Mesh:
    """Watertight outward-oriented ellipsoid built from factory ``sphere_mesh``."""
    if rx <= 0 or ry <= 0 or rz <= 0:
        raise ValueError("ellipsoid radii must be positive")
    unit = orient_outward(sphere_mesh(1.0, segments=segments))
    scaled = scale_mesh(unit, rx, ry, rz)
    scaled.kind = "ellipsoid"
    scaled.dims = (rx, ry, rz)
    return scaled


def elliptical_frustum_mesh(
    rx_bottom: float,
    ry_bottom: float,
    rx_top: float,
    ry_top: float,
    height: float,
    segments: int = 20,
) -> Mesh:
    """Watertight outward-oriented tapered elliptical cylinder centered at origin along Z."""
    if min(rx_bottom, ry_bottom, rx_top, ry_top, height) <= 0:
        raise ValueError("frustum dimensions must be positive")
    if segments < 6:
        raise ValueError("segments must be >= 6")
    mesh = Mesh(kind="elliptical-frustum", dims=(rx_bottom, ry_bottom, rx_top, ry_top, height))
    hz = height / 2.0
    for i in range(segments):
        a = 2.0 * math.pi * i / segments
        ca, sa = math.cos(a), math.sin(a)
        mesh.vertices.append((rx_bottom * ca, ry_bottom * sa, -hz))
        mesh.vertices.append((rx_top * ca, ry_top * sa, hz))
    bottom = len(mesh.vertices)
    mesh.vertices.append((0.0, 0.0, -hz))
    top = len(mesh.vertices)
    mesh.vertices.append((0.0, 0.0, hz))

    for i in range(segments):
        j = (i + 1) % segments
        mesh.triangles.append((2 * i, 2 * j, 2 * j + 1))
        mesh.triangles.append((2 * i, 2 * j + 1, 2 * i + 1))
        mesh.triangles.append((bottom, 2 * j, 2 * i))
        mesh.triangles.append((top, 2 * i + 1, 2 * j + 1))
    return mesh


def frustum_mesh(r_bottom: float, r_top: float, height: float, segments: int = 20) -> Mesh:
    """Watertight outward-oriented circular tapered cylinder centered at origin along Z."""
    m = elliptical_frustum_mesh(r_bottom, r_bottom, r_top, r_top, height, segments=segments)
    m.kind = "frustum"
    m.dims = (r_bottom, r_top, height)
    return m


# ---------------------------------------------------------------------------
# Multi-part & material metadata
# ---------------------------------------------------------------------------

def hex_to_srgb(color_hex: str) -> tuple[float, float, float]:
    h = color_hex.strip().lstrip("#")
    if len(h) != 6:
        raise ValueError(f"expected 6-digit hex color, got {color_hex!r}")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def _srgb_channel_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


@dataclass(frozen=True)
class MaterialSpec:
    name: str
    color_hex: str
    roughness: float = 0.72
    metallic: float = 0.0

    def srgb_rgb(self) -> tuple[float, float, float]:
        return hex_to_srgb(self.color_hex)

    def linear_rgba(self) -> list[float]:
        r, g, b = self.srgb_rgb()
        return [
            round(_srgb_channel_to_linear(r), 6),
            round(_srgb_channel_to_linear(g), 6),
            round(_srgb_channel_to_linear(b), 6),
            1.0,
        ]


@dataclass
class MeshPart:
    name: str
    category: str
    material: str
    mesh: Mesh


def part_mesh_stats(part: MeshPart, *, max_triangles: int = 200_000) -> dict[str, Any]:
    """Compute per-part watertight stats using software_factory.mesh.check_mesh_contract."""
    contract = check_mesh_contract(part.mesh, max_triangles=max_triangles)
    st = contract["stats"]
    sv = round(signed_volume(part.mesh), 6)
    non_manifold = count_non_manifold_edges(part.mesh)
    xs = [v[0] for v in part.mesh.vertices] or [0.0]
    ys = [v[1] for v in part.mesh.vertices] or [0.0]
    zs = [v[2] for v in part.mesh.vertices] or [0.0]
    verdict = "win" if (contract["verdict"] == "win" and sv > 0.0 and non_manifold == 0) else "rejected"
    return {
        "name": part.name,
        "category": part.category,
        "material": part.material,
        "vertices": st["vertices"],
        "triangles": st["triangles"],
        "watertight": bool(st["watertight"]),
        "non_manifold_edges": non_manifold,
        "signed_volume": sv,
        "volume": st["volume"],
        "outward_oriented": sv > 0.0,
        "bbox": st["bbox"],
        "bounds_min": [round(min(xs), 4), round(min(ys), 4), round(min(zs), 4)],
        "bounds_max": [round(max(xs), 4), round(max(ys), 4), round(max(zs), 4)],
        "verdict": verdict,
    }


def merge_parts(parts: list[MeshPart], *, kind: str = "rattle-human") -> Mesh:
    """Merge outward-oriented parts into one composite factory ``Mesh``."""
    composite = Mesh(kind=kind)
    for part in parts:
        composite.add(orient_outward(part.mesh))
    return composite


# ---------------------------------------------------------------------------
# Smooth vertex normals helper
# ---------------------------------------------------------------------------

def compute_vertex_normals(mesh: Mesh) -> list[Vec]:
    accum = [[0.0, 0.0, 0.0] for _ in range(len(mesh.vertices))]
    for a, b, c in mesh.triangles:
        ax, ay, az = mesh.vertices[a]
        bx, by, bz = mesh.vertices[b]
        cx, cy, cz = mesh.vertices[c]
        ux, uy, uz = bx - ax, by - ay, bz - az
        vx, vy, vz = cx - ax, cy - ay, cz - az
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        for idx in (a, b, c):
            accum[idx][0] += nx
            accum[idx][1] += ny
            accum[idx][2] += nz
    normals: list[Vec] = []
    for nx, ny, nz in accum:
        length = math.sqrt(nx * nx + ny * ny + nz * nz)
        if length > 1e-12:
            normals.append((nx / length, ny / length, nz / length))
        else:
            normals.append((0.0, 0.0, 1.0))
    return normals


# ---------------------------------------------------------------------------
# Multi-part OBJ + MTL export
# ---------------------------------------------------------------------------

def export_obj_with_mtl(
    parts: list[MeshPart],
    materials: dict[str, MaterialSpec],
    obj_path: Path,
) -> tuple[Path, Path]:
    """Export multi-part OBJ with smooth normals and companion MTL material library."""
    obj_path = Path(obj_path)
    obj_path.parent.mkdir(parents=True, exist_ok=True)
    mtl_path = obj_path.with_suffix(".mtl")

    # Write MTL
    mtl_lines = ["# rattle-human material library"]
    for mat_name in sorted(materials):
        mat = materials[mat_name]
        r, g, b = mat.srgb_rgb()
        mtl_lines.extend([
            f"newmtl {mat.name}",
            f"Ka {r * 0.15:.4f} {g * 0.15:.4f} {b * 0.15:.4f}",
            f"Kd {r:.4f} {g:.4f} {b:.4f}",
            f"Ks {0.18 * (1.0 - mat.roughness):.4f} {0.18 * (1.0 - mat.roughness):.4f} {0.18 * (1.0 - mat.roughness):.4f}",
            f"Ns {max(8.0, (1.0 - mat.roughness) * 128.0):.1f}",
            "d 1.0",
            "illum 2",
            "",
        ])
    mtl_path.write_text("\n".join(mtl_lines), encoding="utf-8")

    # Write OBJ
    obj_lines = [
        "# rattle-human multi-part parametric character export",
        f"mtllib {mtl_path.name}",
    ]
    v_offset = 0
    for part in parts:
        m = orient_outward(part.mesh)
        normals = compute_vertex_normals(m)
        obj_lines.append(f"o {part.name}")
        obj_lines.append(f"g {part.category}")
        if part.material in materials:
            obj_lines.append(f"usemtl {part.material}")
        for x, y, z in m.vertices:
            obj_lines.append(f"v {x:.6f} {y:.6f} {z:.6f}")
        for nx, ny, nz in normals:
            obj_lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}")
        for a, b, c in m.triangles:
            ia, ib, ic = a + 1 + v_offset, b + 1 + v_offset, c + 1 + v_offset
            obj_lines.append(f"f {ia}//{ia} {ib}//{ib} {ic}//{ic}")
        v_offset += len(m.vertices)

    obj_path.write_text("\n".join(obj_lines) + "\n", encoding="utf-8")
    return obj_path, mtl_path


# ---------------------------------------------------------------------------
# Binary glTF 2.0 (GLB) export — pure Python stdlib
# ---------------------------------------------------------------------------

def _zup_to_gltf_yup(v: Vec) -> Vec:
    """Convert Z-up (+Y forward or -Y forward) to glTF 2.0 Y-up via -90 deg X rotation.

    det([[1, 0, 0], [0, 0, 1], [0, -1, 0]]) = +1, so outward winding is preserved.
    In our character convention: +X = left, -Y = front (face), +Z = up.
    Under (x, y, z) -> (x, z, -y): +X = left, +Y = up, +Z = front (standard glTF!).
    """
    return (v[0], v[2], -v[1])


def export_glb(
    parts: list[MeshPart],
    materials: dict[str, MaterialSpec],
    glb_path: Path,
    *,
    extras: dict[str, Any] | None = None,
) -> Path:
    """Export multi-part colored 3D character as a valid binary glTF 2.0 (.glb) file."""
    glb_path = Path(glb_path)
    glb_path.parent.mkdir(parents=True, exist_ok=True)

    mat_names = sorted(materials.keys())
    mat_index_map = {name: i for i, name in enumerate(mat_names)}
    gltf_materials: list[dict[str, Any]] = []
    for name in mat_names:
        mat = materials[name]
        gltf_materials.append({
            "name": mat.name,
            "pbrMetallicRoughness": {
                "baseColorFactor": mat.linear_rgba(),
                "metallicFactor": round(mat.metallic, 4),
                "roughnessFactor": round(mat.roughness, 4),
            },
        })

    bin_blob = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    gltf_meshes: list[dict[str, Any]] = []
    part_nodes: list[dict[str, Any]] = []

    def _append_buffer_view(raw: bytes, target: int) -> int:
        # 4-byte alignment
        while len(bin_blob) % 4 != 0:
            bin_blob.append(0)
        offset = len(bin_blob)
        bin_blob.extend(raw)
        bv_idx = len(buffer_views)
        buffer_views.append({
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len(raw),
            "target": target,
        })
        return bv_idx

    for part in parts:
        m = orient_outward(part.mesh)
        yup_verts = [_zup_to_gltf_yup(v) for v in m.vertices]
        yup_mesh = Mesh(vertices=yup_verts, triangles=m.triangles, kind=m.kind, dims=m.dims)
        yup_normals = compute_vertex_normals(yup_mesh)

        pos_bytes = bytearray()
        min_v = [float("inf"), float("inf"), float("inf")]
        max_v = [float("-inf"), float("-inf"), float("-inf")]
        for x, y, z in yup_verts:
            if x < min_v[0]:
                min_v[0] = x
            if y < min_v[1]:
                min_v[1] = y
            if z < min_v[2]:
                min_v[2] = z
            if x > max_v[0]:
                max_v[0] = x
            if y > max_v[1]:
                max_v[1] = y
            if z > max_v[2]:
                max_v[2] = z
            pos_bytes.extend(struct.pack("<3f", x, y, z))

        norm_bytes = bytearray()
        for nx, ny, nz in yup_normals:
            norm_bytes.extend(struct.pack("<3f", nx, ny, nz))

        idx_bytes = bytearray()
        for a, b, c in m.triangles:
            idx_bytes.extend(struct.pack("<3I", a, b, c))

        pos_bv = _append_buffer_view(bytes(pos_bytes), 34962)   # ARRAY_BUFFER
        norm_bv = _append_buffer_view(bytes(norm_bytes), 34962)  # ARRAY_BUFFER
        idx_bv = _append_buffer_view(bytes(idx_bytes), 34963)   # ELEMENT_ARRAY_BUFFER

        pos_acc = len(accessors)
        accessors.append({
            "bufferView": pos_bv,
            "componentType": 5126,  # FLOAT
            "count": len(yup_verts),
            "type": "VEC3",
            "min": [round(min_v[0], 6), round(min_v[1], 6), round(min_v[2], 6)],
            "max": [round(max_v[0], 6), round(max_v[1], 6), round(max_v[2], 6)],
        })
        norm_acc = len(accessors)
        accessors.append({
            "bufferView": norm_bv,
            "componentType": 5126,  # FLOAT
            "count": len(yup_normals),
            "type": "VEC3",
        })
        idx_acc = len(accessors)
        accessors.append({
            "bufferView": idx_bv,
            "componentType": 5125,  # UNSIGNED_INT
            "count": len(m.triangles) * 3,
            "type": "SCALAR",
        })

        prim: dict[str, Any] = {
            "attributes": {"POSITION": pos_acc, "NORMAL": norm_acc},
            "indices": idx_acc,
            "mode": 4,  # TRIANGLES
        }
        if part.material in mat_index_map:
            prim["material"] = mat_index_map[part.material]

        mesh_idx = len(gltf_meshes)
        gltf_meshes.append({"name": part.name, "primitives": [prim]})
        part_nodes.append({
            "name": part.name,
            "mesh": mesh_idx,
            "extras": {"category": part.category, "material": part.material},
        })

    # Pad BIN buffer to 4-byte boundary
    while len(bin_blob) % 4 != 0:
        bin_blob.append(0)

    root_node: dict[str, Any] = {
        "name": "rattle_human_root",
        "children": list(range(1, len(part_nodes) + 1)),
    }
    if extras:
        root_node["extras"] = extras

    gltf_doc: dict[str, Any] = {
        "asset": {
            "version": "2.0",
            "generator": "rattle-human (MIT stdlib glTF 2.0 exporter)",
        },
        "scene": 0,
        "scenes": [{"name": "character", "nodes": [0]}],
        "nodes": [root_node, *part_nodes],
        "meshes": gltf_meshes,
        "materials": gltf_materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_blob)}],
    }

    json_bytes = json.dumps(gltf_doc, separators=(",", ":"), sort_keys=True, ensure_ascii=True).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_length = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
    header = struct.pack("<3I", 0x46546C67, 2, total_length)  # 'glTF', version 2, total length
    json_chunk = struct.pack("<2I", len(json_bytes), 0x4E4F534A) + json_bytes  # 'JSON'
    bin_chunk = struct.pack("<2I", len(bin_blob), 0x004E4942) + bytes(bin_blob)  # 'BIN\0'

    glb_path.write_bytes(header + json_chunk + bin_chunk)
    return glb_path
