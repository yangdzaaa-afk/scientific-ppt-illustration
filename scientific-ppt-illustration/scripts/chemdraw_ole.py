# SPDX-License-Identifier: MIT
"""Explicit ChemDraw OLE output for desktop PowerPoint. Separate from native-only mode."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from math import isfinite

from chemdraw_preview import ChargeClearanceError, DativeClearanceError, vector_preview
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

    with olefile.OleFileIO(
        BytesIO(blob), raise_defects=olefile.DEFECT_INCORRECT
    ) as obj:
        if obj.root.clsid.lower() != str(CLASS_ID) or sorted(obj.listdir()) != sorted(
            [[s] for s in (*CONTROL_STREAMS, 'CONTENTS')]
        ):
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
    atoms: tuple
    core: tuple
    radicals: tuple = ()
    charges: tuple = ()
    glyphs: tuple = ()


@dataclass(frozen=True)
class SchemeScale:
    """Shared display dimensions in points. Reuse across slides and presentations."""

    bond_pt: float
    label_pt: float
    line_pt: float
    bold_pt: float = 2.0
    hash_pt: float = 2.5
    margin_pt: float = 1.6
    spacing: float = 0.18
    angle: float = 120
    font: str = "Arial"
    accent: str = "106C78"

    def __post_init__(self):
        if (
            any(
                type(v) not in (int, float) or not isfinite(v) or v <= 0
                for v in (
                    self.bond_pt,
                    self.label_pt,
                    self.line_pt,
                    self.bold_pt,
                    self.hash_pt,
                    self.margin_pt,
                    self.spacing,
                    self.angle,
                )
            )
            or not self.spacing < 0.5
            or not self.angle <= 180
            or self.bond_pt > 300
            or not self.font.isascii()
            or not self.font.strip()
            or len(self.font) > 64
            or len(self.accent) != 6
            or not set(self.accent) <= set("0123456789ABCDEFabcdef")
            or not self.line_pt < self.label_pt < self.bond_pt
        ):
            raise ValueError("expected positive line < label < bond dimensions")


ACS_DOCUMENT_1996 = SchemeScale(14.4, 10, 0.6)
SCIENTIFIC_DEFAULT_SCALE = ACS_DOCUMENT_1996
STYLES = {
    "journal": ACS_DOCUMENT_1996,
    # Nature Portfolio chemical structures guide, measured cm converted to pt.
    "nature": SchemeScale(
        10.8,
        6,
        0.021 * 72 / 2.54,
        0.055 * 72 / 2.54,
        0.06 * 72 / 2.54,
        0.042 * 72 / 2.54,
    ),
    "mechanism": SchemeScale(23, 12, 1, 3.2, 3.7, 1.9, accent="A53C25"),
    "illustration": SchemeScale(32, 16, 1.55, 4.6, 4.5, 2.4, accent="006F83"),
}


def prepare_chemdraw(
    smiles,
    *,
    scheme=None,
    layout="auto",
    core=None,
    abbreviations=(),
    highlight=(),
    rotation=0,
    hydrogens=(),
    circled=(),
    near=(),
    square_planar=(),
):
    """Atom indices refer to input SMILES order, before canonicalization."""
    import json

    from chemical_layout import abbreviated, candidates, document
    from delivery_check import new_cdx

    chem = _chem()
    if (
        not isinstance(smiles, str)
        or not 1 <= len(smiles) <= 8192
        or not smiles.isascii()
        or any(ch.isspace() or ch in "|\0" for ch in smiles)
    ):
        raise ValueError("provide explicit SMILES without annotations or names")
    mol = chem.MolFromSmiles(smiles)
    if (
        mol is None
        or not 1 <= mol.GetNumAtoms() <= 384
        or (
            not mol.GetNumBonds()
            and not (
                mol.GetNumAtoms() == 1
                and scheme
                and (
                    abs(mol.GetAtomWithIdx(0).GetFormalCharge()) == 1
                    or hydrogens
                    or (mol.GetAtomWithIdx(0).GetNumRadicalElectrons() == 1
                        and mol.GetAtomWithIdx(0).GetSymbol() in ("C", "N", "O", "F", "Cl", "Br", "I", "S"))
                    or (
                        mol.GetAtomWithIdx(0).GetSymbol() in ("N", "O", "S", "P", "Se")
                        and mol.GetAtomWithIdx(0).GetTotalNumHs()
                        and not mol.GetAtomWithIdx(0).GetNumRadicalElectrons()
                    )
                )
            )
        )
        or any(a.GetAtomMapNum() or not a.GetAtomicNum() for a in mol.GetAtoms())
    ):
        raise ValueError(
            "expected 2–384 bonded atoms or a single scheme ion / radical / hydrogen-bearing donor, without maps or wildcards"
        )
    if any(a.GetNumRadicalElectrons() > 1 for a in mol.GetAtoms()):
        raise ValueError("at most one unpaired electron per atom is supported")
    identity = chem.MolToSmiles(mol, isomericSmiles=True)
    order = list(range(mol.GetNumAtoms()))
    if scheme and not hydrogens:
        order = json.loads(mol.GetProp("_smilesAtomOutputOrder"))
        mol = chem.MolFromSmiles(identity)
    if any(type(i) != int or i not in order for i in highlight):
        raise ValueError("Invalid highlight atom index")
    if any(type(i) is not int or i not in order for i in (*circled, *hydrogens)):
        raise ValueError("Invalid charge or hydrogen index")
    rings = {i for i, n in enumerate(order) if n in circled}
    if any(mol.GetAtomWithIdx(i).GetFormalCharge() != -1 for i in rings):
        raise ValueError("A circled minus requires formal charge -1")
    if hydrogens:
        if len(set(hydrogens)) != len(hydrogens) or any(
            not mol.GetAtomWithIdx(i).GetTotalNumHs() for i in hydrogens
        ):
            raise ValueError("Specify each hydrogen-bearing atom once")
        size = mol.GetNumAtoms() + sum(
            mol.GetAtomWithIdx(i).GetTotalNumHs() for i in hydrogens
        )
        if size > 384:
            raise ValueError("Expanded hydrogen count exceeds 384 atoms")
        order = list(range(size))
    style = scheme or ACS_DOCUMENT_1996
    selected = {i for i, n in enumerate(order) if n in highlight}
    if near or square_planar:
        if core or (near and square_planar):
            raise ValueError("Choose one of near, square_planar or core")
        sites = near or square_planar
        if (len(sites) != (2 if near else 4)
                or any(type(k) is not int or not 0 <= k < mol.GetNumAtoms() for k in sites)
                or len(set(sites)) != len(sites)):
            raise ValueError("Invalid or repeated layout site indices")
        mapped = tuple(order.index(i) for i in sites)
    if square_planar:
        from chemical_layout import planar_star
        trials = planar_star(mol, mapped)
    elif mol.GetNumAtoms() == 1:
        from rdkit.Chem import rdDepictor

        if core or (rotation and not hydrogens) or abbreviations:
            raise ValueError(
                "One-site ions use the scheme label scale, without core, rotation or abbreviations"
            )
        rdDepictor.Compute2DCoords(mol)
        trials = [(0, mol, ())]
    else:
        trials = candidates(mol, layout, core)
        if near:
            from chemical_layout import proximity
            trials = proximity(trials, mapped)
    if (
        not core
        and not rotation
        and any(b.GetBondType() == chem.BondType.DATIVE for b in mol.GetBonds())
    ):
        from chemical_layout import rotate

        for _, original, match in trials[:1]:
            for angle in (90, 45, 30, 120):
                rotated = chem.Mol(original)
                rotate(rotated, angle)
                trials.append((0, rotated, match))
    error = None
    for _, candidate, match in trials:
        if hydrogens:
            candidate = chem.AddHs(
                candidate, addCoords=True, onlyOnAtoms=sorted(hydrogens)
            )
            conf = candidate.GetConformer()
            conf.Set3D(False)
            for i in range(mol.GetNumAtoms(), size):
                parent = candidate.GetAtomWithIdx(i).GetNeighbors()[0].GetIdx()
                a = conf.GetAtomPosition(parent)
                direction = conf.GetAtomPosition(i) - a
                direction.Normalize()
                conf.SetAtomPosition(i, a + direction * 1.5)
        if rotation:
            from chemical_layout import rotate

            rotate(candidate, rotation)
        try:
            raw = chem.MolToCDXMLBlock(candidate, chem.CDXMLFormat.CDX)
            carbon_labels = [
                a.GetIdx() for a in candidate.GetAtoms()
                if a.GetAtomicNum() == 6 and a.GetDegree() == 2
                and not (a.GetIsotope() or a.GetFormalCharge())
                and all(b.GetBondType() == chem.BondType.DOUBLE for b in a.GetBonds())
            ]
            cdx = new_cdx(document(raw, style, selected, carbon_labels=carbon_labels))
            if cdx_identity(cdx) != identity:
                continue
        except (RuntimeError, ValueError):
            continue
        indices = list(range(len(order)))
        if abbreviations:
            candidate, indices = abbreviated(
                candidate, abbreviations, selected | set(match) | rings | set(hydrogens)
            )
        metrics = {}
        try:
            preview = vector_preview(
                candidate,
                metrics=metrics,
                circled=[i for i, j in enumerate(indices) if j in rings],
                style=style,
                highlight={i for i, j in enumerate(indices) if j in selected},
                line_ratio=style.line_pt / style.bond_pt if scheme else None,
                label_ratio=style.label_pt / style.bond_pt if scheme else None,
            )
        except (ChargeClearanceError, DativeClearanceError) as exc:
            error = exc
            continue
        if (
            scheme
            and abs(metrics["label"] * style.bond_pt / metrics["bond"] - style.label_pt)
            > 0.05
        ):
            raise ValueError("RDKit cannot represent requested atom label scale")
        atoms = [None] * len(order)
        for i, pt in zip(indices, metrics.pop("positions")):
            atoms[order[i]] = pt
        return Drawing(
            identity,
            drawing_storage(cdx),
            *preview,
            atoms=tuple(atoms),
            core=tuple(order[i] for i in match),
            glyphs=tuple(metrics.pop("glyphs", ())),
            charges=tuple(
                sorted(
                    (order[indices[i]], x, y, r)
                    for i, x, y, r in metrics.pop("charge_centers", ())
                )
            ),
            radicals=tuple(
                sorted(
                    (order[indices[i]], x, y)
                    for i, x, y in metrics.pop("radical_centers", ())
                )
            ),
            **metrics,
        )
    if error is not None:
        raise error
    raise ValueError("No layout preserved CDX identity and stereochemistry")


@lru_cache(maxsize=256)
def _shared_drawing(
    smiles,
    scheme,
    layout,
    core,
    abbreviations,
    highlight,
    rotation,
    hydrogens,
    circled,
    near,
    square_planar,
    author,
):
    return prepare_chemdraw(
        smiles,
        scheme=scheme,
        layout=layout,
        core=core,
        abbreviations=abbreviations,
        highlight=highlight,
        rotation=rotation,
        hydrogens=hydrogens,
        circled=circled,
        near=near,
        square_planar=square_planar,
    )


def shared(
    smiles,
    *,
    scheme,
    layout="auto",
    core=None,
    abbreviations=(),
    highlight=(),
    rotation=0,
    hydrogens=(),
    circled=(),
    near=(),
    square_planar=(),
):
    from office_output import username

    return _shared_drawing(
        smiles,
        scheme,
        layout,
        core,
        tuple(abbreviations),
        tuple(highlight),
        rotation,
        tuple(hydrogens),
        tuple(circled),
        tuple(near),
        tuple(square_planar),
        username(),
    )


SCALE_NS = "{urn:chemistry:display-scale:v1}"


def add_chemdraw(
    slide,
    name,
    smiles,
    box_pt,
    *,
    scheme=None,
    layout="auto",
    core=None,
    abbreviations=(),
    highlight=(),
    rotation=0,
    hydrogens=(),
    circled=(),
    near=(),
    square_planar=(),
):
    """Add a self-contained drawing to a python-pptx slide, centered in x,y,w,h (pt)."""
    if not isinstance(name, str) or not name.strip() or any(ord(c) < 32 for c in name):
        raise ValueError('a nonempty object name is required')
    if any(shape.name == name for shape in slide.shapes):
        raise ValueError('duplicate shape name')
    x, y, w, h = box_pt
    if (
        any(type(a) not in (float, int) or not 0 <= a <= 4032 for a in (x, y, w, h))
        or min(w, h) < 1
    ):
        raise ValueError('invalid point box')
    if scheme is not None and not isinstance(scheme, SchemeScale):
        raise ValueError('expected SchemeScale')
    options = {
        'scheme': scheme,
        'layout': layout,
        'core': core,
        'abbreviations': abbreviations,
        'highlight': highlight,
        'rotation': rotation,
        'hydrogens': hydrogens,
        'circled': circled,
        'near': near,
        'square_planar': square_planar,
    }
    drawing = (
        shared(smiles, **options) if scheme else prepare_chemdraw(smiles, **options)
    )
    scale = (
        scheme.bond_pt / drawing.bond
        if scheme
        else min(w / drawing.width, h / drawing.height)
    )
    if scheme is None and drawing.bond * scale < 1:
        raise ValueError('Bond shorter than 1 pt. Enlarge the molecule box')
    if drawing.width * scale > w + 1e-6 or drawing.height * scale > h + 1e-6:
        raise ValueError(
            f'{name} needs at least {drawing.width * scale:.2f} × {drawing.height * scale:.2f} pt at shared scale'
        )
    width, height = drawing.width * scale, drawing.height * scale
    cx, cy = Pt(width), Pt(height)
    # add_ole_object's image sniffer treats EMF as WMF. Declare the correct
    # media type and extension; keep the standard graphicFrame construction.
    package = slide.part.package
    preview = ImagePart(
        package.next_image_partname('emf'),
        'image/x-emf',
        package,
        drawing.emf,
        'drawing.emf',
    )
    frame_id = slide.shapes._next_shape_id
    frame = CT_GraphicalObjectFrame.new_ole_object_graphicFrame(
        frame_id,
        name,
        'rId1',
        PROG_ID,
        'rId2',
        Pt(x + (w - width) / 2),
        Pt(y + (h - height) / 2),
        cx,
        cy,
        cx,
        cy,
    )
    # Measured bounds and atom centroid permit a later core-preserving edit.
    from lxml.etree import SubElement

    ext_list = SubElement(frame.xpath('.//p:cNvPr')[0], qn('a:extLst'))
    ext = SubElement(
        ext_list, qn('a:ext'), uri='{FE72D27C-0591-45B4-A665-E32376E12CF2}'
    )
    metadata = SubElement(
        ext,
        SCALE_NS + 'drawing',
        width=str(drawing.width),
        height=str(drawing.height),
        bond=str(drawing.bond),
        label=str(drawing.label),
        line=str(drawing.line),
        preview=sha256(drawing.emf).hexdigest(),
        storage=sha256(drawing.storage).hexdigest(),
    )
    if not abbreviations:
        for axis, points in zip(("centerX", "centerY"), zip(*drawing.atoms)):
            metadata.set(axis, str(sum(points) / len(points)))
    # python-pptx otherwise assigns 0 to every nested preview.
    preview_id = (
        slide.shapes._next_shape_id if slide.shapes.turbo_add_enabled else frame_id + 1
    )
    frame.xpath('.//p:pic/p:nvPicPr/p:cNvPr')[0].set('id', str(preview_id))
    ole = frame.xpath('.//p:oleObj')[0]
    ole.set('showAsIcon', '0')
    ole.set('name', 'CS ChemDraw Drawing')
    ole.find(qn('p:embed')).set('followColorScheme', 'none')
    object_id = slide.part.add_embedded_ole_object_part(
        PROG_ID, BytesIO(drawing.storage)
    )
    ole.set(qn('r:id'), object_id)
    frame.xpath('.//a:blip')[0].set(
        qn('r:embed'), slide.part.relate_to(preview, RT.IMAGE)
    )
    slide.shapes._spTree.insert_element_before(frame, 'p:extLst')
    return slide.shapes[-1]
