# SPDX-License-Identifier: MIT
"""Resolve an explicit isomer on a saved slide; forward only a rigid group translation."""
from io import BytesIO
import re
import unicodedata
from zipfile import ZipFile

_STEREO = {"顺式": "cis", "反式": "trans", "面式": "fac", "经式": "mer",
           "cis": "cis", "trans": "trans", "fac": "fac", "mer": "mer"}
_ST = re.compile(r"顺式|反式|面式|经式|(?<![a-z])(?:cis|trans|fac|mer)(?![a-z])", re.I)
_METALS = {"铂":"Pt", "钯":"Pd", "钴":"Co", "镍":"Ni", "铑":"Rh", "钌":"Ru", "铱":"Ir", "铜":"Cu", "铁":"Fe"}
_NOUN = r"(?:原生)?(?:配位(?:异构体|结构|组(?:合)?|图形)|配合物(?:组|图)?|异构体(?:组)?|结构(?:组)?|配位体)"
_LIMIT = "请给出一页、一个已声明构型的配位组、一个方向和毫米距离；不会改变配体、构型或其他对象。"
_SUBS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def _label(s):
    # Typography only, not chemical equivalence: CO and OC, NH3 and H3N remain distinct.
    return re.sub(r"_\{(\d+)\}", r"\1", s.translate(_SUBS)).strip()


def requested(text):
    s = unicodedata.normalize("NFC", text).strip().rstrip("。.")
    if len(s)>450:
        return None
    if re.match(r"^(?:please )?move\b", s, re.I) and _ST.search(s) and re.search(r"\b(?:coordination group|complex|coordination isomer)\b",s,re.I):
        # Translate only this fully consumed English operation into the same scoped grammar.
        tail = None
        parts = re.split(r"[;,]",s)
        if len(parts)==2:
            tail=re.fullmatch(r"\s*(?:keep|leave) (?:the )?(cis|trans|fac|mer|other) (?:group|groups|isomer) (?:unchanged|in place)\s*",parts[1],re.I)
        pat=(r"(?:please )?move (?:only )?(?:the )?(?P<st>cis|trans|fac|mer)(?:[ -](?P<metal>[A-Z][a-z]?))? "
             r"(?:coordination group|complex|coordination isomer)(?: (?:with|containing) (?:ligand )?(?P<lig>[A-Za-z][A-Za-z0-9₀-₉′_{}+-]*)(?: ligands?)?)?"
             r" on slide (?P<page>[1-9]\d{0,3}) (?:"
             r"(?:to the )?(?P<dir>left|right|up|down) (?:by )?(?P<num>\d+(?:\.\d+)?) mm|"
             r"(?P<num2>\d+(?:\.\d+)?) mm (?:to the )?(?P<dir2>left|right|up|down))")
        en=re.fullmatch(pat,parts[0],re.I)
        if not en or len(parts)>2 or (len(parts)==2 and not tail):
            return {"coordination":True,"issue":_LIMIT}
        direction={"left":"左","right":"右","up":"上","down":"下"}[(en["dir"] or en["dir2"]).lower()]
        s=(f'把第{en["page"]}页' + (f'含 {en["lig"]} 配体的' if en["lig"] else "")
           + f'{en["st"].lower()} {en["metal"] or ""} 配位组向{direction}移 {en["num"] or en["num2"]} mm')
        if tail:s+="，"+("其他组" if tail[1].lower()=="other" else tail[1].lower())+"保持不变"
    if not _ST.search(s) or not re.search(_NOUN, s) or not re.search(r"(?:平移|移动|[左右上下](?:移|挪))", s):
        return None
    if re.match(r"^(?:请)?(?:如何|怎么|解释|是否|看看|检查|只读|新建|生成|绘制|绘画|画出|创建|重绘)",s):
        return None
    # An existing general named-group operation uses its exact quoted name, not a chemistry guess.
    if re.search(r"(?:组|组合)(?:名为|名称为|语义ID为)?\s*[“\"]",s):
        return None
    bad = {"coordination": True, "issue": _LIMIT}
    clauses = re.split(r"[，,;；]", s)
    main = re.fullmatch(r"(?:请帮我|帮我|麻烦|请)?(?:只)?(?:将|把)?\s*(?:(?:这份|当前|已保存的)?(?:PPTX?|演示文稿)(?:中|里)?的?)?\s*第\s*([1-9]\d{0,3})\s*页(?:中|里)?的?\s*(?:将|把)?(.+?)\s*"
                        r"(?:整体)?(?:向|往)?([左右上下])(?:平移|移动|移|挪动?)\s*(\d{1,4}(?:\.\d{1,5})?)\s*(?:mm|毫米)", clauses[0], re.I)
    if not main:
        return bad
    target = main[2].strip()
    ligand = None
    m = re.search(r"(?:含(?:有)?|带有)\s*[“\"]?([A-Za-zΑ-ω][A-Za-z0-9Α-ω′'₀-₉_{}⁻⁺+−-]{0,20})[”\"]?\s*(?:配体|配位体)(?:的)?", target)
    if m:
        ligand = _label(m[1]); target = target[:m.start()] + target[m.end():]
    noun = re.search(r"\s*(?:的)?" + _NOUN + r"$", target)
    if not noun:
        return bad
    identity = target[:noun.start()].strip()
    stereo = list(_ST.finditer(identity))
    if len(stereo) != 1:
        return bad
    mark = stereo[0]; isomer = _STEREO[mark[0].lower()]
    sides = [part.strip().strip("-").strip().removeprefix("的").removesuffix("的").strip()
             for part in (identity[:mark.start()], identity[mark.end():])]
    centre = "".join(sides)
    if (all(sides) or centre and centre not in _METALS and not re.fullmatch(r"[A-Z][a-z]?", centre)):
        return bad
    centre = _METALS.get(centre, centre)
    for clause in clauses[1:]:
        subject = r"(其他组|其余组|其它组|其余组合|其他页面|其他页|分子结构|结构|配体|构型|顺式|反式|面式|经式|cis|trans|fac|mer)"
        keep = (re.fullmatch(subject+r"\s*(?:那组|组)?(?:均|都)?(?:保持)?(?:不变|不动|原样)",clause.strip(),re.I)
                or re.fullmatch(r"(?:别动|不要动|不改|不改变|保留)\s*"+subject+r"\s*(?:那组|组)?(?:原样)?",clause.strip(),re.I))
        if not keep or _STEREO.get(keep[1].lower()) == isomer:
            return bad
    axis = {"左":(-1,0),"右":(1,0),"上":(0,-1),"下":(0,1)}[main[3]]
    return {"coordination":{"stereochemistry":isomer, **({"centre":centre} if centre else {}),
                            **({"ligand":ligand} if ligand else {})},
            "group":main[2].strip(), "slide":int(main[1]), "move_mm":[float(main[4])*v for v in axis]}


def guard_bridges(root):
    """No independent translation of one source-authored centre or bridge in a linked page."""
    from edit_native import N, _metadata
    for label in root.findall(".//p:cNvPr", N):
        name = label.get("name", "")
        meta = _metadata(label)
        if (name == "Bridging ligands" or re.fullmatch(r"Bridge \d+(?: label)?",name)
                or meta.get("role") == "coordination bridge" or "bridges" in meta):
            raise ValueError("此页含独立桥联线/供体位点；单移配位组可能断开桥联，请单独确认联动布局。")


def select(data, edit):
    """No ID assigned from display name, left/right, shape order, or assumed chemical arrangement."""
    from pptx import Presentation
    from lxml import etree as E
    from edit_native import _metadata, _identity, N
    from organic_biomolecules import GEOMETRIES, _check_stereo, _coord_entry_sites
    desired = edit["coordination"]
    with ZipFile(BytesIO(data)) as z:
        ct=E.fromstring(z.read("[Content_Types].xml"),E.XMLParser(resolve_entities=False,no_network=True))
        types=ct.xpath("//@ContentType")
        main=ct.xpath("//*[local-name()='Override' and @PartName='/ppt/presentation.xml']/@ContentType")
        if main != ["application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"] or any(
                "macroenabled" in v.lower() or "vbaproject" in v.lower() or "digital-signature" in v.lower() for v in types
        ) or any(n.lower().endswith("vbaproject.bin") for n in z.namelist()):
            raise ValueError("Use an ordinary unsigned, macro-free saved PPTX")
        if E.fromstring(z.read("ppt/presentation.xml"),E.XMLParser(resolve_entities=False,no_network=True)).find("p:modifyVerifier",N) is not None:
            raise ValueError("The presentation is write-protected; no group moved")
    prs = Presentation(BytesIO(data))
    page = prs.slides[edit["slide"]-1]
    found = []
    guard_bridges(page._element)
    for nested in page._element.xpath(".//p:grpSp/p:grpSp"):
        meta = _metadata(_identity(nested))
        names = {n.get("name") for n in nested.xpath("./p:sp/p:nvSpPr/p:cNvPr")}
        if meta.get("role") in ("coordination schematic", "coordination bridge") or {"Centre","Geometry"} <= names:
            raise ValueError("嵌套配位组需要明确所属组，不能忽略它并猜选另一个同构型对象。")
    for group in page.shapes:
        if not hasattr(group,"shapes"):
            continue
        meta = _metadata(_identity(group._element))
        names = [s.name for s in group.shapes]
        if meta.get("role") != "coordination schematic":
            if "Centre" in names and ("Geometry" in names or "Site 1 ligand" in names):
                raise ValueError("配位图缺少原有构型元数据；不从可见标签或形状推断。")
            continue
        entry = meta.get("entry")
        if (not isinstance(entry,dict) or entry.get("geometry") not in GEOMETRIES or not isinstance(entry.get("centre"),str)
                or type(entry.get("charge")) is not int or not isinstance(entry.get("ligands"),list)
                or len(entry["ligands"])!=len(GEOMETRIES[entry["geometry"]]) or any(names.count(n)!=1 for n in names if n in ("Centre","Geometry","Total charge") or n.endswith(" ligand"))):
            raise ValueError("配位组缺少完整且唯一的原有位点身份；请检查原始稿。")
        for n, (_,_,depth) in enumerate(GEOMETRIES[entry["geometry"]],1):
            # Seven native hatches form one receding bond in this authored schematic.
            label=f"Site {n}" + (" toward" if depth>0 else " away" if depth<0 else "")
            if names.count(label) != (7 if depth<0 else 1):
                raise ValueError("原生配位键或方向标记已改变，无法确认原始位点；不移动。")
        if any(_identity(s._element).get("hidden","0") not in ("0","false") for s in group.shapes):
            raise ValueError("Hidden coordination marks cannot confirm the visible author identity")
        stereo = entry.get("stereochemistry")
        try:
            labels = [v if isinstance(v,str) else (v.get("notation","")+" "+v["label"]).strip() for v in entry["ligands"]]
            _coord_entry_sites(group,entry)
            if stereo: _check_stereo(entry["geometry"],labels,stereo)
        except (KeyError,ValueError,IndexError,TypeError,AttributeError) as exc:
            raise ValueError("可见配位中心、配体标注/位置、总电荷或构型与作者元数据不一致；不移动。") from exc
        if stereo != desired["stereochemistry"] or ("centre" in desired and entry["centre"] != desired["centre"]):
            continue
        # Match only an author's complete literal ligand label; no chemical name or formula inference.
        raw = [_label(v if isinstance(v,str) else v["label"]) for v in entry["ligands"]]
        if "ligand" in desired and desired["ligand"] not in raw:
            continue
        found.append((group, {k:entry[k] for k in ("centre","geometry","stereochemistry","ligands","charge")}))
    if len(found)!=1:
        raise ValueError("未找到唯一的作者已声明配位组；请核对页码、顺/反/面/经式、中心及具体配体。")
    g, evidence=found[0]
    x,y=g.left+round(edit["move_mm"][0]*36000), g.top+round(edit["move_mm"][1]*36000)
    if min(x,y)<0 or x+g.width>prs.slide_width or y+g.height>prs.slide_height:
        raise ValueError("所请求的平移会让配位组出页；请减小距离。")
    return g.shape_id,evidence
