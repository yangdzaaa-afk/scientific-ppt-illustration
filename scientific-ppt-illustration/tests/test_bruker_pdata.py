"""Generated status parameters and signed integers only. No laboratory fixtures."""
import hashlib
from io import BytesIO
import json
import struct
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pptx import Presentation

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from bruker_pdata import inspect, intent, read
from scientific_ppt import run_request

Q="把这组 Bruker 已处理的一维核磁谱画成原生可编辑 PPT"
EN="Plot the Bruker processed 1D NMR spectrum as an editable PowerPoint chart"


def pair(tmp, *, order='1', nc='2', extra=None, drop=None, run='42', proc='3'):
    d=tmp/run/'pdata'/proc;d.mkdir(parents=True)
    vals=[-702,5,0,4,10007,55,80,-170,20,4,0,0,-95,15,6,5]
    props=dict(AXTYPE='0',AXLEFT='0',AXRIGHT='0',AXUNIT='<>',AXNUC='<13C>',BYTORDP=order,DTYPP='0',FT_mod='6',FTSIZE='16',
               NC_proc=nc,OFFSET='8.25',PPARMOD='0',REVERSE='no',SF='100',SI='16',STSI='16',STSR='0',SW_p='3200',
               XDIM='4',YMAX_p=str(max(vals)),YMIN_p=str(min(vals)))
    oldorder=order
    props.update(extra or {})
    if drop:props.pop(drop)
    a=d/'1r';b=d/'procs';a.write_bytes(struct.pack(('>' if oldorder=='1' else '<')+'16i',*vals))
    b.write_text('##TITLE= Parameter file, TopSpin 3.5\n##DATATYPE= Parameter Values\n##ORIGIN= Bruker BioSpin\n'
                 +'\n'.join(f'##${k}= {v}' for k,v in props.items())+'\n##END=\n',encoding='ascii')
    return a,b,vals


@pytest.mark.parametrize('order,nc,text',[('0','-3',Q),('1','2',EN)])
def test_native_full_observations_and_source_pair(tmp_path,order,nc,text):
    a,b,vals=pair(tmp_path,order=order,nc=nc);ad,bd=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (a,b)]
    d=tmp_path/'edit.pptx';out=run_request(text,sources=[b,a],destination=d)
    assert out['status']=='succeeded',out
    sh=next(s for s in Presentation(d).slides[0].shapes if s.has_chart)
    md=json.loads(sh._element.xpath('./p:nvGraphicFramePr/p:cNvPr')[0].get('descr'))
    assert (md['source_sha256'],md['procs_sha256'],md['experiment_number'],md['processing_number'])==(ad,bd,'42','3')
    assert md['record_bytes']==4 and md['nucleus']=='13C' and md['points']==len(vals)
    ch=sh.chart;rows=list(load_workbook(BytesIO(ch.part.chart_workbook.xlsx_part.blob),read_only=True).active.values)
    assert rows[0]==('Chemical shift (ppm)','Processed intensity (arbitrary units)')
    xs=[8.25-2*i for i in range(16)];ys=[v*2**int(nc) for v in vals]
    assert list(zip(xs,ys))==rows[1:] and ch.category_axis.reverse_order
    assert [float(n) for n in ch._chartSpace.xpath('.//c:xVal//c:pt/c:v/text()')]==xs
    assert [float(n) for n in ch._chartSpace.xpath('.//c:yVal//c:pt/c:v/text()')]==ys
    assert ad==hashlib.sha256(a.read_bytes()).hexdigest() and bd==hashlib.sha256(b.read_bytes()).hexdigest()


def test_zero_xdim_is_not_a_multidimensional_block_size(tmp_path):
    a,b,vals=pair(tmp_path,nc='-2',extra={'XDIM':'0'})
    info,rows=read([a,b])
    assert info['parameters']['XDIM']=='0'
    assert rows==[(8.25-2*i,v/4) for i,v in enumerate(vals)]
    # Zero does not excuse anything else about this layout, source or length.
    for i,overrides in enumerate(({'PPARMOD':'1'},{'STSI':'12'},{'FTSIZE':'32'},
                                  {'DTYPP':'2'},{'YMAX_p':'6'},{'XDIM':'-1'},
                                  {'XDIM':'17'},{'XDIM':'5'})):
        x,y,_=pair(tmp_path,run=str(i+50),extra={'XDIM':'0',**overrides})
        assert inspect(Q,[x,y])[1]
    x,y,_=pair(tmp_path,run='70',drop='XDIM')
    assert inspect(Q,[x,y])[1]
    original=a.read_bytes()
    for wrong in (original[:-4],original+bytes(4)):
        a.write_bytes(wrong)
        assert inspect(Q,[a,b])[1]


def test_fid_is_never_a_ppm_spectrum(tmp_path):
    f=tmp_path/'fid';f.write_bytes(bytes(1024));a=tmp_path/'acqus';a.write_text('##$TD= 32\n##$BYTORDA= 0\n##$DTYPA= 0\n')
    for i,src in enumerate(([f],[a,f])):
        dest=tmp_path/f'never{i}.pptx';r=run_request('把原始 NMR FID 画成 ppm 的 PPT 谱图',sources=src,destination=dest)
        assert r['status']=='needs_input' and 'time-domain' in str(r) and not dest.exists()


@pytest.mark.parametrize('override',[{'DTYPP':'2'},{'BYTORDP':'4'},{'BYTORDP':'0'}, # actual bytes are BE
    {'STSI':'15'},{'STSR':'1'},{'FTSIZE':'32'},{'FT_mod':'0'},{'PPARMOD':'1'},{'REVERSE':'yes'},
    {'SW_p':'0'},{'SF':'-500'},{'OFFSET':'nan'},{'NC_proc':'90'},{'AXUNIT':'<Hz>'},{'AXTYPE':'4'},
    {'XDIM':'6'}, {'YMAX_p':'10006'},{'YMIN_p':'0'}])
def test_no_ambiguous_header_or_block_padding(tmp_path,override):
    a,b,_=pair(tmp_path,extra=override);dest=tmp_path/'bad.pptx';r=run_request(Q,sources=[a,b],destination=dest)
    assert r['status']=='needs_input' and not dest.exists()


def test_partial_crossed_renamed_and_changed_inputs_do_not_publish(tmp_path):
    a,b,_=pair(tmp_path);a2,b2,_=pair(tmp_path,proc='4')
    for i,(f,txt) in enumerate([([a],Q),([a,b2],Q),([a,a,b],Q),([a,b],Q+'并标出所有峰及积分。'),([a,b],Q+'进行相位校正'),([a,b,a2],EN)]):
        dest=tmp_path/f'no-{i}.pptx';r=run_request(txt,sources=f,destination=dest);assert r['status']=='needs_input' and not dest.exists()
    flat=tmp_path/'flat';flat.mkdir()
    (flat/'1r').write_bytes(a.read_bytes());(flat/'procs').write_bytes(b.read_bytes())
    assert inspect(Q,[flat/'1r',flat/'procs'])[1]
    original=a.read_bytes()
    for data in (original[:-4],original+bytes(4)):
        a.write_bytes(data);assert inspect(Q,[a,b])[1]
    a.write_bytes(original)
    from bruker_pdata import build
    info,_=read([a,b]);frozen={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (a,b)}
    b.write_bytes(b.read_bytes().replace(b'##$SF= 100\n',b'##$SF= 101\n'))
    with pytest.raises(ValueError,match='changed'):build(Q,frozen,tmp_path/'swapped.pptx',info)
    assert not (tmp_path/'swapped.pptx').exists()


def test_no_defaulting_from_acquisition_flags_or_incidental_text(tmp_path):
    a,b,_=pair(tmp_path,drop='DTYPP');b.write_bytes(b.read_bytes().replace(b'##END=',b'##$DTYPA= 0\n##END='))
    assert 'DTYPP' in inspect(Q,[a,b])[1]
    assert not intent('把Word图注里的“核磁1r”改成英文', [a,b])
    assert not intent('只改原生PPT标题 NMR reference', [a,b])


def test_precise_source_task_overrides_fuzzy_scene_and_refuses_scoped_extras(tmp_path):
    import subprocess
    a,b,_=pair(tmp_path)
    script=Path(__file__).resolve().parents[1]/'scripts/scientific_ppt.py'
    def cli(q,*,files=(),dest=None):
        cmd=[sys.executable,str(script),'--request',q,'--brief']
        for f in files:cmd+=['--source',str(f)]
        if dest is not None:cmd+=['--execute','--output',str(dest)]
        p=subprocess.run(cmd,text=True,capture_output=True)
        assert 'Traceback' not in p.stderr and p.stdout.strip(),(q,p.stderr)
        return p.returncode,json.loads(p.stdout)
    for i,verb in enumerate(('Please draw','Draw','Render')):
        q=verb+' the Bruker processed 1D NMR spectrum as an editable PowerPoint chart.'
        _,ask=cli(q);assert ask['source_binding']['state']=='needs_input'
        _,plan=cli(q,files=[a,b]);assert plan['source_binding']['state']=='bound_not_executed' and plan['route']=='native_scene'
        dst=tmp_path/f'draw-{i}.pptx';code,done=cli(q,files=[b,a],dest=dst)
        assert code==0 and done['status']=='succeeded' and dst.is_file()
    for i,q in enumerate(('这组 Bruker NMR 只借配色，不读数据。做成 PPT。',
                         '请将这份 Bruker 核磁谱作为配色参考，给我做一张讲不同数据的 PPT。',
                         'Please do not use the NMR data to make the PowerPoint; just check the figure caption.',
                         'Draw the Bruker processed 1D NMR spectrum as an editable PowerPoint chart and assign all peaks.')):
        dst=tmp_path/f'no-unbound-{i}.pptx';code,m=cli(q,files=[a,b],dest=dst)
        assert code==2 and m['status']=='needs_input' and not dst.exists() and m.get('missing')
    f=tmp_path/'note.txt';g=tmp_path/'other.dat'
    f.write_text('illustrative only');g.write_text('not a spectrum')
    for i,files in enumerate(([f],[f,g],[a],[a,b,g])):
        dst=tmp_path/f'no-file-role-{i}.pptx'
        code,m=cli("Please draw the Bruker processed 1D NMR spectrum as an editable PowerPoint chart.",files=files,dest=dst)
        assert code==2 and m['status']=='needs_input' and not dst.exists() and m.get('missing')


def test_excess_instrument_attachments_preserve_the_nonplot_action(tmp_path):
    import subprocess
    from docx import Document
    script=Path(__file__).resolve().parents[1]/'scripts/scientific_ppt.py'
    m=tmp_path/'manuscript.docx';doc=Document();doc.add_paragraph("Figure 1. Context.");doc.save(m)
    note=tmp_path/'notes.txt';note.write_text('style only')
    # Not a readable Bruker pair: neither a caption check nor a palette
    # request may decode these, drop other attachments or produce a spectrum.
    a=tmp_path/'1r';b=tmp_path/'procs';a.write_bytes(b'not sample bytes');b.write_bytes(b'not procs')
    for i,(q,files) in enumerate((
        ('只核对正文的图注，不生成核磁谱PPT。',[m,b,a]),
        ('这组 Bruker NMR 只借配色，不读数据。做成 PPT。',[b,a,note]),
    )):
        dst=tmp_path/f'no-{i}.pptx'
        cmd=[sys.executable,str(script),'--brief','--execute','--request',q,'--output',str(dst)]
        for f in files:cmd+=['--source',str(f)]
        r=subprocess.run(cmd,capture_output=True,text=True)
        assert r.returncode==2 and 'Traceback' not in r.stderr and not dst.exists()
        state=json.loads(r.stdout)
        assert state['status']=='needs_input' and state['route']!='native_scene' and state['missing']
        assert 'extra instrument' in str(state['missing'])
