# SPDX-License-Identifier: MIT
"""Whole-PDF effective image resolution is an explicit read-only review, not a default."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

import pymupdf
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import main, plan_request, run_request
import paper_pdf_review

Q = "检查这份最终 Figure PDF，列出有效分辨率低于 300 ppi 的图片，不修改文件"


def proof(folder, pixels=120):
    png = BytesIO()
    Image.new("RGB", (pixels, pixels // 2), "seagreen").save(png, "PNG")
    path = folder / f"{pixels}.pdf"
    with pymupdf.open() as doc:
        p = doc.new_page(width=216, height=144)
        # Same saved resource both times; first fails in Y despite a displayed 300.0.
        xref = p.insert_image((12, 12, 36, 26.4004), stream=png.getvalue(), keep_proportion=False)
        p.insert_image((108, 12, 120, 36), xref=xref, rotate=90)
        p = doc.new_page()
        # Independent page and genuine equality control: 120 px at 28.8 pt
        # is not exact in float32, so choose a binary-exact 72 pt placement here.
        b = BytesIO()
        Image.new("RGB", (300, 150), "gold").save(b, "PNG")
        p.insert_image((12, 12, 84, 48), stream=b.getvalue())
        doc.save(path)
    return path


def test_two_saved_proofs_measure_each_placement_not_first_image_or_filename(tmp_path, monkeypatch, capsys):
    for pixels in (120, 600):
        path = proof(tmp_path, pixels)
        digest = sha256(path.read_bytes()).hexdigest()
        with monkeypatch.context() as guard:
            guard.setattr(paper_pdf_review, "review", lambda *a, **k: pytest.fail("discovery measured PDF"))
            guard.setattr(paper_pdf_review, "_image", lambda *a, **k: pytest.fail("discovery inspected placements"))
            main(["--request", Q, "--source", str(path), "--brief"])
        plan = json.loads(capsys.readouterr().out)
        bound = plan["source_binding"]
        assert plan["documents"] == ["references/pdf-review.md"]
        assert bound["parameters"] == {"min_ppi": 300, "relation": "strictly_below", "pages": "all"}
        assert (bound["state"], bound["page_count"], bound["source_sha256"]) == ("bound_not_executed", 2, digest)
        main(["--request", Q, "--source", str(path), "--brief", "--execute"])
        result = json.loads(capsys.readouterr().out)
        assert result["route"] == "publication_pdf_review" and result["status"] == "succeeded"
        report = result["result"]["metadata"]["report"]
        assert report == json.loads(json.dumps(paper_pdf_review.review(path, min_ppi=300)))
        assert report["min_pt"] is None and report["source_sha256"] == digest == sha256(path.read_bytes()).hexdigest()
        flags = [m for m in report["review"] if m["issue"] == "image_resolution"]
        if pixels == 120:
            assert len(flags) == 1 and flags[0]["page"] == 1
            flag = flags[0]
            assert flag["image"]["ppi"] == [360, 300] and 299.9 < flag["effective_ppi_unrounded"][1] < 300
        else:
            assert not flags
    assert sorted(f.name for f in tmp_path.iterdir()) == ["120.pdf", "600.pdf"]


@pytest.mark.parametrize("request_text", [
    "核查该投稿 PDF 中哪些位图的有效分辨率小于 300 PPI",
    "检查 PDF，标出所有低于 300 ppi 的图像。",
    "Check this final Figure PDF for images below 300 ppi",
])
def test_equivalent_scopes_require_only_one_pdf(tmp_path, request_text):
    p = proof(tmp_path)
    plan = plan_request(request_text, sources=[p])
    assert plan["source_binding"]["parameters"]["min_ppi"] == 300
    assert plan["source_binding"]["mode"] == "pdf_image_review"
    assert plan["source_binding"]["source_sha256"] == sha256(p.read_bytes()).hexdigest()


@pytest.mark.parametrize("bad", [
    Q.replace("低于", "不超过"), Q.replace("300", "0"), Q.replace("300", "-1"), Q.replace("ppi", "DPI"),
    Q.replace("300", "300 或 450"), Q.replace("列出", "不要列出"), Q + "，只看第 2 页",
    Q.replace("不修改文件", "并提升分辨率"), Q + "，并检查低于 6 pt 的文字",
])
def test_do_not_silently_complete_unbound_conditions(tmp_path, bad):
    p = proof(tmp_path)
    result = run_request(bad, sources=[p])
    assert result["status"] != "succeeded" and set(tmp_path.iterdir()) == {p}


@pytest.mark.parametrize("kind", ["missing", "two", "repeat", "not_pdf", "broken", "locked", "destination", "host"])
def test_require_one_readable_frozen_pdf_and_no_host_or_output(tmp_path, kind):
    p = proof(tmp_path)
    paths, extra = [p], {}
    if kind == "missing": paths = []
    if kind == "two": paths.append(proof(tmp_path, 240))
    if kind == "repeat": paths.append(p)
    if kind == "not_pdf": p.rename(tmp_path / "photo.png"); paths = [tmp_path / "photo.png"]
    if kind == "broken": p.write_bytes(b"not a PDF")
    if kind == "locked":
        with pymupdf.open(p) as d:
            d.save(tmp_path / "locked.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="fixture")
        paths = [tmp_path / "locked.pdf"]
    if kind == "destination": extra = {"destination": tmp_path / "forbidden.pdf"}
    if kind == "host": extra = {"allow_host": True}
    before = {f: sha256(f.read_bytes()).hexdigest() for f in tmp_path.iterdir()}
    assert run_request(Q, sources=paths, **extra)["status"] != "succeeded"
    assert before == {f: sha256(f.read_bytes()).hexdigest() for f in tmp_path.iterdir()}


def test_no_threshold_assumed_for_inventory_or_vector_pdf(tmp_path):
    p = tmp_path / "vector.pdf"
    with pymupdf.open() as doc:
        doc.new_page().draw_rect((30, 30, 90, 50), width=0.75)
        doc.save(p)
    for text, limit in [("检查这份最终 Figure PDF", None), (Q, 300)]:
        result = run_request(text, sources=[p])
        r = result["artifacts"]["result_1"]["metadata"]["report"]
        assert r["min_ppi"] == limit and not r["pages"][0]["images"] and r["pages"][0]["vector_paths"] == 1
        assert all(m["issue"] != "image_resolution" for m in r["review"])
