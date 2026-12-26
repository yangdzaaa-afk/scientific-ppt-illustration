# SPDX-License-Identifier: MIT
"""Real OLE/EMF delivery identity. No host, mocked scanner or clipboard."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import shutil
import sys
from zipfile import ZIP_DEFLATED, ZipFile

import olefile
import pytest
from lxml import etree as ET

PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG / "scripts"))
from origin_delivery import validate
from origin_figures import build
from origin_package import A, MC, P, R, digest
from scientific_ppt import run_request


def built_folder(tmp_path):
    """Use the real portable builder to import measured multi-curve XANES and its edge panel."""
    src = tmp_path / "archive.pptx"
    shutil.copyfile(PKG.parent / "docs/gallery/output/xas/figure.pptx", src)
    recipe = tmp_path / "recipe.json"
    panels = [{"id": name, "source": src.name, "embedded_panel": ref}
              for name, ref in [("spectra", "1/xanes"), ("energy", "1/edge")]]
    recipe.write_text(json.dumps({"request": {"flow": "balanced", "page": [178, 90]},
                                  "figures": [{"panels": panels}]}))
    out = tmp_path / "bundle"
    build(recipe, out)
    return out


def _read(path):
    return json.loads(path.read_text())


def _parts(path):
    with ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def _rewrite(path, parts):
    with ZipFile(path, "w", ZIP_DEFLATED) as z:
        for n, data in parts.items():
            z.writestr(n, data)


@pytest.mark.parametrize("mode,field", [
    ("swapped-emf", "emf_sha256"), ("one-wrong-emf", "emf_sha256"),
    ("cached-legend", "ole_sha256"), ("swapped-ole", "contents_sha256"),
    ("wrong-slot", "box_mm"), ("wrong-class", "progId"),
    ("correct-alternate", None), ("different-alternate", "alternate picture"),
])
def test_readonly_entry_checks_the_actual_project_preview_and_position(tmp_path, mode, field):
    folder = built_folder(tmp_path)
    deck = folder / "figures.pptx"
    index = folder / "index.json"
    snapshots = [p["embedded"] for p in _read(index)["figures"][0]["panels"]]
    a, b = snapshots
    parts = _parts(deck)
    src = tmp_path / "archive.pptx"
    original_ole = parts[a["ole"]]
    if mode in ("swapped-emf", "one-wrong-emf", "swapped-ole"):
        key = "ole" if mode == "swapped-ole" else "emf"
        first = parts[a[key]]
        parts[a[key]] = parts[b[key]]
        if mode != "one-wrong-emf":
            parts[b[key]] = first
    elif mode == "cached-legend":
        # Change only the actual OLE display cache. Its editable CPYUA project
        # stream and the normal PPT EMF still match the original.
        buf = BytesIO(original_ole)
        with olefile.OleFileIO(buf, write_mode=True) as obj:
            cache = "\x02OlePres000"
            before = obj.openstream(cache).read()
            after = before.replace("Reduced".encode("utf-16le"), "Oxidize".encode("utf-16le"))
            assert after != before and len(after) == len(before)
            obj.write_stream(cache, after)
        parts[a["ole"]] = buf.getvalue()
    else:
        tree = ET.fromstring(parts[a["slide_part"]])
        f, g = tree.iter(P + "graphicFrame")
        if mode == "wrong-class":
            for obj in f.iter(P+"oleObj"):
                obj.set("progId", "Origin888.Graph")
        elif mode == "wrong-slot":
            x1, x2 = (n.find(P+"xfrm/"+A+"off").get("x") for n in (f, g))
            for frame, x in ((f, x2), (g, x1)):
                for transform in [frame.find(P+"xfrm"), *frame.iter(A+"xfrm")]:
                    transform.find(A+"off").set("x", x)
        else:
            outer = ET.Element(MC+"AlternateContent")
            f.getparent().replace(f, outer)
            ET.SubElement(outer, MC+"Choice", Requires="p14", nsmap={
                "p14": "http://schemas.microsoft.com/office/powerpoint/2010/main"}).append(f)
            pic = deepcopy(next(f.iter(P+"pic")))
            ident = f.find(P+"nvGraphicFramePr/"+P+"cNvPr")
            props = pic.find(P+"nvPicPr/"+P+"cNvPr")
            for k in ("id", "name"):
                props.set(k, ident.get(k))
            if mode == "different-alternate":
                next(pic.iter(A+"blip")).set(R+"embed", next(g.iter(A+"blip")).get(R+"embed"))
            ET.SubElement(outer, MC+"Fallback").append(pic)
        parts[a["slide_part"]] = ET.tostring(tree)
    _rewrite(deck, parts)
    if mode not in ("swapped-ole", "cached-legend"):
        assert parts[a["ole"]] == original_ole
    files = [src, index, deck]
    pins = [digest(p.read_bytes()) for p in files]
    result = run_request("校验 Origin 交付文件夹", sources=[deck])
    meta = result["artifacts"]["result_1"]["metadata"]
    assert result["status"] == "succeeded" and not meta["host_started"]
    report = meta["report"]
    assert report["ok"] is (field is None)
    if field:
        assert meta["review_required"] and field in str(report["errors"]) and "1/spectra" in str(report["errors"])
    else:
        assert report["checks"]["finalized_panel_matches"] == 2 and not report["errors"]
    assert [digest(p.read_bytes()) for p in files] == pins


@pytest.mark.parametrize("change", ["no-record", "missing-emf", "duplicate-key", "bad-source-paste"])
def test_unproven_and_conflicting_records_do_not_validate(tmp_path, change):
    folder = built_folder(tmp_path)
    idx = folder / "index.json"
    manifest = _read(idx)
    panels = manifest["figures"][0]["panels"]
    a = panels[0]
    if change == "no-record":
        del a["embedded"]
    elif change == "missing-emf":
        del a["embedded"]["emf_sha256"]
    elif change == "duplicate-key":
        panels.append(deepcopy(a))
    else:
        # Independently recorded source-paste fingerprint; never equate the
        # stage's whole OLE container with the final package's whole OLE.
        del a["embedded_panel"]
        a["copy_fingerprint"] = {"contents_sha256": "0"*64}
    idx.write_text(json.dumps(manifest))
    report = validate(folder)
    assert not report["ok"] and report["review_required"]
    error = ("source-to-pasted OLE mismatch" if change == "bad-source-paste"
             else "duplicate" if change == "duplicate-key" else "missing finalized")
    assert error in str(report["errors"])


@pytest.mark.parametrize("mode", ["wrong-selector", "wrong-asserted-preview", "offline"])
def test_reused_projects_must_match_the_selected_panel_not_just_the_source_file(tmp_path, mode):
    folder = built_folder(tmp_path)
    idx, deck = folder / "index.json", folder / "figures.pptx"
    manifest = _read(idx)
    p, q = manifest["figures"][0]["panels"]
    assert p["source_sha256"] == q["source_sha256"]
    if mode == "wrong-selector":
        p["embedded_panel"] = q["embedded_panel"]  # Same donor deck, different scientific plot.
    elif mode == "wrong-asserted-preview":
        a, b = p["embedded"], q["embedded"]
        parts = _parts(deck)
        parts[a["emf"]] = parts[b["emf"]]
        _rewrite(deck, parts)
        a["emf_sha256"] = b["emf_sha256"]  # Self-consistent final record is not independent source evidence.
    else:
        (tmp_path / "archive.pptx").rename(tmp_path / "offline.pptx")
    idx.write_text(json.dumps(manifest))
    report = validate(folder)
    assert report["checks"]["finalized_panel_matches"] == 2 and report["review_required"]
    if mode == "offline":
        assert report["ok"] and report["warnings"] and not report["checks"]["source_provenance_checks"]
        assert report["checks"]["embedded_source_panel_matches"] == 0
    else:
        assert not report["ok"] and "source panel" in str(report["errors"])
        assert report["checks"]["source_provenance_checks"] == 2
        assert report["checks"]["embedded_source_panel_matches"] == 1
