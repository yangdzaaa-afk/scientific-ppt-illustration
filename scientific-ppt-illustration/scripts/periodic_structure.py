# SPDX-License-Identifier: MIT
"""Explicit periodic scientific input; display and finite selection are adapters.

POSCAR is positions-only. CIF1 uses optional installed pymatgen lexical parsing,
then a strict P1 semantic subset. No symmetry, bonding or occupancy is inferred.
"""
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
from math import cos, floor, isclose, isfinite, radians, sin, sqrt
from pathlib import Path
import re
import warnings

from crystal_geometry import Lattice, BasisSite, Supercell
from structure_data import parse_xyz

ELEMENTS=frozenset('H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og'.split())


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)


def number(value,label,bound=1e8):
    if type(value) not in (int,float) or not isfinite(value) or abs(value)>bound:raise ValueError(label+' must be finite bounded numeric, not bool')
    return float(value)


def vector(value,label):
    if type(value) not in (tuple,list) or len(value)!=3:raise ValueError(label+' must have three components')
    return tuple(number(v,label) for v in value)


def text(value,label,limit=2048):
    if type(value) is not str or len(value)>limit or '\x00' in value:raise ValueError(label+' must be bounded text')
    return value


@dataclass(frozen=True)
class PeriodicBudget:
    max_bytes:int=2000000
    max_sites:int=20000
    max_tokens:int=200000
    max_loops:int=64
    max_fields:int=1024

    def __post_init__(self):
        caps={'max_bytes':64000000,'max_sites':100000,'max_tokens':1000000,'max_loops':256,'max_fields':4096}
        for key,cap in caps.items():
            if type(getattr(self,key)) is not int or not 1<=getattr(self,key)<=cap:raise ValueError(key+' must be a positive bounded integer')


@dataclass(frozen=True)
class PeriodicSite:
    identity:str
    element:str
    fractional:tuple
    cartesian:tuple
    occupancy:float
    fractional_su:tuple=(None,None,None)
    occupancy_su:float|None=None
    selective:tuple|None=None  # True = allowed motion in DIRECT axes
    oxidation_number:float|None=None  # NOT formal charge


@dataclass(frozen=True)
class PeriodicStructure:
    lattice:tuple
    sites:tuple
    source_format:str
    source_text:str
    source_sha256:str
    source_name:str=''
    provenance:tuple=()
    origin:tuple=(0.,0.,0.)
    pbc:tuple=(True,True,True)
    unit:str='angstrom'
    symmetry:str=''
    cell_su:tuple=(None,None,None,None,None,None)
    source_details:str='{}'
    integrity_sha256:str=''

    @property
    def lattice_geometry(self):return Lattice(*self.lattice,self.unit,self.origin)
    @property
    def volume(self):return abs(self.lattice_geometry.signed_volume)
    @property
    def sha256(self):return sha256(canonical(self.record()).encode()).hexdigest()

    def validate(self,budget=PeriodicBudget()):
        if type(budget) is not PeriodicBudget:raise ValueError('exact PeriodicBudget required')
        if type(self.lattice) is not tuple or len(self.lattice)!=3 or any(type(v) is not tuple for v in self.lattice):raise ValueError('immutable lattice required')
        lattice=self.lattice_geometry
        if type(self.origin) is not tuple or type(self.pbc) is not tuple:raise ValueError('immutable origin and PBC required')
        if self.unit!='angstrom' or self.pbc!=(True,True,True) or any(type(v) is not bool for v in self.pbc):raise ValueError('explicit fully periodic Angstrom protocol required')
        vector(self.origin,'origin')
        raw=text(self.source_text,'source text',budget.max_bytes).encode('utf-8')
        if len(raw)>budget.max_bytes or sha256(raw).hexdigest()!=self.source_sha256:raise ValueError('source byte SHA or byte budget differs')
        if self.source_format not in ('poscar','cif1-p1','cif1-expanded'):raise ValueError('unknown periodic source format')
        text(self.source_name,'source name');text(self.symmetry,'symmetry')
        if type(self.provenance) is not tuple or len(self.provenance)>64:raise ValueError('bounded immutable provenance required')
        for p in self.provenance:text(p,'provenance',4096)
        if type(self.sites) is not tuple or not 1<=len(self.sites)<=budget.max_sites:raise ValueError('site budget or immutable site tuple')
        seen=set()
        for s in self.sites:
            if type(s) is not PeriodicSite or type(s.identity) is not str or not 1<=len(s.identity)<=64 or s.identity in seen:raise ValueError('unique bounded explicit site identity required')
            seen.add(s.identity)
            if type(s.element) is not str or s.element not in ELEMENTS:raise ValueError('unknown explicit element')
            if type(s.fractional) is not tuple or type(s.cartesian) is not tuple:raise ValueError('immutable site coordinates required')
            vector(s.fractional,'fractional');vector(s.cartesian,'cartesian')
            if any(not isclose(a,b,rel_tol=1e-11,abs_tol=1e-9) for a,b in zip(lattice.world(s.fractional),s.cartesian)):raise ValueError('fractional/cartesian/lattice mismatch')
            occ=number(s.occupancy,'occupancy',1)
            if occ<0:raise ValueError('occupancy outside [0,1]')
            if type(s.fractional_su) is not tuple or len(s.fractional_su)!=3:raise ValueError('fractional SU triple required')
            for v in (*s.fractional_su,s.occupancy_su):
                if v is not None and number(v,'standard uncertainty')<0:raise ValueError('negative standard uncertainty')
            if s.selective is not None and (type(s.selective) is not tuple or len(s.selective)!=3 or any(type(v) is not bool for v in s.selective)):raise ValueError('selective flags must be direct-axis bool triple')
            if s.oxidation_number is not None:number(s.oxidation_number,'oxidation number',15)
        if type(self.cell_su) is not tuple or len(self.cell_su)!=6:raise ValueError('cell SU tuple required')
        for v in self.cell_su:
            if v is not None and number(v,'cell standard uncertainty')<0:raise ValueError('negative cell SU')
        if type(self.source_details) is not str or len(self.source_details.encode())>budget.max_bytes:raise ValueError('source metadata byte budget')
        if canonical(json.loads(self.source_details))!=self.source_details:raise ValueError('canonical source details required')
        fields=asdict(self);fields.pop('integrity_sha256')
        if sha256(canonical(fields).encode()).hexdigest()!=self.integrity_sha256:raise ValueError('periodic structure differs from frozen source-derived integrity')
        return None

    def record(self):
        self.validate();return json.loads(canonical(asdict(self)))

    @classmethod
    def from_record(cls,record):
        if type(record) is not dict or set(record)!=set(cls.__dataclass_fields__):raise ValueError('unknown or missing periodic record fields')
        if type(record['sites']) is not list or not 1<=len(record['sites'])<=100000:raise ValueError('site record budget')
        def freeze(v):return tuple(freeze(x) for x in v) if type(v) is list else v
        sites=[]
        for r in record['sites']:
            if type(r) is not dict or set(r)!=set(PeriodicSite.__dataclass_fields__):raise ValueError('unknown periodic site fields')
            sites.append(PeriodicSite(**{k:freeze(v) for k,v in r.items()}))
        result=cls(**{k:freeze(v) for k,v in record.items() if k!='sites'},sites=tuple(sites));result.validate();return result


def _make(lattice,sites,kind,raw,*,source_name='',provenance=(),symmetry='',cell_su=(None,)*6,details=None,budget=PeriodicBudget()):
    if type(provenance) not in (list,tuple):raise ValueError('provenance sequence required')
    p=PeriodicStructure(tuple(tuple(v) for v in lattice),tuple(sites),kind,raw.decode('utf-8'),sha256(raw).hexdigest(),
        source_name,tuple(provenance),symmetry=symmetry,cell_su=tuple(cell_su),source_details=canonical(details or {}))
    fields=asdict(p);fields.pop('integrity_sha256');p=replace(p,integrity_sha256=sha256(canonical(fields).encode()).hexdigest());p.validate(budget);return p


def _raw(data,budget):
    if type(budget) is not PeriodicBudget:raise ValueError('exact PeriodicBudget required')
    if type(data) is str:raw=data.encode('utf-8')
    elif type(data) is bytes:raw=data
    else:raise ValueError('UTF-8 source text or bytes required')
    if len(raw)>budget.max_bytes:raise ValueError('source byte budget exceeded')
    try:value=raw.decode('utf-8')
    except UnicodeDecodeError as error:raise ValueError('UTF-8 periodic source required') from error
    if '\x00' in value:raise ValueError('NUL in source')
    return raw,value


def _float(token):
    if type(token) is not str or not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eEdD][+-]?\d+)?',token):raise ValueError('invalid numeric source token')
    value=number(float(token.replace('D','E').replace('d','e')),'source numeric')
    if value==0 and any(c in '123456789' for c in re.split('[eEdD]',token)[0]):raise ValueError('source numeric underflow')
    return value


def parse_poscar(data,*,species=None,source_name='',provenance=(),budget=PeriodicBudget()):
    """VASP positions-only POSCAR/CONTCAR; reject trailing dynamic state."""
    raw,value=_raw(data,budget);lines=value.splitlines()
    if len(lines)<8:raise ValueError('truncated POSCAR')
    if any(len(line)>8192 for line in lines):raise ValueError('POSCAR line budget')
    scales=tuple(_float(v) for v in lines[1].split())
    if len(scales) not in (1,3):raise ValueError('POSCAR needs one or three scaling values')
    vectors=tuple(tuple(_float(v) for v in line.split()) for line in lines[2:5])
    if any(len(v)!=3 for v in vectors):raise ValueError('POSCAR lattice dimensions')
    raw_lattice=Lattice(*vectors,'angstrom')
    if len(scales)==1:
        s=scales[0]
        if s==0:raise ValueError('zero POSCAR scale')
        factor=(abs(s)/abs(raw_lattice.signed_volume))**(1/3) if s<0 else s
        factors=(factor,)*3
    else:
        if min(scales)<=0:raise ValueError('three Cartesian scaling factors must be positive')
        factors=scales
    lattice=tuple(tuple(x*f for x,f in zip(v,factors)) for v in vectors);cell=Lattice(*lattice,'angstrom')
    idx=5;tokens=lines[idx].split();external=species
    if all(re.fullmatch(r'\d+',t) for t in tokens) and tokens:
        if type(species) not in (tuple,list):raise ValueError('legacy POSCAR needs caller explicit species; no POTCAR inference')
        elements=tuple(species)
    else:
        elements=tuple(tokens);idx+=1
        if species is not None and tuple(species)!=elements:raise ValueError('caller species differ from declared POSCAR species')
    if not elements or any(e not in ELEMENTS for e in elements):raise ValueError('POSCAR species must be real explicit element symbols')
    if idx>=len(lines):raise ValueError('missing POSCAR counts')
    counts=lines[idx].split();idx+=1
    if len(counts)!=len(elements) or any(not re.fullmatch(r'\d+',v) for v in counts):raise ValueError('species/count mismatch')
    counts=tuple(int(v) for v in counts)
    if min(counts)<1 or sum(counts)>budget.max_sites:raise ValueError('POSCAR site/count budget')
    if idx>=len(lines):raise ValueError('missing POSCAR mode')
    selective=lines[idx].strip().lower() in ('selective dynamics','selective','s')
    if selective:idx+=1
    if idx>=len(lines):raise ValueError('missing POSCAR coordinate mode')
    mode=lines[idx].strip().lower();idx+=1
    if mode in ('direct','d'):mode='direct'
    elif mode in ('cartesian','c','kartesian','k'):mode='cartesian'
    else:raise ValueError('unknown POSCAR coordinate mode; refusing VASP implicit Direct fallback')
    if len(lines)<idx+sum(counts):raise ValueError('truncated POSCAR positions')
    sites=[];original=[]
    for element,count in zip(elements,counts):
        for _ in range(count):
            row=lines[idx].split();idx+=1;n=6 if selective else 3
            if len(row)==n+1 and row[-1]==element:row=row[:-1]
            if len(row)!=n:raise ValueError('unknown POSCAR atom fields')
            xyz=tuple(_float(t) for t in row[:3]);flags=None
            if selective:
                if any(t.upper() not in ('T','F') for t in row[3:]):raise ValueError('invalid selective flags')
                flags=tuple(t.upper()=='T' for t in row[3:])
            if mode=='direct':fractional=xyz;cart=cell.world(xyz)
            else:cart=tuple(v*f for v,f in zip(xyz,factors));fractional=cell.fractional(cart)
            identity=element+str(len(sites)+1)
            sites.append(PeriodicSite(identity,element,fractional,cart,1.,selective=flags));original.append(xyz)
    if any(line.strip() for line in lines[idx:]):raise ValueError('POSCAR velocities/lattice state/predictor-corrector/multiframe trailing data unsupported')
    return _make(lattice,sites,'poscar',raw,source_name=source_name,provenance=provenance,
        symmetry='not determined; explicit full-cell sites',budget=budget,details={'comment':lines[0],'scale_input':scales,
        'effective_cartesian_scale':factors,'raw_lattice':vectors,'species':elements,'counts':counts,'coordinate_mode':mode,
        'source_positions':original,'selective_enabled':selective,'selective_axes':'direct lattice axes even for Cartesian input',
        'species_authority':'declared names or caller binding, not verified against POTCAR','external_species':external})


def _cif_number(token):
    if type(token) is not str:raise ValueError('CIF scalar numeric token required')
    match=re.fullmatch(r'([+-]?(?:\d+(?:\.\d*)?|\.\d+))(?:\((\d+)\))?([eE][+-]?\d+)?',token)
    if not match:raise ValueError('unknown/missing/invalid CIF numeric token')
    mantissa,su,exponent=match.groups();exp=int(exponent[1:]) if exponent else 0
    try:
        value=number(float(mantissa)*(10.**exp),'CIF numeric')
        if value==0 and any(c in '123456789' for c in mantissa):raise ValueError('CIF numeric underflow')
        places=len(mantissa.partition('.')[2]);uncertainty=number(int(su)*10.**(exp-places),'CIF SU') if su else None
        if su and int(su)>0 and uncertainty==0:raise ValueError('CIF SU underflow')
    except (OverflowError,ValueError) as error:raise ValueError('CIF numeric exponent or value exceeds finite domain') from error
    return value,uncertainty


def _cif_tokens(value,budget):
    """Use mature Pymatgen tokenizer; validate bounded subset before parsing.

    This guard prevents duplicate field overwrite and malformed loop truncation
    in tolerant library parsing. No independent STAR lexer is implemented.
    """
    try:from pymatgen.io.cif import CifBlock,CifFile
    except ImportError as error:raise ImportError('CIF import requires optional installed pymatgen; parse in its verified environment and transport PeriodicStructure.record()') from error
    tokens=list(CifBlock._process_string(value))
    if len(tokens)>budget.max_tokens:raise ValueError('CIF token budget')
    if not tokens or not tokens[0][0].lower().startswith('data_'):raise ValueError('one CIF data block required')
    i=1;keys=set();loops=0
    def reserved(t):return bool(t[0]) and (t[0].startswith('_') or t[0].lower().startswith(('data_','loop_','save_','global_','stop_')))
    while i<len(tokens):
        tok=tokens[i][0].lower()
        if tok.startswith('_'):
            if tok in keys:raise ValueError('duplicate CIF tag')
            keys.add(tok);i+=1
            if i>=len(tokens) or reserved(tokens[i]):raise ValueError('missing CIF scalar value')
            i+=1
        elif tok=='loop_':
            loops+=1;i+=1;columns=[]
            while i<len(tokens) and tokens[i][0].startswith('_'):
                key=tokens[i][0].lower()
                if key in keys:raise ValueError('duplicate CIF loop tag')
                keys.add(key);columns.append(key);i+=1
            start=i
            while i<len(tokens) and not reserved(tokens[i]):i+=1
            if not columns or i==start or (i-start)%len(columns):raise ValueError('incomplete CIF loop rows')
        else:raise ValueError('multiple blocks/save frames/unsupported CIF control')
        if loops>budget.max_loops or len(keys)>budget.max_fields:raise ValueError('CIF field/loop budget')
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always');parsed=CifFile.from_str(value)
    if caught or len(parsed.data)!=1:raise ValueError('CIF parser warning or multiple blocks rejected')
    block=next(iter(parsed.data.values()));data={k.lower():v for k,v in block.data.items()}
    if set(data)!=keys:raise ValueError('CIF token/parser field mismatch')
    return data,block.loops,block.header


def parse_cif(data,*,source_name='',provenance=(),budget=PeriodicBudget()):
    """One CIF1 block, P1 identity symmetry, explicit type/occupancy/frac sites."""
    raw,value=_raw(data,budget)
    if not value.isascii() or value.lstrip().startswith('#\\#CIF_2'):raise ValueError('restricted ASCII CIF1 required; CIF2 unsupported')
    fields,loops,header=_cif_tokens(value,budget)
    def scalar(key):
        v=fields.get(key)
        if type(v) is not str:raise ValueError('missing CIF scalar '+key)
        return v
    for key in ('_space_group_it_number','_symmetry_int_tables_number'):
        if key in fields and scalar(key)!='1':raise ValueError('non-P1 or noninteger CIF symmetry declaration; explicitly expand with provenance before import')
    declared=False
    for key in ('_space_group_name_h-m_alt','_symmetry_space_group_name_h-m','_space_group_name_hall','_symmetry_space_group_name_hall'):
        if key in fields:
            if scalar(key).replace(' ','').upper()!='P1':raise ValueError('non-P1 symmetry name unsupported')
            declared=True
    if any(key in fields for key in ('_space_group_it_number','_symmetry_int_tables_number')):declared=True
    if not declared:raise ValueError('explicit P1 symmetry declaration required')
    operation_keys=('_space_group_symop_operation_xyz','_symmetry_equiv_pos_as_xyz')
    for key in operation_keys:
        if key in fields:
            operations=fields[key] if type(fields[key]) is list else [fields[key]]
            if len(operations)!=1 or operations[0].replace(' ','').lower()!='x,y,z':raise ValueError('only explicit identity operation supported')
    allowed_site={'_atom_site_label','_atom_site_type_symbol','_atom_site_fract_x','_atom_site_fract_y','_atom_site_fract_z','_atom_site_occupancy'}
    if sum(allowed_site<=set(k.lower() for k in loop) for loop in loops)!=1:raise ValueError('all required atom-site fields must share one loop')
    if any(k.startswith('_atom_site_') and k not in allowed_site for k in fields):raise ValueError('unsupported atom_site field retained semantics cannot be discarded')
    if any(k.startswith(('_atom_site_aniso','_geom_bond','_atom_sites_')) for k in fields):raise ValueError('unsupported structural CIF category')
    if any('magn' in k or k.startswith(('_space_group_transform','_symmetry_equiv_pos_as_xyz_')) for k in fields):raise ValueError('unsupported magnetic/transformed symmetry')
    parameters=[];su=[]
    for key in ('_cell_length_a','_cell_length_b','_cell_length_c','_cell_angle_alpha','_cell_angle_beta','_cell_angle_gamma'):
        v,u=_cif_number(scalar(key));parameters.append(v);su.append(u)
    a,b,c,alpha,beta,gamma=parameters
    if min(a,b,c)<=0 or any(not 0<v<180 for v in (alpha,beta,gamma)):raise ValueError('CIF cell lengths/angles invalid')
    ca,cb,cg=cos(radians(alpha)),cos(radians(beta)),cos(radians(gamma));sg=sin(radians(gamma))
    if abs(sg)<1e-9:raise ValueError('singular CIF gamma')
    cx,cy=c*cb,c*(ca-cb*cg)/sg;cz2=c*c-cx*cx-cy*cy
    if cz2<=0:raise ValueError('invalid CIF metric')
    lattice=((a,0.,0.),(b*cg,b*sg,0.),(cx,cy,sqrt(cz2)));cell=Lattice(*lattice,'angstrom')
    if '_cell_volume' in fields:
        token=scalar('_cell_volume');declared_volume,declared_su=_cif_number(token)
        # Accept the stated nominal rounding precision; do not silently replace
        # a contradictory auxiliary volume with the metric-derived value.
        nominal=re.sub(r'\(\d+\)','',token);mantissa,_,exponent=nominal.lower().partition('e')
        quantum=10.**((int(exponent) if exponent else 0)-len(mantissa.partition('.')[2]))
        if declared_volume<=0 or abs(declared_volume-abs(cell.signed_volume))>max(quantum/2,declared_su or 0.,1e-8):
            raise ValueError('CIF declared cell volume contradicts nominal lattice metric')
    columns={k:fields.get(k) for k in allowed_site}
    if any(type(v) is not list for v in columns.values()):raise ValueError('explicit atom label/type/fractional/occupancy loop required')
    n=len(columns['_atom_site_label'])
    if not 1<=n<=budget.max_sites or any(len(v)!=n for v in columns.values()):raise ValueError('CIF site budget/column count mismatch')
    oxidation={}
    if '_atom_type_oxidation_number' in fields:
        oxidation_columns={'_atom_type_symbol','_atom_type_oxidation_number'}
        if sum(oxidation_columns<=set(k.lower() for k in loop) for loop in loops)!=1:
            raise ValueError('atom-type element/oxidation columns must share one loop')
        names=fields.get('_atom_type_symbol');values=fields['_atom_type_oxidation_number']
        if type(names) is not list or type(values) is not list or len(names)!=len(values):raise ValueError('atom oxidation table shape')
        for name,v in zip(names,values):
            if name not in ELEMENTS or name in oxidation:raise ValueError('explicit unique atom type element required')
            oxidation[name]=_cif_number(v)[0]
    sites=[]
    for i in range(n):
        label=columns['_atom_site_label'][i];element=columns['_atom_site_type_symbol'][i]
        if element not in ELEMENTS:raise ValueError('CIF type_symbol must explicitly name element; no label inference')
        frac=tuple(_cif_number(columns[k][i]) for k in ('_atom_site_fract_x','_atom_site_fract_y','_atom_site_fract_z'))
        occ,occ_su=_cif_number(columns['_atom_site_occupancy'][i]);f=tuple(v for v,u in frac)
        sites.append(PeriodicSite(label,element,f,cell.world(f),occ,tuple(u for v,u in frac),occ_su,oxidation_number=oxidation.get(element)))
    return _make(lattice,sites,'cif1-p1',raw,source_name=source_name,provenance=provenance,symmetry='P 1 explicit full-cell identity',
        cell_su=su,budget=budget,details={'block':header,'fields':fields,'loops':loops,'cell_parameters':parameters,
        'uncertainty_semantics':'individual CIF scalar standard uncertainties retained; covariance/cartesian propagation not computed',
        'basis_convention':'a along +x, b in xy with +y, c with +z; source fractional origin unchanged'})


def read_periodic(path,*,format,budget=PeriodicBudget(),**kwargs):
    if format not in ('poscar','cif'):raise ValueError('explicit poscar/cif format required')
    with Path(path).open('rb') as stream:raw=stream.read(budget.max_bytes+1)
    return (parse_poscar if format=='poscar' else parse_cif)(raw,source_name=str(path),budget=budget,**kwargs)


@dataclass(frozen=True)
class CrystalInput:
    periodic:PeriodicStructure
    lattice:object
    basis:tuple
    supercell:object
    source_image_shifts:tuple


def crystal_input(structure,colors,*,counts=(1,1,1),start=(0,0,0)):
    """Explicit half-open periodic representatives; preserve original outside f."""
    if type(structure) is not PeriodicStructure:raise ValueError('PeriodicStructure required')
    structure.validate()
    if type(colors) is not dict or set(colors)!={s.element for s in structure.sites}:raise ValueError('one explicit colour per source element required')
    basis=[];shifts=[];seen=set()
    for s in structure.sites:
        shift=tuple(floor(x) for x in s.fractional);f=tuple(x-k for x,k in zip(s.fractional,shift))
        if f in seen:raise ValueError('coincident periodic sites cannot enter CrystalGeometry; preserve disorder in PeriodicStructure')
        seen.add(f);label=f'{s.identity} occ={s.occupancy:g}'
        basis.append(BasisSite(label,s.element,f,colors[s.element]));shifts.append((s.identity,shift))
    return CrystalInput(structure,structure.lattice_geometry,tuple(basis),Supercell(counts,start),tuple(shifts))


@dataclass(frozen=True)
class FinitePeriodicSelection:
    periodic:PeriodicStructure
    structure:object
    source_mapping:tuple  # finite index, scientific site identity, integer cell
    bond_source:str


def finite_structure(structure,cells,*,bonds,bond_source,max_atoms=20000):
    """Finite explicit selection wrapper; occupancy/PBC never silently dropped.

    bonds is a finite explicit 1-based table over this ordered site/cell
    selection; bond_source identifies its scientific/caller origin. No rods.
    """
    if type(structure) is not PeriodicStructure:raise ValueError('PeriodicStructure required')
    structure.validate();text(bond_source,'explicit bond source')
    if not bond_source.strip() or type(cells) not in (tuple,list) or not cells:raise ValueError('explicit nonempty cells and bond source required')
    if len(cells)*len(structure.sites)>max_atoms:raise ValueError('finite selection atom budget')
    clean=[]
    for cell in cells:
        if type(cell) not in (list,tuple) or len(cell)!=3 or any(type(v) is not int or abs(v)>1000 for v in cell):raise ValueError('integer cell triple required')
        clean.append(tuple(cell))
    if len(set(clean))!=len(clean):raise ValueError('duplicate finite selection cell')
    rows=[];mapping=[]
    for cell in clean:
        for s in structure.sites:
            wrapped=tuple(v-floor(v) for v in s.fractional);f=tuple(v+k for v,k in zip(wrapped,cell));p=structure.lattice_geometry.world(f)
            rows.append(s.element+' '+' '.join(format(x,'.17g') for x in p));mapping.append((len(rows),s.identity,cell))
    xyz=f'{len(rows)}\nExplicit finite selection of periodic source {structure.source_sha256}\n'+'\n'.join(rows)+'\n'
    model=parse_xyz(xyz,bonds={'schema':'structure-bonds-v1','index_base':1,'bonds':bonds},length_unit='angstrom',
        provenance=('Periodic source SHA256 '+structure.source_sha256,'Use wrapper.periodic for occupancy/PBC/uncertainty/selective/symmetry; finite XYZ does not encode them.',bond_source))
    return FinitePeriodicSelection(structure,model,tuple(mapping),bond_source)
