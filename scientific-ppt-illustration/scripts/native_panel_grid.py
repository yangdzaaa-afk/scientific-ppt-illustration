# SPDX-License-Identifier: MIT
"""One-slide publication grids of explicitly supplied single-slide native figures."""
from hashlib import sha256
import os
from pathlib import Path
import re
from statistics import median
from tempfile import TemporaryDirectory


def request_grid(text,paths):
    if len(paths)<2 or not all(Path(p).suffix.lower()=='.pptx' for p in paths):return None
    if not re.search(r'文章|论文|[Ff]igure|组图|面板|子图|multi.panel',text,re.I):return None
    if (re.search(r'只读|(?:只|仅)(?:检查|核对|预览|评估)|(?:不要|不需要|禁止)(?:新建|生成|输出)|read.only|only (?:inspect|check|review)',text,re.I)
            or re.match(r'\s*(?:请|帮我|先|please\s+)*(?:比较|检查|核对|对比|审查|评估|check|compare|inspect|review)',text,re.I)):
        return None
    compose=r'(?:拼成?|组合成?|合成|合并|整合|组装|排成|排版|组版|assemble|combine|arrange)'
    if not re.search(compose,text,re.I) or re.search(r'(?:别|不要|不需要|无需|禁止|do not|don.t|without)\s*'+compose,text,re.I):return None
    dims=re.findall(r'(?<!\d)(\d{1,2})\s*[xX×✕*]\s*(\d{1,2})(?!\d)',text)
    if len(dims)!=1:return None
    n,m=map(int,dims[0]);need=n*m
    msg=None
    if not(1<=n<=8 and 1<=m<=8 and 2<=need<=26):msg='Native panel grid supports 2..26 panels and 1..8 rows/columns'
    elif need!=len(paths):msg=f'The requested {n}×{m} grid needs {need} explicitly ordered one-slide PPTX panels; received {len(paths)}'
    elif len(set(map(lambda p: str(Path(p).resolve()),paths)))!=len(paths):msg='Duplicate panel source; for different slides of one deck supply a reviewed per-slide panel plan'
    if re.search(r'第\s*[2-9]\d*\s*页|\bslide\s*[2-9]\d*\b',text,re.I):msg='Explicit slide selection requires a reviewed native-panel plan; do not assume slide one'
    labels=not bool(re.search(r'(?:不要|不加|不需要|无需|without|no\s+).{0,7}(?:标签|编号|labels?)',text,re.I))
    upper=bool(re.search(r'大写|uppercase|\bA\s*[-–—]\s*[B-Z]\b',text))
    # Explicit physical width is a publication requirement, not a hint.
    widths=re.findall(r'(?:总宽(?:度)?|图宽(?:度)?|版宽(?:度)?|宽度|(?:figure )?width)\s*(?:为|是|=|[:：])?\s*(\d+(?:\.\d+)?)\s*(mm|cm|毫米|厘米)',text,re.I)
    width_mm=None
    if widths:
        converted={float(v)*(10 if u.lower() in ('cm','厘米') else 1) for v,u in widths}
        if len(converted)!=1 or not (50<=next(iter(converted))<=500):
            msg='Specify one figure width between 50 and 500 mm'
        else:width_mm=next(iter(converted))
    if re.search(r'(?:并(?:且)?|同时|and)\s*(?:修改|改动|重绘|替换|改变|更新|统一|change|edit|replace)\s*(?:原始)?(?:数据|曲线|图例|颜色|字体|坐标轴|data|series|legend|font)',text,re.I):
        msg='Assemble the existing panels first; apply separately specified data/style edits afterwards'
    return {'rows':n,'columns':m,'labels':labels,'uppercase':upper,**({'width_mm':width_mm} if width_mm is not None else {}),**({'missing':msg} if msg else {})}


def requested_edit(text):
    # Exact, scoped operation only. Never infer the target from colour,
    # position, title similarity or an unrelated drawing in another panel.
    match=re.fullmatch(r'\s*(?:请)?(?:只)?(?:把|将)?\s*(?:面板|子图|panel)\s*([a-z])\s*(?:中|内|里的|中名为|里)\s*(?:名为|名称为)?\s*[“"]([^”"\n]{1,128})[”"]\s*(?:的)?(?:形状|对象)?\s*(?:的)?填充(?:颜色|色)?\s*(?:改为|改成|设为|换成)\s*(#[0-9a-f]{6})\s*[。.]?\s*',text,re.I)
    return {'panel':match[1].lower(),'name':match[2],'rgb':match[3][1:].upper()} if match else None


def panel_operations(donor,edit):
    from edit_native import read_inventory
    inv=read_inventory(donor)
    if len(inv['slides'])!=1:return None
    expected=re.compile(r'figure-panel:'+re.escape(edit['panel'])+r':block-[1-9]\d*$')
    found=[]
    for r in inv['slides'][0]['shapes']:
        if r['type']!='sp' or r['name']!=edit['name']:continue
        if any(expected.fullmatch(i) for parent in r['parent_path'] for i in parent.get('semantic_ids',())):
            found.append(r)
    if len(found)!=1:return None
    r=found[0]
    if not r['fill']['locally_editable_rgb'] or r['fill'].get('transforms'):return None
    return [{'slide':1,'shape_id':r['shape_id'],'fill_rgb':edit['rgb']}]


def _digest(p):
    h=sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def require_one_slide(p):
    from pptx import Presentation
    from pptx.exc import PackageNotFoundError
    try:
        prs=Presentation(p)
    except PackageNotFoundError as error:
        raise ValueError(f"{p.name} is not a valid one-slide PPTX panel") from error
    if len(prs.slides)!=1:raise ValueError(f'{p.name} has {len(prs.slides)} slides. Supply a reviewed per-slide plan: no slide will be silently chosen')


def build_grid(paths,target,grid,frozen):
    from pptx import Presentation
    from figure_panels import assemble,slide_size,PT
    from graphical_abstract import _auto_panel_boxes
    from audit_pptx import validate_delivery_mode
    target=Path(target);paths=[Path(p).resolve(strict=True) for p in paths]
    if (target.exists() or target.is_symlink()):raise FileExistsError(target)
    n,m=grid['rows'],grid['columns']
    if (type(n) is not int or type(m) is not int or not 1<=n<=8 or not 1<=m<=8 or
        type(grid.get('labels')) is not bool or type(grid.get('uppercase')) is not bool or
        not 2<=n*m==len(paths)<=26 or len(set(paths))!=len(paths) or grid.get('missing') or target.suffix.lower()!='.pptx'):
        raise ValueError('Expected a complete native PPTX rectangular grid and a new PPTX destination')
    sizes=[]
    for p in paths:
        if p.suffix.lower()!='.pptx' or frozen.get(p)!=_digest(p):raise ValueError('Panel source changed or was not frozen')
        require_one_slide(p)
        sizes.append(slide_size(p,1))
    # Fixed publication width, allow the art aspect (not a stretch) to set
    # the figure height. Reserve a label strip outside panel contents.
    w=grid.get('width_mm',180.);margin=5.;gap=3.;pt=9.;head=(pt*1.4/PT+1.) if grid['labels'] else 0.
    if type(w) not in (int,float) or not 50<=w<=500:raise ValueError('Native grid width must be 50..500 mm')
    cell=(w-2*margin-(m-1)*gap)/m;h=2*margin+n*(cell*median(y/x for x,y in sizes)+head)+(n-1)*gap
    if cell<8 or h<26 or h>560:raise ValueError('Panel aspect/row count needs an explicit physical page layout')
    page=[w,h];layout={'page_mm':page,'layout':{'mode':'grid','columns':m,'margin_mm':margin,'gap_mm':gap}}
    cells=_auto_panel_boxes(layout,page,[{} for p in paths])
    panels=[];frames={};labels={}
    for i,(p,size,box) in enumerate(zip(paths,sizes,cells,strict=True)):
        key=chr(ord('a')+i);ident='panel-'+key;x,y,cw,ch=box
        frame=[x,y+head,cw,ch-head];frames[ident]=frame;labels[ident]=[x,y,cw,head]
        panels.append({'id':ident,'panel_key':key,'label':key.upper() if grid['uppercase'] else key,
                       'native':str(p),'_source':str(p),'slide':1,'size':size,
                       'frame':[0,0,*size],'ink':[0,0,*size]})
    sheet={'panels':panels,'layout':{'frames':frames,'label_boxes_mm':labels},'options':{'page':page,'labels':grid['labels'],'label_pt':pt,'shared_native_theme':True}}
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as folder:
        temp=Path(folder)/'figure.pptx';assemble(temp,[sheet],fresh=True)
        gate=validate_delivery_mode(temp,'Native',require_split=True)
        if gate['errors']:raise ValueError('Native panel validation failed: '+str(gate['errors']))
        result=Presentation(temp);slide=result.slides[0];native_charts={s.name:s for s in slide.shapes if s.has_chart}
        for item,p in zip(panels,paths,strict=True):
            original=[s for s in Presentation(p).slides[0].shapes if s.has_chart]
            names=item['native_objects'].get('charts',[])
            if len(names)!=len(original):raise ValueError('Lost an original native chart')
            evidence=[]
            for old,name in zip(original,names,strict=True):
                new=native_charts[name]
                a=old.chart.part.chart_workbook.xlsx_part.blob;b=new.chart.part.chart_workbook.xlsx_part.blob
                if a!=b:raise ValueError('Embedded native chart data changed during assembly')
                # The corresponding series cache is copied as XML, not redigitized.
                c='{http://schemas.openxmlformats.org/drawingml/2006/chart}';from lxml import etree as ET
                series=lambda chart:[ET.tostring(v,method='c14n',exclusive=True) for v in chart.part._element.iter(c+'ser')]
                if series(old.chart)!=series(new.chart):raise ValueError('Native chart series cache changed during assembly')
                evidence.append({'chart':name,'series_cache_unchanged':True,'workbook_sha256':sha256(b).hexdigest()})
            item['chart_evidence']=evidence
            if _digest(p)!=frozen[p]:raise ValueError('Source changed during native panel assembly')
        report={'mode':'native_publication_grid','delivery_mode':'Native','grid':[n,m],'page_mm':page,
                'visual_validation':'not_run','theme':'shared donor theme and effective colour map','panel_order':'explicit source order, row major','panels':[
                {'id':i['id'],'label':i['label'] if grid['labels'] else None,'source':p.name,'source_sha256':frozen[p],
                 'art_box_mm':i['page_box_mm'],'label_box_mm':labels[i['id']] if grid['labels'] else None,
                 'native_objects':i['native_objects'],'charts':i['chart_evidence']} for i,p in zip(panels,paths,strict=True)]}
        os.link(temp,target)
    return report
