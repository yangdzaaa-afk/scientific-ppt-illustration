# SPDX-License-Identifier: MIT
"""A request must not override an explicit coordinate-unit line in either finite format."""
from pathlib import Path
import hashlib, json, sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from structure_data import parse_mol_v2000, parse_xyz, read_single_sdf_v2000
from scientific_ppt import plan_request, run_request

def xyz(comment):
    return '2\n'+comment+'\nO 0 0 0\nH .95 0 0\n'

def mol(comment):
    return ('unit witness\n'+' '*20+'3D\n'+comment+'\n  2  1  0  0  0  0            999 V2000\n'
            +''.join(f'{x:10.4f}{0.:10.4f}{0.:10.4f} {e:<3} 0  0\n' for x,e in ((0.,'C'),(1.2,'O')))
            +'  1  2  2  0\nM  END\n')

def sidecar(text):
    return {'schema':'structure-bonds-v1','index_base':1,'source_sha256':hashlib.sha256(text.encode()).hexdigest(),
            'bonds':[{'a':1,'b':2,'order':1}]}

@pytest.mark.parametrize('fmt',['xyz','mol'])
@pytest.mark.parametrize('comment,supplied,ok',[
    ('Illustrative coordinates in angstrom; explicit bonds.','nm',False),
    ('Coordinates in Å.','bohr',False),('Coordinates units: nm','angstrom',False),
    ('Synthetic coordinates in bohr.','a0',True),('Coordinates in Å.','angstrom',True),
    ('Coordinates in nm.','nm',True),('Coordinates in nm.',None,False),
    ('not coordinates in nm','angstrom',True),('reference coordinates in nm; sample B only','angstrom',True),
    ('Coordinates in nm. Do not apply.','angstrom',True),
    ('Run 3. Height 100 nm; peer experiment in angstrom.','bohr',True)])
def test_whole_source_coordinate_statement_only(fmt,comment,supplied,ok):
    text=(xyz if fmt=='xyz' else mol)(comment)
    def read():
        return (parse_xyz(text,bonds=sidecar(text),length_unit=supplied) if fmt=='xyz'
                else parse_mol_v2000(text,length_unit=supplied))
    if ok:
        a=read();f={'nm':10,'angstrom':1,'bohr':.529177210903,'a0':.529177210903}[supplied]
        assert a.atoms[1].position[0]==pytest.approx(a.atoms[1].source_position[0]*f)
        assert a.source_unit==supplied and a.source_sha256==hashlib.sha256(text.encode()).hexdigest()
    else:
        with pytest.raises(ValueError,match='header units conflict' if supplied else 'explicitly'):read()

@pytest.mark.parametrize('fmt',['xyz','mol','sdf'])
def test_conflict_in_public_plan_never_publishes(tmp_path,fmt):
    text=(xyz if fmt=='xyz' else mol)('Coordinates in angstrom.')+('$$$$\n' if fmt=='sdf' else '')
    src=tmp_path/('coordinates.'+fmt);src.write_text(text);paths=[src]
    if fmt=='xyz':
        path=tmp_path/'bonds.json';path.write_text(json.dumps(sidecar(text)));paths.append(path)
    q='把附件中的'+fmt.upper()+'画成原生可编辑的球棍图，坐标单位为 nm。'
    plan=plan_request(q,sources=paths)
    assert plan['source_binding']['state']=='invalid_supplied_input' and 'units conflict' in str(plan['source_binding'])
    dst=tmp_path/'wrong.pptx'
    assert run_request(q,sources=paths,destination=dst)['status']!='succeeded' and not dst.exists()
    assert src.read_text()==text

def test_single_sdfile_still_may_use_header_alone(tmp_path):
    src=tmp_path/'a.sdf';src.write_text(mol('Illustrative coordinates in angstrom; explicit bonds.')+'$$$$\n')
    data,receipt=read_single_sdf_v2000(src,length_unit=None)
    assert data.source_unit=='angstrom' and receipt['unit_evidence']=='explicit CTAB comment'
