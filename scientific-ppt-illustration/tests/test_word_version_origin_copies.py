# SPDX-License-Identifier: MIT
"""Standalone two-version Word comparison, real editable CFB and EMF fixtures."""
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as E
import pytest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL/"scripts"))
from test_word_bound_origin_copy import source, O, W, V, R, MAIN
from manuscript_objects import compare
from document_audit import audit
from journal_document_roles import comparison_pair
from scientific_ppt import main


def docs(tmp_path, mode):
    source(tmp_path, "two")
    with ZipFile(tmp_path/"figure.docx") as z:
        files = {p: z.read(p) for p in z.namelist()}
    root = E.fromstring(files[MAIN])
    # No caption/series registration or bookmark available as graph identity.
    for n in list(root.iter(W+"bookmarkStart", W+"bookmarkEnd")):
        n.getparent().remove(n)
    oles = list(root.iter(O+"OLEObject"))
    for i, n in enumerate(oles):
        n.set("ObjectID", f"_{8301+i}")
    def save(name):
        files[MAIN] = E.tostring(root)
        path = tmp_path/name
        with ZipFile(path, "w", ZIP_DEFLATED) as z:
            for p, v in files.items(): z.writestr(p, v)
        return path
    old = save("old.docx")
    if mode in {"swap", "duplicate", "missing_id", "managed", "reassigned"}:
        for i, n in enumerate(oles): n.set(R+"id", "Ole"+str(2-i))
    if mode == "preview":
        oles[0].getparent().find(".//"+V+"imagedata").set(R+"id", "Plot2")
    elif mode == "duplicate": oles[1].set("ObjectID", oles[0].get("ObjectID"))
    elif mode == "missing_id": del oles[1].attrib["ObjectID"]
    elif mode == "broken": files["word/embeddings/plot2.bin"] = b"wrong stream"
    elif mode == "managed":
        run = oles[0].getparent().getparent(); p = run.getparent(); p.remove(run)
        E.SubElement(p, W+"ins", {W+"id":"119", W+"author":"synthetic"}).append(run)
    elif mode == "reassigned":
        for i, n in enumerate(oles): n.set("ObjectID", f"_{9900+i}")
    elif mode == "order":
        runs = [n.getparent().getparent() for n in oles]
        p = runs[0].getparent();p.remove(runs[1]);p.insert(p.index(runs[0]), runs[1])
    elif mode == "orphan": files["word/embeddings/orphan.bin"] = files["word/embeddings/plot2.bin"]
    return old, save("new.docx")


@pytest.mark.parametrize("mode,rows,count,unknown", [
    ("swap", "contents_sha256", 2, 0), ("preview", "preview_sha256", 1, 0),
    ("order", "relative_order_of_retained_slots", 1, 0),
    ("duplicate", None, 0, 2), ("missing_id", "contents_sha256", 1, 1),
    ("managed", "contents_sha256", 1, 1), ("broken", None, 0, 1),
    ("reassigned", "saved_identity_in_one_version", 4, 0), ("orphan", None, 0, 0),
])
def test_source_pairs_are_not_paired_by_position_label_or_relationship_id(tmp_path, mode, rows, count, unknown):
    old, new = docs(tmp_path, mode); pins = [p.read_bytes() for p in (old,new)]
    report = compare(old, new); changes = report["origin_copy_changes"]
    if rows in {"contents_sha256", "preview_sha256"}:
        matched = [v for v in changes if v["kind"]=="saved_copy"]
        assert len(matched) == count and all(v["components"]==[rows] for v in matched)
    elif rows:
        assert len(changes) == count and all(v["kind"] == rows for v in changes)
    else:
        assert all(v["kind"] != "saved_copy" for v in changes)
    assert len(report["unverified_origin_copies"]) == unknown
    assert all(v["version"] == "after" for v in report["unverified_origin_copies"])
    decision = audit({"word":{"before":str(old), "after":str(new)}})["status"]
    assert decision == ("review_required" if unknown or changes else "no_findings")
    assert pins == [p.read_bytes() for p in (old,new)]


def test_named_and_positional_source_roles_are_strict(tmp_path):
    old, new = docs(tmp_path, "preview"); paths = [new, old]
    assert comparison_pair("只对比两版 Word，第一份是新稿，第二份是旧稿。", paths) == (old,new)
    assert comparison_pair("旧稿=old.docx，新稿=new.docx；只比较两版 Word。", paths) == (old,new)
    assert comparison_pair("比较两版 Word。", paths) == (new,old)
    for q, supplied in [("旧稿=other.docx，新稿=new.docx；", paths),
                        ("第一份是旧稿，第二份是旧稿。", paths), ("比较两版 Word", [old,new,old])]:
        with pytest.raises(ValueError): comparison_pair(q, supplied)


def test_actual_unified_cli_reverse_attachment_order(tmp_path, capsys):
    old, new = docs(tmp_path, "swap")
    main(["--request","只对比两版 Word 补充材料，第一份是新稿，第二份是旧稿。报告嵌入的 Origin 图变化，不修改文件。",
          "--source",str(new),"--source",str(old),"--execute","--brief"])
    j=json.loads(capsys.readouterr().out)
    assert j["status"]=="succeeded" and j["route"]=="document_comparison"
    report=j["result"]["metadata"]["report"]
    assert (report["source_file"],report["revised_file"])==(old.name,new.name)
    assert len(report["origin_copy_changes"])==2 and j["result"]["metadata"]["host_started"] is False
