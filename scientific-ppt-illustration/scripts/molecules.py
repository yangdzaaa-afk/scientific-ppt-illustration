# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Coordinate-driven, editable ball-and-stick molecules.

This module intentionally accepts explicit atom coordinates and bond topology.
Formula strings are labels only; they cannot determine connectivity, isomerism,
stereochemistry, adsorption pose, or a unique 3D conformer.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path


ELEMENT_STYLE = {
    'H': ('F3F5F6', 0.60, 'D5DADD'), 'C': ('6D747C', 0.77, '4D545C'),
    'N': ('386DC2', 0.75, '1D4F9B'), 'O': ('E9534B', 0.73, 'B82E2A'),
    'F': ('66C86B', 0.72, '2C9434'), 'P': ('E59A3A', 0.86, 'B56818'),
    'S': ('E2C44C', 0.85, 'A78417'), 'Cl': ('49A96A', 0.86, '287546'),
    'Br': ('9D553F', 0.94, '6A3225'), 'I': ('8E5DB7', 1.02, '5A367B'),
}
VDW_RADIUS = {'H': 1.20, 'C': 1.70, 'N': 1.55, 'O': 1.52, 'F': 1.47,
              'P': 1.80, 'S': 1.80, 'Cl': 1.75, 'Br': 1.85, 'I': 1.98}


def element_style(preset='default'):
    """Return the legacy style table or all VESTA elemental styles.

    VESTA uses the first radius column as its display-radius input here. The
    edge color is a deterministic 75% shade for the native sphere outline and
    is a rendering control, not a VESTA physical parameter.
    """
    if preset == 'default':
        return ELEMENT_STYLE
    if preset != 'vesta':
        raise ValueError("preset must be 'default' or 'vesta'")
    from vesta_palette import load_vesta_palette
    result = {}
    for item in load_vesta_palette():
        rgb = tuple(int(item.hex[i:i + 2], 16) for i in (0, 2, 4))
        edge = ''.join(f'{round(channel * .75):02X}' for channel in rgb)
        result[item.symbol] = (item.hex, item.radius_1, edge)
    return result


@dataclass(frozen=True)
class Atom:
    element: str
    x: float
    y: float
    z: float
    index: int
    label: str | None = None


@dataclass(frozen=True)
class Bond:
    a: int
    b: int
    order: int = 1


@dataclass(frozen=True)
class MoleculeModel:
    atoms: tuple[Atom, ...]
    bonds: tuple[Bond, ...]
    name: str = ''

    @classmethod
    def from_json(cls, path: str | Path) -> 'MoleculeModel':
        data = json.loads(Path(path).read_text())
        atoms = tuple(Atom(**atom) for atom in data['atoms'])
        bonds = tuple(Bond(**bond) for bond in data['bonds'])
        model = cls(atoms, bonds, data.get('name', ''))
        model.validate()
        return model

    def to_structure_data(self):
        """Convert the legacy model to the explicit topology record.

        The conversion preserves caller coordinates and bonds, while assigning
        a private contiguous index only for the validator's graph model.  It
        never adds hydrogens, infers bonds, or changes the legacy object.
        """
        from structure_data import parse_xyz
        atoms = tuple(self.atoms)
        lines = [str(len(atoms)), self.name or 'legacy explicit molecule']
        index = {atom.index: position for position, atom in enumerate(atoms, 1)}
        for atom in atoms:
            lines.append(f'{atom.element} {atom.x:.17g} {atom.y:.17g} {atom.z:.17g}')
        bonds = [{'a': index[bond.a], 'b': index[bond.b], 'order': bond.order}
                 for bond in self.bonds]
        return parse_xyz('\n'.join(lines) + '\n',
                        bonds={'schema': 'structure-bonds-v1', 'index_base': 1, 'bonds': bonds},
                        length_unit='angstrom', source_name='legacy MoleculeModel')

    def validate(self, *, preset='default', chemistry='none') -> None:
        if not self.atoms:
            raise ValueError('分子模型至少需要一个原子')
        indices = {atom.index for atom in self.atoms}
        if len(indices) != len(self.atoms):
            raise ValueError('原子 index 必须唯一')
        styles = element_style(preset)
        for atom in self.atoms:
            if atom.element not in styles:
                raise ValueError(f'未定义元素外观: {atom.element}')
            if not all(math.isfinite(v) for v in (atom.x, atom.y, atom.z)):
                raise ValueError('原子坐标必须为有限数')
        pairs=set()
        for bond in self.bonds:
            if bond.a not in indices or bond.b not in indices or bond.a == bond.b:
                raise ValueError('键引用了不存在或相同的原子')
            if bond.order not in (1, 2, 3):
                raise ValueError('键级必须为 1、2 或 3')
            pair=tuple(sorted((bond.a,bond.b)))
            if pair in pairs:
                raise ValueError('同一原子对重复定义了键；请使用 order 表示键级')
            pairs.add(pair)
        if chemistry != 'none':
            from structure_chemistry import assert_valid_structure
            assert_valid_structure(self.to_structure_data(), mode=chemistry)

    def bond_valences(self) -> dict[int,int]:
        """Return bond-order sums; charges/surface coordination need caller context."""
        self.validate()
        values={atom.index:0 for atom in self.atoms}
        for bond in self.bonds:
            values[bond.a]+=bond.order
            values[bond.b]+=bond.order
        return values

    def to_json(self, path: str | Path) -> None:
        self.validate()
        Path(path).write_text(json.dumps({
            'name': self.name,
            'atoms': [atom.__dict__ for atom in self.atoms],
            'bonds': [bond.__dict__ for bond in self.bonds],
        }, ensure_ascii=False, indent=2) + '\n')


def project(model: MoleculeModel, *, origin=(0.0, 0.0), scale=1.0,
            azimuth=30.0, elevation=20.0, chemistry='none'):
    """Project coordinates and return ``(atom, x, y, depth)`` tuples."""
    model.validate(chemistry=chemistry)
    if scale <= 0:
        raise ValueError('scale 必须为正')
    az, el = math.radians(azimuth), math.radians(elevation)
    result = []
    for atom in model.atoms:
        u = atom.x * math.cos(az) - atom.z * math.sin(az)
        v = atom.x * math.sin(az) * math.sin(el) + atom.z * math.cos(az) * math.sin(el) - atom.y * math.cos(el)
        depth = atom.x * math.sin(az) * math.cos(el) + atom.z * math.cos(az) * math.cos(el) + atom.y * math.sin(el)
        result.append((atom, origin[0] + scale*u, origin[1] + scale*v, depth))
    return result


def draw_ball_stick(canvas, model: MoleculeModel, *, name='Molecule', origin=(0, 0),
                    scale=80.0, azimuth=30.0, elevation=20.0,
                    atom_scale=1.0, bond_width=3.0, native_atoms=False,
                    preset='default', chemistry='none'):
    """Draw a coordinate-driven editable ball-and-stick model on ``canvas``.

    The output is a native 2D projection with explicit depth ordering. It is
    suitable for figures and remains editable; it is not a substitute for a
    rotatable molecular CAD model. ``native_atoms`` adds PowerPoint native 3D
    formatting to the atom ellipses when the caller wants that experiment.
    """
    from pptx_primitives import gradient, native3d, radial_gradient
    model.validate(preset=preset, chemistry=chemistry)
    styles = element_style(preset)
    projected = project(model, origin=origin, scale=scale, azimuth=azimuth, elevation=elevation)
    by_index = {atom.index: (atom, x, y, depth) for atom, x, y, depth in projected}
    for bond_index, bond in sorted(enumerate(model.bonds), key=lambda item: (by_index[item[1].a][3] + by_index[item[1].b][3]) / 2):
        a, b = by_index[bond.a], by_index[bond.b]
        ax, ay, bx, by = a[1], a[2], b[1], b[2]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length, dx / length
        offsets = {1:(0.0,),2:(-bond_width*.7,bond_width*.7),
                   3:(-bond_width*1.35,0.0,bond_width*1.35)}[bond.order]
        for offset_index, offset in enumerate(offsets):
            start=(ax + nx*offset, ay + ny*offset)
            end=(bx + nx*offset, by + ny*offset)
            canvas.path(f'{name} / bond {bond_index:03d} / order {offset_index} / shadow',
                        [('M', start[0]+.9, start[1]+1.3), ('L', end[0]+.9, end[1]+1.3)],
                        None, ('26313B',48), bond_width+1.5)
            canvas.path(f'{name} / bond {bond_index:03d} / order {offset_index}',
                        [('M', *start), ('L', *end)], None, '626C74', bond_width)
            canvas.path(f'{name} / bond {bond_index:03d} / order {offset_index} / glint',
                        [('M', start[0]-nx*.7, start[1]-ny*.7),
                         ('L', end[0]-nx*.7, end[1]-ny*.7)],
                        None, ('FFFFFF',62), max(.45,bond_width*.2))
    for atom, x, y, depth in sorted(projected, key=lambda item: item[3]):
        base, radius, edge = styles[atom.element]
        r = radius * atom_scale * scale / 10
        shape = canvas.ellipse(f'{name} / atom {atom.index:03d} / {atom.element}', x-r, y-r, 2*r, 2*r,
                               radial_gradient([(0,'FFFFFF',100),(13,'FFFFFF',94),
                                                (34,base,100),(73,base,100),(100,edge,100)],
                                               focus=(.30,.23)), edge, .45)
        if native_atoms:
            native3d(shape, depth=0, bevel_top=(r*.35, r*.35), bevel_bottom=(0, 0), material='softmetal', scene=False)
    return projected
