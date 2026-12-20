# rattle-human (v3 — Photoreal Human Pack)

Parametric & one-sentence **Photoreal 3D Human Pack** built cleanly on top of
the upgraded `software-factory` lanes (`mesh`, `subdiv`, `materials`, `rigging`,
`render`, `human`, `visual_gates`, `scene`).

- **License**: MIT
- **Runtime**: Python 3.11+ standard library only (**0** third-party runtime dependencies, **0** external CDN URLs)
- **Zero Duplication**: `rattle_human/mesh_ext.py` and `rattle_human/factory_bridge.py` re-export directly from upstream `software-factory`
- **Contract**: [`contracts/rattle-human.md`](contracts/rattle-human.md) + Rattle verdict core [`rattle-human/src/lib.rt`](rattle-human/src/lib.rt)
- **Upstream Gap Resolution Log**: [`GAPS.md`](GAPS.md)

---

## What v3 Builds

1. **Seamless Catmull-Clark Subdivided Body + Anatomical Parts**:
   - Single unified watertight `body_skin` with smooth angle-weighted normals, MikkTSpace tangents, and UVs, paired with multi-layer eyes (`sclera`, `iris`, `cornea`), eyebrows, eyelashes, teeth, sculpted hair, and XPBD-draped garments — 100% watertight and outward-oriented (`0` non-manifold edges).
2. **65-Bone Humanoid Rig + 52 ARKit/FACS Blendshapes + XPBD Cloth**:
   - Geodesic top-4 normalized skin weights across a 65-bone humanoid `Skeleton`, 52 3D FACS morph targets, 10 expression presets deformed via Dual-Quaternion Skinning (`apply_pose_dqs`), and XPBD cloth draping (`< 0.25%` clipping, `<= 3.0 mm` max poke-through).
3. **Biophysical PBR Materials, 5 Calibrated Studio Renders & Zero-CDN WebGL2 Viewer**:
   - Procedural skin/eye/hair/fabric PBR texture maps (`textures/*.png`), 5 studio PBR renders (`renders/hero_portrait_85mm.png`, `turnaround_sheet.png`, `eye_skin_closeup.png`, `expressions_10x.png`, `outfits_5x.png`), interactive zero-CDN WebGL2 PBR viewer (`viewer.html`), and 3D-projected vector turnaround (`turnaround.svg` + `turnaround.html`).
4. **Quantitative G1–G7 Visual Proof Gates, `PROOF.md`, & Signed Receipt v2.0**:
   - Every pack is verified by upstream `software_factory.visual_gates.evaluate_human_pack_gates` (geometry, anatomy, rig & cloth, cross-outfit identity lock across 5 outfits, visual proof renders with corneal eye catchlights & CIE2000 skin fidelity, offline safety, and constant-time SHA-256 / HMAC-SHA256 Receipt v2.0 verification).

---

## Quick Start

```bash
# Run full v3 demo (5 outfits, 10 FACS expressions, 5 PBR renders, WebGL2 viewer, G1-G7 PROOF.md, Receipt v2.0)
python3 -m rattle_human demo --out demo_out

# Create a complete Photoreal Human Pack from a single sentence
python3 -m rattle_human create "34-year-old Kenyan astrophysicist, warm confident smile, charcoal wool blazer over rust turtleneck" --out my_human

# Verify any pack receipt + on-disk file hashes offline
python3 -m rattle_human verify demo_out/receipt.json

# Probe upgraded upstream software-factory lanes & capabilities
python3 -m rattle_human probe-factory

# Run full stdlib test suite
python3 -m unittest discover -s tests -v
```
