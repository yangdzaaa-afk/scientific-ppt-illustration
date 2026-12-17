# SPDX-License-Identifier: MIT
"""Explicit ChemDraw OLE output for desktop PowerPoint. Separate from native-only mode."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.oxml.shapes.graphfrm import CT_GraphicalObjectFrame
from pptx.parts.image import ImagePart
from pptx.util import Pt

from chemdraw_preview import vector_preview
from chemdraw_storage import CLASS_ID, CONTROL_STREAMS, PROG_ID, drawing_storage


def _chem():
    from rdkit import Chem
    if not getattr(Chem, 'HasChemDrawCDXSupport', lambda: False)():
        raise RuntimeError('Use an RDKit build with ChemDraw CDX read/write support')
    return Chem


def cdx_identity(data):
    chem = _chem()
    molecules = chem.MolsFromCDXML(data)
    if len(molecules) != 1:
        raise ValueError('expected one CDX molecule')
    return chem.MolToSmiles(molecules[0], isomericSmiles=True)


def inspect_storage(blob):
    """Read generated storage independently with olefile. Never activate OLE."""
    import olefile
    with olefile.OleFileIO(BytesIO(blob), raise_defects=olefile.DEFECT_INCORRECT) as obj:
        if (obj.root.clsid.lower() != str(CLASS_ID)
                or sorted(obj.listdir()) != sorted([[s] for s in (*CONTROL_STREAMS, 'CONTENTS')])):
            raise ValueError('unexpected storage class or stream directory')
        for name, expected in CONTROL_STREAMS.items():
            if obj.openstream(name).read() != expected:
                raise ValueError(f'invalid {name!r} stream')
        data = obj.openstream('CONTENTS').read()
    return dict(smiles=cdx_identity(data), cdx_sha256=sha256(data).hexdigest())


@dataclass(frozen=True)
class Drawing:
    smiles: str
    storage: bytes
    emf: bytes
    width: int
    height: int


def prepare_chemdraw(smiles):
    """One connected small molecule, with an explicit stereochemical round trip."""
    chem = _chem()
    from rdkit.Chem import rdDepictor
    if (not isinstance(smiles, str) or not 1 <= len(smiles) <= 2048
            or not smiles.isascii() or any(ch.isspace() or ch in '.|\0' for ch in smiles)):
        raise ValueError('provide one SMILES without salts, annotations or names')
    mol = chem.MolFromSmiles(smiles)
    if (mol is None or not 2 <= mol.GetNumAtoms() <= 128
            or any(a.GetAtomMapNum() or not a.GetAtomicNum() or a.GetNumRadicalElectrons()
                   for a in mol.GetAtoms())):
        raise ValueError('expected 2–128 atoms without maps, wildcards or radicals')
    identity = chem.MolToSmiles(mol, isomericSmiles=True)
    rdDepictor.Compute2DCoords(mol, forceRDKit=True)
    # Put the CDX drawing inside the positive quadrant of the ChemDraw page.
    conf = mol.GetConformer()
    xyz = conf.GetPositions()
    left, top = min(xyz[:, 0]), max(xyz[:, 1])
    for i, (x, y, _) in enumerate(xyz):
        conf.SetAtomPosition(i, (x-left+2, y-top-2, 0))
    cdx = chem.MolToCDXMLBlock(mol, chem.CDXMLFormat.CDX)
    storage = drawing_storage(cdx)
    if inspect_storage(storage)['smiles'] != identity:
        raise ValueError('CDX round trip changed chemical identity or stereochemistry')
    return Drawing(identity, storage, *vector_preview(mol))


def add_chemdraw(slide, name, smiles, box_pt):
    """Add a self-contained drawing to a python-pptx slide, centered in x,y,w,h (pt)."""
    if not isinstance(name, str) or not name.strip() or any(ord(c) < 32 for c in name):
        raise ValueError('a nonempty object name is required')
    if any(shape.name == name for shape in slide.shapes):
        raise ValueError('duplicate shape name')
    x, y, w, h = box_pt
    if any(type(a) not in (float, int) or not 0 <= a <= 4032 for a in (x, y, w, h)) or min(w, h) < 1:
        raise ValueError('invalid point box')
    drawing = prepare_chemdraw(smiles)
    scale = min(w/drawing.width, h/drawing.height)
    width, height = drawing.width*scale, drawing.height*scale
    cx, cy = Pt(width), Pt(height)
    # add_ole_object's image sniffer treats EMF as WMF. Declare the correct
    # media type and extension; keep the standard graphicFrame construction.
    package = slide.part.package
    preview = ImagePart(package.next_image_partname('emf'), 'image/x-emf',
                        package, drawing.emf, 'drawing.emf')
    frame_id = slide.shapes._next_shape_id
    frame = CT_GraphicalObjectFrame.new_ole_object_graphicFrame(
        frame_id, name, 'rId1', PROG_ID, 'rId2',
        Pt(x+(w-width)/2), Pt(y+(h-height)/2), cx, cy, cx, cy)
    # python-pptx otherwise assigns 0 to every nested preview.
    preview_id = slide.shapes._next_shape_id if slide.shapes.turbo_add_enabled else frame_id+1
    frame.xpath('.//p:pic/p:nvPicPr/p:cNvPr')[0].set('id', str(preview_id))
    ole = frame.xpath('.//p:oleObj')[0]
    ole.set('showAsIcon', '0')
    ole.set('name', 'CS ChemDraw Drawing')
    ole.find(qn('p:embed')).set('followColorScheme', 'none')
    object_id = slide.part.add_embedded_ole_object_part(PROG_ID, BytesIO(drawing.storage))
    ole.set(qn('r:id'), object_id)
    frame.xpath('.//a:blip')[0].set(qn('r:embed'), slide.part.relate_to(preview, RT.IMAGE))
    slide.shapes._spTree.insert_element_before(frame, 'p:extLst')
    return slide.shapes[-1]
