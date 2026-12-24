# SPDX-License-Identifier: MIT
from pathlib import Path
import json
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from entity_source_scanner import scan_file, scan_sources


def test_scan_text_and_json_records_hash_and_unique_entity(tmp_path):
    text = tmp_path / "main.txt"
    text.write_text("Sample Cu catalyst\n", encoding="utf-8")
    data = tmp_path / "map.json"
    data.write_text(json.dumps({"sample": "Ag"}), encoding="utf-8")
    result = scan_sources([text, data])
    assert result["summary"]["source_count"] == 2
    assert result["summary"]["unique"] == 2
    assert all(row["sha256"] for row in result["candidates"])
    assert all(row["entity"] in {"Cu", "Ag"} for row in result["candidates"])


def test_scan_pptx_text_name_and_slide_object(tmp_path):
    path = tmp_path / "figure.pptx"
    xml = '''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:sp><p:nvSpPr><p:cNvPr id="7" name="Cu catalyst" descr="Cu1"/></p:nvSpPr><p:txBody><a:p><a:r><a:t>Cu</a:t></a:r></a:p></p:txBody></p:sp></p:sld>'''
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", xml)
    result = scan_file(path)
    assert result["candidates"][0]["entity"] == "Cu"
    assert result["candidates"][0]["object"]["slide"] == 1
    assert result["candidates"][0]["object"]["shape_id"] == 7


def test_scan_multiple_entities_is_ambiguous_and_unknown_label_pending(tmp_path):
    path = tmp_path / "notes.csv"
    path.write_text("Cu and Ag comparison\n", encoding="utf-8")
    result = scan_file(path, labels=["Sample-A"], include_pending=True)
    assert any(row["status"] == "ambiguous" for row in result["candidates"])
    assert any(row["status"] == "pending" and row["label"] == "Sample-A" for row in result["candidates"])


def test_scan_vesta_keeps_file_name_out_of_identity_resolution(tmp_path):
    path = tmp_path / "Cu1.vesta"
    path.write_text("#VESTA_FORMAT_VERSION 3.5.0\n", encoding="utf-8")
    result = scan_file(path, labels=["Cu1"], include_pending=True)
    assert result["candidates"][0]["status"] == "pending"
    assert result["candidates"][0]["reason"] == "requested_label_not_found"
