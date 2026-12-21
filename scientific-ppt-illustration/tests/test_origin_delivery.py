import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import origin_delivery


def _manifest(folder, fingerprint="abc"):
    source = folder / "source.csv"
    source.write_text("x,y\n1,2\n", encoding="utf8")
    return {
        "source_base": ".",
        "figures": [
            {
                "panels": [
                    {
                        "id": "plot",
                        "source": source.name,
                        "source_sha256": origin_delivery.digest(source.read_bytes()),
                        "page_box_mm": [0, 0, 40, 30],
                        "copy_fingerprint": {"contents_sha256": fingerprint},
                    }
                ]
            }
        ],
    }


def test_origin_delivery_validates_fingerprint_mapping_and_provenance(tmp_path, monkeypatch):
    (tmp_path / "figures.pptx").write_bytes(b"deck")
    (tmp_path / "index.json").write_text(json.dumps(_manifest(tmp_path)), encoding="utf8")
    monkeypatch.setattr(origin_delivery, "audit", lambda path: {"review": []})
    monkeypatch.setattr(
        origin_delivery,
        "scan",
        lambda path: {
            "1/plot": {
                "contents_sha256": "abc",
                "ole": "ppt/embeddings/a.bin",
                "emf": "ppt/media/a.emf",
                "box_mm": [0, 0, 40, 30],
            }
        },
    )
    result = origin_delivery.validate(tmp_path)
    assert result["ok"]
    assert result["checks"]["source_provenance_checks"] == 1


def test_origin_delivery_rejects_stale_pasted_ole(tmp_path, monkeypatch):
    (tmp_path / "figures.pptx").write_bytes(b"deck")
    (tmp_path / "index.json").write_text(json.dumps(_manifest(tmp_path)), encoding="utf8")
    monkeypatch.setattr(origin_delivery, "audit", lambda path: {"review": []})
    monkeypatch.setattr(
        origin_delivery,
        "scan",
        lambda path: {
            "1/plot": {
                "contents_sha256": "stale",
                "ole": "ppt/embeddings/a.bin",
                "emf": "ppt/media/a.emf",
                "box_mm": [0, 0, 40, 30],
            }
        },
    )
    result = origin_delivery.validate(tmp_path)
    assert not result["ok"]
    assert any("source-to-pasted OLE mismatch" in error for error in result["errors"])
