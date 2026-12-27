# SPDX-License-Identifier: MIT
"""Bind organic drawing requests to author-declared events or route graphs; never infer them."""
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

_NAMES={"hat":"hat","氢原子转移":"hat","夺氢":"hat","氢原子抽取":"hat",
        "set":"set","单电子转移":"set","pcet":"pcet","质子耦合电子转移":"pcet",
        "质子偶联电子转移":"pcet","质子偶合电子转移":"pcet",
        "hydrogen atom transfer":"hat","hydrogen atom abstraction":"hat","hydrogen abstraction":"hat",
        "single electron transfer":"set","proton coupled electron transfer":"pcet"}
_PHRASES=r"质子(?:耦合|偶联|偶合)电子转移|单电子转移|氢原子转移|氢原子抽取|夺氢|(?<![a-z0-9_])(?:hydrogen[ -]+atom[ -]+(?:transfer|abstraction)|hydrogen[ -]+abstraction|single[ -]+electron[ -]+transfer|proton[ -]+coupled[ -]+electron[ -]+transfer|pcet|hat|set)(?![a-z0-9_])"
_DRAW=r"(?:绘制|画(?:出|成)?|生成|编译|制作|输出|\b(?:draw|render|generate|compile|create|make|produce)\b)"
_CHEM=r"(?:机理|机制|反应(?:事件|过程)|\b(?:mechanisms?|reaction schemes?|reaction events?|electron[ -]flow)\b)"
_ISSUE="请给出明确、肯定的机理出图目标；不把否定或额外改动当作事件声明，不根据名字、标题或手绘箭头猜机理。"


def _events(text):
    for m in re.finditer(_PHRASES,text,re.I):
        token=m[0]; key=re.sub(r"[ -]+"," ",token.casefold())
        if key in {"hat","set"} and token!=token.upper():
            # "set black"/"a set of figures" is not single-electron transfer.
            # Lower-case abbreviations only count immediately before a chemical qualifier.
            if not re.match(r"[\s-]*(?:反应|机理|机制|事件|过程|mechanisms?\b|reactions?\b|events?\b)",text[m.end():],re.I):
                continue
        yield m,_NAMES[key]


def requested(text):
    """An affirmative named drawing rather than a contract, read-only review or style command."""
    text=unicodedata.normalize("NFKC",text)
    if not re.search(_DRAW,text,re.I) or re.search(r"任务契约|任务合同|task contract|workflow contract",text,re.I):
        return None
    listed=list(_events(text))
    if not listed:return None
    chemistry=bool(re.search(_CHEM,text,re.I)) or any(len(m[0])>4 or m[0]=="夺氢" for m,_ in listed)
    # Also allow the unambiguous immediate Chinese command “画 PCET 示意图”.
    if not chemistry and not any(re.search(_DRAW+r"\s*(?:一张|一个|一份|该|已声明的|a|an|the)?\s*$",text[:m.start()],re.I)
                                for m,_ in listed):
        return None
    names=list(dict.fromkeys(name for _,name in listed))
    exclusive=bool(re.search(r"(?:只|仅)(?:需要?|想)?\s*"+_DRAW+r"|\b(?:only\s+(?:draw|render|generate)|(?:draw|render|generate)\s+only)\b",text,re.I))
    result={"required":names,"only":exclusive}
    if re.search(r"只读|只检查|仅检查|怎么画|如何画|\b(?:inspect only|read.only|how (?:do|to)|do not (?:draw|render|generate))\b",text,re.I):
        return dict(result,issue=_ISSUE)
    for m,_ in listed:
        prefix=text[:m.start()]
        if re.search(r"(?:不要|不必|无需|别|不含|不是|并非|排除|禁止|不)\s*(?:(?:绘制|画|生成|输出|标作|标为|写作|作为|真正的)\s*)?$|\b(?:not|exclude|without)\s+(?:a\s+)?$",prefix,re.I):
            return dict(result,issue=_ISSUE)
    if re.search(r"改成|改为|替换为|(?:箭头颜色|线宽|填充色)\s*(?:set\s+|设为|改|换)|\bset\s+(?:the\s+)?(?:arrow|color|width|font)\b",text,re.I):
        return dict(result,issue="已识别指定的事件，但未绑定附加的样式或改写操作；请在作者配置中明确，不把样式词当作 SET 事件。")
    return result


def read_bound(path, expected_sha, intent):
    from organic_events import _name
    if not path or Path(path).suffix.lower()!='.json':
        raise ValueError("Attach an authored mechanism JSON with reactants, products and explicit typed events")
    raw=Path(path).read_bytes(); digest=sha256(raw).hexdigest()
    if digest!=expected_sha:raise ValueError("Authored mechanism input changed; rebind its current file")
    spec=json.loads(raw.decode('utf-8-sig'))
    if not isinstance(spec,dict) or not isinstance(spec.get('pages'),list) or not spec['pages']:
        raise ValueError("Expected an organic pages specification, not a picture, name, or unrelated JSON")
    found=[];other_steps=0
    for i,page in enumerate(spec['pages'],1):
        if not isinstance(page,dict) or page.get('kind')!='mechanism':
            other_steps+=1; continue
        steps=page.get('steps')
        if not isinstance(steps,list) or not steps:other_steps+=1;continue
        for j,step in enumerate(steps,1):
            if not isinstance(step,dict) or not step.get('reactants') or not step.get('products'):
                other_steps+=1;continue
            events=step.get('events',[])
            if not isinstance(events,list):raise ValueError("The authored step's events must be an array")
            if not events or step.get('arrows'):other_steps+=1
            for event in events:
                name=_name(event)
                found.append({"page":i,"step":j,"type":name})
    present={x['type'] for x in found}; required=set(intent['required'])
    missing=required-present
    if missing:raise ValueError("Requested event(s) not declared on complete authored reaction step(s): "+", ".join(sorted(missing))+
                               ". No event inferred from text, structure or hand-drawn arrows")
    if intent['only'] and (other_steps or present-required):
        raise ValueError("The request limits the output to named events but the plan also contains other content; provide the selected complete steps")
    return spec, {"source_sha256":digest,"required_events":intent['required'],"only_named_events":intent['only'],
            "declared_events":found[:24],"declaration_count":len(found),"other_steps_or_pages":other_steps,
            "boundary":"Declaration and source identity only; existing compiler validates supported atom/bond, charge, radical and H-transfer contracts on execution. This is not experimental or kinetic evidence."}


def bind(path, expected_sha, intent):
    return read_bound(path, expected_sha, intent)[1]


def _plain_reaction_rows(spec, pages):
    """An authored A + B → C row uses one reaction arrow. Do not reinterpret electron mechanisms."""
    if set(spec)-{'pages','style','settings','print_mm','size'}:
        raise ValueError('Ordinary reaction rows require a self-contained molecular recipe')
    structures={}; links={}; count=0; frames=0
    for page in pages:
        if set(page)-{'kind','title','note','steps','settings','style'} or not isinstance(page.get('steps'),list) or not page['steps']:
            raise ValueError('Use only declared reaction rows; mechanisms, overlays and additional actions need their own route')
        for step in page['steps']:
            if (not isinstance(step,dict) or set(step)-{'reactants','products','label','conditions','gap','relation'}
                    or step.get('relation','reaction')!='reaction' or not isinstance(step.get('label'),str)):
                raise ValueError('Each ordinary step needs one forward reaction, not a proposed mechanism or a suppressed plus sign')
            seen=set();count+=1
            for side in ('reactants','products'):
                members=step.get(side)
                if not isinstance(members,list) or not members:
                    raise ValueError('Declare the molecules on both sides of each reaction step')
                for obj in members:
                    if not isinstance(obj,dict) or set(obj)-{'id','smiles','label','rotation','layout'}:
                        raise ValueError('Provide molecular identities, not a text surrogate or atom-level overlay')
                    key,smiles=obj.get('id'),obj.get('smiles')
                    if not all(isinstance(v,str) and v.strip() for v in (key,smiles)) or key in seen or structures.setdefault(key,smiles)!=smiles:
                        raise ValueError('Require unique step-local molecule IDs and the same declared structure for each reused ID')
                    if any(c in smiles for c in '.*>') or any(c.isspace() for c in smiles):
                        raise ValueError('Declare each complete connected molecule separately; no dot-joined co-reactants or unknown atom')
                    seen.add(key);frames+=1
            anchor=next(iter(seen));links.setdefault(anchor,set()).update(seen)
            for key in seen:links.setdefault(key,set()).add(anchor)
    reached=set();pending=[next(iter(links))]
    while pending:
        current=pending.pop()
        if current not in reached:
            reached.add(current);pending.extend(links[current]-reached)
    if len(reached)!=len(structures):
        raise ValueError('Molecular rows describe disconnected schemes; do not present them as one synthesis route')
    return {'step_count':count,'declared_id_count':len(structures),'molecule_occurrences':frames}


def new_route_binding(text, paths):
    """One new authored route, optionally editable later, is not a revision of a saved CDX/PPTX."""
    if len(paths)!=1 or paths[0].suffix.lower()!='.json':return None
    q=''.join(unicodedata.normalize('NFKC',text).casefold().split())
    count=r'[0-9]{1,3}|[一二两三四五六七八九]'
    # Preserve the roles of an attachment declaration, present drawing request
    # and generic future capability. No identified bond or desired bond order
    # can be consumed by the last clause as if it were merely editability.
    declaration=re.match(r'(?P<n>'+count+r')种分子(?:和|与)(?:反应|连接)关系(?:我)?(?:都)?(?:放)?在附件(?:里|中)?(?:了)?[。，,;]',q)
    if declaration:q=q[declaration.end():]
    future=(r'(?:[,;](?:(?:(?P<after>'+count+r')种)?结构)?'
            r'(?:(?:后续)?(?:可以?|能够?)在chemdraw中(?:改键|编辑)|'
            r'(?:之后|后续)(?:我)?(?:想|希望|可以?|能)双击(?:回|进入|打开)chemdraw(?:中|里)?(?:改(?:其中一根)?键|编辑)))?')
    m=re.fullmatch(r'(?:请|帮我)?(?:(?:按|根据)(?:已核实的?)?(?:(?P<before>'+count+r')种)?结构'
                   r'(?:[与和](?P<relation>双向平衡|反应|连接)关系)?[,]?)?'+_DRAW+
                   r'(?P<one>一[条张页])?(?:可编辑的?)?(?:有机)?(?:反应|合成)路线(?:图|scheme)?'
                   +future+r'[。.]?',q)
    if not m:return None
    try:
        p=paths[0]
        if p.stat().st_size>4*1024**2:raise ValueError('Provide a bounded route recipe (at most 4 MiB)')
        raw=p.read_bytes()
        if len(raw)>4*1024**2:raise ValueError('Provide a bounded route recipe (at most 4 MiB)')
        spec=json.loads(raw.decode('utf-8-sig'));pages=spec.get('pages') if isinstance(spec,dict) else None
        if isinstance(pages,list) and pages and all(isinstance(pg,dict) and pg.get('kind')=='mechanism' for pg in pages):
            rows=_plain_reaction_rows(spec,pages)
            if m['relation']=='双向平衡':
                raise ValueError('Ordinary forward molecular rows do not establish an equilibrium')
            for n in (declaration['n'] if declaration else None,m['before'],m['after']):
                if n and rows['declared_id_count']!=(int(n) if n.isascii() else '一二三四五六七八九'.index(n.replace('两','二'))+1):
                    raise ValueError('Stated number of structures does not match the distinct declared molecular IDs')
            if m['one']=='一页' and len(pages)!=1:
                raise ValueError('Requested one page but the reaction rows declare multiple pages')
            return {'reaction_rows':dict(rows,source_sha256=sha256(raw).hexdigest(),one_page=m['one']=='一页')}
        if not isinstance(pages,list) or not pages or not all(
                isinstance(page,dict) and page.get('kind')=='route' and isinstance(page.get('nodes'),list)
                and page['nodes'] and isinstance(page.get('edges'),list) and page['edges'] for page in pages):
            raise ValueError('Provide declared route pages with molecular nodes and edges; do not infer a route or substitute a revision recipe')
        if any(not isinstance(node,dict) or not isinstance(node.get('smiles'),str) or not node['smiles'].strip()
               for page in pages for node in page['nodes']):
            raise ValueError('Editable molecular structures need declared SMILES for every route node; a text label is not a ChemDraw object')
        if m['one']=='一页' and len(pages)!=1:raise ValueError('Requested one page but the recipe contains multiple route pages')
        for n in (declaration['n'] if declaration else None,m['before'],m['after']):
            if n and (len(pages)!=1 or len(pages[0]['nodes'])!=(int(n) if n.isascii() else '一二三四五六七八九'.index(n.replace('两','二'))+1)):
                raise ValueError('Stated structure count does not match one declared route page')
        if m['relation']=='双向平衡' and any(not isinstance(e,dict) or e.get('relation')!='equilibrium' for page in pages for e in page['edges']):
            raise ValueError('Requested equilibrium requires explicitly declared equilibrium edges')
    except (OSError,ValueError,RecursionError) as error:return {'issue':str(error)}
    return {}
