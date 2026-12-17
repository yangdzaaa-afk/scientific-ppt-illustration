# SPDX-License-Identifier: MIT
"""Inspect known ChemDraw presentations without activating embedded objects."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn

from chemdraw_ole import cdx_identity, inspect_storage
from chemdraw_storage import CLASS_ID, PROG_ID


def _embedded(slide, rid, kind):
    rel = slide.part.rels[rid]
    if rel.is_external or rel.reltype != kind:
        raise ValueError('expected an embedded part')
    return rel.target_part


def _read_edited(blob):
    # Windows may refresh cache/control streams. Still require the ChemDraw
    # class and actual CDX. This mode is not an audit for untrusted files.
    import olefile
    with olefile.OleFileIO(BytesIO(blob)) as obj:
        if obj.root.clsid.lower() != str(CLASS_ID):
            raise ValueError('unexpected edited class')
        data = obj.openstream('CONTENTS').read()
    return dict(smiles=cdx_identity(data), cdx_sha256=sha256(data).hexdigest())


def inspect_presentation(path, *, edited=False):
    result = {}
    for i, slide in enumerate(Presentation(path).slides, 1):
        for shape in slide.shapes:
            nodes = shape._element.xpath('.//p:oleObj')
            if not nodes:
                continue
            # Office save may write mc:Choice and mc:Fallback for one frame.
            # Both branches must describe the same embedded object.
            if len({n.get(qn('r:id')) for n in nodes}) != 1:
                raise ValueError('ambiguous OLE frame')
            if any(ole.get('progId') != PROG_ID or ole.find(qn('p:embed')) is None
                   or ole.find(qn('p:link')) is not None
                   or ole.get('showAsIcon', '0') not in ('false', '0') for ole in nodes):
                raise ValueError('expected embedded ChemDraw drawing in content mode')
            obj = _embedded(slide, nodes[0].get(qn('r:id')), RT.OLE_OBJECT)
            pic, = shape._element.xpath('.//p:oleObj/p:pic/p:blipFill/a:blip')
            if pic.get(qn('r:link')):
                raise ValueError('external image')
            image = _embedded(slide, pic.get(qn('r:embed')), RT.IMAGE)
            if not edited and (image.blob[40:44] != b' EMF' or image.content_type != 'image/x-emf'):
                raise ValueError('missing EMF preview')
            key = f'{i}/{shape.name}'
            if key in result:
                raise ValueError('ambiguous object name')
            result[key] = dict((_read_edited if edited else inspect_storage)(obj.blob),
                               preview_sha256=sha256(image.blob).hexdigest(),
                               preview_type=image.content_type)
    if not result:
        raise ValueError('no embedded drawings')
    return result


def changes(source, edited):
    if source.keys() != edited.keys():
        raise ValueError('drawing names or slide numbers changed; compare manually')
    return {key: [k for k in before if before[k] != edited[key][k]]
            for key, before in source.items()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--edited', type=Path)
    args = parser.parse_args()
    original = inspect_presentation(args.source)
    report = dict(original=original)
    if args.edited:
        updated = inspect_presentation(args.edited, edited=True)
        report.update(edited=updated, changed_fields=changes(original, updated))
    print(json.dumps(report, indent=2, ensure_ascii=False))
