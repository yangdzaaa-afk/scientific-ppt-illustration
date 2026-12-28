# SPDX-License-Identifier: MIT
"""Explicit CIF symmetry expansion. No group search or coordinate repair.

Pymatgen tokenizes CIF and parses each source XYZ operation. Exact rational
group algebra checks the finite operation table; nominal input sites stay fixed.
"""
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from math import floor, sqrt
import json
import re

from periodic_structure import (PeriodicBudget, PeriodicStructure, PeriodicSite,
    _raw, _cif_tokens, _cif_number, _make, canonical, parse_cif, text)


@dataclass(frozen=True)
class SymmetryBudget:
    max_operations: int = 192
    max_group_products: int = 36864
    max_images: int = 20000

    def __post_init__(self):
        for k, f in self.__dataclass_fields__.items():
            if type(getattr(self,k)) is not int or not 1 <= getattr(self,k) <= f.default:
                raise ValueError(k+' must be positive and only lowerable')


@dataclass(frozen=True)
class ExpansionAlias:
    source_site: str
    operation_index: int                 # original one-based table index
    operation_xyz: str
    image_shift: tuple                   # raw R f+t = wrapped + integer shift
    raw_fractional: tuple


@dataclass(frozen=True)
class ExpandedPeriodic:
    periodic: PeriodicStructure
    operations: tuple                    # source strings, order unchanged
    site_aliases: tuple                   # (expanded identity, aliases)
    source_sites_json: str
    declarations_json: str
    budget: SymmetryBudget

    @property
    def sha256(self): return sha256(canonical(asdict(self)).encode()).hexdigest()

    def validate(self):
        if type(self.periodic) is not PeriodicStructure: raise ValueError('exact periodic source required')
        self.periodic.validate()
        expected=expand_cif(self.periodic.source_text.encode(), source_name=self.periodic.source_name,
                            provenance=self.periodic.provenance, budget=self.budget)
        if expected != self: raise ValueError('expanded record differs from source replay')

    def record(self):
        self.validate()
        return json.loads(canonical(asdict(self)))

    @classmethod
    def from_record(cls,record):
        if type(record) is not dict or set(record)!=set(cls.__dataclass_fields__): raise ValueError('unknown expansion record fields')
        p=PeriodicStructure.from_record(record['periodic'])
        budget=SymmetryBudget(**record['budget'])
        expected=expand_cif(p.source_text.encode(),source_name=p.source_name,provenance=p.provenance,budget=budget)
        if canonical(asdict(expected))!=canonical(record): raise ValueError('expansion transport differs from literal source replay')
        return expected


def _operation(xyz):
    from pymatgen.core.operations import SymmOp
    if type(xyz) is not str or not 1 <= len(xyz) <= 128 or not re.fullmatch(r'[xyzXYZ0-9,+\-./ ]+',xyz):
        raise ValueError('restricted explicit XYZ operation required')
    try:op=SymmOp.from_xyz_str(xyz)
    except (ValueError,IndexError,ZeroDivisionError,OverflowError) as error:raise ValueError('invalid explicit XYZ operation') from error
    rot=[]
    for row in op.rotation_matrix:
        rr=[]
        for v in row:
            n=round(float(v))
            if abs(v-n)>1e-12 or abs(n)>2: raise ValueError('integral bounded crystallographic rotation required')
            rr.append(n)
        rot.append(tuple(rr))
    R=tuple(rot);translations=[];source_rot=[]
    components=xyz.replace(' ','').lower().split(',')
    if len(components)!=3:raise ValueError('three XYZ operation components required')
    # Recover constants from their literal source rational, rather than rounding
    # a library float (which would turn a tiny nonzero shift into identity).
    for expression in components:
        terms=re.findall(r'[+-]?[^+-]+',expression);constant=Fraction(0);coeff=[0,0,0]
        if not terms or ''.join(terms)!=expression:raise ValueError('restricted linear XYZ terms required')
        for term in terms:
            if any(c in term for c in 'xyz'):
                match=re.fullmatch(r'([+-]?)([012]?)([xyz])',term)
                if not match:raise ValueError('bounded integral XYZ variable term required')
                sign=-1 if match[1]=='-' else 1
                coeff['xyz'.index(match[3])]+=sign*int(match[2] or '1')
            else:
                try:constant+=Fraction(term)
                except (ValueError,ZeroDivisionError) as error:raise ValueError('explicit rational translation required') from error
        if constant.denominator>48 or abs(constant)>1000:raise ValueError('translation denominator or magnitude exceeds finite domain')
        source_rot.append(tuple(coeff));translations.append(constant)
    t=tuple(translations)
    if tuple(source_rot)!=R or any(abs(float(a)-float(b))>1e-12 for a,b in zip(t,op.translation_vector)):
        raise ValueError('source rational operation and mature parser disagree')
    det=R[0][0]*(R[1][1]*R[2][2]-R[1][2]*R[2][1])-R[0][1]*(R[1][0]*R[2][2]-R[1][2]*R[2][0])+R[0][2]*(R[1][0]*R[2][1]-R[1][1]*R[2][0])
    if abs(det)!=1: raise ValueError('unimodular source rotation required')
    return R,t


def _key(R,t): return R,tuple(v%1 for v in t)


def nominal_fraction(token):
    """Exact bounded CIF nominal scalar, with original numeric/SU validation."""
    if type(token) is not str or len(token)>128:raise ValueError('nominal rational token budget')
    _cif_number(token)
    return Fraction(re.sub(r'\(\d+\)','',token))


def _group(operations,lattice,budget):
    if len(operations)>budget.max_operations or len(operations)**2>budget.max_group_products:
        raise ValueError('symmetry operation/group-product budget')
    parsed=tuple(_operation(v) for v in operations);keys={_key(*v) for v in parsed}
    if len(keys)!=len(parsed): raise ValueError('duplicate symmetry operations modulo lattice translation')
    identity=((1,0,0),(0,1,0),(0,0,1))
    if (identity,(Fraction(0),)*3) not in keys: raise ValueError('explicit symmetry identity missing')
    G=tuple(tuple(sum(a*b for a,b in zip(u,v)) for v in lattice) for u in lattice)
    residual=0.
    for R,t in parsed:
        for i in range(3):
            for j in range(3):
                q=sum(R[k][i]*G[k][l]*R[l][j] for k in range(3) for l in range(3))
                residual=max(residual,abs(q-G[i][j]))
                # Scale each metric entry by its own two axis lengths. An
                # absolute Angstrom^2 floor hides large errors on short axes;
                # a single largest-cell scale likewise hides anisotropy.
                scale=sqrt(G[i][i])*sqrt(G[j][j])
                if abs(q-G[i][j])/scale>1e-9:
                    raise ValueError('source operation does not preserve lattice metric')
    for R,t in parsed:
        for S,u in parsed:
            T=tuple(tuple(sum(R[i][k]*S[k][j] for k in range(3)) for j in range(3)) for i in range(3))
            v=tuple(sum((R[i][k]*u[k] for k in range(3)),Fraction(0))+t[i] for i in range(3))
            if _key(T,v) not in keys: raise ValueError('source symmetry table not closed modulo translations')
    return parsed,residual


def _default_composition(fields):
    """Only simple integral formula units justify the restricted coreCIF defaults."""
    from periodic_structure import ELEMENTS
    formula=fields.get('_chemical_formula_sum')
    z=fields.get('_cell_formula_units_z')
    if not isinstance(formula,str) or len(formula)>256 or not isinstance(z,str) or not re.fullmatch(r'[1-9][0-9]{0,4}',z):
        raise ValueError('simple elemental formula and positive integral Z required for omitted site fields')
    counts={}
    for item in formula.split():
        m=re.fullmatch(r'([A-Z][a-z]?)([1-9][0-9]{0,4})?',item)
        if not m or m[1] not in ELEMENTS or m[1] in counts:
            raise ValueError('simple unambiguous elemental formula required for omitted site fields')
        counts[m[1]]=int(m[2] or 1)*int(z)
    if not counts:raise ValueError('empty formula for omitted site fields')
    return counts


@lru_cache(maxsize=32)
def _hall_reference(hall):
    # spglib is already a dependency of the optional CIF reader (pymatgen).
    import spglib
    for index in range(1,531):
        group=spglib.get_spacegroup_type(index)
        if group.hall_symbol == hall:
            table=spglib.get_symmetry_from_database(index)
            keys={_key(tuple(tuple(map(int,row)) for row in r),
                       tuple(Fraction(float(v)).limit_denominator(48) for v in t))
                  for r,t in zip(table['rotations'],table['translations'])}
            return group,keys
    raise ValueError('unrecognized source Hall setting for omitted site fields')


def _verify_default_symmetry(fields, parsed):
    hall=fields.get('_symmetry_space_group_name_hall',fields.get('_space_group_name_hall'))
    if not isinstance(hall,str):raise ValueError('an explicit Hall setting is required for omitted site fields')
    group,reference=_hall_reference(hall)
    for k in ('_space_group_name_hall','_symmetry_space_group_name_hall'):
        if k in fields and fields[k]!=hall:raise ValueError('contradictory Hall settings')
    for k in ('_space_group_it_number','_symmetry_int_tables_number'):
        if k in fields and int(fields[k])!=group.number:raise ValueError('space-group number and Hall setting disagree')
    # H-M symbols may print screw axes as 21 or 2_1. Keep axis-token
    # boundaries: 'P 2 121 21' is NOT the three axes in 'P 21 21 21'.
    def hm(name):
        return tuple(re.sub(r'([2346])_(?=[1-5])',r'\1',w) for w in name.split())
    names={hm(alias) for name in (group.international_short,group.international_full,group.international)
           for alias in name.split('=')}
    for k in ('_space_group_name_h-m_alt','_symmetry_space_group_name_h-m'):
        if k in fields and hm(fields[k]) not in names:
            raise ValueError('space-group name and Hall setting disagree')
    if {_key(*op) for op in parsed}!=reference:
        raise ValueError('declared operation table does not match complete source Hall setting')


def expand_cif(data, *, source_name='', provenance=(), budget=SymmetryBudget()):
    if type(budget) is not SymmetryBudget: raise ValueError('exact SymmetryBudget required')
    raw,value=_raw(data,PeriodicBudget())
    text(source_name,'source name')
    if type(provenance) not in (tuple,list): raise ValueError('provenance sequence required')
    return _expand(raw,source_name,tuple(provenance),budget)


@lru_cache(maxsize=8)
def _expand(raw,source_name,provenance,budget):
    value=raw.decode('utf-8')
    if not value.isascii() or value.lstrip().startswith('#\\#CIF_2'): raise ValueError('ASCII CIF1 required')
    fields,loops,header=_cif_tokens(value,PeriodicBudget())
    if any('magn' in k or k.startswith(('_space_group_transform','_atom_sites_','_geom_bond','_atom_site_aniso')) for k in fields):
        raise ValueError('magnetic/transformed/anisotropic/bond CIF categories unsupported')
    names=('_space_group_it_number','_symmetry_int_tables_number','_space_group_name_h-m_alt',
           '_symmetry_space_group_name_h-m','_space_group_name_hall','_symmetry_space_group_name_hall')
    declarations={k:fields[k] for k in names if k in fields}
    if not declarations or any(type(v) is not str for v in declarations.values()): raise ValueError('explicit scalar spacegroup declaration required')
    numbers=[fields[k] for k in names[:2] if k in fields]
    if numbers and (len(set(numbers))!=1 or not re.fullmatch(r'\d+',numbers[0]) or not 1<=int(numbers[0])<=230):
        raise ValueError('inconsistent or invalid declared spacegroup number')
    opkeys=tuple(k for k in ('_space_group_symop_operation_xyz','_symmetry_equiv_pos_as_xyz') if k in fields)
    if len(opkeys)!=1 or type(fields[opkeys[0]]) is not list: raise ValueError('one explicit symmetry operation loop required')
    operations=tuple(fields[opkeys[0]])
    required=('_atom_site_label','_atom_site_type_symbol','_atom_site_fract_x','_atom_site_fract_y','_atom_site_fract_z','_atom_site_occupancy')
    type_key,occ_key=required[1],required[-1]
    missing={k for k in (type_key,occ_key) if k not in fields}
    expected=_default_composition(fields) if missing else None
    if type_key in missing and any(k.startswith('_atom_type_') for k in fields):
        raise ValueError('explicit atom-type table requires an explicit site type for this import')
    allowed=set(required)|{'_atom_site_u_iso_or_equiv','_atom_site_symmetry_multiplicity','_atom_site_wyckoff_symbol','_atom_site_attached_hydrogens','_atom_site_calc_flag'}
    if any(k.startswith('_atom_site_') and k not in allowed for k in fields): raise ValueError('unsupported atom-site semantics')
    site_columns=set(fields)&allowed
    if not set(required)-missing<=site_columns or not any(site_columns<={k.lower() for k in loop} for loop in loops):
        raise ValueError('required source atom fields must share a loop')
    n=len(fields[required[0]])
    if not 1<=n<=budget.max_images or any(type(fields.get(k)) is not list or len(fields[k])!=n for k in site_columns):
        raise ValueError('source-site column/image budget')
    if n*len(operations)>budget.max_images: raise ValueError('source-operation image budget')
    if len(set(fields['_atom_site_label']))!=n: raise ValueError('unique asymmetric source labels required')
    # A synthetic P1 is a validation aid only. The final scientific record keeps
    # original source bytes, spacegroup and full source fields; it is not P1.
    cellkeys=('_cell_length_a','_cell_length_b','_cell_length_c','_cell_angle_alpha','_cell_angle_beta','_cell_angle_gamma')
    p1=['data_validation','_space_group_IT_number 1']
    for k in cellkeys+('_cell_volume',):
        if k in fields:
            if type(fields[k]) is not str: raise ValueError('scalar cell value required')
            p1.append(k+' '+fields[k])
    p1+=['loop_',*required]
    source_sites=[]
    oxidation={}
    if '_atom_type_oxidation_number' in fields:
        if not any({'_atom_type_symbol','_atom_type_oxidation_number'}<=set(k.lower() for k in loop) for loop in loops):
            raise ValueError('oxidation columns must share one loop')
        names=fields.get('_atom_type_symbol');numbers=fields['_atom_type_oxidation_number']
        if type(names) is not list or type(numbers) is not list or len(names)!=len(numbers):raise ValueError('explicit matching oxidation columns required')
        for a,b in zip(names,numbers):
            if a in oxidation: raise ValueError('duplicate atom-type oxidation row')
            oxidation[a]=_cif_number(b)[0]
    from pymatgen.core import Element, Species
    for i in range(n):
        label=fields[required[0]][i]
        if type_key in missing:
            m=re.fullmatch(r'([A-Z][a-z]?)(?:[0-9]+)?',label)
            if not m or m[1] not in expected:raise ValueError('unambiguous formula element and optional numeric site label required')
            token=m[1]
        else:token=fields[type_key][i]
        if '_atom_site_u_iso_or_equiv' in fields:
            u,_=_cif_number(fields['_atom_site_u_iso_or_equiv'][i])
            if u<0:raise ValueError('negative isotropic displacement is not supported')

        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]{0,39}',label): raise ValueError('bounded source label required')
        try:
            if re.fullmatch(r'[A-Z][a-z]?',token):element=Element(token).symbol;type_oxidation=None
            elif re.fullmatch(r'[A-Z][a-z]?(?:\d+(?:\.\d+)?)?[+-]',token):
                specie=Species.from_str(token);element=specie.element.symbol;type_oxidation=specie.oxi_state
            else:raise ValueError('unsupported type_symbol grammar')
        except (ValueError,IndexError) as e: raise ValueError('explicit element/oxidation type_symbol required') from e
        if token in oxidation and type_oxidation is not None and oxidation[token]!=type_oxidation:raise ValueError('type_symbol and oxidation table disagree')
        if token not in oxidation and type_oxidation is not None:oxidation[token]=float(type_oxidation)
        if fields.get('_atom_site_attached_hydrogens',['0']*n)[i] not in ('0','0.','0.0'):
            raise ValueError('implicit attached hydrogens cannot be materialized')
        if fields.get('_atom_site_calc_flag',['d']*n)[i] not in ('d','c'):
            raise ValueError('dummy/unknown calculated-site flags cannot be materialized')
        values=tuple(fields[k][i] for k in required[2:-1])+('1' if occ_key in missing else fields[occ_key][i],)
        occupancy=nominal_fraction(values[-1])
        if missing and occupancy!=1:raise ValueError('partial occupancy cannot use default site field interpretation')
        if not 0<=occupancy<=1:raise ValueError('exact nominal occupancy outside [0,1]')
        p1.append(' '.join((label,element,*values)))
        source_sites.append({k:fields[k][i] for k in allowed if k in fields})
    base=parse_cif('\n'.join(p1)+'\n')
    parsed,metric=_group(operations,base.lattice,budget)
    if missing:_verify_default_symmetry(fields,parsed)
    sites=[];mapping=[];default_positions=set()
    for src,row in zip(base.sites,source_sites):
        unique={}
        tokens=tuple(row['_atom_site_fract_'+v] for v in 'xyz')
        if any(len(v)>128 for v in tokens):raise ValueError('fractional rational token budget')
        # Nominal source decimals/exponents become exact rationals. SU stays
        # separately in source_sites; no tolerance-based position repair occurs.
        f=tuple(nominal_fraction(v) for v in tokens)
        for oi,((R,t),xyz) in enumerate(zip(parsed,operations),1):
            rf=tuple(sum((R[j][k]*f[k] for k in range(3)),Fraction(0))+t[j] for j in range(3))
            shift=tuple(floor(v) for v in rf);exact=tuple(v-q for v,q in zip(rf,shift));wrapped=tuple(float(v) for v in exact)
            if any(not 0<=v<1 for v in wrapped) or any(floor(float(v))!=q for v,q in zip(rf,shift)):
                raise ValueError('fractional float cannot safely represent exact lattice boundary side')
            alias=ExpansionAlias(src.identity,oi,xyz,shift,tuple(float(v) for v in rf))
            # Deduplicate only the same source site's special-position aliases;
            # no near-position snapping and no merging different occupancies.
            unique.setdefault(exact,[wrapped,[]])[1].append(alias)
        mult=row.get('_atom_site_symmetry_multiplicity')
        if mult is not None and (not re.fullmatch(r'\d+',mult) or int(mult)!=len(unique)):
            raise ValueError('declared special-position multiplicity differs from nominal explicit expansion; no coordinate repair')
        if missing:
            if default_positions.intersection(unique):raise ValueError('coincident sites cannot use default site fields')
            default_positions.update(unique)
        for j,(f,aliases) in enumerate(unique.values(),1):
            identity=f'{src.identity}@{j}'
            sites.append(PeriodicSite(identity,src.element,f,base.lattice_geometry.world(f),src.occupancy,
                occupancy_su=src.occupancy_su,oxidation_number=oxidation.get(row.get(type_key,src.element))))
            mapping.append((identity,tuple(aliases)))
    details={'protocol':'explicit-cif-symmetry-v1','block':header,'fields':fields,'loops':loops,
        'declarations':declarations,'operations':operations,'source_sites':source_sites,
        'site_aliases':[(k,[asdict(a) for a in v]) for k,v in mapping],
        'group_checks':{'products':len(parsed)**2,'identity':True,'closure':True,'metric_max_residual':metric},
        'symmetry_authority':'source declaration retained; explicit operation table checked, no spacegroup inference or named-group equivalence claim',
        'uncertainties':'source scalar SU retained in source_sites; transformed covariance/cartesian SU not inferred',
        'occupancy':'site occupancy retained; no disorder realization or bond inference'}
    if missing:
        from collections import Counter
        if Counter(site.element for site in sites)!=expected:
            raise ValueError('expanded cell composition disagrees with declared formula times Z')
        # source_sites/fields remain literal; distinguish resolved defaults from supplied measurements.
        details['corecif_site_defaults']={k:('element from simple label component 0' if k==type_key else 'dictionary nominal default 1; not measured')
                                          for k in sorted(missing)}
    periodic=_make(base.lattice,sites,'cif1-expanded',raw,source_name=source_name,provenance=provenance,
        symmetry='original source symmetry '+canonical(declarations),cell_su=base.cell_su,details=details)
    return ExpandedPeriodic(periodic,operations,tuple(mapping),canonical(source_sites),canonical(declarations),budget)
