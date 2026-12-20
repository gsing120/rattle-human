# Upstream Software-Factory Upgrades (`software_factory/mesh.py` & `software_factory/scene.py`)

This document specifies the upstream upgrades needed in `~/workspace/software-factory`
based on building **Rattle Human v2** (Catmull-Clark subdivided 7.5-head parametric humans,
smooth angle-weighted normals, organic PBR/SSS/hair/cloth shading, studio turnaround SVG,
and per-pixel Z-buffer HTML5 Canvas rendering) using pure Python 3.11+ standard library.

Every API design below is MIT-compatible, zero-dependency, deterministic, and backed by
reference implementations already proven in `rattle_human/mesh_ext.py` and
`rattle_human/turnaround.py`.

---

## 0. Baseline Status & Remaining Precision Bug (P0)

Probing the latest `~/workspace/software-factory` confirms that basic transforms, OBJ+MTL/GLB
export, and the `sphere_mesh()` outward-winding fix have landed upstream (`probe-factory` now
reports `inverted_winding_primitives = []`), while two core issues remain:

1. **Bug M-2 — `mesh_stats()` truncates realistic millimeter-scale volumes to `0.0` (`software_factory/mesh.py:222`)**:
   - `mesh_stats()` stores `"volume": round(abs(volume), 6)` and `check_mesh_contract()` checks
     `stats["volume"] <= 0`.
   - Any physically realistic small anatomical/mechanical part in meter units (e.g., an eye pupil
     of radius 3 mm has volume `~1.1e-7 m³`; an eyelid has `~4.0e-7 m³`) rounds to `0.0` and is
     falsely rejected despite being strictly watertight with positive signed volume.
   - **Fix**: Check raw unrounded `signed_volume > 0.0` inside `check_mesh_contract()` and
     keep adaptive precision (`round(v, 10)` when `0 < abs(v) < 1e-5`).
2. **Scene Lane Gap — Hardcoded 7 skills & 2D-only rendering (`software_factory/scene.py`)**:
   - `route_skill("Parametric 3D human character turnaround...")` still falls back to `"teardown"`,
     and `scene.py` has no real 3D camera projection, studio lighting, or smooth-shaded rendering.

---

## 1. Mesh Lane Upgrades (`software_factory/mesh.py`)

### U-1. Subdivision Surfaces & Lofted Control Cages

Current `software_factory/mesh.py` only emits flat-faceted low-poly primitives (`box`, `cyl`,
`sphere`, `cone`). Organic shapes (humans, animals, ergonomic hardware enclosures, garments)
require **Catmull-Clark** (for quad/mixed control cages) and **Loop** (for triangle meshes)
subdivision surfaces that preserve watertight manifoldness and outward orientation.

#### Proposed API Design

```python
@dataclass
class PolyMesh:
    """Manifold polygon/quad control cage for Catmull-Clark subdivision."""
    vertices: list[Vec] = field(default_factory=list)
    faces: list[tuple[int, ...]] = field(default_factory=list)  # CCW outward polygons (len >= 3)
    kind: str = "poly-mesh"
    dims: tuple[float, ...] = ()

def loft_poly_mesh(
    rings: list[list[Vec]],
    *,
    cap_bottom: bool = True,
    cap_top: bool = True,
    bottom_pole: Vec | None = None,
    top_pole: Vec | None = None,
    kind: str = "loft",
) -> PolyMesh:
    """Loft N closed cross-section rings (equal vertex count, CCW around loft axis)
    into a closed watertight PolyMesh ready for Catmull-Clark subdivision."""

def catmull_clark_step(poly: PolyMesh) -> PolyMesh:
    """One exact Catmull-Clark iteration: face points F, edge points E=(u+v+f0+f1)/4,
    vertex update V'=(F_avg + 2*R_avg + (n-3)*V)/n. Deterministic sorted edge ordering."""

def catmull_clark_subdivide(poly: PolyMesh, levels: int = 1) -> Mesh:
    """Apply `levels` Catmull-Clark iterations and triangulate quads along the shorter
    diagonal into a strictly watertight, outward-oriented triangle Mesh."""

def loop_subdivide(mesh: Mesh, levels: int = 1) -> Mesh:
    """Apply `levels` Loop subdivision iterations directly on a watertight triangle Mesh
    using exact C2 Loop vertex weights beta(n) and 3/8-1/8 edge stencil."""
```

#### Contract Invariants
- If input `PolyMesh` / `Mesh` is closed manifold (every undirected edge shared by 2 faces)
  and outward-oriented, output for any `levels >= 0` MUST satisfy:
  - `count_non_manifold_edges(out) == 0`
  - `signed_volume(out) > 0.0`
  - `len(loop_subdivide(m, k).triangles) == len(m.triangles) * (4 ** k)`
  - Byte-identical deterministic vertex/face ordering across runs.

---

### U-2. Smooth Shading & Angle-Weighted Vertex Normals

Current `export_obj()` emits only `v` and `f` with flat facets and no `vn` normals or `s`
smoothing groups. Smooth organic rendering (in Blender, Three.js, glTF viewers, and factory
SVG/Canvas renderers) requires smooth per-vertex normals with optional hard-edge crease angles.

#### Proposed API Design

```python
def signed_volume(mesh: Mesh) -> float:
    """Exact signed volume via divergence theorem (>0 means outward CCW winding)."""

def orient_outward(mesh: Mesh) -> Mesh:
    """Return a copy of `mesh` with guaranteed positive signed volume."""

def count_non_manifold_edges(mesh: Mesh) -> int:
    """Return count of edges not shared by exactly 2 triangles."""

def compute_vertex_normals(
    mesh: Mesh,
    *,
    weighting: Literal["angle", "area", "uniform"] = "angle",
    crease_angle_deg: float | None = None,
) -> list[Vec]:
    """Compute unit smooth vertex normals.
    - 'angle' (default): weights each incident triangle normal by the interior corner angle,
      eliminating pinching artifacts at polar caps and non-uniform aspect ratios.
    - 'crease_angle_deg': optional hard-edge split threshold for CAD/mechanical parts."""
```

#### Upstream Integration
- `export_obj()` should accept `smooth_normals: bool = True` and write `vn` + `s 1` + `f a//a b//b c//c`.
- `export_glb()` MUST populate the `NORMAL` vertex attribute on every primitive using
  `compute_vertex_normals()`.

---

### U-3. Multi-Part Containers, Rich PBR / Organic Materials & Stdlib GLB Export

Current `Mesh.add()` merges all parts into an anonymous soup, losing part boundaries,
anatomical/mechanical hierarchy, and materials. Meanwhile, GLB export currently routes only to
an optional external GPL Sculta binary.

#### Proposed API Design

```python
@dataclass(frozen=True)
class MaterialSpec:
    """PBR metallic-roughness material extended with organic/studio shading cues."""
    name: str
    color_hex: str
    roughness: float = 0.72
    metallic: float = 0.0
    # Organic / lookdev extensions (stored in glTF extras & used by Scene renderer)
    subsurface: float = 0.0           # 0.0..1.0 wrapped diffuse + terminator scatter (skin, wax)
    subsurface_color: str = ""        # Optional #RRGGBB warm scatter tint
    specular: float = 0.22            # Dielectric specular intensity (cornea, lips, leather)
    shininess: float = 28.0           # Blinn-Phong exponent for software/SVG shaders
    anisotropy: float = 0.0           # 0.0..1.0 Kajiya-Kay strand highlight (hair, brushed metal)
    fabric_pattern: str = "solid"     # solid|skin|hair_strands|denim|wool|twill|tech_knit|leather|metal

    def srgb_rgb(self) -> tuple[float, float, float]: ...
    def linear_rgba(self) -> list[float]: ...

@dataclass
class MeshPart:
    name: str
    category: str
    material: str
    mesh: Mesh
    uvs: list[tuple[float, float]] | None = None  # Future UV texture coordinate channel

@dataclass
class SceneAsset:
    """Multi-part 3D asset with named parts, material table, and optional joint hierarchy."""
    parts: list[MeshPart]
    materials: dict[str, MaterialSpec]
    joints: dict[str, dict[str, Any]] = field(default_factory=dict)

def part_mesh_stats(part: MeshPart, *, max_triangles: int = 200_000) -> dict[str, Any]: ...
def export_obj_with_mtl(parts: list[MeshPart], materials: dict[str, MaterialSpec], obj_path: Path) -> tuple[Path, Path]: ...
def export_glb(
    parts: list[MeshPart],
    materials: dict[str, MaterialSpec],
    glb_path: Path,
    *,
    extras: dict[str, Any] | None = None,
) -> Path:
    """Pure-stdlib binary glTF 2.0 (.glb) writer with Z-up -> Y-up conversion,
    smooth NORMALs, PBR metallicRoughness materials, and 4-byte aligned BIN/JSON chunks."""
```

---

### U-4. Python Transform & Organic Primitive API

`software_factory/mesh.py` only parses transforms inside `eval_pipe()` strings, has no
rotation at all, and does not flip winding on negative scale/reflection.

#### Proposed API Design

```python
def translate_mesh(mesh: Mesh, dx: float, dy: float, dz: float) -> Mesh: ...
def scale_mesh(mesh: Mesh, sx: float, sy: float, sz: float) -> Mesh: ...  # Flips tris if sx*sy*sz < 0
def rotate_mesh(mesh: Mesh, rx_deg: float = 0.0, ry_deg: float = 0.0, rz_deg: float = 0.0) -> Mesh: ...
def mirror_mesh(mesh: Mesh, axis: Literal["x", "y", "z"] = "x") -> Mesh: ...
def align_mesh_between(mesh: Mesh, p0: Vec, p1: Vec) -> Mesh: ...  # SO(3) Rodrigues alignment

def ellipsoid_mesh(rx: float, ry: float, rz: float, segments: int = 20) -> Mesh: ...
def frustum_mesh(r_bottom: float, r_top: float, height: float, segments: int = 20) -> Mesh: ...
def elliptical_frustum_mesh(
    rx_bottom: float, ry_bottom: float, rx_top: float, ry_top: float, height: float, segments: int = 20
) -> Mesh: ...
def capsule_mesh(radius: float, height: float, segments: int = 20) -> Mesh: ...
```

---

## 2. Scene Lane Upgrades (`software_factory/scene.py`)

Currently `software_factory/scene.py` draws hand-coded 2D SVG diagrams separate from its 3D
`Mesh` objects, supports only 7 hardcoded skills, and has no real 3D camera, lighting, or
material-aware rendering pipeline.

### U-5. 3D Camera Projection & Rasterization Engine

#### Proposed API Design

```python
@dataclass(frozen=True)
class Camera:
    """3D camera supporting orthographic (turnarounds/CAD) and perspective (portraits/scenes)."""
    mode: Literal["orthographic", "perspective"] = "orthographic"
    yaw_deg: float = 0.0
    pitch_deg: float = 0.0
    target: Vec = (0.0, 0.0, 0.9)
    distance: float = 4.0            # Used for perspective projection
    fov_deg: float = 35.0            # Portrait focal length (~55-85mm equiv)
    ortho_px_per_unit: float = 280.0
    viewport: tuple[int, int] = (400, 560)

    def basis(self) -> tuple[Vec, Vec, Vec]:
        """Return orthonormal (right, up, forward_toward_cam) camera vectors."""

    def project_point(self, p: Vec) -> tuple[float, float, float]:
        """Project 3D world point to (screen_x, screen_y, depth)."""

def project_asset_svg(
    asset: SceneAsset,
    camera: Camera,
    rig: "StudioLightRig",
    *,
    smooth_normals: bool = True,
    backface_cull: bool = True,
    z_clip: tuple[float, float] | None = None,
) -> list[str]:
    """Project a multi-part 3D SceneAsset into depth-sorted studio-shaded SVG polygons
    annotated with `data-mat` and `data-shade` for live interactive material switching."""

def pack_asset_canvas_buffers(asset: SceneAsset) -> dict[str, Any]:
    """Quantize vertices (Int16), smooth normals (Int8), indices (Uint16/Uint32),
    and material IDs (Uint8) into base64 typed arrays for zero-dependency offline
    per-pixel Z-buffer HTML5 Canvas rendering."""
```

---

### U-6. Studio Lighting & Organic Shading Pipeline

Flat Lambertian shading (`0.4 + 0.6 * max(0, N·L)`) makes organic forms look like cheap
clay/plastic mannequins. The Scene lane needs a unified, physically-inspired studio light rig
shared across SVG and HTML5 Canvas backends.

#### Proposed API Design

```python
@dataclass(frozen=True)
class DirectionalLight:
    direction: Vec                    # Normalized direction toward light in camera or world space
    color: tuple[float, float, float] # Linear RGB intensity
    intensity: float = 1.0

@dataclass(frozen=True)
class StudioLightRig:
    """3-point studio lighting + hemisphere ambient + Fresnel rim + tone mapping."""
    key: DirectionalLight
    fill: DirectionalLight
    rim_color: tuple[float, float, float] = (0.74, 0.85, 1.00)
    rim_intensity: float = 0.25
    rim_power: float = 2.8
    ambient_sky: tuple[float, float, float] = (0.20, 0.22, 0.26)
    ambient_ground: tuple[float, float, float] = (0.12, 0.11, 0.11)
    tone_map: Literal["aces_filmic", "reinhard", "linear"] = "aces_filmic"
    soft_floor_shadow: bool = True

    @classmethod
    def preset(cls, name: Literal["warm_studio", "neutral_daylight", "dramatic_rim"]) -> "StudioLightRig": ...

def evaluate_surface_shading(
    mat: MaterialSpec,
    normal_cam: Vec,
    world_pos: Vec,
    rig: StudioLightRig,
    *,
    ao: float = 1.0,
) -> tuple[float, float, float]:
    """Evaluate per-pixel or per-triangle studio lighting:
    - Wrapped diffuse + Gaussian subsurface-scattering terminator glow when mat.subsurface > 0
    - Blinn-Phong specular (dielectric / metallic) OR Kajiya-Kay anisotropic band when mat.anisotropy > 0
    - Fresnel rim light + grazing fabric fuzz sheen for woven textiles
    - Procedural micro-albedo modulation (hair strands, iris limbal ring, denim/twill/wool/knit)
    - ACES filmic tone mapping."""
```

#### HTML5 Canvas Software Z-Buffer Backend
- Include a reusable inline JS module `render_studio_canvas_js()` in `software_factory/scene.py`
  so ANY 3D scene skill (turnaround, teardown, anatomy, machine) gets:
  - Per-pixel barycentric normal interpolation (eliminating triangle faceting completely),
  - True Z-buffer depth accuracy (eliminating painter's algorithm overlap errors),
  - Interactive pointer-drag 360° orbit and lighting preset switcher,
  - Zero external libraries or WebGL driver failure modes (pure 2D `ImageData` + `Float32Array` Z-buffer).

---

### U-7. Extensible Skill Registry, Multi-View Layouts & Reusable Offline Receipts

1. **Plugin Skill Registration (`register_scene_skill`)**:
   - Replace hardcoded `SCENE_SKILLS` tuple with a registry API so domain apps like
     `rattle-human` can register `"turnaround"` / `"human"` without patching `scene.py`:
     ```python
     def register_scene_skill(
         name: str,
         *,
         is_3d: bool,
         keywords: tuple[tuple[str, int], ...],
         renderer: Callable[[str, dict[str, Any]], dict[str, Any]],
     ) -> None: ...
     ```
2. **Multi-View Turnaround Layout Helper (`render_turnaround_layout_svg`)**:
   - Synchronizes Front (`0°`), Three-Quarter (`-34°`), Side (`-90°`), and optional Zoomed
     Detail Inset cameras on shared vertical landmark rulers + soft Gaussian floor shadows
     + cyclorama backdrop gradients.
3. **Public Offline-Safety & Receipt Utilities**:
   - Promote `_check_offline_safe()`, `_canonical_json_bytes()`, and `_sha256_bytes()` to
     public helpers and parameterize `build_receipt(tool=..., payload=...)` /
     `verify_receipt(receipt, expected_tool=..., signing_key=...)` instead of hardcoding
     `tool == "rattle-scene"`.

---

## 3. Recommended Upstream Priority Roadmap

| Priority | Upgrade | Target Module | Impact |
|---|---|---|---|
| **P0** | Fix `sphere_mesh()` winding + `mesh_stats()` sub-`1e-6` volume precision + public `signed_volume` / `orient_outward` | `mesh.py` | Eliminates silent volume cancellation and false rejections of small watertight parts |
| **P1** | `PolyMesh`, `loft_poly_mesh`, `catmull_clark_subdivide`, `loop_subdivide`, angle-weighted `compute_vertex_normals` | `mesh.py` | Unlocks smooth organic curved geometry across all 3D skills |
| **P2** | `MaterialSpec`, `MeshPart`, `export_obj_with_mtl`, pure-stdlib `export_glb`, Python transform API | `mesh.py` | Multi-part colored glTF 2.0 export with zero external/GPL dependencies |
| **P3** | `Camera`, `StudioLightRig`, `evaluate_surface_shading`, `project_asset_svg`, per-pixel Canvas Z-buffer viewer | `scene.py` | Upgrades all 3D scenes from flat 2D diagrams to studio-lit smooth 3D renders |
| **P4** | UV parameterization (`TEXCOORD_0`), procedural/image texture baking, strand hair curves, glTF skeletal `skins` + morph `targets` | `mesh.py` + `scene.py` | Path from stylized studio lookdev toward true photographic digital humans |
