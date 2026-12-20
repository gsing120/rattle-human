# Factory Lane Gaps Discovered (`software_factory/mesh.py` & `software_factory/scene.py`)

This report records every bug and missing capability found by using
`~/workspace/software-factory/software_factory/mesh.py` and
`~/workspace/software-factory/software_factory/scene.py` **as-is first** while
building `rattle-human`, along with the minimal local additions implemented in
this repo that should be upstreamed to `software-factory`.

Reproduce the baseline probe directly with:

```bash
python3 -m rattle_human probe-factory
```

---

## 1. What Worked As-Is From the Factory Lanes

- **`software_factory.mesh`**:
  - Core `Mesh(vertices, triangles, kind, dims)` container and `Mesh.add(other, offset)`.
  - Watertight primitives: `box_mesh`, `beveled_box_mesh`, `cyl_mesh`, `cone_mesh` (all outward-oriented and manifold).
  - `mesh_stats(mesh)` and `check_mesh_contract(mesh, max_triangles=...)` for edge-manifold watertightness and triangle budgets.
  - `export_stl(mesh, path)` for deterministic binary STL output.
- **`software_factory.scene`**:
  - Rattle contract + `.rt` verdict core architecture (`contracts/rattle-*.md`, `rattle-*/src/lib.rt`, Python mirror).
  - Offline-safe zero-CDN HTML5 + inline SVG pattern and canonical SHA-256 / HMAC-SHA256 receipt verification design.

---

## 2. Bugs Found in Factory Lanes As-Is

### Bug M-1 (High): `sphere_mesh()` has inverted (inward-pointing) triangle winding
- **Where**: `software_factory/mesh.py` (`sphere_mesh`, lines 142–168).
- **Evidence**: Probing `sphere_mesh(0.5, 24)` gives `signed_volume = -0.508819` (`outward_oriented = False`), while `cyl_mesh`, `box_mesh`, `beveled_box_mesh`, and `cone_mesh` all have positive signed volume.
- **Impact**:
  1. `mesh_stats()` takes `abs(volume)`, so `check_mesh_contract(sphere_mesh(0.5))` falsely returns `verdict = "win"` even though exported STL normals point inward (causing inside-out rendering / back-face culling holes in 3D viewers).
  2. Combining `cyl_mesh(0.5, 1.0)` (`+0.776457`) and `sphere_mesh(0.5)` (`-0.508819`) via `Mesh.add()` silently **subtracts** the sphere volume: `mesh_stats()` reports `0.267638` instead of `1.285276` (`1.017638` volume lost!).
  3. Even `software_factory/scene.py` had to work around this privately with `_signed_volume()` and `_orient_outward()` (lines 325–345).
- **Local workaround**: `rattle_human/mesh_ext.py` provides `signed_volume()` and `orient_outward()` and enforces `outward_oriented == True` per part.
- **Upstream fix**: Fix pole/quad triangle winding in `sphere_mesh()`, expose `signed_volume()` & `orient_outward()` in `mesh.py`, and fail `check_mesh_contract()` when signed volume is non-positive.

---

## 3. Missing Features in `software_factory/mesh.py` (Candidates to Upstream)

| ID | Category | Missing Feature | Why Needed for `rattle-human` | Local Minimal Addition (`rattle_human/mesh_ext.py`) |
|---|---|---|---|---|
| **M-2** | Primitives | **Ellipsoid** (`ellipsoid_mesh(rx, ry, rz)`) | Cranium, jaw, hair volume, eyes, ears, organic head shaping | `ellipsoid_mesh()` built on `orient_outward(sphere_mesh(1.0))` + non-uniform scale |
| **M-3** | Primitives | **Tapered cylinder / frustum & elliptical frustum** (`frustum_mesh`, `elliptical_frustum_mesh`) | Tapered upper arms, forearms, thighs, calves, neck, chest/waist/pelvis torso cross-sections (`cyl_mesh` has uniform circular radius; `cone_mesh` tapers to a point) | `elliptical_frustum_mesh()` & `frustum_mesh()` (watertight, outward-oriented) |
| **M-4** | Transforms | **Python transform API** (`translate_mesh`, `scale_mesh`, `rotate_mesh`, `mirror_mesh`) | `mesh.py` only supports `translate`/`scale` inside string `eval_pipe()`, has **no rotation at all**, and `scale` does not flip triangle winding on negative scale/reflection | `translate_mesh()`, `scale_mesh()` (winding-safe), `rotate_mesh()`, `mirror_mesh()`, plus SO(3) Rodrigues limb alignment in `character.py` |
| **M-5** | Multi-part | **Named sub-meshes & per-part contract stats** (`MeshPart`, `part_mesh_stats`) | `Mesh.add()` flattens all parts into one anonymous vertex/triangle list, losing part boundaries, anatomical group names, and per-part watertight diagnostics | `MeshPart`, `part_mesh_stats()`, `count_non_manifold_edges()`, `merge_parts()` |
| **M-6** | Materials | **Color / PBR material metadata** (`MaterialSpec`) | Skin tone, hair/eye color, and 5 outfit color variants cannot be represented on `Mesh` | `MaterialSpec(name, color_hex, roughness, metallic)` with sRGB & linear RGBA helpers |
| **M-7** | Export | **Multi-part OBJ + MTL with normals** | `export_obj()` emits only flat `v`/`f` lines with no `o`/`g` part groups, no `vn` normals, and no `mtllib`/`usemtl` colors | `export_obj_with_mtl()` + `compute_vertex_normals()` |
| **M-8** | Export | **Built-in binary glTF 2.0 (`.glb`) export** | `model_doctor()` routes GLB exclusively to the optional external GPL Sculta engine, leaving zero-dep MIT pipelines without GLB | `export_glb()` in pure Python stdlib (`struct` + `json`), Z-up → glTF Y-up conversion, multi-part nodes, PBR materials, `extras` metadata |
| **M-9** | Rigging | **Joint / skeleton metadata** | Character consistency and future animation/rigging require named joint positions and parent-child hierarchy | `joints` dict in `CharacterBuild` & `mesh_stats.json` |

### Additional `mesh.py` Nice-to-Haves Not Implemented Locally (Future Factory Work)
- **Capsule primitive** (`capsule_mesh`) and **lofted cross-section / spline skinning** for smoother organic body transitions without visible joint seams.
- **Vertex-color / UV texture coordinate** (`vt` / `TEXCOORD_0`) support for detailed facial textures and clothing patterns.
- **Skeletal skinning** (`JOINTS_0`, `WEIGHTS_0`, glTF `skins`) so exported GLBs can be posed directly in Blender/Three.js without rigid-part detachment.

---

## 4. Missing Features in `software_factory/scene.py` (Candidates to Upstream)

| ID | Category | Missing Feature | Evidence / Impact | Local Minimal Addition (`rattle_human/turnaround.py` & `contract.py`) |
|---|---|---|---|---|
| **S-1** | Extensibility | **No custom skill registration / plugin API** | `SCENE_SKILLS` and `_SVG_RENDERERS` are hardcoded to 7 skills; feeding a humanoid turnaround prompt to `route_skill()` falls back to `"teardown"` (a 4-layer electronics box diagram) | Dedicated `rattle_human.turnaround` renderer & `rattle_human.contract` |
| **S-2** | 3D Rendering | **No true 3D `Mesh` camera projection to SVG** | `scene.py` draws hand-coded 2D SVG shapes and `_iso_prism` boxes separate from its 3D `Mesh`; it cannot project arbitrary `MeshPart` triangles from front/side/3/4 cameras with depth sorting & shading | `_project_view_polygons()`: orthographic camera basis (`yaw_deg`), back-face culling, painter's algorithm depth sort, Lambertian shading |
| **S-3** | Layout | **No multi-view turnaround layout & proportion rulers** | Character design requires synchronized Front (`0°`), Three-Quarter (`38°`), and Side (`90°`) views aligned on shared landmark rulers (crown/chin/shoulder/waist/hip/knee/ground) | `render_turnaround_svg()` 3-panel aligned orthographic layout + outfit swatch strip + 10 expression portrait cards |
| **S-4** | Interactivity | **No parametric state / variant switcher in HTML viewer** | `scene.py`'s `_build_html_viewer()` only supports an explode slider and animation pause button; no outfit palette switcher or expression inspector | `render_turnaround_html()` with live `data-mat`/`data-shade` 5-outfit re-shading, 10-expression selector, saved slider readout, and per-part stats table |
| **S-5** | Shared Utilities | **Receipt & offline-safety validators are private or hardcoded to `rattle-scene`** | `_check_offline_safe()`, `_canonical_json_bytes()`, and `_sha256_bytes()` are private (`_`-prefixed), and `verify_scene_receipt()` rejects any `tool != "rattle-scene"` | Reusable `check_offline_safe()`, `build_character_receipt()`, `verify_character_receipt()` in `rattle_human` |

---

## 5. Recommended Upstream Priority Order for `software-factory`

1. **Fix `sphere_mesh()` winding + add `signed_volume()` / `orient_outward()` + enforce positive signed volume in `check_mesh_contract()`** (fixes a real silent correctness bug affecting any composite mesh).
2. **Add Python transform API (`translate_mesh`, `scale_mesh`, `rotate_mesh`, `mirror_mesh`) and `ellipsoid_mesh` / `frustum_mesh` / `elliptical_frustum_mesh`** to `software_factory/mesh.py`.
3. **Add `MeshPart`, `MaterialSpec`, `export_obj_with_mtl()`, and stdlib `export_glb()`** to `software_factory/mesh.py` so every factory lane gets multi-part colored glTF 2.0 out of the box with zero external dependencies.
4. **Extract public `project_mesh_svg()`, `check_offline_safe()`, and generic receipt signing/verification** into `software_factory/scene.py` (or a shared helper module) plus a skill-registration hook.
