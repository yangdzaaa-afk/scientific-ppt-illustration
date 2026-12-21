# SPDX-License-Identifier: MIT
"""Check provenance, displayed expressions, sample spelling and field integrity."""

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from docx import Document
from lxml import etree
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from manuscript_objects import apply
from manuscript_review import evaluate
from native_scripts import W


def field(doc, code, value):
    p = doc.add_paragraph()
    for name, text in [
        ("fldChar", "begin"),
        ("instrText", code[:15]),
        ("instrText", code[15:]),
        ("fldChar", "separate"),
        ("t", value),
        ("fldChar", "end"),
    ]:
        n = etree.SubElement(p.add_run()._r, W + name)
        if name == "fldChar":
            n.set(W + "fldCharType", text)
        else:
            n.text = text


def cite(doc, doi="10.1234/x", key="x"):
    data = {
        "citationID": key,
        "citationItems": [{"uris": ["urn:mock:1"], "itemData": {"DOI": doi}}],
    }
    field(doc, " ADDIN ZOTERO_ITEM CSL_CITATION " + json.dumps(data), "[1]")


@pytest.fixture
def material(tmp_path):
    book = Workbook()
    book.active.append([5, 0.01, 1.9297, 0, -2, "=A1", 1])
    book.save(tmp_path / "book.xlsx")
    doc = Document()
    p = doc.add_paragraph("样品Cu&Ag–TiO")
    p.add_run("2").font.subscript = True
    p.add_run("/Ti, copper reference Cu. Cu-1")
    doc.add_paragraph("Yield is 50%.")
    doc.add_paragraph("Salt is 1 mol L⁻¹.")
    doc.add_paragraph("@eq")
    cite(doc)
    field(doc, " ADDIN ZOTERO_BIBL ", "Cu-Ag/Ti")
    doc.save(tmp_path / "original.docx")
    apply(
        tmp_path / "original.docx",
        {
            "equations": [
                {"id": "rate", "anchor": "@eq", "expression": {"frac": ["n", "Q"]}}
            ]
        },
        tmp_path / "main.docx",
    )
    doc = Document()
    doc.add_paragraph("Cu-Ag/Ti and Cu&Ag–TiO2/Ti")
    doc.add_paragraph("Selectivity 50%. FE 50%.")
    cite(doc, "10.1234/X")
    doc.save(tmp_path / "SI.docx")
    return {
        "sources": {"data": "book.xlsx"},
        "documents": {"main": {"source": "main.docx"}, "SI": {"source": "SI.docx"}},
        "objects": {"test": {"inputs": ["data"]}},
    }


def cell(col, unit):
    return {"source": "data", "sheet": "Sheet", "cell": col + "1", "unit": unit}


def compare(ref, prefix="Yield is ", doc="main", **extras):
    return dict(
        id=prefix,
        reference=ref,
        observations=[{"document": doc, "prefix": prefix}],
        **extras,
    )


def test_derived_quantities_and_authored_expression(tmp_path, material):
    product = cell("A", "µmol")
    base = cell("B", "mmol")
    expr = {"document": "main", "bookmark": "rate", "expression": {"frac": ["n", "Q"]}}
    material["quantities"] = [
        compare(
            {"formula": "yield", "product": product, "theoretical": base}, equation=expr
        ),
        compare(
            {"formula": "selectivity", "product": product, "total": base},
            "Selectivity ",
            "SI",
        ),
        compare(
            {
                "formula": "FE",
                "electrons": 2,
                "faraday_C_per_mol": 96485,
                "product": product,
                "charge": cell("C", "C"),
            },
            "FE ",
            "SI",
        ),
        compare(cell("G", "M"), "Salt is "),
    ]
    material["quantities"][1]["observations"][0]["suffix"] = ". FE"
    result = evaluate(material, root=tmp_path)
    assert result["review"] == []
    assert all(
        Decimal(r["reference"]["value"]) == 50
        for r in result["checks"]["quantities"][:3]
    )
    expr["expression"] = "nQ"
    assert (
        evaluate(material, root=tmp_path)["review"][0]["equation"]["status"]
        == "different_equation"
    )
    expr["bookmark"] = "lost"
    assert (
        evaluate(material, root=tmp_path)["review"][0]["equation"]["status"]
        == "missing_or_ambiguous_equation"
    )


@pytest.mark.parametrize(
    "column,unit,status",
    [
        ("D", "C", "invalid_input_sign_or_zero"),
        ("E", "C", "invalid_input_sign_or_zero"),
        ("C", "mV", "input_unit_mismatch"),
        ("F", "C", "input_unavailable"),
        ("C", "mC", "read"),
    ],
)
def test_invalid_fe_is_reviewable(tmp_path, material, column, unit, status):
    ref = {
        "formula": "FE",
        "electrons": 2,
        "faraday_C_per_mol": 96485,
        "product": cell("A", "μmol"),
        "charge": cell(column, unit),
    }
    material["quantities"] = [compare(ref)]
    result = evaluate(material, root=tmp_path)["review"][0]
    assert result["reference"]["status"] == status
    if status == "read":
        assert result["reference"]["outside_percent_range"]
    del ref["electrons"]
    with pytest.raises(ValueError):
        evaluate(material, root=tmp_path)


def test_sample_boundaries_and_indices(tmp_path, material):
    material["samples"] = [
        {"canonical": "Cu&Ag–TiO_{2}/Ti", "aliases": ["Cu-Ag/Ti"]},
        {"canonical": "Cu", "documents": ["main"]},
    ]
    before = (tmp_path / "main.docx").read_bytes()
    report = evaluate(material, root=tmp_path)
    assert len(report["review"]) == 1
    assert [m["status"] for m in report["review"][0]["locations"]] == [
        "alias",
        "script_mismatch",
    ]
    assert all(
        len(row["locations"]) == 1
        for row in report["checks"]["samples"]
        if row["document"] == "main"
    )
    assert (tmp_path / "main.docx").read_bytes() == before
    material["samples"][0]["aliases"].append("Cu&Ag–TiO₂/Ti")
    with pytest.raises(ValueError):
        evaluate(material, root=tmp_path)


def test_citation_fields_and_cross_document_conflicts(tmp_path, material):
    material["citations"] = {"documents": ["main", "SI"]}
    original = evaluate(material, root=tmp_path)
    assert not original["review"]
    doc = Document()
    cite(doc, "10.1234/other")
    cite(doc, "10.1234/other")
    field(doc, " ADDIN ZOTERO_ITEM CSL_CITATION bad", "")
    doc.save(tmp_path / "SI.docx")
    before = (tmp_path / "SI.docx").read_bytes()
    material["citations"]["require_bibliography"] = True
    report = evaluate(material, root=tmp_path, previous=original)
    main, si = report["review"]
    assert main["fields"][0]["issues"] == ["conflicting_DOI"]
    assert set(si["issues"]) == {
        "changed_code_sha256",
        "changed_cache_sha256",
        "missing_bibliography",
    }
    assert "duplicate_citation_id" in si["fields"][1]["issues"]
    assert "unreadable_zotero_metadata" in si["fields"][2]["issues"]
    assert "empty_cache" in si["fields"][2]["issues"]
    assert "urn:mock" not in json.dumps(report)
    assert (tmp_path / "SI.docx").read_bytes() == before


def test_same_codes_and_values_different_field_binding(tmp_path, material):
    material["citations"] = {"documents": ["SI"]}
    for swap in [False, True]:
        doc = Document()
        field(doc, " ADDIN EN.CITE X", "[2]" if swap else "[1]")
        field(doc, " ADDIN EN.CITE Y", "[1]" if swap else "[2]")
        doc.save(tmp_path / "SI.docx")
        if not swap:
            baseline = evaluate(material, root=tmp_path)
    report = evaluate(material, root=tmp_path, previous=baseline)
    assert report["review"][0]["issues"] == ["changed_field_cache_pair"]
