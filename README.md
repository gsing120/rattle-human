# rattle-human

Parametric 3D human character consistency app built on the `software-factory`
**Rattle Mesh** (`software_factory/mesh.py`) and **Rattle Scene**
(`software_factory/scene.py`) lanes.

- **License**: MIT
- **Runtime**: Python 3.11+ standard library only (**0** third-party dependencies, **0** external CDN URLs)
- **Contract**: [`contracts/rattle-human.md`](contracts/rattle-human.md) + Rattle verdict core [`rattle-human/src/lib.rt`](rattle-human/src/lib.rt)
- **Factory Gap Report**: [`GAPS.md`](GAPS.md)

---

## What It Builds

1. **Same Person Every Time (Saved Sliders)**:
   - Saves and reloads a strict JSON slider profile (`sliders.json`):
     - `height` (`1.40`–`2.15` m)
     - `build` (`0.0` slender – `1.0` broad)
     - `head_size` (`0.80`–`1.25`x)
     - `shoulder_width` (`0.75`–`1.35`x)
     - `face_proportions`: `jaw_width`, `eye_spacing`, `nose_length`, `forehead_height`, `cheekbone_width`
     - Identity appearance colors: `skin_tone`, `hair_color`, `eye_color`
   - Produces a deterministic `character_id` (16-hex SHA-256 of sliders) and `geometry_sha256` (SHA-256 of all part vertices & triangles). Reloading `sliders.json` reproduces **byte-identical** STL, OBJ, GLB, and SVG outputs.
2. **41 Watertight 3D Body Parts Across 5 Anatomical Groups**:
   - `head` (cranium, jaw, hair volume, nose, 2 eyes, 2 brows, 2 ears, neck)
   - `torso` (chest, waist, pelvis, collar trim, belt trim)
   - `arms` (2 upper arms, 2 forearms, 2 hands)
   - `legs` (2 thighs, 2 calves, 2 feet flat at `z = 0.0`)
   - `joints` (neck, shoulders, elbows, wrists, hips, knees, ankles — 13 spherical joints + 18-node joint hierarchy in `mesh_stats.json`)
   - Every single part is independently verified watertight manifold (`0` non-manifold edges) and outward-oriented (`signed_volume > 0`), and the merged composite passes `software_factory.mesh.check_mesh_contract`.
3. **Multi-Format 3D Exports**:
   - **STL** (`character.stl`) via factory `software_factory.mesh.export_stl`
   - **OBJ + MTL** (`character.obj`, `character.mtl`) with per-part objects (`o`), group tags (`g`), smooth normals (`vn`), and colors
   - **GLB** (`character.glb`) — pure-stdlib binary glTF 2.0 (Z-up → glTF Y-up, 41 part nodes, 7 PBR metallicRoughness materials, `extras` metadata)
4. **3D-Projected Turnaround Sheet & Character Pack**:
   - **Turnaround SVG** (`turnaround.svg`): orthographic 3D projection of the real part meshes from **Front (0°)**, **Three-Quarter (38°)**, and **Side Profile (90°)** with shared landmark alignment rulers (`CROWN`, `CHIN`, `SHOULDER`, `WAIST`, `HIP`, `KNEE`, `GROUND`).
   - **5 Outfit Color Variants** (`casual_indigo`, `studio_noir`, `field_olive`, `cobalt_runner`, `crimson_formal`): exported as individual colored `.glb` + `.obj`/`.mtl` files, all sharing the **exact same `geometry_sha256`**.
   - **10 Expression Labels on Sheet**: `01 Neutral`, `02 Warm Smile`, `03 Laughing`, `04 Focused`, `05 Surprised`, `06 Skeptical`, `07 Determined`, `08 Sad`, `09 Angry`, `10 Tired` — rendered as parametric micro-portraits locked to the character's saved `face_proportions`, `skin_tone`, `hair_color`, and `eye_color`.
   - **Offline-Safe Interactive HTML5 Viewer** (`turnaround.html`): zero external URLs, live 5-outfit 3D re-shading, 10-expression inspector, saved slider panel, per-part watertight mesh stats table, and SHA-256 receipt readout.

---

## Honest Measured Numbers

Measured from `python3 -m rattle_human demo --out demo_out` (default demo profile `Elena Vance`, `height=1.74m`, `build=0.45`, `head_size=1.00`, `shoulder_width=1.02`):

### Per-Group Watertight Mesh Stats

| Group | Parts | Watertight & Outward | Vertices | Triangles | Sum of Signed Volumes (m³) |
|---|---:|---:|---:|---:|---:|
| `head` | 11 | 11 / 11 | 798 | 1,552 | 0.007121 |
| `torso` | 5 | 5 / 5 | 206 | 392 | 0.028322 |
| `arms` | 6 | 6 / 6 | 184 | 344 | 0.006234 |
| `legs` | 6 | 6 / 6 | 184 | 344 | 0.019562 |
| `joints` | 13 | 13 / 13 | 902 | 1,752 | 0.007172 |
| **Composite Total** | **41** | **41 / 41** | **2,274** | **4,384** | **0.068411** |

- **Composite bounding box**: `[0.7356, 0.3081, 1.7443]` m (`X` span × `Y` depth × `Z` height)
- **Composite watertightness**: `True` (`0` non-manifold edges across all 41 parts)
- **Triangle budget utilization**: `4,384 / 200,000` (`2.19%`)

### Export Sizes & Runtime

| Artifact | Measured Size | Notes |
|---|---:|---|
| `sliders.json` | 410 bytes | Saved parametric slider values + `character_id` |
| `character.stl` | 219,284 bytes | Binary STL (`84 + 50 × 4,384` bytes), exported via factory `mesh.py` |
| `character.obj` + `.mtl` | 282,070 + 811 bytes | Multi-part OBJ with smooth normals + 7 materials |
| `character.glb` | 136,148 bytes | Binary glTF 2.0 (42 nodes, 41 meshes, 7 PBR materials, 107,184-byte BIN) |
| `outfits/<id>.glb` (×5) | ~135.8 KB each | 5 outfit color variants, identical `geometry_sha256` |
| `turnaround.svg` | 949,179 bytes | 7,320 depth-sorted projected triangles across 3 views + 5 outfits + 10 expressions |
| `turnaround.html` | 967,820 bytes | Offline-safe interactive viewer (zero external URLs) |
| `mesh_stats.json` | 30,253 bytes | Full 41-part watertight stats + 18-joint hierarchy |
| `receipt.json` | 3,703 bytes | Canonical SHA-256 receipt covering all exports |

- **Full demo runtime** (including double-pass round-trip byte-identical consistency check across 5 outfits): **~1.20 s** on Python 3.12 stdlib
- **Test suite**: **13 / 13** tests passing (`python3 -m unittest discover -s tests -v`) in **~2.4 s**

### Honest Scope Limitations

- **Stylized articulated primitives, not organic sculpted skin**: body segments are watertight parametric primitives (ellipsoids, elliptical frustums, beveled boxes, spherical joints). Adjacent segments overlap slightly at joints so there are no gaps; there is no Boolean CSG union (the composite volume `0.068411 m³` is the exact sum of the 41 watertight part volumes, slightly higher than a CSG-unioned skin shell).
- **Rigid parts, not skinned rigging**: `mesh_stats.json` records the 18-joint hierarchy, and `.glb` exports 41 named part nodes, but glTF `skins` / vertex blend weights (`JOINTS_0`/`WEIGHTS_0`) are not yet generated.
- **Expression portraits vs 3D facial blendshapes**: the 10 expression labels are rendered on the turnaround sheet as parametric 2D facial portraits locked to the saved `face_proportions`; 3D glTF morph targets (`targets`) are not yet implemented.
- **Rattle `.rt` verification**: `rattle-human/src/lib.rt` specifies the total verdict predicates in Rattle syntax matching `software-factory`, mirrored at runtime by `rattle_human/contract.py` (the Rattle research-preview compiler is not required at runtime).

---

## Quick Start

```bash
# 1. Run the full CLI demo (exports STL, OBJ+MTL, GLB, 5 outfits, turnaround SVG/HTML, stats, receipt)
python3 -m rattle_human demo --out demo_out

# 2. Verify the emitted receipt offline
python3 -m rattle_human verify demo_out/receipt.json

# 3. Probe software-factory Mesh & Scene lanes as-is to reproduce GAPS.md
python3 -m rattle_human probe-factory

# 4. Customize sliders and save a persistent character profile
python3 -m rattle_human save-sliders \
  --name "Kira Sato" --height 1.68 --build 0.35 --head-size 1.04 --shoulder-width 0.94 \
  --jaw-width 0.90 --eye-spacing 1.04 --nose-length 0.95 \
  --out kira_sliders.json

# 5. Build a character pack from saved sliders (same person every time)
python3 -m rattle_human pack --sliders kira_sliders.json --out kira_pack

# 6. Run tests
python3 -m unittest discover -s tests -v
```
