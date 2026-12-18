# SPDX-License-Identifier: MIT
"""Inspect ChemDraw drawings in trusted mixed presentations without activating them."""

import argparse
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from chemdraw_measure import compare_scales, describe, display
from chemdraw_ole import inspect_storage
from chemdraw_storage import CLASS_ID, PROG_ID
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn

NATIVE = "ChemDraw_x64.Document.6.0"


def _embedded(slide, rid, kind):
    rel = slide.part.rels[rid]
    if rel.is_external or rel.reltype != kind:
        raise ValueError("expected an embedded part")
    return rel.target_part


def _read_edited(blob):
    # Windows may refresh cache/control streams. Require the class and actual CDX.
    import olefile

    with olefile.OleFileIO(BytesIO(blob)) as obj:
        if obj.root.clsid.lower() != str(CLASS_ID):
            raise ValueError("unexpected edited class")
        data = obj.openstream("CONTENTS").read()
    return describe(data)


def inspect_presentation(path, *, edited=False, metrics=False):
    result = {}
    for i, slide in enumerate(Presentation(path).slides, 1):
        for frame in slide._element.xpath(".//p:graphicFrame"):
            nodes = frame.xpath(".//p:oleObj")
            if not any("chemdraw" in n.get("progId", "").lower() for n in nodes):
                continue
            # Office may write mc:Choice and mc:Fallback for one frame.
            if len({(n.get(qn("r:id")), n.get("progId")) for n in nodes}) != 1:
                raise ValueError("ambiguous OLE frame")
            if any(
                ole.get("progId") not in (PROG_ID, NATIVE)
                or ole.find(qn("p:embed")) is None
                or ole.find(qn("p:link")) is not None
                or ole.get("showAsIcon", "0") not in ("false", "0")
                for ole in nodes
            ):
                raise ValueError("expected embedded ChemDraw drawing in content mode")
            obj = _embedded(slide, nodes[0].get(qn("r:id")), RT.OLE_OBJECT)
            pics = frame.xpath(".//p:oleObj/p:pic/p:blipFill/a:blip")
            if len({p.get(qn("r:embed")) for p in pics}) != 1 or any(
                p.get(qn("r:link")) for p in pics
            ):
                raise ValueError("missing, conflicting or external preview")
            image = _embedded(slide, pics[0].get(qn("r:embed")), RT.IMAGE)
            if not edited and (
                image.blob[40:44] != b" EMF" or image.content_type != "image/x-emf"
            ):
                raise ValueError("missing EMF preview")
            name = frame.xpath("./p:nvGraphicFramePr/p:cNvPr")[0].get("name")
            key = f"{i}/{name}"
            if key in result:
                raise ValueError("ambiguous object name")
            if not edited and nodes[0].get("progId") == PROG_ID:
                row = inspect_storage(obj.blob)
                row["kind"] = "molecule"
                dimensions = {}
            else:
                row, dimensions = _read_edited(obj.blob)
            row.update(
                preview_sha256=sha256(image.blob).hexdigest(),
                preview_type=image.content_type,
            )
            if metrics:
                row["display"] = display(frame, obj.blob, image.blob, dimensions)
            result[key] = row
    if not result:
        raise ValueError("no embedded drawings")
    return result


def changes(source, edited):
    if source.keys() != edited.keys():
        raise ValueError("drawing names or slide numbers changed; compare manually")
    return {
        key: sorted(
            k
            for k in before.keys() | edited[key].keys()
            if before.get(k) != edited[key].get(k)
        )
        for key, before in source.items()
    }


def verify_expected(rows, expected):
    """Compare explicitly mapped names to independent structures or exact label text."""
    from chemdraw_ole import _chem

    chem = _chem()
    for k, spec in expected.items():
        if k not in rows or set(spec) not in ({"smiles"}, {"text"}):
            raise ValueError(f"{k}: invalid chemical reference")
        if "smiles" in spec:
            mol = chem.MolFromSmiles(spec["smiles"])
            actual = rows[k]["smiles"]
            if mol is None or chem.MolToSmiles(mol, isomericSmiles=True) != actual:
                if (
                    mol
                    and actual
                    and chem.MolToSmiles(mol, isomericSmiles=False)
                    == chem.MolToSmiles(
                        chem.MolFromSmiles(actual), isomericSmiles=False
                    )
                ):
                    raise ValueError(
                        f"{k}: structure mismatch, check stereochemistry or isotopes"
                    )
                raise ValueError(f"{k}: structure mismatch")
        elif rows[k].get("text") != spec["text"]:
            raise ValueError(f"{k}: label mismatch")
    return sorted(rows.keys() - expected.keys())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--edited", type=Path)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--expected", type=Path)
    parser.add_argument("--peer", type=Path, action="append", default=[])
    parser.add_argument("--tolerance", type=float, default=0.05)
    args = parser.parse_args()
    original = inspect_presentation(args.source, edited=args.native, metrics=True)
    report = {"original": original}
    if args.expected:
        report["unmapped"] = verify_expected(
            original, json.loads(args.expected.read_text(encoding="utf-8-sig"))
        )
    if args.edited:
        updated = inspect_presentation(args.edited, edited=True, metrics=True)
        report.update(edited=updated, changed_fields=changes(original, updated))
    peers = {
        f"peer{i}": inspect_presentation(path, edited=args.native, metrics=True)
        for i, path in enumerate(args.peer, 1)
    }
    report["scales"] = compare_scales(
        {"original": original, **peers}, tolerance=args.tolerance
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
