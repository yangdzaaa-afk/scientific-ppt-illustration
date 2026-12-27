# SPDX-License-Identifier: MIT
"""Real CLI exact saved-name lookup, not fuzzy matching, re-rendering or an edit."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from lxml import etree as E
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from edit_native import N, set_semantic_metadata
from pptx_object_inventory import inspect, intent
from task_router import route

Q='只查这个 PPT 中名为“出料口”的对象在哪一页，列出页码和对象编号，不要改稿。'
ODD='Probe  ＡⅠ'
KEY='ChemDraw 然后重绘参考图'
def findq(name):
    return f'Locate the shape named "{name}" in the attached PPTX; report slide numbers and shape IDs; read-only.'


def fixture(path):
    d=Presentation();pages=[d.slides.add_slide(d.slide_layouts[6]) for _ in range(3)]
    def add(where,name,text='',role='sample-port'):
        s=where.shapes.add_shape(MSO_SHAPE.RECTANGLE,500,400,3000,2500)
        s.name=name;s.text=text;set_semantic_metadata(s,{'role':role});return s
    a=add(pages[0],'阀');add(pages[0],'阀旁','出料口',role='出料口')
    g=pages[1].shapes.add_group_shape();g.name='装置区';g2=g.shapes.add_group_shape();g2.name='取样架'
    hit=add(g2,'出料口','Reading');b=add(pages[1],'阀');c=add(g,'阀')
    g._element.xpath('./p:nvGrpSpPr/p:cNvPr')[0].set('hidden','1')
    odd=add(pages[2],ODD);add(pages[2],'Probe  AI');add(pages[2],KEY);pages[2]._element.set('show','0')
    ids=d.slides._sldIdLst;ids.insert(0,ids[-1]);d.save(path)
    return {'unique':hit.shape_id,'duplicate':[(2,a.shape_id),(3,b.shape_id),(3,c.shape_id)],'odd':odd.shape_id}


def call(root,q,*flags):
    run=subprocess.run([sys.executable,str(ROOT/'scripts/scientific_ppt.py'),'--brief','--request',q,*map(str,flags)],
                       cwd=root,capture_output=True)
    return run.returncode,json.loads(run.stdout) if run.stdout else None


def read(src,q):
    rc,j=call(src.parent,q,'--source',src,'--execute')
    assert rc==0 and j['status']=='succeeded'
    meta=j['result']['metadata']
    assert j['result']['path'] is None and meta['host_started'] is False and not j['deliverable_ready']
    assert meta['report']['source_sha256']==sha256(src.read_bytes()).hexdigest()
    return meta['report']['exact_name_lookup']


def test_display_order_exact_name_group_ancestors_and_all_duplicated_targets(tmp_path):
    s=tmp_path/'working.pptx';truth=fixture(s);orig=s.read_bytes()
    rc,plan=call(tmp_path,Q,'--source',s)
    assert rc==0 and plan['route']=='figure_source_inspection' and plan['executor']=='scripts/pptx_object_inventory.py'
    assert plan['parameters']['exact_object_name']=='出料口' and not plan['candidates'] and 'missing_inputs' not in plan
    r=read(s,Q);row,=r['matches']
    assert (r['status'],r['match_count'],r['inspected_slides'])==('one_match_in_scope',1,3)
    assert (row['slide'],row['shape_id'],row['part'])==(3,truth['unique'],'ppt/slides/slide2.xml')
    assert [p['name'] for p in row['parent_groups']]==['装置区','取样架'] and row['object_or_parent_hidden']
    dup=read(s,findq('阀')); assert dup['status']=='ambiguous' and dup['match_count']==3
    assert sorted((m['slide'],m['shape_id']) for m in dup['matches'])==sorted(truth['duplicate'])
    assert s.read_bytes()==orig and set(tmp_path.iterdir())=={s}


def test_literal_names_not_roles_text_or_route_instructions_and_scope(tmp_path):
    s=tmp_path/'working.pptx';truth=fixture(s)
    for name in [ODD,KEY]:
        r=read(s,findq(name));m,=r['matches'];assert r['name']==name and m['slide']==1 and m['slide_hidden']
        if name==ODD:assert m['shape_id']==truth['odd']
    for name in ('sample-port','reading','出料','probe  AI'):
        assert read(s,findq(name))['status']=='not_found_in_scope'
    q='请在这份 PPT 第２页中定位名称为“出料口”的形状'
    r=read(s,q);assert (r['requested_slide'],r['inspected_slides'],r['match_count'])==(2,1,0)
    bad=call(tmp_path,q.replace('第２页','第9页'),'--source',s,'--execute')
    assert bad[0]!=0 and bad[1]['result'] is None


def test_partial_or_conflicting_ids_are_not_unique(tmp_path):
    src=tmp_path/'original.pptx';fixture(src)
    with ZipFile(src) as z:parts={k:z.read(k) for k in z.namelist()}
    part='ppt/slides/slide2.xml';orig=parts[part]
    for corruption in ('alternate','id'):
        root=E.fromstring(orig)
        if corruption=='alternate':
            tree=root.find('p:cSld/p:spTree',N);E.SubElement(tree,'{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent')
        else:
            nodes=root.xpath('//*[local-name()="cNvPr" and @name="出料口"]')
            other=root.xpath('//*[local-name()="cNvPr" and @name="阀"]')[0];nodes[0].set('id',other.get('id'))
        parts[part]=E.tostring(root);s=tmp_path/(corruption+'.pptx')
        with ZipFile(s,'w') as z:
            for k,b in parts.items():z.writestr(k,b)
        r=read(s,Q)
        assert r['status']==('partial_scope' if corruption=='alternate' else 'non_unique_slide_id')
        if corruption=='alternate':assert r['unresolved_containers']==1
        else:assert not r['matches'][0]['unique_slide_id']


def test_locator_reads_only_presentation_and_selected_slide_parts(tmp_path,monkeypatch):
    s=tmp_path/'a.pptx';fixture(s);pin=sha256(s.read_bytes()).hexdigest();reads=[];original=ZipFile.read
    def logged(z,part,*args,**kwargs):reads.append(part);return original(z,part,*args,**kwargs)
    monkeypatch.setattr(ZipFile,'read',logged)
    assert inspect(s,pin,slide=2,exact_name='阀')['exact_name_lookup']['status']=='one_match_in_scope'
    assert reads==['ppt/presentation.xml','ppt/_rels/presentation.xml.rels','ppt/slides/slide1.xml']
    with pytest.raises(ValueError,match='freezing'):inspect(s,'0'*64,exact_name='阀')


def test_no_files_hosts_foreign_sources_or_partial_edit(tmp_path):
    s=tmp_path/'source.pptx';fixture(s);r=tmp_path/'other.pptx';r.write_bytes(s.read_bytes());orig=s.read_bytes()
    wrong=tmp_path/'input.txt';wrong.write_text('not a deck')
    for args in [[],['--source',s,'--source',r],['--source',s,'--source',s],['--source',wrong],
                 ['--source',s,'--output',tmp_path/'out.pptx'],['--source',s,'--allow-host'],
                 ['--source',s,'--assemble'],['--source',s,'--audit-json',tmp_path/'out.json']]:
        rc,j=call(tmp_path,Q,*args,'--execute');assert rc!=0 and (not j or j['result'] is None)
    assert set(tmp_path.iterdir())=={s,r,wrong} and orig==s.read_bytes()
    for q in [Q+' 然后把它移到第1页。',Q.replace('只查','不要查'),Q.replace('出料口','阀”与“出料口'),
              '把第1页的文字修改为“'+Q+'”。']:
        assert not (intent(q) or {}).get('exact_name')
        assert 'exact_object_name' not in route(q).get('parameters',{})


def test_large_duplicate_set_is_never_truncated_to_false_uniqueness(tmp_path):
    d=Presentation();p=d.slides.add_slide(d.slide_layouts[6])
    for i in range(15):
        p.shapes.add_shape(MSO_SHAPE.RECTANGLE,i*3000,0,2000,2000).name='Gate'
    src=tmp_path/'many.pptx';d.save(src)
    short=read(src,findq('Gate'))
    assert short['status']=='ambiguous' and short['match_count']==15
    assert short['omitted_matches']==3 and len(short['matches'])==12
    cmd=[sys.executable,str(ROOT/'scripts/scientific_ppt.py'),'--execute','--request',findq('Gate'),'--source',str(src)]
    full=json.loads(subprocess.run(cmd,cwd=tmp_path,capture_output=True,check=True).stdout)
    hit=full['artifacts']['result_1']['metadata']['report']['exact_name_lookup']
    assert hit['match_count']==len(hit['matches'])==len({m['shape_id'] for m in hit['matches']})==15
    assert set(tmp_path.iterdir())=={src}
