# SPDX-License-Identifier: MIT
"""Native faces of supplied open level sets must not lose a sign or reverse overlap."""
from hashlib import sha256
from math import cos, radians, sin
from pathlib import Path
import json
import sys
from zipfile import ZipFile

import numpy as np
from pptx import Presentation
import pytest
shapely = pytest.importorskip("shapely")

K = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(K / 'scripts'))
from scientific_ppt import run_request
from spatial_geometry import Camera, Mesh, MeshLayer
from mesh_visibility import prepare_opaque_scene

N = np.array([5, 4, 3])
A = np.array([[.62, .07, 0], [0, .78, .03], [0, .14, 1.32]])
O = np.array([-1.43, .18, -2.29])
LINEAR = [0, .11, .22, .33]
FOLDED = [0, .41, -.17, .29]


def source(path, offsets):
    # A skew, unequal-size cell; data are *not* asserted to be a real orbital calculation.
    const = -2.3 if offsets == LINEAR else -2.301
    head = ['Synthetic affine/piecewise-affine control', 'X outer, Y middle, Z inner', '-1 -1.43 0.18 -2.29',
            *(f'{-s} ' + ' '.join(map(str, v)) for s, v in zip(N, A)), '6 6 0 0 0', '1 23']
    samples = [f'{i+offsets[j]+.13*k+const:.12g}' for i in range(N[0]) for j in range(N[1]) for k in range(N[2])]
    path.write_text('\n'.join([*head, ' '.join(samples)])+'\n', encoding='ascii')


def actual_triangle(shape):
    path, = shape._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')
    assert [c.tag.split('}')[-1] for c in path] == ['moveTo', 'lnTo', 'lnTo', 'close']
    xy = np.array([(int(p.get('x')), int(p.get('y'))) for p in path.xpath('./*/a:pt')])
    wh = [int(path.get(k)) for k in ('w', 'h')]
    return (np.array([shape.left, shape.top]) + xy*[shape.width, shape.height]/wh)/10160.


def oracle(folder, offsets, level, *, path=None, geometry=True):
    """Solve each camera ray against the supplied field; decode actual DrawingML in saved paint order."""
    src = json.loads((folder/'scene.record.json').read_bytes())['source_scene']
    obj = src['objects'][0]; geom = obj['geometry']; c = geom['camera']
    az, el = [radians(c[k]) for k in ('azimuth', 'elevation')]
    rot = np.array([[cos(az), 0, -sin(az)], [sin(az)*sin(el), -cos(el), cos(az)*sin(el)],
                    [sin(az)*cos(el), sin(el), cos(az)*cos(el)]])
    size = [src['page'][k] for k in ('width', 'height')]
    xx, yy = np.meshgrid(np.arange(1.37, size[0], 4.7), np.arange(2.53, size[1], 4.7))
    pts = np.stack([xx.ravel(), yy.ravel()], axis=1)
    inv = np.linalg.inv(A)
    i0 = (((pts-c['origin'])/c['scale'])@rot[:2] - O)@inv
    di = rot[2]@inv
    hits = []; labels = []; valid = np.ones(len(pts), dtype=bool)
    intervals = [(0,3)] if offsets == LINEAR else [(0,1),(1,2),(2,3)]
    const = -2.3 if offsets == LINEAR else -2.301
    for j, end in intervals:
        grad = np.array([1, (offsets[end]-offsets[j])/(end-j), .13])
        for sign in (1,-1):
            t = (sign*level - const - offsets[j] + j*grad[1] - i0@grad)/(di@grad)
            ijk = i0+t[:,None]*di
            clearance = np.min(np.minimum(ijk-[0,j,0], [4,end,2]-ijk), axis=1)
            valid &= np.abs(clearance) > .004  # exclude rays at the sampling-box edge/fold, not wrong signs
            hits.append(np.where(clearance>0, t, -np.inf)); labels.append(sign)
    depth = np.array(hits); seen = np.isfinite(depth)
    expected = np.where(seen.any(axis=0), np.array(labels)[depth.argmax(axis=0)], 0)
    shapes = Presentation(path or folder/'scenes.pptx').slides[0].shapes
    assert len(shapes) == 1 and not shapes._spTree.xpath('.//p:pic|.//p:oleObj|.//a:gradFill|.//a:sp3d')
    group = shapes[0]
    # Emitted group transform is translation identity, so child positions alone suffice.
    xf = group._element.grpSpPr.xfrm
    assert (xf.off.x,xf.off.y,xf.ext.cx,xf.ext.cy)==(xf.chOff.x,xf.chOff.y,xf.chExt.cx,xf.chExt.cy)
    projected = {}; faces = {}; shades = {}
    light = np.array([-1,1,2])/np.sqrt(6)
    for layer in geom['layers']:
        sign = 1 if layer['name'] == 'positive' else -1
        xyz = np.array(layer['vertices']); idx = (xyz-O)@inv
        f = idx[:,0] + np.interp(idx[:,1],np.arange(4),offsets) + .13*idx[:,2]+const
        assert np.max(abs(f-sign*level)) < 1e-9
        projected[sign] = (xyz@rot[:2].T)*c['scale']+c['origin']
        faces[sign] = np.array(layer['faces'])
        tri=xyz[faces[sign]]; ni=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        j=np.clip(np.floor(np.mean(idx[faces[sign]],axis=1)[:,1]).astype(int),0,2)
        grads=np.stack([np.ones(len(j)),np.diff(offsets)[j],.13*np.ones(len(j))],axis=1)@inv.T
        assert np.max(sign*np.sum(ni*grads,axis=1))<0
        rgb=np.array([int(layer['fill'][k:k+2],16) for k in (0,2,4)])
        intens=.35+.65*np.maximum(0,(ni/np.linalg.norm(ni,axis=1)[:,None])@light)
        shades[sign]=np.rint(intens[:,None]*rgb).astype(int)
    actual = np.zeros(len(pts),int); ids=set()
    for shape in group.shapes:
        _, name, number = shape.name.split(' / ')
        sign=1 if name=='positive' else -1; index=int(number.split()[-1])
        assert (sign,index) not in ids;ids.add((sign,index))
        xy = actual_triangle(shape)
        if geometry:
            ref=projected[sign][faces[sign][index]]
            assert max(min(np.linalg.norm(v-p) for p in xy) for v in ref)<.003
            assert str(shape.fill.fore_color.rgb)==''.join(f'{v:02X}' for v in shades[sign][index])
        actual[shapely.contains_xy(shapely.Polygon(xy),pts[:,0],pts[:,1])]=sign
    return {'sheets':{s:sum(k[0]==s for k in ids) for s in (1,-1)},'tested':int(valid.sum()),
            'positive':int(np.sum((expected==1)&valid)), 'negative':int(np.sum((expected==-1)&valid)),
            'overlap':int(np.sum((seen.sum(axis=0)>=2)&valid)),'wrong':int(np.sum((actual!=expected)&valid))}


@pytest.mark.parametrize('offsets,level,az,el', [(LINEAR,.63,35,25), (LINEAR,.093,35,25), (FOLDED,.093,-35,13)])
def test_signed_sheets_in_saved_xml(tmp_path,offsets,level,az,el):
    cube=tmp_path/'field.cube'; source(cube,offsets);h=sha256(cube.read_bytes()).hexdigest()
    q=f'将 Gaussian Cube 的正负等值面生成原生可编辑 PPT，阈值 ±{level}，坐标单位 Å，标量单位 fixture，方位角 {az}，仰角 {el}'
    out=tmp_path/'result'
    result=run_request(q,sources=[cube],destination=out)
    assert result['status']=='succeeded'
    meta=result['artifacts']['result_1']['metadata']['report']
    assert meta['source_sha256']==h==sha256(cube.read_bytes()).hexdigest() and meta['dataset_ids']==[23]
    assert all(m['boundary_status']=='truncated_at_volume_boundary' for m in meta['surfaces'])
    scores=oracle(out,offsets,level)
    assert scores['sheets']=={s:m['faces'] for s,m in zip((1,-1),meta['surfaces'])}
    assert min(scores['positive'], scores['negative'], scores['overlap'])>100 and scores['wrong']==0
    if offsets==FOLDED:
        saved=out/'scenes.pptx'; target=tmp_path/'edit.pptx'
        op={'slide':1,'within_semantic_id':'cube-surface','name':'cube-surface / positive / face 0','fill_rgb':'7C4431'}
        assert run_request('只修改已有 PPT 的填充颜色',sources=[saved],destination=target,operations=[op])['status']=='succeeded'
        before,after=[Presentation(p).slides[0].shapes[0] for p in (saved,target)]
        assert [a.name for a,b in zip(before.shapes,after.shapes,strict=True) if a._element.xml!=b._element.xml]==[op['name']]
        assert oracle(out,offsets,level,path=target,geometry=False)==scores


def strip(name,a,b):
    # Narrow tilted quads around three sides of a triangle. Each end sits
    # above the next start, but no two faces intersect in world space.
    a,b=map(np.array,(a,b));u=(b-a)/np.linalg.norm(b-a);v=np.array([-u[1],u[0]])*.15
    pts=[(*map(float,p),float(z)) for p,z in [(a-v,-1),(b-v,1),(b+v,1),(a+v,-1)]]
    return MeshLayer(name,Mesh(pts,[(0,1,2,3)]))


@pytest.mark.parametrize('case,reason',[('cycle','Cyclic'),('crossing','splitting'),('coincident','coplanar'),
                                         ('precision','viewport|feature|quantiz|precision')])
def test_unsupported_order_or_precision_refused(case,reason):
    cam=Camera(azimuth=0,elevation=0,scale=40)
    if case=='cycle':
        p=[(0.,0.),(4.,0.),(2.,4.)]
        layers=[strip(f'side{i}',p[i],p[(i+1)%3]) for i in range(3)]
    else:
        xy=[(-1,-1),(1,-1),(0,1)]
        layers=[MeshLayer(str(i),Mesh(tuple((x,y,z(x)) for x,y in xy),[(0,1,2)]))
                for i,z in enumerate((lambda x:x, lambda x:-x if case=='crossing' else x))]
        if case=='precision':layers=layers[:1];cam=Camera(azimuth=0,elevation=0,scale=.0005)
    with pytest.raises(ValueError,match=reason):
        prepare_opaque_scene(layers,cam,edge_mode='none',cull_backfaces=False,whole_faces=True)


def test_open_budget_does_not_return_partial_pptx(tmp_path):
    path=tmp_path/'budget.cube'
    # 9 x 9 x 6 samples, two cuts each spanning 8 x 5 cells (>512 combined triangles).
    text=['Synthetic signed field', 'x-outer/y-middle/z-inner', '0 0 0 0',
          '9 1 0 0','9 0 1 0','6 0 0 1',
          ' '.join(str(i-4) for i in range(9) for j in range(9) for k in range(6))]
    path.write_text('\n'.join(text)+'\n',encoding='ascii');digest=sha256(path.read_bytes()).digest()
    out=tmp_path/'refused.pptx'
    r=run_request('生成原生可编辑 Cube 正负等值面，阈值 ±0.7',sources=[path],destination=out)
    assert r['status']=='failed' and '512-input-face' in str(r['nodes']) and not out.exists()
    assert sha256(path.read_bytes()).digest()==digest
