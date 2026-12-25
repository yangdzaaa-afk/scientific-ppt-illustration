# SPDX-License-Identifier: MIT
"""Forward-only local paint: actual slide, source/plan binding, decline drift."""

from base64 import b64decode, b64encode
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json, sys, zlib
from lxml import etree as E
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from edit_native import patch_pptx
from scientific_ppt import plan_request, run_request
from scene_delivery import compile_scene_ir
from structure_data import read_xyz
from sphere_portable import N, NS, P, A, bind_saved_sphere, ident, read, objects, raw
from sphere_portable_issue import verify_saved
from sphere_material import SphereFrame, SphereMaterial, prepare_sphere

ISSUE = "将场景JSON编译为支持跨环境球体改色的原生PPTX"


def op(rgb):
    return "把第1页“water”内编号1原子的基色改为 #" + rgb


EDIT = {"slide": 1, "owner": "water", "atom": 1, "rgb": "06D7B1"}
MEM = "ppt/presentation.xml"
SL = "ppt/slides/slide1.xml"


def scene():
    examples = ROOT / "examples/data"
    data = read_xyz(
        examples / "r11-water.xyz", bonds_path=examples / "r11-water-bonds.json", length_unit="angstrom"
    ).record()
    return {
        "schema_version": 1,
        "page": {"width": 420, "height": 270},
        "objects": [
            {
                "id": "paper",
                "type": "rect",
                "geometry": {"x": 0, "y": 0, "width": 420, "height": 270},
                "style": {"fill": "E8EEF1", "stroke": None},
            },
            {
                "id": "water",
                "type": "ball_stick",
                "geometry": {
                    "structure": data,
                    "camera": {"origin": [205, 131], "scale": 95, "automatic_view": True},
                    "chemistry": "organic",
                    "style": "vesta",
                },
            },
        ],
    }


@pytest.fixture(scope="module")
def issued(tmp_path_factory):
    root = tmp_path_factory.mktemp("original")
    source = root / "scene.json"
    source.write_text(json.dumps(scene()))
    out = root / "original.pptx"
    rep = run_request(ISSUE, sources=[source], destination=out)
    assert rep["status"] == "succeeded"
    return out


def alter(src, out, part, fn):
    with ZipFile(src) as a, ZipFile(out, "x") as b:
        for i in a.infolist():
            val = a.read(i)
            if i.filename == part:
                n = E.fromstring(val)
                fn(n)
                val = E.tostring(n, encoding="utf-8", xml_declaration=True, standalone=True)
            b.writestr(i, val)
    return out


def ext(s, host):
    return s.xpath(".//" + host + ":ext[@uri=$u]", namespaces=N, u=NS)[0]


def mod(v, k="val"):
    v.set(k, str(int(v.get(k)) + 1))


def damage_slide(s, key):
    own = next(g for g in objects(s) if g.tag == P + "grpSp")
    sphere = own.find("p:grpSp", N)
    layer = sphere.find("p:sp", N)
    fill = layer.find("p:spPr/a:gradFill", N)
    if key == "alpha":
        mod(sphere.find(".//a:alpha", N))
    elif key == "line":
        layer.find("p:spPr/a:ln", N).set("w", "429")
    elif key == "geometry":
        mod(sphere.find(".//a:pt", N), "x")
    elif key == "offset":
        mod(sphere.find("p:grpSpPr/a:xfrm/a:off", N), "x")
    elif key in ("source", "atom-source"):
        parent = own if key == "source" else sphere
        v = ident(parent).find(".//{urn:scientific-ppt-illustration:semantic}metadata")
        record = json.loads(v.text)
        assert "source_sha256" in record
        record["source_sha256"] = "0" * 64
        v.text = raw(record).decode()
    elif key == "label":
        ident(sphere).set("name", "same-looking hand-edited group")
    elif key == "plan":
        v = ident(sphere)
        data = json.loads(v.get("descr"))
        data["plan_sha256"] = "3" * 64
        v.set("descr", raw(data).decode())
    elif key == "old-stops":
        fill.find(".//a:srgbClr", N).set("val", "AA7711")
    elif key == "depth":
        own.append(own.find("p:grpSp", N))
    elif key == "page-order":
        s.find("p:cSld/p:spTree", N).append(objects(s)[0])
    elif key == "missing-owner":
        v = ext(s, "a")
        v.getparent().remove(v)
    elif key == "owner-issue":
        ext(s, "a")[0].set("issue", "0" * 32)
    else:
        raise AssertionError(key)


def damage_receipt(p, key):
    e = ext(p, "p")
    r = e[0]
    if key == "missing":
        e.getparent().remove(e)
    elif key == "duplicate":
        e.getparent().append(E.Element(P + "ext", uri=NS))
    elif key == "packed":
        r.text = "non-base64"
    elif key == "truncated":
        r.text = r.text[:-8]
    elif key == "issue":
        r.set("issue", "f" * 32)
    elif key == "payload-plan":
        payload = json.loads(zlib.decompress(b64decode(r.text)))
        payload["owners"][0]["rows"][0]["plan"]["frame"]["radius"] += 1
        b = raw(payload)
        r.text = b64encode(zlib.compress(b)).decode()
        r.set("pin", sha256(b).hexdigest())
    elif key == "wrong-page":
        p.find("p:sldSz", N).set("cx", "888")
    else:
        raise AssertionError(key)


@pytest.mark.parametrize(
    "part,damage,key",
    [
        (SL, damage_slide, k)
        for k in (
            "alpha",
            "line",
            "geometry",
            "offset",
            "source",
            "atom-source",
            "label",
            "plan",
            "old-stops",
            "depth",
            "page-order",
            "missing-owner",
            "owner-issue",
        )
    ]
    + [
        (MEM, damage_receipt, k)
        for k in ("missing", "duplicate", "packed", "truncated", "issue", "payload-plan", "wrong-page")
    ],
)
def test_refuse_local_and_metadata_drift(issued, tmp_path, part, damage, key):
    ops = bind_saved_sphere(issued, EDIT)["operations"]
    changed = alter(issued, tmp_path / "altered.pptx", part, lambda root: damage(root, key))
    original = changed.read_bytes()
    dest = tmp_path / "no.pptx"
    with pytest.raises(ValueError):
        bind_saved_sphere(changed, EDIT)
    with pytest.raises(ValueError):
        patch_pptx(changed, dest, ops)
    assert changed.read_bytes() == original and not dest.exists()
    if key in ("missing-owner", "missing"):
        legacy = [
            {**{k: v for k, v in ops[0].items() if k != "portable_sphere_rgb"}, "atom_rgb": "#AABBCC"}
        ]
        with pytest.raises(ValueError):
            patch_pptx(changed, dest, legacy)


def test_other_user_paint_survives_while_stale_source_fails(issued, tmp_path):
    bound = bind_saved_sphere(issued, EDIT)

    def bg(s):
        objects(s)[0].find("p:spPr/a:solidFill/a:srgbClr", N).set("val", "23C995")

    manual = alter(issued, tmp_path / "manual.pptx", SL, bg)
    out = tmp_path / "again.pptx"
    with pytest.raises(ValueError, match="SHA256 conflict"):
        patch_pptx(manual, out, bound["operations"], bound["source_sha256"])
    assert not out.exists()
    res = run_request(op("06D7B1"), sources=[manual], destination=out)
    assert res["status"] == "succeeded"
    with ZipFile(out) as z:
        assert (
            objects(E.fromstring(z.read(SL)))[0].find("p:spPr/a:solidFill/a:srgbClr", N).get("val")
            == "23C995"
        )


def test_copy_between_independent_issuances(issued, tmp_path):
    same, _ = compile_scene_ir(scene(), tmp_path / "same.pptx", portable_spheres=True)
    with ZipFile(same) as z:
        other = ext(E.fromstring(z.read(MEM)), "p")

    def transplant(n):
        old = ext(n, "p")
        old.getparent().replace(old, deepcopy(other))

    mismatched = alter(issued, tmp_path / "mismatch.pptx", MEM, transplant)
    with pytest.raises(ValueError, match="Wrong owner receipt"):
        bind_saved_sphere(mismatched, EDIT)


def test_real_brief_then_two_oracle_equivalent_saved_edits(issued, tmp_path):
    previous = issued
    initial = issued.read_bytes()
    for col in ("06D7B1", "FE014C"):
        brief = plan_request(op(col), sources=[previous])
        b = brief["source_binding"]
        assert b["state"] == "bound_not_executed" and b["target_count"] == 1
        out = tmp_path / (col + ".pptx")
        state = run_request(op(col), sources=[previous], destination=out)
        assert state["status"] == "succeeded"
        t = b["targets"][0]
        core, rows = verify_saved(out)
        row = rows[t["shape_id"]][2]
        oracle = prepare_sphere(
            SphereFrame.from_record(row["frame"]), SphereMaterial.from_record(row["material"])
        )
        assert raw(oracle.record()) == raw(row) and oracle.sha256 == t["requested_plan_sha256"]
        previous = out
    assert issued.read_bytes() == initial


def test_refusals_for_legacy_and_unscoped_brief(issued, tmp_path):
    assert plan_request(op("123456"), sources=[issued])["source_binding"]["state"] == "bound_not_executed"
    old, _ = compile_scene_ir(scene(), tmp_path / "old.pptx")
    for q, src in [
        (op("123456"), old),
        (op("123456").replace("编号1", "编号99"), issued),
        (op("123456").replace("第1页", "第2页"), issued),
    ]:
        b = plan_request(q, sources=[src])
        assert b["source_binding"]["state"] != "bound_not_executed"
        dest = tmp_path / "none.pptx"
        res = run_request(q, sources=[src], destination=dest)
        assert res["status"] != "succeeded" and not dest.exists()


def test_unsupported_scene_is_not_issued(tmp_path):
    sc = scene()
    sc["objects"] = sc["objects"][:1]
    p = tmp_path / "nothing.pptx"
    with pytest.raises(ValueError, match="No supported portable sphere"):
        compile_scene_ir(sc, p, portable_spheres=True)
    assert not p.exists()


@pytest.mark.parametrize("light", [(0, 0, 1), (0, 0, -1), (-0.43, 0.81, -0.72)])
def test_bounded_replay_tracks_true_generator_even_with_backlighting(light):
    from dataclasses import replace
    from sphere_paint_replay import replay, radial_dials

    frame = SphereFrame((100.25, 80.5), 41.125)
    material = SphereMaterial("metal", "084E91", light_direction=light, opacity=85)
    original = prepare_sphere(frame, material).record()
    dials = radial_dials(original)
    for new in ("000000", "FF00FD", "06D7B1", "FFFFFF"):
        expected = prepare_sphere(frame, replace(material, base_rgb=new)).record()
        assert raw(replay(original, dials, new)) == raw(expected)


def test_explicit_operations_cannot_expand_bound_scope(issued, tmp_path):
    dest = tmp_path / "no.pptx"
    state = run_request(
        op("12009F"),
        sources=[issued],
        destination=dest,
        operations=[{"slide": 1, "name": "paper", "fill_rgb": "112233"}],
    )
    assert state["status"] != "succeeded" and not dest.exists()


def test_unscoped_and_caption_are_not_typed_authority(issued, tmp_path):
    from sphere_portable import request_edit

    for text in ("图注提到：" + op("123456"), op("123456") + "，再移动球体"):
        assert request_edit(text) is None
    for text in (op("123456").replace("第1页", ""), "把第1页球体的基色改为 #123456"):
        plan = plan_request(text, sources=[issued])
        assert plan["source_binding"]["state"] != "bound_not_executed"
        dest = tmp_path / "none.pptx"
        assert (
            run_request(text, sources=[issued], destination=dest)["status"] != "succeeded"
            and not dest.exists()
        )
