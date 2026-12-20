# Contract: rattle-human parametric 3D character consistency

## Requires
- effects: none (pure deterministic geometry and offline static document generation)
- Saved slider profile supplies finite, in-range values for height, build, head_size, shoulder_width, and face_proportions (jaw_width, eye_spacing, nose_length, forehead_height, cheekbone_width), plus valid #RRGGBB skin/hair/eye hex colors.
- Runtime uses exclusively the Python 3.11+ standard library and the sibling software-factory Mesh/Scene lanes with zero third-party packages and zero external CDN URLs.

## Ensures
- Same person every time: loading the same saved slider JSON always yields the exact same character_id, geometry_sha256, joint coordinates, vertex positions, triangle topology, and byte-identical STL, OBJ/MTL, GLB, SVG, and HTML outputs.
- Anatomical completeness: the generated character includes all five required body groups (head, torso, arms, legs, joints).
- Per-part watertightness: every individual body part is watertight manifold (every edge shared by exactly 2 triangles) with strictly positive signed volume (outward-oriented normals), correcting the inward-winding defect found in factory sphere_mesh.
- Composite contract: the merged composite Mesh passes software_factory.mesh.check_mesh_contract with watertight=True, positive volume, and triangles <= 200,000.
- Character pack consistency: all 5 outfit color variants share the exact same geometry_sha256 while varying only material colors, and all 10 expression labels appear on the turnaround sheet locked to the character's saved face_proportions.
- Turnaround sheet: front (0 deg), three-quarter (38 deg), and side (90 deg) views are orthographically projected from the real 3D part meshes into valid XML SVG and an interactive offline-safe HTML5 viewer containing zero external http:// or https:// URLs.
- Offline receipt: every pack emits a canonical SHA-256 receipt verified in constant time; tampered receipts are rejected under default deny.
- The verdict core is written in Rattle (rattle-human/src/lib.rt) and mirrored in rattle_human/contract.py.

## Failure modes
- Out-of-range slider value, NaN/Inf, or invalid hex color: rejected with ValueError before meshing.
- Non-watertight or inward-wound part, zero volume, or triangle budget overflow: verdict rejected.
- Geometry drift across outfit variants (mismatched geometry_sha256): deterministic_identity=False, pack verdict rejected.
- External CDN URL in SVG or HTML: offline_safe=False, pack verdict rejected.
- Receipt digest or HMAC mismatch: verify_character_receipt returns False with diagnostic errors.

## Assumptions
- Built-in geometry uses parametric articulated anatomical primitives (ellipsoids, elliptical frustums, beveled boxes, spherical joints) rather than high-poly subdivided skin sculpting or skeletal skinning weights.
- @assumed(review-by: 2027-01-20) Rattle .rt scaffold is not yet compiled by the research-preview toolchain; rattle_human/contract.py mirrors the exact total verdict predicate.
