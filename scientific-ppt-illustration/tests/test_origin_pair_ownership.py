# SPDX-License-Identifier: MIT
"""Real Origin compound streams/EMF; no Origin or PowerPoint activation."""
import sys
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
import pytest
K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from origin_package import P,A,R,MC,scan,replace,digest
from origin_figures import compare
DOC=K.parent/'docs/gallery/output/xas/figure.pptx'

def fixture(out,mode):
    with ZipFile(DOC)as z, ZipFile(out,'w')as w:
        for i in z.infolist():
            data=z.read(i)
            if i.filename=='ppt/slides/slide1.xml':
                root=E.fromstring(data);tree=root.find('.//'+P+'spTree')
                f=next(s for s in tree.iter(P+'graphicFrame')if s.find('.//'+P+'cNvPr').get('name')=='xanes')
                g=deepcopy(f)
                if mode=='alternative':
                    n=list(tree).index(f);tree.remove(f);alt=E.Element(MC+'AlternateContent');tree.insert(n,alt)
                    E.SubElement(alt,MC+'Choice',Requires='p').append(f);E.SubElement(alt,MC+'Fallback').append(g)
                elif mode=='duplicate':
                    for j,prop in enumerate(g.iter(P+'cNvPr')):prop.set('id',str(900+j))
                    tree.append(g)
                else:
                    pic=deepcopy(f.find('.//'+P+'pic'));n=pic.find('.//'+P+'cNvPr');n.set('name','Independent comparison');n.set('id','922')
                    if mode=='group':ng=E.SubElement(tree,P+'grpSp');ng.append(pic)
                    else:tree.append(pic)
                data=E.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True)
            w.writestr(i,data)

@pytest.mark.parametrize('mode',['picture','group','duplicate'])
def test_different_displayed_occurrences_do_not_share_a_mutation(tmp_path,mode):
    src=tmp_path/'base.pptx';out=tmp_path/'no.pptx';fixture(src,mode);pins=[digest(p.read_bytes())for p in (src,DOC)]
    with pytest.raises(ValueError,match='shared emf|multiple displayed'):replace(src,DOC,{'1/xanes':'1/edge'},out)
    assert not out.exists() and pins==[digest(p.read_bytes())for p in (src,DOC)]

def test_actual_ole_choice_and_fallback_is_one_visible_occurrence(tmp_path):
    src=tmp_path/'alt.pptx';fixture(src,'alternative');out=tmp_path/'new.pptx'
    result=replace(src,DOC,{'1/xanes':'1/edge'},out)
    assert len(result)==4 and result['1/xanes']['contents_sha256']==scan(DOC)['1/edge']['contents_sha256']
    assert compare(src,out,edited=['1/xanes'])['1/edge']==[]

def test_prior_bad_candidate_cannot_pass_edited_verification(tmp_path):
    src=tmp_path/'shared.pptx';out=tmp_path/'collateral.pptx';fixture(src,'picture')
    before=scan(src)
    with ZipFile(src) as z, ZipFile(out,'w') as w:
        swaps={before['1/xanes'][r]:before['1/edge'][r] for r in ('ole','emf')}
        for item in z.infolist():w.writestr(deepcopy(item),z.read(swaps.get(item.filename,item.filename)))
    with pytest.raises(ValueError,match='shared emf'):
        compare(src,out,edited=['1/xanes'])
