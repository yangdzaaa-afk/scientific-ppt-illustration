# SPDX-License-Identifier: MIT
"""Bounded, explicit 3-D atom/bond records for editable scientific figures.

No bond inference, hydrogen completion, conformer generation, or optimization is
performed here.  Coordinates in :class:`StructureData` are Angstrom; source
coordinates, declared units, exact source SHA-256, and caller transforms remain
available for audit.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import hashlib
from itertools import islice
import json
import math
from pathlib import Path
import re


_ELEMENTS = frozenset(
    'H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn '
    'Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La '
    'Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi '
    'Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt '
    'Ds Rg Cn Nh Fl Mc Lv Ts Og'.split())
_UNITS = {'angstrom': 1.0, 'A': 1.0, 'Å': 1.0, 'nm': 10.0,
          'bohr': 0.529177210903, 'a0': 0.529177210903}
_FLOAT = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eEdD][+-]?\d+)?\Z')
_INTEGRITY = 'structure-data-integrity-v1'


def _count(value, name, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f'{name} must be an integer >= {minimum}')
    return value


def _finite(value, name):
    if isinstance(value, bool):
        raise ValueError(f'{name} must be finite numeric data')
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{name} must be finite numeric data') from exc
    if not math.isfinite(number):
        raise ValueError(f'{name} must be finite numeric data')
    return number


def _unit(unit):
    if not isinstance(unit, str) or unit not in _UNITS:
        raise ValueError('length_unit must be explicitly angstrom, nm, or bohr')
    return unit, _UNITS[unit]


def _sha(value, label):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value):
        raise ValueError(f'{label} must be a lowercase SHA-256 hex digest')
    return value


def _triplet(values, name):
    try:
        result = tuple(islice(iter(values), 4))
    except TypeError as exc:
        raise ValueError(f'{name} needs three coordinates') from exc
    if len(result) != 3:
        raise ValueError(f'{name} needs three coordinates')
    return tuple(_finite(v, name) for v in result)


@dataclass(frozen=True)
class StructureAtom:
    index: int
    element: str
    position: tuple[float, float, float]
    source_position: tuple[float, float, float]
    charge: int = 0


@dataclass(frozen=True)
class StructureBond:
    index: int
    a: int
    b: int
    order: int


@dataclass(frozen=True)
class StructureData:
    atoms: tuple[StructureAtom, ...]
    bonds: tuple[StructureBond, ...]
    name: str
    source_format: str
    source_unit: str
    source_sha256: str
    source_name: str | None = None
    sidecar_sha256: str | None = None
    provenance: tuple[str, ...] = ()
    transforms: tuple[tuple, ...] = ()
    source_records: tuple[str, ...] = ()
    length_unit: str = 'angstrom'
    _integrity_sha256: str = field(default='', repr=False, compare=True)

    def record(self):
        """JSON-compatible frozen record; includes source-derived integrity."""
        from dataclasses import asdict
        self.validate()
        return json.loads(json.dumps(asdict(self), allow_nan=False))

    @classmethod
    def from_record(cls, record):
        """Read explicit data only; no file/module access or repair of evidence."""
        from dataclasses import fields
        if type(record) is not dict or set(record)!={f.name for f in fields(cls)}:
            raise ValueError('unknown or missing structure record fields')
        if type(record['atoms']) is not list or not 1<=len(record['atoms'])<=100000:
            raise ValueError('structure atom record budget')
        if type(record['bonds']) is not list or len(record['bonds'])>200000:
            raise ValueError('structure bond record budget')
        def frozen(value):
            return tuple(frozen(v) for v in value) if isinstance(value,list) else value
        atoms=[];bonds=[]
        for row in record['atoms']:
            if type(row) is not dict or set(row)!={f.name for f in fields(StructureAtom)}:
                raise ValueError('unknown atom fields')
            atoms.append(StructureAtom(**{k:frozen(v) for k,v in row.items()}))
        for row in record['bonds']:
            if type(row) is not dict or set(row)!={f.name for f in fields(StructureBond)}:
                raise ValueError('unknown bond fields')
            bonds.append(StructureBond(**row))
        values={k:frozen(v) for k,v in record.items() if k not in ('atoms','bonds')}
        data=cls(tuple(atoms),tuple(bonds),**values)
        data.validate()
        return data

    def validate(self, *, max_atoms=100000, max_bonds=200000):
        _count(max_atoms, 'max_atoms', 1); _count(max_bonds, 'max_bonds')
        if self.length_unit != 'angstrom':
            raise ValueError('canonical StructureData coordinates must use Angstrom')
        _unit(self.source_unit); _sha(self.source_sha256, 'source_sha256')
        if not isinstance(self.name, str) or not isinstance(self.source_format, str) or not self.source_format:
            raise ValueError('structure name and source format must be strings')
        if self.source_name is not None and not isinstance(self.source_name, str):
            raise ValueError('source_name must be text or None')
        if self.sidecar_sha256 is not None: _sha(self.sidecar_sha256, 'sidecar_sha256')
        if not isinstance(self.transforms, tuple) or len(self.transforms) > 1000:
            raise ValueError('transforms must be an immutable tuple of at most 1000 placements')
        if not isinstance(self.atoms, tuple) or not isinstance(self.bonds, tuple):
            raise ValueError('atoms and bonds must be immutable tuples')
        if not self.atoms or len(self.atoms) > max_atoms or len(self.bonds) > max_bonds:
            raise ValueError('structure exceeds atom/bond budget or has no atoms')
        for atom in self.atoms:
            if not isinstance(atom, StructureAtom): raise ValueError('atoms must contain StructureAtom records')
            if not isinstance(atom.position, tuple) or not isinstance(atom.source_position, tuple):
                raise ValueError('atom coordinates must be immutable tuples')
            if any(isinstance(v, (str, bytes)) for v in atom.position + atom.source_position):
                raise ValueError('atom coordinates must be numeric values, not text')
            _triplet(atom.position, 'atom position'); _triplet(atom.source_position, 'source position')
        ids = set()
        positions = {}
        factor = _UNITS[self.source_unit]
        for record in self.transforms:
            if not isinstance(record, tuple) or len(record) != 4:
                raise ValueError('transform provenance record has invalid shape')
            label, rotation, scale, translation = record
            if not isinstance(label, str) or not label.strip(): raise ValueError('transform label is invalid')
            if (not isinstance(rotation, tuple) or any(not isinstance(row, tuple) for row in rotation)
                    or not isinstance(translation, tuple)):
                raise ValueError('transform provenance coordinates must be immutable tuples')
            rotation = tuple(_triplet(row, 'rotation row') for row in rotation)
            if len(rotation) != 3: raise ValueError('transform rotation must be 3 by 3')
            scale = _finite(scale, 'uniform scale'); translation = _triplet(translation, 'translation')
            if scale <= 0: raise ValueError('transform uniform scale must be positive')
            for i in range(3):
                for j in range(3):
                    dot = sum(rotation[k][i] * rotation[k][j] for k in range(3))
                    if abs(dot - (1. if i == j else 0.)) > 1e-9:
                        raise ValueError('transform rotation must be orthonormal')
            det = (rotation[0][0]*(rotation[1][1]*rotation[2][2]-rotation[1][2]*rotation[2][1])
                   - rotation[0][1]*(rotation[1][0]*rotation[2][2]-rotation[1][2]*rotation[2][0])
                   + rotation[0][2]*(rotation[1][0]*rotation[2][1]-rotation[1][1]*rotation[2][0]))
            if abs(det - 1.) > 1e-9: raise ValueError('transform rotation must preserve handedness')
            for atom in self.atoms:
                p = positions.get(atom.index, tuple(v * factor for v in atom.source_position))
                positions[atom.index] = tuple(sum(rotation[i][j] * p[j] for j in range(3))*scale + translation[i]
                                               for i in range(3))
        for i, atom in enumerate(self.atoms, 1):
            if isinstance(atom.index, bool) or not isinstance(atom.index, int) or atom.index != i or atom.index in ids:
                raise ValueError('atom indices must be unique, contiguous, and source ordered')
            ids.add(atom.index)
            if atom.element not in _ELEMENTS: raise ValueError(f'unsupported element: {atom.element}')
            expected = positions.get(atom.index, tuple(v * factor for v in atom.source_position))
            if any(not math.isclose(actual, expected_value, rel_tol=1e-12, abs_tol=1e-12)
                   for actual, expected_value in zip(atom.position, expected)):
                raise ValueError('canonical atom position does not match source coordinates and transform provenance')
            if isinstance(atom.charge, bool) or not isinstance(atom.charge, int) or not -15 <= atom.charge <= 15:
                raise ValueError('atom charge must be an integer from -15 to 15')
        seen = set()
        for i, bond in enumerate(self.bonds, 1):
            if (not isinstance(bond, StructureBond) or isinstance(bond.index, bool)
                    or not isinstance(bond.index, int) or bond.index != i):
                raise ValueError('bond indices must be contiguous and source ordered')
            if any(isinstance(v, bool) or not isinstance(v, int) for v in (bond.a, bond.b, bond.order)):
                raise ValueError('bond endpoint and order fields must be integers')
            if bond.a not in ids or bond.b not in ids or bond.a == bond.b:
                raise ValueError('bond endpoint is missing or self-referential')
            if isinstance(bond.order, bool) or bond.order not in (1, 2, 3):
                raise ValueError('only explicit bond orders 1, 2, 3 are supported')
            pair = tuple(sorted((bond.a, bond.b)))
            if pair in seen: raise ValueError('duplicate bond between same atom pair')
            seen.add(pair)
        if not isinstance(self.provenance, tuple) or any(not isinstance(v, str) for v in self.provenance):
            raise ValueError('provenance must be a tuple of strings')
        if not isinstance(self.transforms, tuple) or any(not isinstance(v, tuple) for v in self.transforms):
            raise ValueError('transforms must be immutable tuples')
        if not isinstance(self.source_records, tuple) or any(not isinstance(v, str) for v in self.source_records):
            raise ValueError('source_records must be an immutable tuple of strings')
        if self._integrity_sha256 != _integrity(self):
            raise ValueError('StructureData no longer matches its frozen source-derived integrity record')
        return None


def _integrity(data):
    payload = {
        'tag': _INTEGRITY, 'atoms': [vars(x) for x in data.atoms],
        'bonds': [vars(x) for x in data.bonds], 'name': data.name,
        'format': data.source_format, 'unit': data.source_unit, 'sha': data.source_sha256,
        'source': data.source_name, 'sidecar_sha': data.sidecar_sha256,
        'provenance': data.provenance, 'transforms': data.transforms,
        'records': data.source_records, 'canonical_unit': data.length_unit,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'),
                                    ensure_ascii=False, default=list).encode()).hexdigest()


def _make(atoms, bonds, *, name, source_format, source_unit, source_sha256,
          source_name=None, sidecar_sha256=None, provenance=(), transforms=(), source_records=()):
    if isinstance(provenance, str): raise ValueError('provenance must be a sequence of text records')
    data = StructureData(tuple(atoms), tuple(bonds), name, source_format, source_unit,
                         source_sha256, source_name, sidecar_sha256, tuple(provenance),
                         tuple(transforms), tuple(source_records))
    return replace(data, _integrity_sha256=_integrity(data))


def _raw_text(text, *, max_bytes):
    _count(max_bytes, 'max_bytes', 1)
    if not isinstance(text, str): raise ValueError('parser expects text; use read_* for files')
    try: raw = text.encode('utf-8')
    except UnicodeEncodeError as exc: raise ValueError('source is not valid UTF-8 text') from exc
    if len(raw) > max_bytes: raise ValueError('structure input exceeds max_bytes budget')
    return raw


def _read(path, max_bytes):
    _count(max_bytes, 'max_bytes', 1)
    path = Path(path).expanduser()
    with path.open('rb') as stream: raw = stream.read(max_bytes + 1)
    if len(raw) > max_bytes: raise ValueError('structure input exceeds max_bytes budget')
    try: return raw, raw.decode('utf-8')
    except UnicodeDecodeError as exc: raise ValueError('structure input must be UTF-8') from exc


def _coordinate_comment_unit(comment, length_unit, source):
    """Only one entire, explicit coordinates statement; do not mine free-form comments."""
    decl=re.fullmatch(r'(?:(?:synthetic|non-optimized|illustrative) )*coordinates (?:in|units?[:=])\s*'
                      r'(angstroms?|Å|nm|bohr)(?:[.;]\s*(?:explicit bonds[.]?)?)?',comment.strip(),re.I)
    header_unit=None if not decl else {'angstrom':'angstrom','angstroms':'angstrom','å':'angstrom','nm':'nm','bohr':'bohr'}[decl[1].casefold()]
    if header_unit and length_unit and _unit(header_unit)[1] != _unit(length_unit)[1]:
        raise ValueError(f'Explicit request and {source} coordinate header units conflict ({length_unit} vs {header_unit})')
    return header_unit


def _parse_xyz(raw, text, bonds, *, length_unit, source_name=None, sidecar_raw=None, provenance=(),
               max_atoms=100000, max_bonds=200000):
    source_unit, factor = _unit(length_unit)
    _count(max_atoms, 'max_atoms', 1); _count(max_bonds, 'max_bonds')
    if not isinstance(bonds, dict) or set(bonds) - {'schema', 'index_base', 'bonds', 'name', 'source_sha256'}:
        raise ValueError('XYZ requires an explicit structure-bonds-v1 sidecar without inferred fields')
    if bonds.get('schema') != 'structure-bonds-v1' or isinstance(bonds.get('index_base'), bool) or bonds.get('index_base') != 1:
        raise ValueError('bond sidecar must declare structure-bonds-v1 and 1-based indices')
    if 'name' in bonds and not isinstance(bonds['name'], str):
        raise ValueError('sidecar structure name must be text')
    declared_source = bonds.get('source_sha256')
    source_sha = hashlib.sha256(raw).hexdigest()
    if declared_source is not None and _sha(declared_source, 'sidecar source_sha256') != source_sha:
        raise ValueError('bond sidecar source_sha256 does not match XYZ source bytes')
    lines = text.splitlines()
    if len(lines) < 3: raise ValueError('XYZ must contain count, comment, and atom records')
    _coordinate_comment_unit(lines[1], length_unit, 'XYZ')
    if not re.fullmatch(r'\s*\d+\s*', lines[0]): raise ValueError('XYZ atom count must be an integer')
    count = int(lines[0]);
    if count < 1 or count > max_atoms: raise ValueError('XYZ atom count exceeds max_atoms budget')
    if len(lines) != count + 2: raise ValueError('only one complete XYZ coordinate frame is supported')
    atoms = []
    for i, line in enumerate(lines[2:], 1):
        fields = line.split()
        if len(fields) != 4: raise ValueError('XYZ atom records must contain symbol and exactly 3 coordinates')
        element = fields[0]
        if element not in _ELEMENTS: raise ValueError(f'unsupported XYZ element: {element}')
        xyz = tuple(_finite_token(v, 'XYZ coordinate') for v in fields[1:])
        atoms.append(StructureAtom(i, element, tuple(v * factor for v in xyz), xyz, 0))
    bond_records = bonds.get('bonds')
    if not isinstance(bond_records, list) or len(bond_records) > max_bonds:
        raise ValueError('sidecar bonds must be a list within max_bonds budget')
    parsed_bonds = []
    for i, record in enumerate(bond_records, 1):
        if not isinstance(record, dict) or set(record) != {'a', 'b', 'order'}:
            raise ValueError('each bond sidecar entry must contain only a, b, order')
        a, b, order = record['a'], record['b'], record['order']
        if any(isinstance(x, bool) or not isinstance(x, int) for x in (a, b, order)):
            raise ValueError('bond endpoint and order fields must be integers')
        parsed_bonds.append(StructureBond(i, a, b, order))
    side_raw = sidecar_raw if sidecar_raw is not None else json.dumps(
        bonds, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    data = _make(atoms, parsed_bonds, name=bonds.get('name', lines[1].strip()),
                 source_format='xyz+explicit-bond-sidecar', source_unit=source_unit,
                 source_sha256=source_sha, source_name=source_name, provenance=provenance,
                 sidecar_sha256=hashlib.sha256(side_raw).hexdigest(), source_records=tuple(lines))
    data.validate(max_atoms=max_atoms, max_bonds=max_bonds)
    return data


def _finite_token(token, label):
    if not _FLOAT.fullmatch(token): raise ValueError(f'invalid {label} token')
    return _finite(token.replace('D', 'E').replace('d', 'e'), label)


def parse_xyz(text, *, bonds=None, length_unit=None, source_name=None, provenance=(),
              max_atoms=100000, max_bonds=200000, max_bytes=64000000):
    """Parse one XYZ frame plus required explicit 1-based JSON bond sidecar."""
    raw = _raw_text(text, max_bytes=max_bytes)
    if bonds is None: raise ValueError('XYZ connectivity is never inferred; supply explicit bonds sidecar')
    return _parse_xyz(raw, text, bonds, length_unit=length_unit, source_name=source_name,
                      provenance=provenance,
                      max_atoms=max_atoms, max_bonds=max_bonds)


def read_xyz(path, *, bonds_path=None, bonds=None, length_unit=None,
             provenance=(),
             max_atoms=100000, max_bonds=200000, max_bytes=64000000,
             max_sidecar_bytes=16000000):
    """Read bounded UTF-8 XYZ and its explicit JSON topology sidecar."""
    raw, text = _read(path, max_bytes)
    side_raw = None
    if bonds_path is not None:
        if bonds is not None: raise ValueError('supply bonds or bonds_path, not both')
        side_raw, side_text = _read(bonds_path, max_sidecar_bytes)
        def unique(rows):
            result={}
            for key,value in rows:
                if key in result:raise ValueError('duplicate sidecar JSON key')
                result[key]=value
            return result
        try: bonds = json.loads(side_text,object_pairs_hook=unique)
        except json.JSONDecodeError as exc: raise ValueError('invalid JSON bond sidecar') from exc
    if bonds is None: raise ValueError('XYZ connectivity is never inferred; supply bonds_path or bonds')
    return _parse_xyz(raw, text, bonds, length_unit=length_unit, source_name=str(path),
                      provenance=provenance,
                      sidecar_raw=side_raw, max_atoms=max_atoms, max_bonds=max_bonds)


def _field_int(line, start, end, label, default=0):
    token = line[start:end].strip()
    if not token: return default
    if not re.fullmatch(r'[+-]?\d+', token): raise ValueError(f'invalid V2000 {label} field')
    return int(token)


def _field_float(line, start, end, label):
    token = line[start:end].strip()
    if not token: raise ValueError(f'missing V2000 {label}')
    return _finite_token(token, 'V2000 ' + label)


def parse_mol_v2000(text, *, length_unit=None, source_name=None,
                    provenance=(),
                    max_atoms=100000, max_bonds=200000, max_bytes=64000000):
    """Parse a strict 3-D single-record V2000 molfile subset; unsupported semantics reject."""
    raw = _raw_text(text, max_bytes=max_bytes)
    source_unit, factor = _unit(length_unit)
    _count(max_atoms, 'max_atoms', 1); _count(max_bonds, 'max_bonds')
    lines = text.splitlines()
    if len(lines) < 6: raise ValueError('truncated V2000 molfile')
    if '$$$$' in lines: raise ValueError('multi-record SDfile is outside the single-molfile contract')
    if len(lines[1]) < 22 or lines[1][20:22].strip() != '3D':
        raise ValueError('V2000 source must explicitly mark 3D coordinates in the header')
    if len(lines[3]) < 34 or lines[3][33:39].strip() != 'V2000':
        raise ValueError('only V2000 connection tables are supported')
    _coordinate_comment_unit(lines[2], length_unit, 'V2000')
    atoms_count = _field_int(lines[3], 0, 3, 'atom count')
    bonds_count = _field_int(lines[3], 3, 6, 'bond count')
    lists_count = _field_int(lines[3], 6, 9, 'atom-list count')
    chiral = _field_int(lines[3], 12, 15, 'chiral flag')
    if atoms_count < 1 or atoms_count > min(max_atoms, 999) or not 0 <= bonds_count <= min(max_bonds, 999):
        raise ValueError('V2000 counts exceed atom/bond budget')
    if lists_count != 0 or chiral != 0:
        raise ValueError('V2000 atom lists and global chiral flag are unsupported')
    for start in (9, 15, 18, 21, 24, 27):
        if _field_int(lines[3], start, start + 3, 'unsupported count field'):
            raise ValueError('V2000 auxiliary/obsolete count fields are unsupported')
    if len(lines[3]) > 39 and lines[3][39:].strip():
        raise ValueError('trailing V2000 counts fields are unsupported')
    end_atoms = 4 + atoms_count; end_bonds = end_atoms + bonds_count
    if len(lines) < end_bonds + 1: raise ValueError('truncated V2000 atom or bond block')
    atoms = []; charge_code = {0: 0, 1: 3, 2: 2, 3: 1, 5: -1, 6: -2, 7: -3}
    for i, line in enumerate(lines[4:end_atoms], 1):
        if len(line) < 34: raise ValueError('truncated V2000 atom record')
        source_position = tuple(_field_float(line, start, start + 10, 'coordinate')
                                for start in (0, 10, 20))
        position = tuple(v * factor for v in source_position)
        element = line[31:34].strip()
        if element not in _ELEMENTS: raise ValueError(f'unsupported V2000 element/query symbol: {element}')
        mass_diff = _field_int(line, 34, 36, 'mass difference')
        encoded_charge = _field_int(line, 36, 39, 'charge')
        parity = _field_int(line, 39, 42, 'stereo parity')
        hcount = _field_int(line, 42, 45, 'hydrogen count')
        stereo_care = _field_int(line, 45, 48, 'stereo-care')
        valence = _field_int(line, 48, 51, 'valence')
        h0 = _field_int(line, 51, 54, 'H0 flag')
        atom_map = _field_int(line, 60, 63, 'atom map')
        reaction_fields = tuple(_field_int(line, start, start + 3, 'reaction atom field')
                                for start in (63, 66))
        unused_fields = tuple(_field_int(line, start, start + 3, 'unused atom field')
                              for start in (54, 57))
        if any(unused_fields) or (len(line) > 69 and line[69:].strip()):
            raise ValueError('V2000 auxiliary/trailing atom fields are unsupported')
        if mass_diff or parity or hcount or stereo_care or valence or h0 or atom_map or any(reaction_fields):
            raise ValueError('V2000 isotopes, stereo, implicit-H/query, valence and reaction-map fields are unsupported')
        if encoded_charge not in charge_code:
            raise ValueError('V2000 radical/unknown atom charge code is unsupported')
        atoms.append(StructureAtom(i, element, position, source_position, charge_code[encoded_charge]))
    bonds = []
    for i, line in enumerate(lines[end_atoms:end_bonds], 1):
        if len(line) < 9: raise ValueError('truncated V2000 bond record')
        a = _field_int(line, 0, 3, 'bond endpoint'); b = _field_int(line, 3, 6, 'bond endpoint')
        order = _field_int(line, 6, 9, 'bond type')
        stereo = _field_int(line, 9, 12, 'bond stereo')
        unused = (_field_int(line, 12, 15, 'bond unused field'),
                  _field_int(line, 15, 18, 'bond topology'),
                  _field_int(line, 18, 21, 'reaction center'))
        if order not in (1, 2, 3): raise ValueError('only explicit single/double/triple V2000 bonds are supported')
        if stereo or any(unused): raise ValueError('V2000 bond stereo/query/reaction annotations are unsupported')
        if len(line) > 21 and line[21:].strip():
            raise ValueError('V2000 trailing bond fields are unsupported')
        bonds.append(StructureBond(i, a, b, order))
    property_lines = lines[end_bonds:]
    if not property_lines or 'M  END' not in property_lines:
        raise ValueError('V2000 property block must terminate with M  END')
    end_index = property_lines.index('M  END')
    if any(line.strip() for line in property_lines[end_index + 1:]):
        raise ValueError('trailing nonempty V2000/SDF content is unsupported')
    charges = {atom.index: atom.charge for atom in atoms}
    has_m_chg = any(line.split()[:2] == ['M', 'CHG'] for line in property_lines[:end_index])
    if has_m_chg:
        charges = {atom.index: 0 for atom in atoms}
    charge_indices = set()
    for line in property_lines[:end_index]:
        if not line.strip(): continue
        fields = line.split()
        if len(fields) < 3 or fields[:2] != ['M', 'CHG']:
            raise ValueError(f'unsupported V2000 property record: {line[:40]!r}')
        n = int(fields[2])
        if not 1 <= n <= 8 or len(fields) != 3 + 2 * n:
            raise ValueError('malformed V2000 M CHG record')
        for j in range(n):
            index, value = int(fields[3 + 2*j]), int(fields[4 + 2*j])
            if index not in charges or not -15 <= value <= 15:
                raise ValueError('V2000 M CHG atom index or charge outside supported range')
            if index in charge_indices:
                raise ValueError('duplicate V2000 M CHG entry for the same atom')
            charge_indices.add(index)
            charges[index] = value
    atoms = [replace(atom, charge=charges[atom.index]) for atom in atoms]
    data = _make(atoms, bonds, name=lines[0].strip(), source_format='mol-v2000-3d',
                 source_unit=source_unit, source_sha256=hashlib.sha256(raw).hexdigest(),
                 source_name=source_name, provenance=provenance, source_records=tuple(lines))
    data.validate(max_atoms=max_atoms, max_bonds=max_bonds)
    return data


def read_single_sdf_v2000(path, *, length_unit, max_atoms=128, max_bonds=256, max_bytes=512_000):
    """One *complete* 3-D V2000 SDfile record. SD values are archival text, not chemistry.

    Parse the unchanged connection-table bytes through the existing strict MOL reader.
    Keep BOTH source hashes and the whole, bounded source record. Never use a
    first-record fallback, interpret a data property as a bond/charge, or infer units.
    """
    raw,text=_read(path,max_bytes)
    if any(ord(c)<32 and c not in '\r\n\t' for c in text) or any(c in text for c in ('\u0085','\u2028','\u2029')):
        raise ValueError('Unsupported SDfile controls or line separators')
    pieces=text.splitlines(keepends=True)
    if len(pieces)>8192:raise ValueError('SDfile line budget exceeded')
    rows=[line.rstrip('\r\n') for line in pieces]
    terminators=[i for i,line in enumerate(rows) if line=='$$$$']
    if len(terminators)!=1 or any(line.strip() for line in rows[terminators[0]+1:]):
        raise ValueError('Supply exactly one SDfile record ending in $$$$; choose a record explicitly, never the first by default')
    stop=terminators[0]
    try:end=rows.index('M  END',4,stop)+1
    except ValueError as err:raise ValueError('Missing M  END in the single SDfile record') from err
    ctab=''.join(pieces[:end])
    # A data-item value never sets units, topology or charge. In the absence of
    # an explicit request unit accept only a plainly labelled units statement
    # in the CTAB's one comment line, not a filename, ID or SDF default.
    header_unit = _coordinate_comment_unit(rows[2], length_unit, 'SDfile')
    if not length_unit and not header_unit:raise ValueError('State the coordinate unit; no recognized explicit CTAB comment unit')
    chosen=length_unit or header_unit
    inner=parse_mol_v2000(ctab,length_unit=chosen,source_name=str(path),max_atoms=max_atoms,max_bonds=max_bonds,max_bytes=max_bytes)
    i=end;names=[]
    while i<stop:
        if not rows[i].strip():i+=1;continue
        m=re.fullmatch(r'>[ \t]*<([A-Za-z][A-Za-z0-9_. -]{0,63})>(?:[ \t]+\(\d{1,6}\))?[ \t]*',rows[i])
        if not m or m[1].strip()!=m[1] or m[1] in names or len(names)>=32:
            raise ValueError('Unsupported or duplicate SDfile data header; no extra connection table or field guessing')
        names.append(m[1]);i+=1;start=i
        while i<stop and rows[i].strip():
            if (rows[i].startswith('>') or rows[i]=='M  END' or len(rows[i])>2048 or i-start>=64):
                raise ValueError('Malformed or overbudget SDfile data value')
            i+=1
        if i==stop:raise ValueError('Terminate each SDfile data item with a blank line before $$$$')
    digest=hashlib.sha256(raw).hexdigest()
    data=_make(inner.atoms,inner.bonds,name=inner.name,source_format='single-sdf-v2000-3d',
               source_unit=inner.source_unit,source_sha256=digest,source_name=str(path),
               provenance=('Single SDfile record; geometry and charges from the explicit V2000 CTAB only.',
                           'CTAB bytes SHA-256: '+inner.source_sha256),source_records=rows)
    data.validate(max_atoms=max_atoms,max_bonds=max_bonds)
    return data,{'records':1,'ctab_sha256':inner.source_sha256,'data_fields':names,'unit_evidence':'request' if length_unit else 'explicit CTAB comment',
                 'field_policy':'SD data retained as inert source records, not interpreted as units, coordinates, charge or connectivity.'}


def read_mol_v2000(path, *, length_unit=None, max_atoms=100000,
                   max_bonds=200000, max_bytes=64000000, provenance=()):
    raw, text = _read(path, max_bytes)
    return parse_mol_v2000(text, length_unit=length_unit, source_name=str(path), provenance=provenance,
                            max_atoms=max_atoms, max_bonds=max_bonds, max_bytes=max_bytes)


def transform_structure(data, *, rotation=((1.,0.,0.),(0.,1.,0.),(0.,0.,1.)),
                        scale=1.0, translation=(0.,0.,0.), label='illustrative rigid placement'):
    """Apply a proper rotation, positive uniform scale, and translation for figure placement."""
    data.validate()
    try: matrix = tuple(_triplet(row, 'rotation row') for row in islice(iter(rotation), 4))
    except TypeError as exc: raise ValueError('rotation must be 3 by 3') from exc
    if len(matrix) != 3: raise ValueError('rotation must be 3 by 3')
    scale = _finite(scale, 'uniform scale')
    if scale <= 0: raise ValueError('uniform scale must be positive')
    translation = _triplet(translation, 'translation')
    if not isinstance(label, str) or not label.strip(): raise ValueError('transform label must be nonempty')
    tol = 1e-9
    for i in range(3):
        for j in range(3):
            dot = sum(matrix[k][i] * matrix[k][j] for k in range(3))
            if abs(dot - (1. if i == j else 0.)) > tol:
                raise ValueError('transform rotation must be orthonormal')
    det = (matrix[0][0]*(matrix[1][1]*matrix[2][2]-matrix[1][2]*matrix[2][1])
           - matrix[0][1]*(matrix[1][0]*matrix[2][2]-matrix[1][2]*matrix[2][0])
           + matrix[0][2]*(matrix[1][0]*matrix[2][1]-matrix[1][1]*matrix[2][0]))
    if abs(det - 1.) > tol: raise ValueError('transform rotation must be proper (determinant +1)')
    atoms = []
    for atom in data.atoms:
        p = tuple(sum(matrix[i][j] * atom.position[j] for j in range(3))*scale + translation[i]
                  for i in range(3))
        atoms.append(replace(atom, position=p))
    record = (label, matrix, scale, translation)
    transforms = data.transforms + (record,)
    moved = _make(atoms, data.bonds, name=data.name, source_format=data.source_format,
                  source_unit=data.source_unit, source_sha256=data.source_sha256,
                  source_name=data.source_name, sidecar_sha256=data.sidecar_sha256,
                  provenance=data.provenance, transforms=transforms, source_records=data.source_records)
    moved.validate()
    return moved
