# SPDX-License-Identifier: MIT
"""Real archived Origin projects + EMFs. No embedded contents are activated."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree as E
import pytest
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_figures import compare
from origin_package import P,A,R,MC,scan,replace
from scientific_ppt import run_request,plan_request
from test_saved_origin_pair import SRC,Q

SL='ppt/slides/slide1.xml';REL='ppt/slides/_rels/slide1.xml.rels';EXTRA='ppt/media/compat-plot.emf'
def h(path):return sha256(path.read_bytes()).hexdigest()
def fill(path, name, variant):
    with ZipFile(SRC)as z:parts={n:z.read(n) for n in z.namelist()}
    root=E.fromstring(parts[SL]); rels=E.fromstring(parts[REL]);tree=root.find('.//'+P+'spTree')
    frames={f.find(P+'nvGraphicFramePr/'+P+'cNvPr').get('name'):f for f in tree.findall(P+'graphicFrame')}
    frame=frames[name]
    if variant!='plain':
        idx=tree.index(frame);tree.remove(frame)
        alt=E.Element(MC+'AlternateContent',nsmap={'mc':MC[1:-1],'p14':'http://schemas.microsoft.com/office/powerpoint/2010/main'})
        tree.insert(idx,alt);E.SubElement(alt,MC+'Choice',Requires='p14').append(frame)
        fall=E.SubElement(alt,MC+'Fallback')
        if variant=='same-frame': fall.append(deepcopy(frame))
        elif variant=='other-project':
            other=deepcopy(frames['wavelet']);other.find(P+'nvGraphicFramePr/'+P+'cNvPr').set('name','Legacy other')
            fall.append(other)
        elif variant=='other-class':
            fall.append(deepcopy(frame));f=frame.find('.//'+MC+'Choice/'+P+'oleObj')
            f.set('progId','Package');f.set(R+'id',frames['wavelet'].find('.//'+P+'oleObj').get(R+'id'))
        else:
            pic=deepcopy(frame.find('.//'+P+'pic'));pr=pic.find(P+'nvPicPr/'+P+'cNvPr')
            pr.set('name',name);pr.set('id',frame.find(P+'nvGraphicFramePr/'+P+'cNvPr').get('id'));fall.append(pic)
            blip=pic.find('.//'+A+'blip');rid=blip.get(R+'embed')
            if variant not in ('same-rid','same-rid-unrelated'):
                rel=next(r for r in rels if r.get('Id')==rid);new=deepcopy(rel)
                new.set('Id','rIdAlternate');new.set('Target','../media/compat-plot.emf');rels.append(new)
                blip.set(R+'embed','rIdAlternate');part='ppt/'+rel.get('Target').removeprefix('../')
                parts[EXTRA]=parts[part] if variant!='wrong-image' else parts[scan(SRC)['1/wavelet']['emf']]
            if variant=='crop':
                src=E.Element(A+'srcRect');src.set('l','5000');pic.find(P+'blipFill').insert(1,src)
            if variant=='different-id':pr.set('id','555')
            if variant in ('shared','same-rid-unrelated'):
                x=deepcopy(pic);prop=x.find(P+'nvPicPr/'+P+'cNvPr');prop.set('name','Other analysis');prop.set('id','302');tree.append(x)
            if variant=='other-rel':
                new=deepcopy(rels[-1]);new.set('Id','rIdCollateralOther');rels.append(new)
    parts[SL]=E.tostring(root);parts[REL]=E.tostring(rels)
    with ZipFile(path,'w',ZIP_DEFLATED) as z:
        for n,data in parts.items():z.writestr(n,data)
    return path

@pytest.mark.parametrize('base_variant,donor_variant',[
    ('independent','plain'),('same-rid','plain'),('same-frame','same-frame'),
    ('independent','independent'),('plain','independent'),
])
def test_whole_native_pair_and_the_actual_alternate_match(tmp_path,base_variant,donor_variant):
    b=fill(tmp_path/'base.pptx','xanes',base_variant); d=fill(tmp_path/'donor.pptx','edge',donor_variant)
    before=[h(b),h(d)];out=tmp_path/'candidate.pptx'
    st=run_request(Q,sources=[d,b],destination=out);assert st['status']=='succeeded'
    a=scan(b);g=scan(d)['1/edge'];r=scan(out)['1/xanes']
    assert r['contents_sha256']==g['contents_sha256'] and r['emf_sha256']==g['emf_sha256'] and r['box_mm']==a['1/xanes']['box_mm']
    with ZipFile(b)as x,ZipFile(d)as donor,ZipFile(out)as o:
        assert set(x.namelist())==set(o.namelist());parts={r['emf'],r['ole'],'docProps/core.xml'}
        if base_variant=='independent':
            assert x.read(EXTRA)==x.read(r['emf']) and o.read(EXTRA)==donor.read(g['emf'])!=x.read(EXTRA)
            parts.add(EXTRA)
        assert all(x.read(n)==o.read(n) for n in x.namelist() if n not in parts)
    assert compare(b,out,edited=['1/xanes'])['1/edge']==[] and [h(b),h(d)]==before

@pytest.mark.parametrize('side,kind',[
    ('base','other-project'),('donor','other-project'),('base','wrong-image'),('donor','wrong-image'),
    ('base','crop'),('donor','crop'),('base','other-class'),('donor','other-class'),
    ('base','shared'),('base','other-rel'),('base','different-id'),('base','same-rid-unrelated'),
])
def test_unverified_view_or_shared_resource_stops_before_publication(tmp_path,side,kind):
    b=fill(tmp_path/'base.pptx','xanes',kind if side=='base' else 'plain')
    d=fill(tmp_path/'donor.pptx','edge',kind if side=='donor' else 'plain');pins=[h(b),h(d)];out=tmp_path/'no.pptx'
    assert plan_request(Q,sources=[b,d])['source_binding']['state']!='bound_not_executed'
    assert run_request(Q,sources=[b,d],destination=out)['status']=='needs_input'
    assert pins==[h(b),h(d)] and not out.exists()

def test_stale_candidate_fails_independent_check_and_reflow_never_leaves_split_geometry(tmp_path):
    b=fill(tmp_path/'base.pptx','xanes','independent');d=fill(tmp_path/'donor.pptx','edge','plain');bad=tmp_path/'stale.pptx'
    src,don=scan(b)['1/xanes'],scan(d)['1/edge']
    with ZipFile(b)as x,ZipFile(d)as y,ZipFile(bad,'w',ZIP_DEFLATED)as z:
        swaps={src[k]:don[k] for k in ('ole','emf')}
        for n in x.namelist():z.writestr(n,y.read(swaps[n]) if n in swaps else x.read(n))
    with pytest.raises(ValueError,match='alternate picture'):compare(b,bad,edited=['1/xanes'])
    out=tmp_path/'no-reflow.pptx'
    with pytest.raises(ValueError,match='fixed-frame'):
        replace(b,d,{'1/xanes':'1/edge'},out,donor_box=True)
    assert not out.exists()

def test_compare_does_not_accept_silently_removing_the_old_authored_display_path(tmp_path):
    b=fill(tmp_path/'base.pptx','xanes','independent');d=fill(tmp_path/'donor.pptx','edge','plain')
    valid=tmp_path/'changed.pptx';replace(b,d,{'1/xanes':'1/edge'},valid)
    bad=tmp_path/'erased.pptx'
    with ZipFile(valid)as z, ZipFile(bad,'w',ZIP_DEFLATED)as out:
        for n in z.namelist():
            data=z.read(n)
            if n==SL:
                s=E.fromstring(data);alt=s.find('.//'+P+'spTree/'+MC+'AlternateContent')
                alt.remove(alt.find(MC+'Fallback'));data=E.tostring(s)
            out.writestr(n,data)
    with pytest.raises(ValueError,match='representation added or removed'):compare(b,bad,edited=['1/xanes'])

def test_empty_authored_fallback_is_not_a_second_stale_graph(tmp_path):
    b=fill(tmp_path/'base.pptx','xanes','same-frame');d=fill(tmp_path/'donor.pptx','edge','plain')
    with ZipFile(b)as z:parts={n:z.read(n) for n in z.namelist()}
    slide=E.fromstring(parts[SL]);fallback=slide.find('.//'+P+'spTree/'+MC+'AlternateContent/'+MC+'Fallback')
    fallback.remove(fallback[0]);parts[SL]=E.tostring(slide)
    with ZipFile(b,'w',ZIP_DEFLATED)as z:
        for n,data in parts.items():z.writestr(n,data)
    out=tmp_path/'candidate.pptx'
    assert run_request(Q,sources=[b,d],destination=out)['status']=='succeeded'
    with ZipFile(out)as z:assert z.read(SL)==parts[SL]

def test_compare_rejects_losing_one_of_two_authored_static_views(tmp_path):
    b=fill(tmp_path/'base.pptx','xanes','independent');d=fill(tmp_path/'donor.pptx','edge','plain')
    def rewrite(source,dest,operation):
        with ZipFile(source) as z:parts={n:z.read(n) for n in z.namelist()}
        s=E.fromstring(parts[SL]);alt=s.find('.//'+P+'spTree/'+MC+'AlternateContent')
        operation(alt);parts[SL]=E.tostring(s)
        with ZipFile(dest,'w',ZIP_DEFLATED)as o:
            for n,data in parts.items():o.writestr(n,data)
    def add(alt):
        c=E.Element(MC+'Choice',nsmap={'p15':'http://schemas.microsoft.com/office/powerpoint/2012/main'},Requires='p15')
        c.append(deepcopy(alt.find(MC+'Fallback/'+P+'pic')));alt.insert(0,c)
    rewrite(b,b,add);ok=tmp_path/'updated.pptx';replace(b,d,{'1/xanes':'1/edge'},ok)
    assert compare(b,ok,edited=['1/xanes'])['1/edge']==[]
    bad=tmp_path/'one-view-removed.pptx';rewrite(ok,bad,lambda alt:alt.remove(alt[0]))
    with pytest.raises(ValueError,match='representation added or removed'):compare(b,bad,edited=['1/xanes'])
