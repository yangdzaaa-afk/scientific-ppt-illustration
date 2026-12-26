# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Targeted changes preserve manual work, untouched objects and package resources."""
import hashlib
import json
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
        c.text("Unicode formula", "O₂", 50, 60, 300, 40)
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

    def test_existing_unicode_script_text_does_not_block_unrelated_edit(self):
        self.create_source()
        patch_pptx(self.source, self.output, [
            {"slide": 1, "name": "Editable label", "text": "Updated label"}
        ])
        assert not audit(self.output)["errors"]


    def test_semantic_text_and_role_selectors_locate_without_shape_id(self):
        self.create_source()
        patch_pptx(self.source, self.output, [
            {"slide": 1, "text_contains": "Original", "text": "Updated label"},
            {"slide": 1, "role": "electrode", "fill_rgb": "C0D0E0"},
        ])
        shapes = Presentation(self.output).slides[0].shapes
        self.assertEqual(next(s.text for s in shapes if s.name == "Editable label"), "Updated label")
        self.assertEqual(next(s.fill.fore_color.rgb.__str__() for s in shapes
                              if s.name == "Working electrode"), "C0D0E0")

    def test_semantic_text_selector_rejects_ambiguous_match(self):
        self.create_source()
        deck = Presentation(self.source)
        box = deck.slides[0].shapes.add_textbox(1, 1, 100, 100)
        box.text = "Original label duplicate"
        deck.save(self.source)
        with self.assertRaisesRegex(ValueError, "found 2"):
            patch_pptx(self.source, self.output, [
                {"slide": 1, "text_contains": "label", "text": "Updated"}
            ])
        self.assertFalse(self.output.exists())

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

    def test_exact_archived_atom7_rgb_preserves_geometry_and_can_be_reapplied(self):
        source = ROOT / "docs/gallery/3d-structures/benzaldehyde-native.pptx"
        # Fixed original C atom whose archived plan was exactly reproduced by
        # the independent cloud runtime. No desktop-host claim. Atom 5 is a
        # separate, intentionally NOT-portable case; never substitute targets.
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),
                         "93b606f6ba2c8e3a866fec9bde89e1d8d595e8285408e87fc6db6a0638835539")
        operation = {"slide": 1, "within": "benzaldehyde-native",
                     "metadata": {"kind": "ball_stick_atom", "identity": 7}, "atom_rgb": "#007A84"}
        report = patch_pptx(source, self.output, [operation])
        target = report["changes"][0]
        self.assertEqual(target["base_rgb"], "007A84")
        self.assertEqual({e["role"] for e in target["layers"]}, {"base", "diffuse", "specular", "rim"})
        old = read_inventory(source)["slides"][0]["shapes"]
        new = read_inventory(self.output)["slides"][0]["shapes"]
        changed = {target["shape_id"], *(e["shape_id"] for e in target["layers"])}
        for before, after in zip(old, new, strict=True):
            if before["shape_id"] not in changed:
                self.assertEqual(before, after)
            self.assertEqual(before["bounds_emu"], after["bounds_emu"])
            self.assertEqual(before["metadata"], after["metadata"])
        restored = self.root / "restored.pptx"
        patch_pptx(self.output, restored, [dict(operation, atom_rgb=target["previous_rgb"])])
        self.assertEqual(read_inventory(restored)["slides"][0]["shapes"], old)
        manual = self.root / "hand-adjusted.pptx"
        patch_pptx(self.output, manual, [{
            "slide": 1, "shape_id": target["layers"][0]["shape_id"],
            "gradient_stops": [{"index": 2, "rgb": "AA3131"}],
        }])
        with self.assertRaisesRegex(ValueError, "manually edited"):
            patch_pptx(manual, self.source, [operation])
        self.assertFalse(self.source.exists())

    def test_metadata_group_fit_and_identity_ungroup(self):
        canvas = Canvas()
        for i in range(2):
            part = canvas.rect(f"Label {i}", 30 + 50*i, 50, 50, 50, "112233")
            set_semantic_metadata(part, {"assembly": "labels", "id": f"label{i}"})
        canvas.rect("Other", 310, 150, 40, 50, "AABBCC")
        canvas.save(self.source)
        original = read_inventory(self.source)["slides"][0]["shapes"]
        group = {"name": "Legend", "metadata": {"assembly": "labels"}, "expected": 2}
        info = patch_pptx(self.source, self.output, [{"slide": 1, "group": group}])
        self.assertEqual(info["changes"][0]["member_ids"], [r["shape_id"] for r in original[:2]])
        undo = {"slide": 1, "name": "Legend", "ungroup": True}
        restored = self.root / "restored.pptx"
        patch_pptx(self.output, restored, [undo])
        self.assertEqual(read_inventory(restored)["slides"][0]["shapes"], original)
        fitted = self.root / "fit.pptx"
        patch_pptx(self.output, fitted, [{"slide": 1, "name": "Legend", "fit_mm": [5, 5, 80, 60]}])
        rows = read_inventory(fitted)["slides"][0]["shapes"]
        self.assertEqual(rows[0]["bounds_emu"], [5*36000, 15*36000, 80*36000, 40*36000])
        self.assertEqual(rows[-1], original[-1])
        self.assertEqual(rows[1]["metadata"], original[0]["metadata"])
        with self.assertRaisesRegex(ValueError, "identity group transform"):
            patch_pptx(fitted, self.root / "invalid.pptx", [undo])

    def test_revision_records_native_group_and_repositioning(self):
        from figure_revision import revise
        self.create_source()
        config = self.root / "revision.json"
        config.write_text(json.dumps({
            "base": self.source.name,
            "native_edits": [
                {"slide": 1, "group": {"name": "Labels", "members": [
                    {"name": "Editable label"}, {"name": "Rich formula"}]}},
                {"slide": 1, "name": "Labels", "fit_mm": [10, 10, 90, 40]},
            ],
        }), encoding="utf-8")
        delivery = self.root / "delivery"
        changes = revise(config, delivery)["native_edits"]
        self.assertEqual([c["fields"] for c in changes], [["group"], ["fit_mm"]])
        self.assertEqual(changes[0]["shape_id"], changes[1]["shape_id"])
        self.assertEqual(len(changes[0]["member_ids"]), 2)
        self.assertEqual(changes, json.loads((delivery / "revision.json").read_text(encoding="utf-8"))["native_edits"])

    def test_group_preserves_z_order_and_rejects_crossing_unselected_shapes(self):
        self.create_source()
        def group(*names):
            return {"slide": 1, "group": {"name": "Labels", "members": [{"name": n} for n in names]}}
        for names in [("Working electrode", "Editable label"), ("Child A", "Editable label"),
                      ("Child A", "Child A")]:
            with self.assertRaises(ValueError):
                patch_pptx(self.source, self.output, [group(*names)])
            self.assertFalse(self.output.exists())
        patch_pptx(self.source, self.output, [group("Rich formula", "Editable label")])
        legend = next(s for s in Presentation(self.output).slides[0].shapes if s.name == "Labels")
        self.assertEqual([s.name for s in legend.shapes], ["Editable label", "Rich formula"])

    def test_group_refuses_external_connector_or_animation_target(self):
        from pptx.enum.shapes import MSO_CONNECTOR
        canvas = Canvas()
        first = canvas.rect("A", 10, 10, 50, 50, "ABCDEF")
        canvas.rect("B", 80, 10, 50, 50, "ABCDEF")
        connector = canvas.slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 100, 100)
        connector.begin_connect(first, 0)
        canvas.save(self.source)
        operation = {"slide": 1, "group": {"name": "AB", "members": [{"name": "A"}, {"name": "B"}]}}
        with self.assertRaisesRegex(ValueError, "connector crosses"):
            patch_pptx(self.source, self.output, [operation])
        self.assertFalse(self.output.exists())
        connector._element.getparent().remove(connector._element)
        timing = E.SubElement(canvas.slide._element, "{" + N["p"] + "}timing")
        E.SubElement(timing, "{" + N["p"] + "}spTgt", spid=str(first.shape_id))
        animated = self.root / "animated.pptx"
        canvas.save(animated)
        with self.assertRaisesRegex(ValueError, "animation targets"):
            patch_pptx(animated, self.output, [operation])
        self.assertFalse(self.output.exists())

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

    def test_joint_move_keeps_native_attachments_and_free_endpoint(self):
        from figure_geometry import _read_endpoints
        from native_connections import connect_shapes, connection_sites

        c = Canvas()
        left = c.rect("Feed", 30, 30, 40, 40, "AABBCC")
        right = c.rect("Cell", 180, 40, 40, 40, "DDEEFF")
        incident = connect_shapes(c, "Flow", left, right, kind="elbow", width=2)
        free = connect_shapes(c, "Probe", left, right, source_site=2, target_site=2)
        free_ref = free._element.find(".//a:endCxn", N)
        free_ref.getparent().remove(free_ref)
        reference = c.rect("Reference", 310, 30, 30, 30, "8899AA")
        sink = c.rect("Sink", 420, 90, 40, 40, "8899AA")
        unrelated = connect_shapes(c, "Control", reference, sink)
        c.save(self.source)
        original = self.source.read_bytes()
        result = patch_pptx(self.source, self.output, [{
            "slide": 1,
            "move_connected": [
                {"select": {"name": "Feed"}, "delta_mm": [4, 10]},
                {"select": {"shape_id": right.shape_id}, "delta_mm": [0, -5]},
            ],
        }])
        slide = Presentation(self.output).slides[0]
        objects = {s.name: s for s in slide.shapes}
        flows = {row["name"]: row for row in result["changes"][0]["connectors"]}
        self.assertEqual(set(flows), {"Flow", "Probe"})
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(objects["Feed"].left, left.left + 144000)
        self.assertEqual(objects["Cell"].top, right.top - 180000)
        self.assertEqual(objects["Control"]._element.xml, unrelated._element.xml)

        for original_arrow in (incident, free):
            arrow = objects[original_arrow.name]
            for expr in ("p:nvCxnSpPr", "p:spPr/a:prstGeom", "p:spPr/a:ln"):
                self.assertEqual(
                    E.tostring(arrow._element.find(expr, N)),
                    E.tostring(original_arrow._element.find(expr, N)),
                )
        updated = _read_endpoints(objects["Flow"]._element.find("p:spPr/a:xfrm", N))
        self.assertEqual(updated, [connection_sites(objects["Feed"])[3],
                                   connection_sites(objects["Cell"])[1]])
        self.assertEqual(flows["Probe"]["before_emu"][1], flows["Probe"]["after_emu"][1])
        self.assertIsNone(flows["Probe"]["attachments"][1])

    def test_joint_translation_resolves_a_temporary_endpoint_collision(self):
        from native_connections import connect_shapes

        c = Canvas()
        left = c.rect("Feed", 30, 30, 40, 40, "AABBCC")
        right = c.rect("Cell", 180, 30, 40, 40, "DDEEFF")
        connect_shapes(c, "Flow", left, right)
        c.save(self.source)
        gap = right.left - left.left - left.width
        result = patch_pptx(self.source, self.output, [{
            "slide": 1,
            "move_connected": [
                {"select": {"name": shape.name}, "delta_mm": [gap / 36000, 0]}
                for shape in (left, right)
            ],
        }])
        [flow] = result["changes"][0]["connectors"]
        self.assertEqual(flow["after_emu"], [(x + gap, y) for x, y in flow["before_emu"]])

    def test_connected_move_uses_slide_axes_in_scaled_rotated_groups(self):
        from figure_geometry import _read_endpoints
        from native_connections import connect_shapes, connection_sites
        from pptx_primitives import group_transform

        c = Canvas()
        left = c.rect("Tank", 30, 30, 40, 40, "AABBCC")
        right = c.rect("Pump", 180, 40, 40, 40, "DDEEFF")
        right.rotation = 30
        arrow = connect_shapes(c, "Outlet", left, right)
        inner = c.group("Loop", [left, right, arrow])
        mark = c.rect("Support", 290, 100, 30, 20, "AABBCC")
        outer = c.group("Assembly", [inner, mark])
        group_transform(inner, extent=(380, 150), child_extent=(190, 50), flip_h=True)
        group_transform(outer, rotation=90)
        c.save(self.source)

        result = patch_pptx(self.source, self.output, [{
            "slide": 1,
            "move_connected": [
                {"select": {"name": "Tank", "within": "Assembly"}, "delta_mm": [3, 4]},
            ],
        }])
        [assembly] = Presentation(self.output).slides[0].shapes
        loop, _ = assembly.shapes
        self.assertEqual(
            result["changes"][0]["moves"][0]["delta_parent_emu"], [-72000, -36000]
        )
        for before, after in ((outer, assembly), (inner, loop)):
            self.assertEqual(
                E.tostring(before._element.find("p:grpSpPr", N)),
                E.tostring(after._element.find("p:grpSpPr", N)),
            )
        updated_left, fixed_right, updated_arrow = loop.shapes
        self.assertEqual((updated_left.left, updated_left.top),
                         (left.left - 72000, left.top - 36000))
        self.assertEqual(fixed_right._element.xml, right._element.xml)
        self.assertEqual(
            _read_endpoints(updated_arrow._element.find("p:spPr/a:xfrm", N)),
            [connection_sites(updated_left, parent_local=True)[3],
             connection_sites(fixed_right, parent_local=True)[1]],
        )

    def test_connected_move_rejects_unsupported_routes_atomically(self):
        from native_connections import connect_shapes

        for mode, reason in (
            ("curve", "straight or elbow"),
            ("cross-group", "same parent"),
            ("extent", "DrawingML limits"),
            ("coincident", "endpoints coincide"),
        ):
            with self.subTest(mode=mode):
                c = Canvas()
                left = c.rect("Feed", 30, 30, 40, 40, "AABBCC")
                right = c.rect("Cell", 180, 30, 40, 40, "DDEEFF")
                arrow = connect_shapes(c, "Arrow", left, right)
                delta = [2, 4]
                if mode == "curve":
                    arrow._element.find("p:spPr/a:prstGeom", N).set("prst", "curvedConnector3")
                elif mode == "cross-group":
                    c.group("Other parent", [right])
                elif mode == "extent":
                    delta = [1e306, 0]
                else:
                    delta = [(right.left - left.left - left.width) / 36000, 0]
                source = self.root / (mode + ".pptx")
                c.save(source)
                original = source.read_bytes()
                with self.assertRaisesRegex(ValueError, reason):
                    patch_pptx(source, self.output, [{
                        "slide": 1,
                        "move_connected": [{"select": {"name": "Feed"}, "delta_mm": delta}],
                    }])
                self.assertFalse(self.output.exists())
                self.assertEqual(source.read_bytes(), original)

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


    def test_raw_unicode_script_in_existing_slide_does_not_block_targeted_edit(self):
        self.create_source()
        with ZipFile(self.source) as archive:
            parts = {name: archive.read(name) for name in archive.namelist()}
        root = E.fromstring(parts["ppt/slides/slide1.xml"])
        node = root.find(".//a:t", N)
        node.text = (node.text or "") + " O₂"
        parts["ppt/slides/slide1.xml"] = E.tostring(root)
        with ZipFile(self.source, "w") as archive:
            for name, data in parts.items():
                archive.writestr(name, data)
        self.assertTrue(audit(self.source)["errors"])
        report = patch_pptx(
            self.source, self.output, [{"slide": 1, "name": "Editable label", "text": "Updated"}]
        )
        self.assertTrue(any("Unicode script characters" in row for row in report["validation"]["warnings"]))
        self.assertFalse(audit(self.output)["errors"])


    def test_nested_shape_move_uses_group_local_scale(self):
        self.create_source()
        report = patch_pptx(
            self.source, self.output,
            [{"slide": 1, "name": "Child A", "move_mm": [2, 3]}],
        )
        assert report["changes"][0]["name"] == "Child A"
        before = read_inventory(self.source, slide=1)["slides"][0]["shapes"]
        after = read_inventory(self.output, slide=1)["slides"][0]["shapes"]
        old = next(row for row in before if row["name"] == "Child A")
        new = next(row for row in after if row["name"] == "Child A")
        assert new["bounds_emu"][0] - old["bounds_emu"][0] == 72000
        assert new["bounds_emu"][1] - old["bounds_emu"][1] == 108000


if __name__ == "__main__":
    unittest.main()
