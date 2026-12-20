# Factory Lane Gaps & Upstream Resolution Log (`software-factory` v3)

This document tracks every bug and missing capability originally discovered when
building `rattle-human` against `software-factory`, together with their
**upstream resolution** in `~/workspace/software-factory` verified live via:

```bash
python3 -m rattle_human probe-factory
```

---

## Status Summary: All Tracked Gaps Upstreamed & Verified

| ID | Category | Original Gap | Upstream Resolution in `software-factory` | Live Probe Status |
|---|---|---|---|---|
| **BUG-M1** | Winding / Correctness | `sphere_mesh()` had inverted (inward) winding (`signed_volume < 0`), causing composite `cyl + sphere` volume loss (`1.017638`) and silent inside-out normals | Fixed `sphere_mesh()` pole/quad winding in `software_factory/mesh.py`, exposed `signed_volume()` + `orient_outward()`, and enforced inward-winding rejection in `check_mesh_contract()` | **RESOLVED** (`sphere.outward_oriented=True`, `inverted_winding_primitives=[]`, `volume_lost=0.0`, `inward_rejection_enforced=True`) |
| **M-2** | Primitives | Missing `ellipsoid_mesh(rx, ry, rz)` & `capsule_mesh(...)` | Added watertight outward `ellipsoid_mesh` & `capsule_mesh` to `software_factory/mesh.py` | **RESOLVED** (`ellipsoid` & `capsule` contract `win`) |
| **M-3** | Primitives | Missing `frustum_mesh` & `elliptical_frustum_mesh` | Added watertight outward `frustum_mesh` & `elliptical_frustum_mesh` to `software_factory/mesh.py` | **RESOLVED** (`frustum` & `elliptical_frustum` contract `win`) |
| **M-4** | Transforms | Missing Python transform API (`translate_mesh`, `scale_mesh`, `rotate_mesh`, `mirror_mesh`) | Added winding-safe transform API directly to `software_factory/mesh.py` | **RESOLVED** (re-exported directly in `rattle_human/mesh_ext.py`) |
| **M-5** | Multi-part | Missing named `MeshPart`, `part_mesh_stats`, `count_non_manifold_edges`, `merge_parts` | Added `MeshPart` (with UVs, normals, tangents, skin weights, morph targets) and part stats to `software_factory/mesh.py` | **RESOLVED** (zero local copies in `rattle-human`) |
| **M-6** | Materials | Missing PBR material metadata & procedural textures | Added `MaterialSpec` in `mesh.py` plus full biophysical `PBRMaterial` + PNG codec + skin/eye/hair/fabric bakers in `software_factory/materials.py` | **RESOLVED** (`upstream_capabilities.materials=True`) |
| **M-7** | Export | Missing multi-part OBJ+MTL with smooth normals | Added `compute_vertex_normals` & `export_obj_with_mtl` in `software_factory/mesh.py` + `compute_smooth_normals` / `compute_mikktspace_tangents` in `software_factory/subdiv.py` | **RESOLVED** |
| **M-8** | Export | Missing built-in zero-dep binary glTF 2.0 (`.glb`) | Added full stdlib `export_glb` (skins, 52 morph targets, UVs, tangents, embedded PBR textures, extras) to `software_factory/mesh.py` | **RESOLVED** (`upstream_capabilities.export_glb=True`) |
| **M-9** | Rigging & Cloth | Missing skeleton, skinning weights, blendshapes, and cloth simulation | Added 65-bone humanoid `Skeleton`, geodesic skinning, DQS+PSD, 52 ARKit/FACS blendshapes in `software_factory/rigging.py`, plus XPBD cloth draping in `software_factory/human.py` | **RESOLVED** (`upstream_capabilities.rigging_65_facs_52=True`) |
| **S-1** | Extensibility | No custom skill registration hook in `scene.py` | Added public `register_scene_skill()` in `software_factory/scene.py` | **RESOLVED** (`scene_probe.register_scene_skill_public=True`) |
| **S-2** | 3D Rendering | No true 3D `Mesh` SVG projection or PBR software rasterizer | Added public `project_mesh_svg()` in `software_factory/scene.py` + full pure-stdlib PBR rasterizer (`render_parts_to_png`, 3-point `LightRig`, calibrated studio cameras) in `software_factory/render.py` | **RESOLVED** (`scene_probe.project_mesh_svg_public=True`, `upstream_capabilities.render_pbr_webgl2=True`) |
| **S-3** | Layout & Visual Gates | No quantitative visual proof gates or `PROOF.md` | Added G1–G7 visual & geometric proof gates, corneal catchlight proof, shading smoothness, CIE2000 skin chromaticity, Rattle `.rt` verdict mirror, and `PROOF.md` in `software_factory/visual_gates.py` | **RESOLVED** (`upstream_capabilities.visual_gates=True`) |
| **S-4** | Interactivity | No interactive zero-CDN 3D PBR viewer | Added offline zero-CDN WebGL2 PBR viewer (`build_webgl2_pbr_viewer`) in `software_factory/render.py` | **RESOLVED** (`upstream_capabilities.render_pbr_webgl2=True`) |
| **S-5** | Shared Utilities | Offline-safety & receipt helpers were private (`_`-prefixed) | Exposed public `check_offline_safe()`, `canonical_json_bytes()`, `sha256_bytes()`, `build_signed_receipt()`, and `verify_signed_receipt()` in `software_factory/scene.py` | **RESOLVED** (`scene_probe.check_offline_safe_public=True`) |

---

## Architecture Result in `rattle-human` v3

Because every bug and capability above has been upstreamed into `software-factory`:
- `rattle_human/mesh_ext.py` is now a pure thin re-export layer with **zero** duplicated mesh, subdivision, tangent, or GLB code.
- `rattle_human/turnaround.py` delegates offline safety directly to `software_factory.scene.check_offline_safe` and WebGL2 PBR viewing directly to `software_factory.render.build_webgl2_pbr_viewer`.
- `rattle_human/character.py` and `rattle_human/pack.py` build directly on `software_factory.human`, `software_factory.render`, and `software_factory.visual_gates`.
