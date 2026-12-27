# SPDX-License-Identifier: MIT
"""An explicit numerical camera must change the native projection, not just a plan field."""
from pathlib import Path
import sys, json
from hashlib import sha256
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from crystal_scene import options_from_request
from scientific_ppt import run_request
from test_crystal_indexed_view import source, centres, basis, A, F, Q
from pptx import Presentation
import numpy as np

@pytest.mark.parametrize('q,a,e',[
    ('azimuth -61 degrees, elevation 18 degrees.',-61,18),
    ('方位角（azimuth）−61°，俯仰角（elevation）+18°',-61,18),
    ('AZIMUTH +43°, elevation −24.5°',43,-24.5),
    ('azimuth .5 degrees and elevation 0°',.5,0),
    ('方位 62，仰角 0',62,0),('只设仰角为 18°，方位角保持默认。',35,18),
    ('Set elevation to 18 degrees only and leave azimuth at its default.',35,18)])
def test_explicit_signed_angle_choices(q,a,e):
    assert options_from_request(q)=={'camera':{'azimuth':a,'elevation':e}}

@pytest.mark.parametrize('q',['保持原有默认相机','保持默认角度，不明确指定方位角或仰角。',
                             'keep the default without specifying azimuth or elevation.'])
def test_no_override_for_ordinary_default(q):
    assert options_from_request(q)=={}

@pytest.mark.parametrize('q',['azimuth 999 degrees','elevation 95°','不要把方位角设成43度',
        '方位角大概40到60度','azimuth 20 or 25 degrees','azimuth 20°, 25°','azimuth 20 to 25',
        'azimuth 30；azimuth 40','elevation -20 radians','azimuth 5 nm','elevation 1e-2',
        '方位角（elevation）20','方位角40°，从 [001] 晶向看向原点','azimuth 40°?','no azimuth 20 degrees','azimuth 40°, roll 5 degrees',
        '方位角 30°，仰角 20°，方位从 +X 向 +Y'])
def test_unbound_or_conflicting_camera_does_not_fall_back(q):
    with pytest.raises(ValueError):options_from_request(q)

@pytest.mark.parametrize('a,e',[(43,27),(129,-24)])
def test_public_native_projection_matches_requested_degrees(tmp_path,a,e):
    p=source(tmp_path/'POSCAR');h=sha256(p.read_bytes()).hexdigest();out=tmp_path/'result'
    st=run_request(Q+f'azimuth {a} degrees, elevation {e} degrees.',sources=[p],destination=out)
    assert st['status']=='succeeded' and sha256(p.read_bytes()).hexdigest()==h
    src=json.loads((out/'scene.record.json').read_bytes())['source_scene']['objects'][0]['geometry']
    c=src['camera']; assert [c['azimuth'],c['elevation']]==[a,e] and src['structure']['source_sha256']==h
    az,el=np.radians([a,e]);v=[np.sin(az)*np.cos(el),np.sin(el),np.cos(az)*np.cos(el)]
    xy=centres(Presentation(out/'scenes.pptx').slides[0].shapes[0]);exp=F@A@basis(np.array(v)).T
    ids=['Cu1','Ag2','O3'];assert list(xy)==[ids[k] for k in np.argsort(exp[:,2])]
    for name,row in zip(ids,exp):assert np.max(abs(xy[name]-np.array(c['origin'])-c['scale']*row[:2]))<.0003
