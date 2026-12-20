# Contract: rattle-human v3 photoreal 3D human pack

## Requires
- effects: none (pure deterministic geometry, PBR software rendering, and offline static document generation)
- Saved slider profile (`sliders.json`) or 84-parameter `HumanDNA` (`dna.json`) supplies finite, in-range body and facial proportions plus valid `#RRGGBB` skin/hair/eye colors.
- Runtime uses exclusively the Python 3.11+ standard library and the upgraded sibling `software-factory` lanes (`mesh`, `subdiv`, `materials`, `rigging`, `render`, `human`, `visual_gates`, `scene`) with zero third-party packages and zero external CDN URLs.

## Ensures
- Seamless subdivided geometry: single unified Catmull-Clark subdivided `body_skin` with smooth normals, MikkTSpace tangents, and UVs, paired with multi-layer eyes (sclera/iris/cornea), hair, teeth, and XPBD-draped garments.
- Watertight & outward-oriented: 100% of closed parts have 0 non-manifold edges and strictly positive signed volume; composite mesh passes `software_factory.mesh.check_mesh_contract` with `0 < triangles <= 200,000`.
- Full 65-bone rig + 52 ARKit/FACS blendshapes: normalized top-4 geodesic skin weights over an exact 65-bone humanoid `Skeleton`, all 52 `FACS_52_NAMES` morph targets with non-zero displacement, and 10 3D expression presets.
- XPBD cloth draping: < 0.25% protruding skin vertices and <= 3.0 mm maximum poke-through across all draped garments.
- Deterministic identity across 5 outfits: reloading saved `sliders.json` / `dna.json` reproduces identical `character_id`, `body_geometry_sha256`, and byte-identical 3D geometry across all 5 outfit variants.
- Quantitative G1-G7 visual proof gates: upstream `software_factory.visual_gates.evaluate_human_pack_gates` passes G1 (geometry), G2 (anatomy: 6.5-8.5 heads, < 2 mm symmetry, |z_min| <= 2 mm), G3 (rig & cloth), G4 (cross-outfit identity & roundtrip determinism), G5 (anti-cheat PNG/GLB validation, framing/coverage, exposure dynamic range, dual corneal eye catchlights, smooth skin shading, CIE2000 skin chromaticity), G6 (optional ref match), and G7 (offline safety & Receipt v2.0 crypto).
- Offline zero-CDN viewers: `viewer.html` (WebGL2 PBR), `turnaround.svg` (valid XML), `turnaround.html`, and `PROOF.md` contain zero external `http://` or `https://` URLs.
- Receipt v2.0: canonical SHA-256 (and optional HMAC-SHA256) receipt verified offline in constant time with on-disk file re-hashing; tampered packs or receipts are rejected under default deny.
- Verdict core is specified in Rattle (`rattle-human/src/lib.rt`) as `human_character_is_win` and `character_pack_is_win` and mirrored in `rattle_human/contract.py`.

## Failure modes
- Out-of-range slider value, NaN/Inf, or invalid hex color: rejected with `ValueError` before meshing.
- Non-watertight or inward-wound mesh, missing bones/FACS, cloth clipping >= 0.25% or > 3.0 mm, or triangle budget overflow: verdict `rejected`.
- Geometry drift across the 5 outfit variants or roundtrip mismatch: `deterministic_identity=False`, verdict `rejected`.
- Failed G1-G7 visual proof gate (missing eye catchlights, flat faceting, exposure clipping, off-target skin chromaticity, corrupt PNG/GLB): verdict `rejected`.
- External CDN URL in `viewer.html`, `turnaround.svg`, `turnaround.html`, or `PROOF.md`: `offline_safe=False`, verdict `rejected`.
- Receipt digest, HMAC, or on-disk file hash mismatch: `verify_character_receipt` returns `False` with diagnostic errors.

## Assumptions
- Tier-0 visual proof uses pure Python stdlib PBR rasterization (`software_factory.render`) while Tier-1 external raytracers (e.g., Blender Cycles) are optional and validated through the identical G1-G7 quantitative proof gates.
- @assumed(review-by: 2027-01-20) Rattle `.rt` scaffold is not yet compiled by the research-preview toolchain; `rattle_human/contract.py` and `software_factory/visual_gates.py` enforce the exact total verdict predicates at runtime.
