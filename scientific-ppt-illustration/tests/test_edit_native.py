# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Targeted changes preserve manual work, untouched objects and package resources."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_pptx import audit
from edit_native import N, patch_pptx, read_inventory, set_semantic_metadata
from pptx import Presentation
from pptx_primitives import Canvas, native3d


def members(path):
    with ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


class TargetedEditTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source, self.output = self.root / "source.pptx", self.root / "output.pptx"

    def create_source(self):
        c = Canvas()
        target = c.rect("Working electrode", 60, 90, 110, 180, "778899")
        target._element.find("p:nvSpPr/p:cNvPr", N).set("descr", "Original user alt text")
        set_semantic_metadata(target, {"id": "working-electrode", "role": "electrode"})
        native3d(target, depth=7, material="metal")
        untouched = c.rect("User adjusted component", 310, 120, 180, 110, "334455")
        untouched.left += 12345
        untouched.rotation = 17
        c.text("Editable label", "Original label", 50, 10, 300, 40)
        c.formula_text("Rich formula", "SO_4^2-", 500, 30, 240, 50)
        c.slide.notes_slide.notes_text_frame.text = "User notes and unpublished explanation"
        children = [c.rect("Child A", 620, 240, 50, 70, "AABBCC"),
                    c.rect("Child B", 680, 240, 50, 70, "DDEEFF")]
        c.group("Nested assembly", children)
        c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
        c.save(self.source)
        return target.shape_id

    def test_local_color_move_and_label_preserve_user_adjustments_and_other_parts(self):
        target_id = self.create_source()
        before = self.source.read_bytes()
        old_parts = members(self.source)
        old_slide = E.fromstring(old_parts["ppt/slides/slide1.xml"])
        untouched_before = old_slide.xpath("//p:sp[p:nvSpPr/p:cNvPr[@name='User adjusted component']]", namespaces=N)[0]
        report = patch_pptx(self.source, self.output, [
            {"slide": 1, "shape_id": target_id, "fill_rgb": "C0D0E0", "opacity": 35, "move_mm": [0, 2]},
            {"slide": 1, "name": "Editable label", "text": "User requested label"},
        ], hashlib.sha256(before).hexdigest())
        self.assertEqual(self.source.read_bytes(), before)
        new_parts = members(self.output)
        changed = [name for name in old_parts if old_parts[name] != new_parts[name]]
        self.assertEqual(changed, ["ppt/slides/slide1.xml"])
        self.assertEqual(report["changed_parts"], changed)
        new_slide = E.fromstring(new_parts[changed[0]])
        untouched_after = new_slide.xpath("//p:sp[p:nvSpPr/p:cNvPr[@name='User adjusted component']]", namespaces=N)[0]
        self.assertEqual(E.tostring(untouched_before), E.tostring(untouched_after))
        restored = Presentation(self.output).slides[0].shapes
        target = next(shape for shape in restored if shape.shape_id == target_id)
        self.assertEqual(target.fill.fore_color.rgb.__str__(), "C0D0E0")
        self.assertEqual(target.top, 90 * 10160 + 2 * 36000)
        self.assertEqual(target._element.spPr.find("a:sp3d", N).get("extrusionH"), str(7 * 12700))
        self.assertEqual(next(s.text for s in restored if s.name == "Editable label"), "User requested label")
        self.assertFalse(audit(self.output)["errors"])

    def test_layer_reorder_and_name_preserve_shape_identity_and_group(self):
        target_id = self.create_source()
        patch_pptx(self.source, self.output, [
            {"slide": 1, "shape_id": target_id, "rename": "RDE", "z_order": "front"},
            {"slide": 1, "name": "Child A", "within": "Nested assembly", "z_order": "forward"},
        ])
        shapes = Presentation(self.output).slides[0].shapes
        self.assertEqual((shapes[-1].name, shapes[-1].shape_id), ("RDE", target_id))
        group = next(s for s in shapes if s.name == "Nested assembly")
        self.assertEqual([shape.name for shape in group.shapes], ["Child B", "Child A"])
        self.assertEqual(read_inventory(self.output)["slides"][0]["shapes"][-1]["metadata"]["id"],
                         "working-electrode")

    def test_inventory_and_semantic_selection_retain_alt_text_and_nested_identity(self):
        self.create_source()
        inventory = read_inventory(self.source)
        rows = inventory["slides"][0]["shapes"]
        electrode = next(row for row in rows if row["metadata"].get("id") == "working-electrode")
        self.assertEqual(electrode["alt_text"], "Original user alt text")
        child = next(row for row in rows if row["name"] == "Child A")
        self.assertEqual(child["parent_path"][0]["name"], "Nested assembly")
        patch_pptx(self.source, self.output, [
            {"slide": 1, "semantic_id": "working-electrode", "fill_rgb": "ABCDEF"}])
        updated = read_inventory(self.output)["slides"][0]["shapes"]
        self.assertEqual(next(row for row in updated if row["shape_id"] == electrode["shape_id"])["alt_text"],
                         "Original user alt text")

    def test_logical_slide_order_is_resolved_from_relationships(self):
        self.create_source()
        parts = members(self.source)
        presentation = E.fromstring(parts["ppt/presentation.xml"])
        order = presentation.find("p:sldIdLst", N)
        first, second = list(order)
        order.remove(first); order.append(first)
        reordered = self.root / "reordered.pptx"
        with ZipFile(reordered, "w") as archive:
            for name, data in parts.items():
                archive.writestr(name, E.tostring(presentation) if name == "ppt/presentation.xml" else data)
        inventory = read_inventory(reordered)
        self.assertEqual(inventory["slides"][0]["part"], "ppt/slides/slide2.xml")
        patch_pptx(reordered, self.output, [{"slide": 2, "name": "Editable label", "text": "Second logical slide"}])
        restored = Presentation(self.output)
        self.assertFalse(restored.slides[0].shapes)
        self.assertEqual(next(s.text for s in restored.slides[1].shapes if s.name == "Editable label"),
                         "Second logical slide")

    def test_hash_conflict_and_any_invalid_operation_leave_no_output(self):
        self.create_source()
        before = self.source.read_bytes()
        for operations, expected in [
            ([{"slide": 1, "name": "Editable label", "text": "Changed"}], "0" * 64),
            ([{"slide": 1, "name": "Editable label", "text": "Changed"},
              {"slide": 1, "name": "Rich formula", "text": "flattened"}], None),
            ([{"slide": 1, "name": "Working electrode", "fill_rgb": "bad"}], None),
            ([{"slide": 1, "name": "Child A", "move_mm": [0, 2]}], None),
            ([{"slide": 1, "name": "Working electrode", "opacity": float("nan")}], None),
        ]:
            with self.subTest(operations=operations), self.assertRaises(ValueError):
                patch_pptx(self.source, self.output, operations, expected)
            self.assertFalse(self.output.exists())
            self.assertEqual(self.source.read_bytes(), before)

    def test_ambiguous_name_and_existing_destination_are_refused(self):
        c = Canvas()
        c.rect("Same name", 0, 0, 20, 20, "112233")
        c.rect("Same name", 30, 0, 20, 20, "445566")
        c.save(self.source)
        with self.assertRaisesRegex(ValueError, "match one shape"):
            patch_pptx(self.source, self.output, [{"slide": 1, "name": "Same name", "fill_rgb": "FFFFFF"}])
        self.output.write_bytes(b"User-owned existing file")
        with self.assertRaises(FileExistsError):
            patch_pptx(self.source, self.output, [{"slide": 1, "shape_id": 2, "fill_rgb": "FFFFFF"}])
        self.assertEqual(self.output.read_bytes(), b"User-owned existing file")

    def test_opacity_only_cannot_flatten_an_existing_gradient(self):
        from pptx_primitives import MATERIALS
        c = Canvas(); c.rect("Metal gradient", 0, 0, 20, 20, MATERIALS["steel"]); c.save(self.source)
        with self.assertRaisesRegex(ValueError, "explicit RGB solid fill"):
            patch_pptx(self.source, self.output, [{"slide": 1, "name": "Metal gradient", "opacity": 40}])
        self.assertFalse(self.output.exists())

    def test_recolor_preserves_alpha_and_every_other_existing_color_transform(self):
        c = Canvas()
        shape = c.rect("Manually styled", 30, 30, 80, 80, "778899")
        color = shape._element.spPr.find("a:solidFill/a:srgbClr", N)
        for kind, value in (("alpha", "55000"), ("tint", "18000"),
                            ("lumMod", "72000"), ("lumOff", "10000"),
                            ("satMod", "85000"), ("alphaMod", "80000")):
            E.SubElement(color, "{" + N["a"] + "}" + kind, val=value)
        transforms_before = [E.tostring(node) for node in color]
        c.save(self.source)
        summary = read_inventory(self.source)["slides"][0]["shapes"][0]["fill"]
        self.assertEqual(summary["type"], "solidFill")
        self.assertEqual(summary["color_type"], "srgbClr")
        self.assertEqual(summary["rgb"], "778899")
        self.assertTrue(summary["locally_editable_rgb"])
        self.assertEqual([node["type"] for node in summary["transforms"]],
                         ["alpha", "tint", "lumMod", "lumOff", "satMod", "alphaMod"])
        patch_pptx(self.source, self.output,
                   [{"slide": 1, "name": "Manually styled", "fill_rgb": "B18C65"}])
        restored = Presentation(self.output).slides[0].shapes[0]
        updated_color = restored._element.spPr.find("a:solidFill/a:srgbClr", N)
        self.assertEqual(updated_color.get("val"), "B18C65")
        self.assertEqual([E.tostring(node) for node in updated_color], transforms_before)
        opacity_output = self.root / "opacity-edited.pptx"
        patch_pptx(self.source, opacity_output,
                   [{"slide": 1, "name": "Manually styled", "opacity": 30}])
        updated_color = Presentation(opacity_output).slides[0].shapes[0]._element.spPr.find(
            "a:solidFill/a:srgbClr", N)
        self.assertEqual(updated_color.get("val"), "778899")
        self.assertEqual(updated_color.find("a:alpha", N).get("val"), "30000")
        self.assertIsNone(updated_color.find("a:alphaMod", N))
        self.assertEqual([E.tostring(node) for node in updated_color if E.QName(node).localname != "alpha"],
                         [xml for xml, node in zip(transforms_before, color)
                          if E.QName(node).localname not in {"alpha", "alphaMod", "alphaOff"}])

    def test_recolor_and_opacity_refuse_gradient_theme_and_inherited_fills(self):
        from pptx_primitives import MATERIALS
        for kind in ("gradient", "theme", "inherited", "none"):
            with self.subTest(kind=kind):
                c = Canvas()
                shape = c.rect("Keep fill", 30, 30, 80, 80,
                               MATERIALS["steel"] if kind == "gradient" else "778899")
                properties = shape._element.spPr
                if kind == "theme":
                    fill = properties.find("a:solidFill", N)
                    fill.remove(fill[0])
                    themed = E.SubElement(fill, "{" + N["a"] + "}schemeClr", val="accent2")
                    E.SubElement(themed, "{" + N["a"] + "}lumMod", val="60000")
                elif kind in {"inherited", "none"}:
                    fill = properties.find("a:solidFill", N)
                    properties.remove(fill)
                    if kind == "none":
                        properties.insert(2, E.Element("{" + N["a"] + "}noFill"))
                source = self.root / (kind + ".pptx")
                c.save(source)
                before = source.read_bytes()
                summary = read_inventory(source)["slides"][0]["shapes"][0]["fill"]
                self.assertEqual(summary["type"], {"gradient": "gradFill", "theme": "solidFill",
                                                  "inherited": "inherited", "none": "noFill"}[kind])
                self.assertFalse(summary["locally_editable_rgb"])
                if kind == "theme":
                    self.assertEqual(summary["color_type"], "schemeClr")
                    self.assertEqual(summary["color_value"], "accent2")
                for change in ({"fill_rgb": "B18C65"}, {"opacity": 30}):
                    with self.assertRaisesRegex(ValueError, "explicit RGB solid fill"):
                        patch_pptx(source, self.output, [{"slide": 1, "name": "Keep fill", **change}])
                    self.assertFalse(self.output.exists())
                    self.assertEqual(source.read_bytes(), before)

    def test_moving_attached_shape_requires_joint_connector_update(self):
        from scientific_components import attached_connector
        c = Canvas()
        left = c.rect("Left", 30, 30, 40, 40, "AABBCC")
        right = c.rect("Right", 180, 30, 40, 40, "DDEEFF")
        attached_connector(c, "Attached", left, right)
        c.save(self.source)
        with self.assertRaisesRegex(ValueError, "attached connectors"):
            patch_pptx(self.source, self.output, [{"slide": 1, "name": "Left", "move_mm": [2, 0]}])
        self.assertFalse(self.output.exists())

    def test_patch_gradient_and_arrow_stroke_without_reserializing_other_content(self):
        from pptx_primitives import MATERIALS
        from scientific_components import attached_connector

        c = Canvas()
        atom = c.rect("Material layer", 25, 30, 50, 50, MATERIALS["steel"])
        atom._element.find("p:nvSpPr/p:cNvPr", N).set(
            "descr", '{"kind":"sphere_material_layer","role":"diffuse"}'
        )
        c.group("Atom 1", [atom])
        left = c.rect("Source", 110, 30, 30, 30, "112233")
        right = c.rect("Destination", 190, 30, 30, 30, "778899")
        arrow = attached_connector(c, "Reaction arrow", left, right)
        set_semantic_metadata(arrow, {"role": "reaction", "index": 3})
        c.slide.notes_slide.notes_text_frame.text = "Draft notes"
        c.save(self.source)
        # An existing author's content should survive even when it resembles
        # publishing boilerplate which the broad Office cleanup would remove.
        old = members(self.source)
        old["ppt/notesSlides/notesSlide1.xml"] = old["ppt/notesSlides/notesSlide1.xml"].replace(
            b"Draft notes", b"This file was generated by Python"
        )
        with ZipFile(self.source, "w") as package:
            for name, content in old.items():
                package.writestr(name, content)
        patch_pptx(self.source, self.output, [
            {"slide": 1, "within": "Atom 1", "metadata": {"role": "diffuse"},
             "gradient_stops": [{"index": 2, "rgb": "CC8833"}]},
            {"slide": 1, "metadata": {"role": "reaction", "index": 3},
             "line_pt": 1.4, "line_rgb": "305C81"},
        ])
        after = members(self.output)
        self.assertEqual([key for key in old if old[key] != after[key]], ["ppt/slides/slide1.xml"])
        values = read_inventory(self.output, slide=1, metadata={"role": "diffuse"})
        self.assertEqual(values["slides"][0]["shapes"][0]["fill"]["stops"][1]["rgb"], "CC8833")
        orig, edited = (E.fromstring(parts["ppt/slides/slide1.xml"]) for parts in (old, after))
        for expr in ("//a:stCxn", "//a:endCxn", "//a:tailEnd", "//a:gradFill/a:lin"):
            self.assertEqual([E.tostring(n) for n in orig.xpath(expr, namespaces=N)],
                             [E.tostring(n) for n in edited.xpath(expr, namespaces=N)])


if __name__ == "__main__":
    unittest.main()
