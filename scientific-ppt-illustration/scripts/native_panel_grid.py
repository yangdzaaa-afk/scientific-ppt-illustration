# SPDX-License-Identifier: MIT
"""Native publication grids of supplied figures or explicitly selected slides."""
from hashlib import sha256
import os
from pathlib import Path
import re
from statistics import median
from tempfile import TemporaryDirectory


def _filename_order(text,paths,rows,columns):
    """Only a complete named permutation can override attachment order."""
    quoted=r'(?:“[^“”"\r\n]{1,255}”|"[^“”"\r\n]{1,255}")'
    # Direction words *inside a filename* are data, not an ordering command.
    plain=re.sub(quoted,lambda m:' '*len(m[0]),text)
    cue=r'(?:从|由)(?:左[到至]右|右[到至]左|上[到至]下|下[到至]上)|(?:按行)?阅读顺序(?:为|是|[:：])|(?:文件|面板)顺序(?:为|是|[:：])'
    marks=list(re.finditer(cue,plain))
    incompatible=r'(?:倒序|逆序|逆向顺序|相反顺序|(?:放|排|置|在)在?(?:最)?[左右](?:边|侧)|[左右](?:边|侧|栏|列)(?:放|排|用|是))'
    if not marks and not re.search(incompatible,plain):
        mentions=[v[0][1:-1] for v in re.finditer(quoted,text) if v[0][1:-1].lower().endswith('.pptx')]
        if mentions and mentions!=[Path(p).name for p in paths]:
            raise ValueError('Named donors are partial or not in attachment order; give a complete explicit filename order')
        # Do not imply a prose/English filename permutation was honoured just
        # because this parser only implements finite, quoted source clauses.
        if re.search(r'\.pptx',text,re.I) and re.search(r'(?:倒序|交换顺序|先.{0,120}(?:再|后)|left.to.right|top.to.bottom|row.major order|in (?:this|the following) order|reverse order)',plain,re.I):
            raise ValueError('State a single complete quoted filename order; do not guess a requested source permutation')
        return None
    if len(marks)!=1 or re.search(incompatible,plain):
        raise ValueError('Ambiguous panel order: give one complete ordered list of quoted exact PPTX filenames')
    m=marks[0];prefix=plain[:m.start()]
    if m[0] in ('从左到右','由左至右','从左至右','由左到右'):
        valid=rows==1
    elif m[0] in ('从上到下','由上至下','从上至下','由上到下'):
        valid=columns==1
    else:valid=('顺序' in m[0])
    if not valid:raise ValueError('Panel order conflicts with grid direction; use a single row/column or state the complete row-major reading order')
    tail=text[m.end():]
    names=re.fullmatch(r'\s*(?:(?:依次|顺序)?(?:排列|排)?(?:为|是))?\s*[:：]?\s*('+quoted+
                       r'(?:\s*[、,，]\s*'+quoted+r')*)\s*[。.]?\s*',tail)
    if not names:
        # Merely stating the assembly direction, without declaring a new
        # list, is not a permutation; the ordinary donor order stays in force.
        if (not re.search(quoted,text) and not re.search(r'\.pptx',text,re.I) and '顺序' not in m[0]
                and re.match(r'\s*(?:按附件顺序)?(?:排成|排列成|组装(?:成|为)|拼成|组合成)',tail)):return None
        raise ValueError('End the order clause with all quoted exact PPTX filenames; do not infer order from roles or a partial list')
    order=[v[0][1:-1] for v in re.finditer(quoted,names[1])]
    _ordered_paths(paths,order)
    if re.search(r'(?:按|依|按照)(?:照)?(?:所附|附件|上传|输入)(?:文件)?顺序',prefix) and order!=[Path(p).name for p in paths]:
        raise ValueError('The stated attachment order conflicts with the explicitly named reading order')
    return order


def _ordered_paths(paths,names):
    by_name={Path(p).name:p for p in paths}
    if (not isinstance(names,list) or any(not isinstance(k,str) for k in names) or len(by_name)!=len(paths)
            or len(names)!=len(paths) or len(set(names))!=len(names) or set(names)!=set(by_name)):
        raise ValueError('Each supplied one-slide PPTX must have a unique complete filename and be named exactly once')
    return [by_name[name] for name in names]


def request_grid(text,paths):
    from native_panel_reference import request as reference_request
    reference=reference_request(text,paths)
    if reference is not None:return reference
    if not paths or not all(Path(p).suffix.lower()=='.pptx' for p in paths):return None
    from native_panel_pages import CUE,selection,nonfirst_donor_pages
    single=len(paths)==1
    # Quoted input filenames are data, not dimensions, page selectors, label styles or width instructions.
    without_names=re.sub(r'[“"][^“”"\r\n]{1,255}\.pptx[”"]',' PPT ',text,flags=re.I)
    if single and not CUE.search(without_names):return None
    if not re.search(r'文章|论文|[Ff]igure|组图|面板|子图|multi.panel',without_names,re.I):return None
    if (re.search(r'只读|(?:只|仅)(?:检查|核对|预览|评估)|(?:不要|不需要|禁止)(?:新建|生成|输出)|read.only|only (?:inspect|check|review)',without_names,re.I)
            or re.match(r'\s*(?:请|帮我|先|please\s+)*(?:比较|检查|核对|对比|审查|评估|check|compare|inspect|review)',without_names,re.I)):
        return None
    compose=r'(?:拼成?|组合成?|合成|合并|整合|组装|排成|排版|组版|assemble|combine|arrange)'
    if not re.search(compose,without_names,re.I) or re.search(r'(?:别|不要|不需要|无需|禁止|do not|don.t|without)\s*'+compose,without_names,re.I):return None
    dims=re.findall(r'(?<!\d)(\d{1,2})\s*[xX×✕*]\s*(\d{1,2})(?!\d)',without_names)
    if len(dims)!=1:return None
    n,m=map(int,dims[0]);need=n*m
    msg=None;pages=None
    if not(1<=n<=8 and 1<=m<=8 and 2<=need<=26):msg='Native panel grid supports 2..26 panels and 1..8 rows/columns'
    elif single:
        try:pages=selection(text,need,Path(paths[0]).name,rows=n,columns=m)
        except ValueError as err:msg=str(err)
    elif need!=len(paths):msg=f'The requested {n}×{m} grid needs {need} explicitly ordered one-slide PPTX panels; received {len(paths)}'
    elif len(set(map(lambda p: str(Path(p).resolve()),paths)))!=len(paths):msg='Duplicate panel source; for different slides of one deck supply a reviewed per-slide panel plan'
    if not single and nonfirst_donor_pages(without_names):
        msg='Multiple files with specific source pages need a reviewed per-file plan; do not assume slide one'
    labels=not bool(re.search(r'(?:不要|不加|不需要|无需|without|no\s+).{0,7}(?:标签|编号|labels?)',without_names,re.I))
    upper=bool(re.search(r'大写|uppercase|(?<![A-Za-z])A\s*[-–—]\s*[B-Z](?![A-Za-z])',without_names))
    # Explicit physical width is a publication requirement, not a hint.
    widths=re.findall(r'(?:总宽(?:度)?|图宽(?:度)?|版宽(?:度)?|宽度|(?:figure )?width)\s*(?:为|是|=|[:：])?\s*(\d+(?:\.\d+)?)\s*(mm|cm|毫米|厘米)',without_names,re.I)
    width_mm=None
    if widths:
        converted={float(v)*(10 if u.lower() in ('cm','厘米') else 1) for v,u in widths}
        if len(converted)!=1 or not (50<=next(iter(converted))<=500):
            msg='Specify one figure width between 50 and 500 mm'
        else:width_mm=next(iter(converted))
    if re.search(r'(?:并(?:且)?|同时|and)\s*(?:修改|改动|重绘|替换|改变|更新|统一|change|edit|replace)\s*(?:原始)?(?:数据|曲线|图例|颜色|字体|坐标轴|data|series|legend|font)',without_names,re.I):
        msg='Assemble the existing panels first; apply separately specified data/style edits afterwards'
    order=None
    if not msg and not single:
        try:order=_filename_order(text,paths,n,m)
        except ValueError as err:msg=str(err)
    from native_panel_photo import request as photo_request, requested_charts
    photo=photo_request(text)
    chart_requirement=None
    if photo=='preserve':
        try:chart_requirement=requested_charts(text)
        except ValueError as err:msg=str(err)
    if photo=="conflict" or (single and photo):msg="State one independent-donor grid preserving source photo pixels, not an all-native or page-selection request"
    return {'rows':n,'columns':m,'labels':labels,'uppercase':upper,**({'preserve_source_photo':True,**({'source_chart_count':chart_requirement} if chart_requirement is not None else {})} if photo=='preserve' else {}),**({'width_mm':width_mm} if width_mm is not None else {}),**({'source_filename_order':order} if order else {}),**({'source_pages':pages} if pages else {}),**({'missing':msg} if msg else {})}


def requested_edit(text):
    from native_panel_reference import edit_request
    scoped=edit_request(text)
    if scoped:return scoped
    # Exact, scoped operation only. Never infer the target from colour,
    # position, title similarity or an unrelated drawing in another panel.
    bg=re.fullmatch(r'\s*(?:请)?(?:只)?(?:把|将)?\s*(?:面板|子图|panel)\s*([a-z])\s*(?:的)?(?:原生)?背景(?:填充)?(?:颜色|色)?\s*(?:改为|改成|设为|换成)\s*(#[0-9a-f]{6})\s*[。.]?\s*',text,re.I)
    if bg:return {'panel':bg[1].lower(),'background':True,'rgb':bg[2][1:].upper()}
    # A source-preserving tail is a constraint, not another edit. Only remove
    # it before matching the existing single named solid-fill operation.
    keep=re.fullmatch(r'(.+#[0-9a-f]{6})\s*[，,；;。]\s*([^。；;\n]+?)\s*(?:均|都)?(?:保持)?不变[。.]?\s*',text,re.I)
    if keep:
        terms=[v.strip() for v in re.split(r'[、和与及]',keep[2])]
        if not terms or any(v not in {'其他面板','其余面板','其他子图','其余子图','元素位置','形状位置','图表数据','数据','文字'} for v in terms):
            return None
        text=keep[1]
    match=re.fullmatch(r'\s*(?:请)?(?:只)?(?:把|将)?\s*(?:面板|子图|panel)\s*([a-z])\s*(?:中|内|里的|中名为|里)\s*(?:名为|名称为)?\s*[“"]([^”"\n]{1,128})[”"]\s*(?:的)?(?:形状|对象)?\s*(?:的)?填充(?:颜色|色)?\s*(?:改为|改成|设为|换成)\s*(#[0-9a-f]{6})\s*[。.]?\s*',text,re.I)
    return {'panel':match[1].lower(),'name':match[2],'rgb':match[3][1:].upper(),**({'preserve_other_content':True} if keep else {})} if match else None


def panel_operations(donor,edit):
    from edit_native import read_inventory
    inv=read_inventory(donor)
    if len(inv['slides'])!=1:return None
    if edit.get('background'):
        from native_panel_backdrop import plate,A,P
        from pptx import Presentation
        s=Presentation(donor).slides[0];n=plate(s,edit['panel'])
        if n is None:return None
        sp=n.find(P+'spPr');fills=[p for p in sp if p.tag in {A+k for k in ('solidFill','gradFill','blipFill','pattFill','noFill','grpFill')}]
        if len(fills)!=1 or fills[0].tag!=A+'solidFill' or len(fills[0])!=1:return None
        clr=fills[0][0]
        if clr.tag!=A+'srgbClr' or len(clr) or not re.fullmatch('[0-9a-fA-F]{6}',clr.get('val','')):return None
        i=int(n.find(P+'nvSpPr/'+P+'cNvPr').get('id'))
        if [r['shape_id'] for r in inv['slides'][0]['shapes']].count(i)!=1:return None
        return [{'slide':1,'shape_id':i,'fill_rgb':edit['rgb']}]
    expected=re.compile(r'figure-panel:'+re.escape(edit['panel'])+r':block-[1-9]\d*$')
    found=[]
    for r in inv['slides'][0]['shapes']:
        if r['type']!='sp' or r['name']!=edit['name']:continue
        if edit.get('within') and (not r['parent_path'] or r['parent_path'][-1]['name']!=edit['within']):continue
        if any(expected.fullmatch(i) for parent in r['parent_path'] for i in parent.get('semantic_ids',())):
            found.append(r)
    if len(found)!=1:return None
    r=found[0]
    if 'protected_panel' in edit:
        rows=inv['slides'][0]['shapes']
        group=edit['protected_panel']
        pattern=re.compile(r'figure-panel:'+re.escape(group)+r':block-[1-9]\d*$')
        other=[q for q in rows if q['type']=='sp' and q['name']==edit['name'] and
               any(pattern.fullmatch(i) for parent in q['parent_path'] for i in parent.get('semantic_ids',()))]
        peer=[q for q in rows if q['type']=='sp' and q['name']==edit['protected_sibling'] and q['parent_path']==r['parent_path']]
        if len(other)!=1 or len(peer)!=1:return None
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


def print_type_handoff(width_mm):
    return {"status":"not_measured_no_final_pdf","page_width_mm":width_mm,"threshold":None,
            "next_step":"Export at the intended final width, then attach that PDF. 检查这份最终 Figure PDF，列出低于 <自选数值> pt 的可提取文字，不修改文件。",
            "boundary":"Grid geometry, native font sizes, and chart-frame scale do not measure printed ticks, legends or script glyphs; no default journal threshold."}


def build_grid(paths,target,grid,frozen):
    from pptx import Presentation
    from figure_panels import assemble,slide_size,PT
    from graphical_abstract import _auto_panel_boxes
    from audit_pptx import validate_delivery_mode
    target=Path(target);paths=[Path(p).resolve(strict=True) for p in paths]
    if (target.exists() or target.is_symlink()):raise FileExistsError(target)
    reference=grid.get('reference_layout');single='source_pages' in grid
    if reference:
        from native_panel_reference import extract
        named={p.name:p for p in paths}
        names=[name for k,name in reference['donors']];markers=[k for k,name in reference['donors']]
        if (set(frozen)!=set(paths) or len(named)!=len(paths) or len(names)+1!=len(paths) or
                markers!=[chr(97+i) for i in range(len(names))] or not 2<=len(names)<=26 or
                {reference['template'],*names}!=set(named) or target.suffix.lower()!='.pptx' or single or grid.get('missing')):
            raise ValueError('Incomplete reference layout role binding')
        template=named[reference['template']]
        if _digest(template)!=frozen[template]:raise ValueError('Template changed after source freeze')
        measured,label_bodies=extract(template,reference,grid['labels'])
        if measured!=grid.get('bound_reference'):raise ValueError('Reference geometry or labels changed since binding')
        paths=[named[n] for n in names];n,m=None,None
    else:
        n,m=grid['rows'],grid['columns']
        if (type(n) is not int or type(m) is not int or not 1<=n<=8 or not 1<=m<=8 or
            type(grid.get('labels')) is not bool or type(grid.get('uppercase')) is not bool or not 2<=n*m<=26 or
            len(set(paths))!=len(paths) or grid.get('missing') or target.suffix.lower()!='.pptx' or
            (single and (len(paths)!=1 or 'source_filename_order' in grid)) or (not single and len(paths)!=n*m)):
            raise ValueError('Expected a complete native PPTX rectangular grid and a new PPTX destination')
        if 'source_filename_order' in grid:paths=_ordered_paths(paths,grid['source_filename_order'])
    donors={}
    for p in paths:
        if p.suffix.lower()!='.pptx' or frozen.get(p)!=_digest(p):raise ValueError('Panel source changed or was not frozen')
        donors[p]=Presentation(p)
        if not single and len(donors[p].slides)!=1:raise ValueError('Supply one slide per file, or explicit pages from a single deck')
    if single:
        from native_panel_pages import selected_parts
        records=selected_parts(paths[0],grid['source_pages'])
        if (len(records)!=n*m or records!=grid.get('bound_pages') or set(frozen)!=set(paths)
                or any(donors[paths[0]].slides[r['page']-1].slide_id!=r['slide_id'] for r in records)):raise ValueError('Selected source-page bindings changed; recheck the donor')
        pages=[r['page'] for r in records];seq=paths*(n*m)
    else:pages=[1]*len(paths);seq=paths
    sizes=[[donors[p].slide_width,donors[p].slide_height] for p in seq]
    # Fixed publication width, allow the art aspect (not a stretch) to set
    # the figure height. Reserve a label strip outside panel contents.
    if reference:
        page=[v/36000 for v in measured['page_emu']];w=page[0];head=0.;pt=9.
        cells=[[v/36000 for v in measured['slots_emu'][k]] for k in markers]
    else:
        w=grid.get('width_mm',180.);margin=5.;gap=3.;pt=9.;head=(pt*1.4/PT+1.) if grid['labels'] else 0.
        if type(w) not in (int,float) or not 50<=w<=500:raise ValueError('Native grid width must be 50..500 mm')
        cell=(w-2*margin-(m-1)*gap)/m;h=2*margin+n*(cell*median(y/x for x,y in sizes)+head)+(n-1)*gap
        if cell<8 or h<26 or h>560:raise ValueError('Panel aspect/row count needs an explicit physical page layout')
        page=[w,h];layout={'page_mm':page,'layout':{'mode':'grid','columns':m,'margin_mm':margin,'gap_mm':gap}}
        cells=_auto_panel_boxes(layout,page,[{} for p in seq])
    panels=[];frames={};labels={}
    for i,(p,size,box) in enumerate(zip(seq,sizes,cells,strict=True)):
        key=chr(ord('a')+i);ident='panel-'+key;x,y,cw,ch=box
        frame=[x,y+head,cw,ch-head];frames[ident]=frame;labels[ident]=[x,y,cw,head]
        panels.append({'id':ident,'panel_key':key,'label':key.upper() if grid.get('uppercase') else key,
                       'native':str(p),'_source':str(p),'slide':pages[i],'size':size,
                       'frame':[0,0,*size],'ink':[0,0,*size]})
        if reference:panels[-1]['_reference_chart_scale']=True
        if reference and grid['labels']:
            lab=measured['labels'][key];labels[ident]=[v/36000 for v in lab['box_emu']]
            panels[-1].update(label=lab['text'],_ref_label_body=label_bodies[key],_ref_label_box=lab['box_emu'])
    # A table/chart combination was previously rejected. Scale the explicit
    # chart paint for every selected donor in this new grid: a chart in the
    # neighbouring file can otherwise outgrow the plotting area just as easily.
    table_grid = not reference and any(sh.has_table for p,num in zip(seq,pages,strict=True)
                                      for sh in donors[p].slides[num-1].shapes)
    if table_grid:
        for panel in panels:panel['_table_grid_chart_scale']=True
    photo_record=None
    if grid.get('preserve_source_photo'):
        if reference or single:raise ValueError('Preserving source photo pixels requires independent single-slide PPTX donors')
        from native_panel_photo import bind
        photo_index,photo_record=bind(donors,seq,pages,sizes,grid.get('source_chart_count'))
        panels[photo_index]['_preserved_photo']=photo_record
    mode="Hybrid" if photo_record else "Native"
    sheet={'panels':panels,'layout':{'frames':frames,'label_boxes_mm':labels},'options':{'page':page,'labels':grid['labels'],'label_pt':pt,'shared_native_theme':True}}
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as folder:
        temp=Path(folder)/'figure.pptx';assemble(temp,[sheet],fresh=True)
        gate=validate_delivery_mode(temp,mode,require_split=True)
        if gate['errors']:raise ValueError('Native panel validation failed: '+str(gate['errors']))
        result=Presentation(temp);slide=result.slides[0];native_charts={s.name:s for s in slide.shapes if s.has_chart}
        for item,p in zip(panels,seq,strict=True):
            if item["native_objects"].get("background"):
                from native_panel_backdrop import plate,digest,A,P
                rec=item["native_objects"]["background"];shape=plate(slide,item["panel_key"])
                if shape is None:raise ValueError("Saved panel backdrop is not its first full-frame native child")
                fill=shape.find(P+'spPr/'+A+('solidFill' if rec['fill_kind']=='solid' else 'gradFill'))
                if fill is None or digest(fill)!=rec['source_fill_sha256']:raise ValueError("Saved backdrop paint differs from the donor")
            source_shapes=donors[p].slides[item['slide']-1].shapes
            tables=item['native_objects'].get('tables',[])
            if tables:
                from native_panel_tables import digest
                for old,rec in zip((v for v in source_shapes if v.has_table),tables,strict=True):
                    copies=[v for v in slide.shapes if v.has_table and v.name==rec['name']]
                    if (len(copies)!=1 or digest(old.table._tbl)!=rec['source_table_sha256'] or
                            digest(copies[0].table._tbl)!=rec['resized_table_sha256']):
                        raise ValueError('Saved native table no longer matches the selected source or resized grid')
            original=[s for s in source_shapes if s.has_chart]
            names=item['native_objects'].get('charts',[])
            if len(names)!=len(original):raise ValueError('Lost an original native chart')
            evidence=[]
            for old,name in zip(original,names,strict=True):
                new=native_charts[name]
                a=old.chart.part.chart_workbook.xlsx_part.blob;b=new.chart.part.chart_workbook.xlsx_part.blob
                if a!=b:raise ValueError('Embedded native chart data changed during assembly')
                # The corresponding series cache is copied as XML, not redigitized.
                c='{http://schemas.openxmlformats.org/drawingml/2006/chart}';from lxml import etree as ET
                source_tree=old.chart.part._element;scale_receipt={}
                if reference or table_grid:
                    from copy import deepcopy
                    from native_panel_charts import scale_explicit_paint
                    source_tree=deepcopy(source_tree);factor=item['page_box_mm'][2]*36000/item['size'][0]
                    scale_receipt={'explicit_native_style_scale':factor,'scaled_attributes':scale_explicit_paint(source_tree,factor)}
                series=lambda tree:[ET.tostring(v,method='c14n',exclusive=True) for v in tree.iter(c+'ser')]
                if series(source_tree)!=series(new.chart.part._element):raise ValueError('Native chart series data or validated display style changed unexpectedly')
                evidence.append({'chart':name,'series_cache_unchanged':True,'workbook_sha256':sha256(b).hexdigest(),**scale_receipt})
            item['chart_evidence']=evidence
        if reference:
            from native_panel_reference import verify_labels
            verify_labels(result,measured)
        if any(_digest(p)!=digest for p,digest in frozen.items()):raise ValueError('Source changed during native panel assembly')
        report={'mode':'native_publication_grid','delivery_mode':mode,'grid':[n,m],'page_mm':page,
                'visual_validation':'not_run','theme':'shared donor theme and effective colour map','panel_order':('explicit source slide order, row major' if single else 'explicit filename order, row major' if 'source_filename_order' in grid else 'explicit source order, row major'),'panels':[
                {'id':i['id'],'label':i['label'] if grid['labels'] else None,'source':p.name,'source_sha256':frozen[p],
                 **({'source_slide':records[ix]} if single else {}),'art_box_mm':i['page_box_mm'],'label_box_mm':labels[i['id']] if grid['labels'] else None,
                 'native_objects':i['native_objects'],'charts':i['chart_evidence']} for ix,(i,p) in enumerate(zip(panels,seq,strict=True))]}
        if photo_record:
            from native_panel_photo import verify
            report['preserved_source_photo']=verify(slide,panels[photo_index],photo_record)
        if reference:
            report.pop('grid')
            report.update(mode='native_reference_layout',panel_order='explicit template slot to donor name, not attachment order',
                          reference_layout={**measured,'source_sha256':frozen[template]})
        if single:report['selected_source_pages']={'file':paths[0].name,'source_sha256':frozen[paths[0]],'pages':pages,'slide_ids':[r['slide_id'] for r in records]}
        backdrops=[{'panel':i['panel_key'],'source':i['native_objects']['background']['source_level'],
                    'fill':i['native_objects']['background']['fill_kind']} for i in panels if 'background' in i['native_objects']]
        if backdrops:report['native_panel_backgrounds']=backdrops
        if 'width_mm' in grid or any(i['native_objects'].get('tables') for i in panels):
            report['print_type_review']=print_type_handoff(w)
        os.link(temp,target)
    return report
