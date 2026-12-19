# SPDX-License-Identifier: MIT
"""Explicit ChemDraw OLE output for desktop PowerPoint. Separate from native-only mode."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from math import isfinite

from chemdraw_preview import vector_preview
from chemdraw_storage import CLASS_ID, CONTROL_STREAMS, PROG_ID, drawing_storage
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.oxml.shapes.graphfrm import CT_GraphicalObjectFrame
from pptx.parts.image import ImagePart
from pptx.util import Pt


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
    return {'smiles': cdx_identity(data), 'cdx_sha256': sha256(data).hexdigest()}


@dataclass(frozen=True)
class Drawing:
    smiles: str
    storage: bytes
    emf: bytes
    width: int
    height: int
    bond: float
    label: float
    line: float


@dataclass(frozen=True)
class SchemeScale:
    """Shared display dimensions in points. Reuse across slides and presentations."""
    bond_pt: float
    label_pt: float
    line_pt: float

    def __post_init__(self):
        if (any(type(v) not in (int, float) or not isfinite(v) or v <= 0
                for v in (self.bond_pt, self.label_pt, self.line_pt))
                or not self.line_pt < self.label_pt < self.bond_pt):
            raise ValueError('expected positive line < label < bond dimensions')


def prepare_chemdraw(smiles, *, scheme=None):
    """One connected small molecule, with an explicit stereochemical round trip."""
    chem = _chem()
    from rdkit.Chem import rdDepictor
    if (not isinstance(smiles, str) or not 1 <= len(smiles) <= 2048
            or not smiles.isascii() or any(ch.isspace() or ch in '.|\0' for ch in smiles)):
        raise ValueError('provide one SMILES without salts, annotations or names')
    mol = chem.MolFromSmiles(smiles)
    if (mol is None or not 2 <= mol.GetNumAtoms() <= 128
            or any(a.GetAtomMapNum() or not a.GetAtomicNum() for a in mol.GetAtoms())):
        raise ValueError('expected 2–128 atoms without maps or wildcards')
    if sum(a.GetNumRadicalElectrons() for a in mol.GetAtoms()) > 1:
        raise ValueError('at most one explicitly located unpaired electron is supported')
    identity = chem.MolToSmiles(mol, isomericSmiles=True)
    if scheme:
        # Equivalent SMILES must yield the same placement in different schemes.
        mol = chem.MolFromSmiles(identity)
    rdDepictor.Compute2DCoords(mol, forceRDKit=True)
    # Put the CDX drawing inside the positive quadrant of the ChemDraw page.
    conf = mol.GetConformer()
    xyz = conf.GetPositions()
    left, top = min(xyz[:, 0]), max(xyz[:, 1])
    for i, (x, y, _) in enumerate(xyz):
        conf.SetAtomPosition(i, (x-left+2, y-top-2, 0))
    from delivery_check import new_cdx

    cdx = new_cdx(chem.MolToCDXMLBlock(mol, chem.CDXMLFormat.CDX))
    storage = drawing_storage(cdx)
    if inspect_storage(storage)['smiles'] != identity:
        raise ValueError('CDX round trip changed chemical identity or stereochemistry')
    metrics = {}
    preview = vector_preview(mol, metrics=metrics,
                             line_ratio=scheme.line_pt/scheme.bond_pt if scheme else None,
                             label_ratio=scheme.label_pt/scheme.bond_pt if scheme else None)
    if scheme and abs(metrics['label']*scheme.bond_pt/metrics['bond']-scheme.label_pt) > .05:
        raise ValueError('RDKit cannot represent requested atom label scale')
    return Drawing(identity, storage, *preview, **metrics)


@lru_cache(maxsize=128)
def _shared_drawing(smiles, scheme):
    return prepare_chemdraw(smiles, scheme=scheme)


SCALE_NS = '{urn:chemistry:display-scale:v1}'


def add_chemdraw(slide, name, smiles, box_pt, *, scheme=None):
    """Add a self-contained drawing to a python-pptx slide, centered in x,y,w,h (pt)."""
    if not isinstance(name, str) or not name.strip() or any(ord(c) < 32 for c in name):
        raise ValueError('a nonempty object name is required')
    if any(shape.name == name for shape in slide.shapes):
        raise ValueError('duplicate shape name')
    x, y, w, h = box_pt
    if any(type(a) not in (float, int) or not 0 <= a <= 4032 for a in (x, y, w, h)) or min(w, h) < 1:
        raise ValueError('invalid point box')
    if scheme is not None and not isinstance(scheme, SchemeScale):
        raise ValueError('expected SchemeScale')
    drawing = _shared_drawing(smiles, scheme) if scheme else prepare_chemdraw(smiles)
    scale = scheme.bond_pt/drawing.bond if scheme else min(w/drawing.width, h/drawing.height)
    if drawing.width*scale > w+1e-6 or drawing.height*scale > h+1e-6:
        raise ValueError(f'{name} needs at least {drawing.width*scale:.2f} × {drawing.height*scale:.2f} pt at shared scale')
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
    # Store only dimensions and content hashes. Discard stale measurements after edits.
    from lxml.etree import SubElement
    ext_list = SubElement(frame.xpath('.//p:cNvPr')[0], qn('a:extLst'))
    ext = SubElement(ext_list, qn('a:ext'), uri='{FE72D27C-0591-45B4-A665-E32376E12CF2}')
    SubElement(ext, SCALE_NS+'drawing', width=str(drawing.width), height=str(drawing.height),
               bond=str(drawing.bond), label=str(drawing.label), line=str(drawing.line),
               preview=sha256(drawing.emf).hexdigest(), storage=sha256(drawing.storage).hexdigest())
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
