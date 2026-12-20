"""Comprehensive test suite for rattle-human v3 (Python stdlib unittest, zero deps)."""

from __future__ import annotations

import json
import math
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from rattle_human import mesh_ext
from rattle_human.character import (
    DEFAULT_EXPRESSIONS,
    DEFAULT_OUTFITS,
    FaceProportions,
    HumanSliders,
    build_character,
    character_fingerprint,
    load_sliders,
    save_sliders,
)
from rattle_human.cli import main as cli_main
from rattle_human.contract import (
    FACS_52_COUNT,
    HUMANOID_BONE_COUNT,
    build_character_receipt,
    character_pack_is_win,
    check_character_contract,
    human_character_is_win,
    verify_character_receipt,
)
from rattle_human.factory_bridge import (
    box_mesh,
    capsule_mesh,
    check_mesh_contract,
    mesh as factory_mesh,
    probe_factory_lanes,
    proof as factory_proof,
    rigging as factory_rigging,
    scene as factory_scene,
    sphere_mesh,
    subdiv as factory_subdiv,
)
from rattle_human.mesh_ext import (
    catmull_clark_subdivide,
    compute_vertex_normals,
    count_non_manifold_edges,
    ellipsoid_mesh,
    elliptical_frustum_mesh,
    frustum_mesh,
    loft_poly_mesh,
    loop_subdivide,
    mirror_mesh,
    orient_outward,
    rotate_mesh,
    scale_mesh,
    signed_volume,
    translate_mesh,
)
from rattle_human.turnaround import (
    check_offline_safe,
    render_turnaround_html,
    render_turnaround_svg,
    render_webgl2_viewer,
)


class TestFactoryUpstreamProbe(unittest.TestCase):
    """Verify upstream software-factory Bug M-1 fix, capabilities, and zero-duplication re-exports."""

    def test_factory_probe_confirms_bug_m1_fixed_and_v3_capabilities(self) -> None:
        report = probe_factory_lanes()
        sph = report["primitives"]["sphere"]
        self.assertGreater(sph["signed_volume"], 0.0)
        self.assertTrue(sph["outward_oriented"])
        self.assertEqual(sph["contract_verdict"], "win")
        self.assertEqual(report["inverted_winding_primitives"], [])
        self.assertEqual(report["composite_volume_bug"]["volume_lost"], 0.0)
        self.assertTrue(report["inward_rejection_enforced"])

        caps = report["upstream_capabilities"]
        for cap_key in (
            "subdiv",
            "materials",
            "rigging_65_facs_52",
            "render_pbr_webgl2",
            "human_lane",
            "visual_gates",
            "export_glb",
        ):
            self.assertTrue(caps[cap_key], f"missing upstream capability: {cap_key}")

        sp = report["scene_probe"]
        self.assertTrue(sp["check_offline_safe_public"])
        self.assertTrue(sp["register_scene_skill_public"])
        self.assertTrue(sp["project_mesh_svg_public"])

    def test_mesh_ext_and_turnaround_directly_reexport_upstream_symbols(self) -> None:
        self.assertIs(mesh_ext.signed_volume, factory_mesh.signed_volume)
        self.assertIs(mesh_ext.orient_outward, factory_mesh.orient_outward)
        self.assertIs(mesh_ext.ellipsoid_mesh, factory_mesh.ellipsoid_mesh)
        self.assertIs(mesh_ext.capsule_mesh, factory_mesh.capsule_mesh)
        self.assertIs(mesh_ext.export_glb, factory_mesh.export_glb)
        self.assertIs(mesh_ext.export_obj_with_mtl, factory_mesh.export_obj_with_mtl)
        self.assertIs(mesh_ext.PolyMesh, factory_subdiv.PolyMesh)
        self.assertIs(mesh_ext.catmull_clark_subdivide, factory_subdiv.catmull_clark_subdivide)
        self.assertIs(mesh_ext.loop_subdivide, factory_subdiv.loop_subdivide)
        self.assertIs(mesh_ext.compute_mikktspace_tangents, factory_subdiv.compute_mikktspace_tangents)
        self.assertIs(check_offline_safe, factory_scene.check_offline_safe)

    def test_inward_winding_rejected_and_orient_outward_repairs(self) -> None:
        raw = sphere_mesh(0.5, segments=20)
        self.assertGreater(signed_volume(raw), 0.0)
        inverted = scale_mesh(raw, 1.0, 1.0, 1.0)
        inverted.triangles = [(a, c, b) for a, b, c in raw.triangles]
        self.assertLess(signed_volume(inverted), 0.0)
        self.assertEqual(check_mesh_contract(inverted)["verdict"], "rejected")
        fixed = orient_outward(inverted)
        self.assertGreater(signed_volume(fixed), 0.0)
        self.assertEqual(check_mesh_contract(fixed)["verdict"], "win")


class TestUpstreamSubdivisionAndPrimitives(unittest.TestCase):
    """Test upstream Catmull-Clark & Loop subdivision, primitives, and transforms."""

    def test_catmull_clark_and_loop_subdivision_watertight_and_outward(self) -> None:
        rings = []
        for z in (-0.5, 0.0, 0.5):
            r = 0.5 if z == 0.0 else 0.35
            rings.append([
                (r * math.cos(2.0 * math.pi * i / 8), r * math.sin(2.0 * math.pi * i / 8), z)
                for i in range(8)
            ])
        cage = loft_poly_mesh(rings, bottom_pole=(0.0, 0.0, -0.7), top_pole=(0.0, 0.0, 0.7))
        m1 = catmull_clark_subdivide(cage, levels=1)
        self.assertEqual(count_non_manifold_edges(m1), 0)
        self.assertEqual(check_mesh_contract(m1)["verdict"], "win")
        self.assertGreater(signed_volume(m1), 0.0)
        norms = compute_vertex_normals(m1)
        self.assertEqual(len(norms), len(m1.vertices))
        for nx, ny, nz in norms:
            self.assertAlmostEqual(math.sqrt(nx * nx + ny * ny + nz * nz), 1.0, places=5)

        base = box_mesh(1.0, 1.0, 1.0)
        sub1 = loop_subdivide(base, levels=1)
        self.assertEqual(len(sub1.triangles), len(base.triangles) * 4)
        self.assertEqual(check_mesh_contract(sub1)["verdict"], "win")

    def test_primitives_and_transforms_preserve_watertightness_and_outward_winding(self) -> None:
        for m in (
            ellipsoid_mesh(0.10, 0.12, 0.15, segments=16),
            frustum_mesh(0.08, 0.05, 0.30, segments=16),
            elliptical_frustum_mesh(0.14, 0.09, 0.18, 0.11, 0.32, segments=18),
            capsule_mesh(0.08, 0.30, segments=16, rings=6),
        ):
            chk = check_mesh_contract(m)
            self.assertEqual(chk["verdict"], "win")
            self.assertGreater(signed_volume(m), 0.0)

        base = frustum_mesh(0.1, 0.06, 0.4, segments=16)
        base_vol = signed_volume(base)
        moved = translate_mesh(base, 1.0, -2.0, 0.5)
        rotated = rotate_mesh(moved, rx_deg=25.0, ry_deg=-40.0, rz_deg=15.0)
        mirrored = mirror_mesh(rotated, axis="x")
        scaled = scale_mesh(mirrored, 1.0, 1.0, -1.0)
        for m in (moved, rotated, mirrored, scaled):
            self.assertEqual(check_mesh_contract(m)["verdict"], "win")
            self.assertAlmostEqual(signed_volume(m), base_vol, places=5)


class TestV3CharacterRigClothAndSliders(unittest.TestCase):
    """Verify seamless v3 character, 65-bone rig, 52 FACS, XPBD cloth, sliders & 5 outfits."""

    def test_slider_validation_rejects_out_of_range(self) -> None:
        with self.assertRaises(ValueError):
            HumanSliders(height=0.5)
        with self.assertRaises(ValueError):
            HumanSliders(build=1.5)
        with self.assertRaises(ValueError):
            HumanSliders(skin_tone="not-a-hex")
        with self.assertRaises(ValueError):
            FaceProportions(nose_length=2.5)

    def test_seamless_character_eyes_hair_65_bones_52_facs_and_xpbd_cloth(self) -> None:
        c = build_character(bake_textures=False)
        part_names = {p.name for p in c.parts}
        for req in (
            "body_skin",
            "eye_sclera_l", "eye_iris_l", "eye_cornea_l",
            "eye_sclera_r", "eye_iris_r", "eye_cornea_r",
            "eyebrow_l", "eyelash_l", "teeth_upper", "teeth_lower",
            "hair_volume", "garment_top", "garment_trouser_l", "garment_shoe_l",
        ):
            self.assertIn(req, part_names)

        for st in c.part_stats:
            self.assertTrue(st["watertight"], f"{st['name']} not watertight")
            self.assertEqual(st["non_manifold_edges"], 0)
            self.assertTrue(st["outward_oriented"], f"{st['name']} inward-wound")
            self.assertGreater(st["signed_volume"], 0.0)

        self.assertEqual(len(c.skeleton.bones), HUMANOID_BONE_COUNT)
        skin_part = c.body_parts[0]
        self.assertEqual(skin_part.name, "body_skin")
        self.assertEqual(len(skin_part.morph_targets), FACS_52_COUNT)
        self.assertEqual(set(skin_part.morph_targets.keys()), set(factory_rigging.FACS_52_NAMES))
        self.assertEqual([e.id for e in DEFAULT_EXPRESSIONS], list(factory_rigging.EXPRESSION_PRESETS.keys()))

        self.assertLess(c.cloth_clipping_report["protruding_pct"], 0.25)
        self.assertLessEqual(c.cloth_clipping_report["max_poke_through_mm"], 3.0)
        self.assertAlmostEqual(c.landmarks_z["ground"], 0.0, places=5)
        contract = check_character_contract(c)
        self.assertEqual(contract["verdict"], "win", f"contract reasons: {contract['reasons']}")

    def test_saved_sliders_roundtrip_and_slider_sensitivity(self) -> None:
        sliders = HumanSliders(
            name="Marcus Chen",
            height=1.86,
            build=0.72,
            head_size=0.95,
            shoulder_width=1.18,
            face_proportions=FaceProportions(
                jaw_width=1.12,
                eye_spacing=0.94,
                nose_length=1.08,
                forehead_height=0.96,
                cheekbone_width=1.05,
            ),
            skin_tone="#C99674",
            hair_color="#1A1817",
            eye_color="#3B2E26",
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = save_sliders(sliders, Path(tmp) / "marcus.json")
            reloaded = load_sliders(p)
            self.assertEqual(sliders, reloaded)
            self.assertEqual(character_fingerprint(sliders), character_fingerprint(reloaded))

            c1 = build_character(sliders, subdiv_level=0, bake_textures=False)
            c2 = build_character(reloaded, subdiv_level=0, bake_textures=False)
            self.assertEqual(c1.character_id, c2.character_id)
            self.assertEqual(c1.body_geometry_sha256, c2.body_geometry_sha256)
            self.assertEqual(c1.joints, c2.joints)
            self.assertEqual(c1.composite.vertices, c2.composite.vertices)

        base = build_character(
            HumanSliders(height=1.70, build=0.45, head_size=1.0, shoulder_width=1.0),
            subdiv_level=0,
            bake_textures=False,
        )
        variants = {
            "height": HumanSliders(height=1.95, build=0.45, head_size=1.0, shoulder_width=1.0),
            "build": HumanSliders(height=1.70, build=0.92, head_size=1.0, shoulder_width=1.0),
            "head_size": HumanSliders(height=1.70, build=0.45, head_size=1.12, shoulder_width=1.0),
            "shoulder_width": HumanSliders(height=1.70, build=0.45, head_size=1.0, shoulder_width=1.22),
            "jaw_width": HumanSliders(height=1.70, face_proportions=FaceProportions(jaw_width=1.20)),
            "eye_spacing": HumanSliders(height=1.70, face_proportions=FaceProportions(eye_spacing=1.15)),
            "nose_length": HumanSliders(height=1.70, face_proportions=FaceProportions(nose_length=1.22)),
            "forehead_height": HumanSliders(height=1.70, face_proportions=FaceProportions(forehead_height=1.20)),
            "cheekbone_width": HumanSliders(height=1.70, face_proportions=FaceProportions(cheekbone_width=1.20)),
        }
        for label, sl in variants.items():
            other = build_character(sl, subdiv_level=0, bake_textures=False)
            self.assertNotEqual(other.geometry_sha256, base.geometry_sha256, f"slider {label} did not change geometry")

    def test_five_outfit_variants_preserve_byte_identical_body_geometry(self) -> None:
        self.assertEqual(len(DEFAULT_OUTFITS), 5)
        sliders = HumanSliders()
        base = build_character(sliders, outfit=DEFAULT_OUTFITS[0], bake_textures=False)
        for ov in DEFAULT_OUTFITS[1:]:
            other = build_character(sliders, outfit=ov, bake_textures=False, shared_body=base)
            self.assertEqual(other.character_id, base.character_id)
            self.assertEqual(other.body_geometry_sha256, base.body_geometry_sha256)
            self.assertEqual(other.geometry_sha256, base.geometry_sha256)
            self.assertNotEqual(other.materials["garment_top"].color_hex, base.materials["garment_top"].color_hex)

    def test_xss_escaping_offline_safety_and_hmac_receipt_tamper_rejection(self) -> None:
        xss_sliders = HumanSliders(name='Aria <script>alert(1)</script> Stone')
        c = build_character(xss_sliders, subdiv_level=0, bake_textures=False)
        svg = render_turnaround_svg(c)
        html_doc = render_turnaround_html(c, svg)
        viewer_html = render_webgl2_viewer(c)
        self.assertNotIn("<script>alert(1)</script>", svg)
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertNotIn("<script>alert(1)</script>", viewer_html)
        ok_off, violations = check_offline_safe(svg, html_doc, viewer_html)
        self.assertTrue(ok_off, f"offline violations: {violations}")

        contract = check_character_contract(c)
        receipt = build_character_receipt(
            character=c,
            character_contract=contract,
            svg=svg,
            html_doc=html_doc,
            offline_safe=ok_off,
            outfit_ids=[o.id for o in DEFAULT_OUTFITS],
            expression_ids=[e.id for e in DEFAULT_EXPRESSIONS],
            deterministic_identity=True,
            export_hashes={"stl": "a" * 64, "obj": "b" * 64, "mtl": "c" * 64, "glb": "d" * 64, "svg": "e" * 64, "html": "f" * 64},
            signing_key="test-secret",
        )
        ok, errs = verify_character_receipt(receipt, signing_key="test-secret")
        self.assertTrue(ok, f"signed receipt verify failed: {errs}")
        ok_wrong, _ = verify_character_receipt(receipt, signing_key="wrong-key")
        self.assertFalse(ok_wrong)
        tampered = dict(receipt)
        tampered["composite_triangles"] = 1
        ok_tampered, _ = verify_character_receipt(tampered, signing_key="test-secret")
        self.assertFalse(ok_tampered)


class TestV3FullPackExportsVisualGatesAndCLI(unittest.TestCase):
    """Verify full v3 pack (GLB rig+52 FACS+PBR, 5 outfits, 5 renders, WebGL2, G1-G7, PROOF.md, receipt) & CLI."""

    def test_verdict_mirrors_and_rattle_rt_scaffold(self) -> None:
        self.assertTrue(
            human_character_is_win(
                all_parts_watertight=True,
                all_parts_outward=True,
                composite_watertight=True,
                volume_positive=True,
                triangles=11380,
                rig_and_facs_ok=True,
                cloth_clipping_ok=True,
            )
        )
        self.assertFalse(
            human_character_is_win(
                all_parts_watertight=True,
                all_parts_outward=True,
                composite_watertight=True,
                volume_positive=True,
                triangles=11380,
                rig_and_facs_ok=False,
                cloth_clipping_ok=True,
            )
        )
        self.assertFalse(
            character_pack_is_win(
                character_win=True,
                deterministic_identity=True,
                outfit_count=5,
                expression_count=10,
                offline_safe=True,
                svg_valid_xml=True,
                exports_complete=True,
                visual_gates_ok=True,
                eye_catchlights_ok=False,
            )
        )
        repo = Path(__file__).resolve().parents[1]
        rt_text = (repo / "rattle-human" / "src" / "lib.rt").read_text(encoding="utf-8")
        self.assertIn("pub fn human_character_is_win", rt_text)
        self.assertIn("pub fn character_pack_is_win", rt_text)
        self.assertTrue((repo / "contracts" / "rattle-human.md").is_file())

    def test_cli_demo_verify_probe_and_full_v3_pack_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            demo_dir = Path(tmp) / "cli_demo"
            self.assertEqual(cli_main(["demo", "--out", str(demo_dir), "--texture-res", "64"]), 0)
            self.assertEqual(cli_main(["verify", str(demo_dir / "receipt.json")]), 0)
            self.assertEqual(cli_main(["probe-factory"]), 0)

            # Verify quality_report.json G1-G7 WIN and PROOF.md
            qr = json.loads((demo_dir / "quality_report.json").read_text(encoding="utf-8"))
            self.assertTrue(qr["passed"], f"failures: {qr['failure_packets']}")
            self.assertEqual(qr["verdict"], "WIN")
            for gid, gres in qr["gates"].items():
                self.assertTrue(gres["passed"], f"gate {gid} failed: {gres['failures']}")
            proof_md = (demo_dir / "PROOF.md").read_text(encoding="utf-8")
            self.assertIn("WIN", proof_md)
            self.assertIn("hero_portrait_85mm.png", proof_md)

            # Verify all 5 render PNGs pass anti-cheat validate_proof_file
            for rname in (
                "hero_portrait_85mm.png",
                "turnaround_sheet.png",
                "eye_skin_closeup.png",
                "expressions_10x.png",
                "outfits_5x.png",
            ):
                ok_p, err_p = factory_proof.validate_proof_file(demo_dir / "renders" / rname)
                self.assertTrue(ok_p, f"render {rname} failed validate_proof_file: {err_p}")

            # Verify zero-CDN WebGL2 viewer.html, valid XML turnaround.svg, turnaround.html
            viewer_html = (demo_dir / "viewer.html").read_text(encoding="utf-8")
            svg_text = (demo_dir / "turnaround.svg").read_text(encoding="utf-8")
            html_text = (demo_dir / "turnaround.html").read_text(encoding="utf-8")
            self.assertIn("webgl2", viewer_html.lower())
            ok_off, violations = check_offline_safe(viewer_html, svg_text, html_text, proof_md)
            self.assertTrue(ok_off, f"offline violations: {violations}")
            root = ET.fromstring(svg_text)
            views = {el.attrib.get("data-view") for el in root.iter() if "data-view" in el.attrib}
            self.assertEqual(views, {"front", "three_quarter", "side"})
            outfit_nodes = {el.attrib.get("data-outfit") for el in root.iter() if el.attrib.get("class") == "outfit-card"}
            self.assertEqual(len(outfit_nodes), 5)
            expr_nodes = {el.attrib.get("data-expression") for el in root.iter() if el.attrib.get("class") == "expr-card"}
            self.assertEqual(expr_nodes, {e.id for e in DEFAULT_EXPRESSIONS})

            # Verify STL + OBJ+MTL
            stl_bytes = (demo_dir / "character.stl").read_bytes()
            tri_count = struct.unpack_from("<I", stl_bytes, 80)[0]
            self.assertEqual(len(stl_bytes), 84 + 50 * tri_count)
            obj_text = (demo_dir / "character.obj").read_text(encoding="utf-8")
            mtl_text = (demo_dir / "character.mtl").read_text(encoding="utf-8")
            self.assertIn("mtllib character.mtl", obj_text)
            self.assertIn("o body_skin", obj_text)
            self.assertIn("newmtl skin", mtl_text)

            # Verify GLB has skins (65 joints), 52 FACS morph targets, PBR materials, embedded textures
            glb_bytes = (demo_dir / "character.glb").read_bytes()
            magic, version, total_len = struct.unpack_from("<3I", glb_bytes, 0)
            self.assertEqual(magic, 0x46546C67)
            self.assertEqual(version, 2)
            self.assertEqual(total_len, len(glb_bytes))
            self.assertEqual(len(glb_bytes) % 4, 0)
            jlen, jtype = struct.unpack_from("<2I", glb_bytes, 12)
            self.assertEqual(jtype, 0x4E4F534A)
            jdoc = json.loads(glb_bytes[20 : 20 + jlen].decode("utf-8"))
            self.assertEqual(jdoc["asset"]["version"], "2.0")
            self.assertIn("skins", jdoc)
            self.assertEqual(len(jdoc["skins"][0]["joints"]), HUMANOID_BONE_COUNT)
            skin_mesh_doc = next(m for m in jdoc["meshes"] if m.get("name") == "body_skin")
            self.assertEqual(len(skin_mesh_doc["primitives"][0]["targets"]), FACS_52_COUNT)
            self.assertGreaterEqual(len(jdoc.get("textures", [])), 8)
            self.assertGreaterEqual(len(jdoc.get("materials", [])), 8)

            # Verify all 5 outfit GLBs exist & match primary body SHA-256
            stats = json.loads((demo_dir / "mesh_stats.json").read_text(encoding="utf-8"))
            self.assertEqual(len(stats["outfits"]), 5)
            for orec in stats["outfits"]:
                self.assertTrue(orec["geometry_matches_primary"])
                og = demo_dir / orec["files"]["glb"]
                self.assertTrue(og.is_file())
                self.assertEqual(struct.unpack_from("<I", og.read_bytes(), 0)[0], 0x46546C67)

            # Verify on-disk tamper detection rejects modified pack file
            receipt = json.loads((demo_dir / "receipt.json").read_text(encoding="utf-8"))
            (demo_dir / "viewer.html").write_text(viewer_html + "<!-- tampered -->", encoding="utf-8")
            ok_tampered, _ = verify_character_receipt(receipt, pack_dir=demo_dir)
            self.assertFalse(ok_tampered)

    def test_cli_create_sentence_pack_and_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            create_dir = Path(tmp) / "cli_create"
            self.assertEqual(
                cli_main([
                    "create",
                    "34-year-old Kenyan astrophysicist, warm confident smile, charcoal wool blazer over rust turtleneck",
                    "--out",
                    str(create_dir),
                    "--texture-res",
                    "64",
                ]),
                0,
            )
            self.assertEqual(cli_main(["verify", str(create_dir / "receipt.json")]), 0)
            qr = json.loads((create_dir / "quality_report.json").read_text(encoding="utf-8"))
            self.assertTrue(qr["passed"])
            self.assertEqual(qr["verdict"], "WIN")


if __name__ == "__main__":
    unittest.main()
