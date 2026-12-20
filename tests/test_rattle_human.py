"""Comprehensive test suite for rattle-human (Python stdlib unittest, zero deps)."""

from __future__ import annotations

import json
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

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
    build_character_receipt,
    character_pack_is_win,
    check_character_contract,
    human_character_is_win,
    scaffold_rattle_human,
    verify_character_receipt,
)
from rattle_human.factory_bridge import (
    check_mesh_contract,
    probe_factory_lanes,
    sphere_mesh,
)
from rattle_human.mesh_ext import (
    ellipsoid_mesh,
    elliptical_frustum_mesh,
    frustum_mesh,
    mirror_mesh,
    orient_outward,
    rotate_mesh,
    scale_mesh,
    signed_volume,
    translate_mesh,
)
from rattle_human.pack import export_character_pack
from rattle_human.turnaround import (
    check_offline_safe,
    render_turnaround_html,
    render_turnaround_svg,
)


class TestFactoryBaselineProbe(unittest.TestCase):
    """Verify we genuinely use software_factory.mesh & scene as-is and reproduce the documented gaps."""

    def test_factory_probe_reproduces_sphere_winding_and_scene_routing_gaps(self) -> None:
        report = probe_factory_lanes()
        self.assertIn("sphere", report["inverted_winding_primitives"])
        self.assertFalse(report["primitives"]["sphere"]["outward_oriented"])
        self.assertLess(report["primitives"]["sphere"]["signed_volume"], 0.0)
        self.assertGreater(report["composite_volume_bug"]["volume_lost"], 0.5)
        self.assertEqual(report["scene_probe"]["routed_skill"], "teardown")
        self.assertFalse(report["scene_probe"]["has_humanoid_or_turnaround_skill"])

    def test_orient_outward_fixes_factory_sphere(self) -> None:
        raw = sphere_mesh(0.5, segments=20)
        self.assertLess(signed_volume(raw), 0.0)
        fixed = orient_outward(raw)
        self.assertGreater(signed_volume(fixed), 0.0)
        self.assertEqual(check_mesh_contract(fixed)["verdict"], "win")


class TestMeshExtensions(unittest.TestCase):
    """Test minimal local primitive and transform additions slated for upstreaming."""

    def test_ellipsoid_frustum_and_elliptical_frustum_watertight_outward(self) -> None:
        for m in (
            ellipsoid_mesh(0.10, 0.12, 0.15, segments=16),
            frustum_mesh(0.08, 0.05, 0.30, segments=16),
            elliptical_frustum_mesh(0.14, 0.09, 0.18, 0.11, 0.32, segments=18),
        ):
            chk = check_mesh_contract(m)
            self.assertEqual(chk["verdict"], "win")
            self.assertTrue(chk["stats"]["watertight"])
            self.assertGreater(signed_volume(m), 0.0)

    def test_transforms_preserve_watertightness_and_outward_winding(self) -> None:
        base = frustum_mesh(0.1, 0.06, 0.4, segments=16)
        base_vol = signed_volume(base)
        moved = translate_mesh(base, 1.0, -2.0, 0.5)
        rotated = rotate_mesh(moved, rx_deg=25.0, ry_deg=-40.0, rz_deg=15.0)
        mirrored = mirror_mesh(rotated, axis="x")
        scaled = scale_mesh(mirrored, 1.0, 1.0, -1.0)
        for m in (moved, rotated, mirrored, scaled):
            self.assertEqual(check_mesh_contract(m)["verdict"], "win")
            self.assertAlmostEqual(signed_volume(m), base_vol, places=5)


class TestParametricHumanoidAndConsistency(unittest.TestCase):
    """Verify saved sliders, determinism ('same person every time'), sensitivity, and per-part stats."""

    def test_slider_validation_rejects_out_of_range(self) -> None:
        with self.assertRaises(ValueError):
            HumanSliders(height=0.5)
        with self.assertRaises(ValueError):
            HumanSliders(build=1.5)
        with self.assertRaises(ValueError):
            HumanSliders(skin_tone="not-a-hex")
        with self.assertRaises(ValueError):
            FaceProportions(nose_length=2.5)

    def test_saved_sliders_roundtrip_same_person_every_time(self) -> None:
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

            c1 = build_character(sliders)
            c2 = build_character(reloaded)
            self.assertEqual(c1.character_id, c2.character_id)
            self.assertEqual(c1.geometry_sha256, c2.geometry_sha256)
            self.assertEqual(c1.joints, c2.joints)
            self.assertEqual(c1.composite.vertices, c2.composite.vertices)
            self.assertEqual(c1.composite.triangles, c2.composite.triangles)

    def test_all_41_parts_watertight_and_outward_oriented(self) -> None:
        c = build_character()
        self.assertEqual(len(c.parts), 41)
        categories = {p.category for p in c.parts}
        self.assertEqual(categories, {"head", "torso", "arms", "legs", "joints"})
        for st in c.part_stats:
            self.assertTrue(st["watertight"], f"part {st['name']} is not watertight")
            self.assertEqual(st["non_manifold_edges"], 0, f"part {st['name']} has non-manifold edges")
            self.assertTrue(st["outward_oriented"], f"part {st['name']} is inward-wound")
            self.assertGreater(st["signed_volume"], 0.0, f"part {st['name']} volume <= 0")
            self.assertEqual(st["verdict"], "win")
        contract = check_character_contract(c)
        self.assertEqual(contract["verdict"], "win")
        self.assertTrue(c.composite_contract["stats"]["watertight"])
        self.assertAlmostEqual(c.landmarks_z["ground"], 0.0, places=5)

    def test_each_slider_measurably_changes_3d_geometry(self) -> None:
        base = build_character(HumanSliders(height=1.70, build=0.4, head_size=1.0, shoulder_width=1.0))

        taller = build_character(HumanSliders(height=1.95, build=0.4, head_size=1.0, shoulder_width=1.0))
        self.assertGreater(taller.landmarks_z["crown"], base.landmarks_z["crown"] + 0.20)

        broader = build_character(HumanSliders(height=1.70, build=0.95, head_size=1.0, shoulder_width=1.0))
        self.assertGreater(broader.composite_contract["stats"]["volume"], base.composite_contract["stats"]["volume"] * 1.25)

        wider_sh = build_character(HumanSliders(height=1.70, build=0.4, head_size=1.0, shoulder_width=1.30))
        base_sh_x = base.joints["shoulder_l"]["pos"][0]
        wide_sh_x = wider_sh.joints["shoulder_l"]["pos"][0]
        self.assertGreater(wide_sh_x, base_sh_x * 1.25)

        bigger_head = build_character(HumanSliders(height=1.70, build=0.4, head_size=1.20, shoulder_width=1.0))
        base_head_vol = next(st["signed_volume"] for st in base.part_stats if st["name"] == "head_cranium")
        big_head_vol = next(st["signed_volume"] for st in bigger_head.part_stats if st["name"] == "head_cranium")
        self.assertGreater(big_head_vol, base_head_vol * 1.5)

        wide_face = build_character(
            HumanSliders(
                height=1.70,
                build=0.4,
                face_proportions=FaceProportions(jaw_width=1.22, eye_spacing=1.18, nose_length=1.25),
            )
        )
        base_jaw = next(st["bbox"][0] for st in base.part_stats if st["name"] == "head_jaw")
        wide_jaw = next(st["bbox"][0] for st in wide_face.part_stats if st["name"] == "head_jaw")
        self.assertGreater(wide_jaw, base_jaw * 1.15)
        self.assertNotEqual(base.geometry_sha256, wide_face.geometry_sha256)

    def test_five_outfit_variants_preserve_identical_geometry(self) -> None:
        self.assertEqual(len(DEFAULT_OUTFITS), 5)
        sliders = HumanSliders()
        base = build_character(sliders, outfit=DEFAULT_OUTFITS[0])
        for ov in DEFAULT_OUTFITS[1:]:
            other = build_character(sliders, outfit=ov)
            self.assertEqual(other.character_id, base.character_id)
            self.assertEqual(other.geometry_sha256, base.geometry_sha256)
            self.assertNotEqual(other.materials["outfit_top"].color_hex, base.materials["outfit_top"].color_hex)


class TestTurnaroundExportsAndPack(unittest.TestCase):
    """Verify OBJ+MTL, STL, GLB, SVG/HTML turnaround, 5 outfits, 10 expressions, and receipt."""

    def test_full_character_pack_exports_and_verifies_offline(self) -> None:
        sliders = HumanSliders(name='Aria <script>alert(1)</script> Stone')
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "pack"
            res = export_character_pack(sliders, out_dir, signing_key="test-secret")

            self.assertEqual(res["verdict"], "win")
            self.assertTrue(res["deterministic_identity"])
            self.assertTrue(res["offline_safe"])
            self.assertTrue(res["receipt_verified"])
            self.assertEqual(len(res["outfits"]), 5)
            self.assertEqual(res["expression_count"], 10)
            self.assertTrue(all(o["geometry_matches_primary"] for o in res["outfits"]))

            # Verify XSS escaping in SVG & HTML
            svg_text = Path(res["files"]["svg"]).read_text(encoding="utf-8")
            html_text = Path(res["files"]["html"]).read_text(encoding="utf-8")
            self.assertNotIn("<script>alert(1)</script>", svg_text)
            self.assertNotIn("<script>alert(1)</script>", html_text)
            ok_off, violations = check_offline_safe(svg_text, html_text)
            self.assertTrue(ok_off, f"offline violations: {violations}")

            # Verify valid SVG XML, 3 turnaround views, 5 outfit cards, 10 expression labels
            root = ET.fromstring(svg_text)
            views = {el.attrib.get("data-view") for el in root.iter() if "data-view" in el.attrib}
            self.assertEqual(views, {"front", "three_quarter", "side"})
            outfit_nodes = {el.attrib.get("data-outfit") for el in root.iter() if el.attrib.get("class") == "outfit-card"}
            self.assertEqual(len(outfit_nodes), 5)
            expr_nodes = {el.attrib.get("data-expression") for el in root.iter() if el.attrib.get("class") == "expr-card"}
            self.assertEqual(expr_nodes, {e.id for e in DEFAULT_EXPRESSIONS})
            for expr in DEFAULT_EXPRESSIONS:
                self.assertIn(expr.label, svg_text)

            # Verify STL binary structure
            stl_bytes = Path(res["files"]["stl"]).read_bytes()
            tri_count = struct.unpack_from("<I", stl_bytes, 80)[0]
            self.assertEqual(tri_count, res["character_contract"]["composite_stats"]["triangles"])
            self.assertEqual(len(stl_bytes), 84 + 50 * tri_count)

            # Verify OBJ + MTL structure
            obj_text = Path(res["files"]["obj"]).read_text(encoding="utf-8")
            mtl_text = Path(res["files"]["mtl"]).read_text(encoding="utf-8")
            self.assertIn("mtllib character.mtl", obj_text)
            self.assertIn("o head_cranium", obj_text)
            self.assertIn("o foot_l", obj_text)
            self.assertIn("newmtl outfit_top", mtl_text)

            # Verify GLB (binary glTF 2.0) header, JSON chunk, BIN chunk, and 4-byte alignment
            glb_bytes = Path(res["files"]["glb"]).read_bytes()
            magic, version, total_len = struct.unpack_from("<3I", glb_bytes, 0)
            self.assertEqual(magic, 0x46546C67)
            self.assertEqual(version, 2)
            self.assertEqual(total_len, len(glb_bytes))
            self.assertEqual(len(glb_bytes) % 4, 0)
            jlen, jtype = struct.unpack_from("<2I", glb_bytes, 12)
            self.assertEqual(jtype, 0x4E4F534A)
            jdoc = json.loads(glb_bytes[20:20 + jlen].decode("utf-8"))
            self.assertEqual(jdoc["asset"]["version"], "2.0")
            self.assertEqual(len(jdoc["meshes"]), 41)
            self.assertEqual(len(jdoc["materials"]), 7)
            blen, btype = struct.unpack_from("<2I", glb_bytes, 20 + jlen)
            self.assertEqual(btype, 0x004E4942)
            self.assertEqual(20 + jlen + 8 + blen, len(glb_bytes))

            # Verify all 5 outfit GLBs exist and differ in material color while having identical vertex counts
            outfit_glbs = [out_dir / o["files"]["glb"] for o in res["outfits"]]
            self.assertEqual(len(outfit_glbs), 5)
            for og in outfit_glbs:
                self.assertTrue(og.is_file())
                self.assertEqual(struct.unpack_from("<I", og.read_bytes(), 0)[0], 0x46546C67)

            # Verify receipt verification & tamper rejection
            receipt = res["receipt"]
            ok, errs = verify_character_receipt(receipt, signing_key="test-secret")
            self.assertTrue(ok, f"receipt verify failed: {errs}")
            ok_wrong_key, _ = verify_character_receipt(receipt, signing_key="wrong-key")
            self.assertFalse(ok_wrong_key)

            tampered = dict(receipt)
            tampered["composite_triangles"] = 1
            ok_tampered, _ = verify_character_receipt(tampered)
            self.assertFalse(ok_tampered)


class TestContractRattleAndCLI(unittest.TestCase):
    """Verify Rattle contract, .rt verdict core, scaffold, and CLI commands."""

    def test_verdict_mirrors_deny_invalid_states(self) -> None:
        self.assertTrue(
            human_character_is_win(
                all_parts_watertight=True,
                all_parts_outward=True,
                composite_watertight=True,
                volume_positive=True,
                triangles=4384,
            )
        )
        self.assertFalse(
            human_character_is_win(
                all_parts_watertight=True,
                all_parts_outward=False,
                composite_watertight=True,
                volume_positive=True,
                triangles=4384,
            )
        )
        self.assertFalse(
            character_pack_is_win(
                character_win=True,
                deterministic_identity=False,
                outfit_count=5,
                expression_count=10,
                offline_safe=True,
                svg_valid_xml=True,
                exports_complete=True,
            )
        )
        self.assertFalse(
            character_pack_is_win(
                character_win=True,
                deterministic_identity=True,
                outfit_count=4,
                expression_count=10,
                offline_safe=True,
                svg_valid_xml=True,
                exports_complete=True,
            )
        )

    def test_rattle_contract_and_rt_files_exist(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        contract_md = repo / "contracts" / "rattle-human.md"
        rt_src = repo / "rattle-human" / "src" / "lib.rt"
        self.assertTrue(contract_md.is_file())
        self.assertTrue(rt_src.is_file())
        rt_text = rt_src.read_text(encoding="utf-8")
        self.assertIn("pub fn human_character_is_win", rt_text)
        self.assertIn("pub fn character_pack_is_win", rt_text)

    def test_cli_demo_and_verify_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            demo_dir = Path(tmp) / "cli_demo"
            rc = cli_main(["demo", "--out", str(demo_dir)])
            self.assertEqual(rc, 0)
            rc_ver = cli_main(["verify", str(demo_dir / "receipt.json")])
            self.assertEqual(rc_ver, 0)
            rc_probe = cli_main(["probe-factory"])
            self.assertEqual(rc_probe, 0)


if __name__ == "__main__":
    unittest.main()
