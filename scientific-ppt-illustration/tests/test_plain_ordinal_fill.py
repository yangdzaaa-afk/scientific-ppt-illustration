# SPDX-License-Identifier: MIT
"""Ordinary editor-authored native PPTX: geometry and colour, never a guessed name."""
from hashlib import sha256
from zipfile import ZipFile
from lxml import etree as E
from pptx import Presentation
from pptx.util import Inches
from pptx.dml.color import RGBColor
import pytest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request
from edit_native import N
from plain_ordinal_fill import requested

Q="请把科研装置图从上往下第三条蓝色带改成 #E57532，保留前方夹具遮挡、其他对象和原生可编辑性。"
RGB="27568C"
TARGET="E57532"

def deck(path, vertical=False, reverse=False, trouble=None):
    p=Presentation();s=p.slides.add_slide(p.slide_layouts[6])
    def shape(name,x,y,w,h,col,typ=1):
        o=s.shapes.add_shape(typ,*(Inches(q) for q in (x,y,w,h)))
        o.name=name;o.fill.solid();o.fill.fore_color.rgb=RGBColor.from_string(col);o.line.fill.background()
        return o
    rows={}
    for j in ([3,1,2,0] if reverse else range(4)):
        coords=(1.2+j*1.4,1,0.65,4.8) if vertical else (1.3,1+j*1.25,6.7,.65)
        rows[j]=shape(f"Arbitrary {j+1}",*coords,RGB)
    shape("Foreground clip",4.9,.8,.95,5.8,"AAC4CC",5)
    if trouble=="extra":shape("another blue shape",.25,.25,.5,.5,RGB)
    if trouble=="pale":rows[1].fill.fore_color.rgb=RGBColor.from_string("A8CFEF")
    if trouble=="different_blue":rows[1].fill.fore_color.rgb=RGBColor.from_string("175F9D")
    if trouble=="gradient":rows[1].fill.gradient()
    if trouble=="rotation":rows[1].rotation=23
    if trouble=="overlap":rows[1].top=rows[0].top
    if trouble=="offset":rows[1].left+=Inches(.2)
    if trouble=="hidden":rows[1]._element.find("p:nvSpPr/p:cNvPr",N).set("hidden","1")
    if trouble=="second_page":p.slides.add_slide(p.slide_layouts[6])
    p.save(path)
    return path

def xml(path):
    with ZipFile(path) as z:return E.fromstring(z.read("ppt/slides/slide1.xml"))

@pytest.mark.parametrize("vertical,reverse,direction,expected",
    [(False,False,"上往下","Arbitrary 3"),(False,True,"上往下","Arbitrary 3"),
     (False,True,"下往上","Arbitrary 2"),(True,False,"左向右","Arbitrary 3"),
     (True,True,"右到左","Arbitrary 2")])
def test_native_ordinal_direction_without_registry(tmp_path,vertical,reverse,direction,expected):
    src=deck(tmp_path/"bands.pptx",vertical,reverse);out=tmp_path/"changed.pptx"
    digest=sha256(src.read_bytes()).hexdigest()
    query=Q.replace("上往下",direction)
    r=run_request(query,sources=[src],destination=out)
    assert r["status"]=="succeeded" and out.is_file()
    a,b=xml(src),xml(out)
    selected=b.xpath(".//p:sp[p:nvSpPr/p:cNvPr/@name=$name]/p:spPr/a:solidFill/a:srgbClr",namespaces=N,name=expected)
    assert len(selected)==1 and selected[0].get("val")==TARGET
    selected[0].set("val",RGB)
    assert E.tostring(a,method="c14n")==E.tostring(b,method="c14n")
    assert sha256(src.read_bytes()).hexdigest()==digest
    with ZipFile(src) as x,ZipFile(out) as y:
        assert set(x.namelist())==set(y.namelist())
        assert all(x.read(n)==y.read(n) for n in x.namelist() if n not in ("ppt/slides/slide1.xml","docProps/core.xml"))

@pytest.mark.parametrize("trouble",["extra","pale","different_blue","gradient","rotation","overlap","offset","hidden","second_page"])
def test_ambiguous_unqualified_bands_refuse(tmp_path,trouble):
    src=deck(tmp_path/"bands.pptx",trouble=trouble);out=tmp_path/"changed.pptx"
    r=run_request(Q,sources=[src],destination=out)
    assert r["status"]!="succeeded" and not out.exists()

def test_actual_complete_request_and_output_guard(tmp_path):
    src=deck(tmp_path/"bands.pptx");out=tmp_path/"orange.pptx"
    query=f"请把 {src} 中"+Q[2:-1]+"，另存同目录 orange.pptx。只处理这个合成样本，不碰现有 Office 窗口，不改仓库或安装，不启动其他任务。简短报告结果。"
    # The prefix must reference the exact file. Other filenames / paths cannot be substituted.
    for wrong in (tmp_path/"wrong.pptx",tmp_path/"elsewhere"/"orange.pptx"):
        wrong.parent.mkdir(exist_ok=True)
        r=run_request(query,sources=[src],destination=wrong)
        assert r["status"]!="succeeded" and not wrong.exists()
    wrong=tmp_path/"other.pptx";deck(wrong)
    r=run_request(query,sources=[wrong],destination=out)
    assert r["status"]!="succeeded" and not out.exists()
    assert run_request(query,sources=[src],destination=out)["status"]=="succeeded"

@pytest.mark.parametrize("extra",["，再移动夹具。","，保留前方并移动夹具遮挡。","，另存同目录 a.pptx，另存同目录 b.pptx。"])
def test_extra_actions_never_partially_execute(tmp_path,extra):
    src=deck(tmp_path/"bands.pptx");out=tmp_path/"changed.pptx"
    assert requested(Q[:-1]+extra)["issue"]
    assert run_request(Q[:-1]+extra,sources=[src],destination=out)["status"]!="succeeded"
    assert not out.exists()

def test_literal_color_and_wrong_direction_or_source_count(tmp_path):
    src=deck(tmp_path/"bands.pptx");other=deck(tmp_path/"other.pptx")
    for q,paths in [(Q.replace("上往下","上往左"),[src]),(Q,[src,other]),(Q,[src,src])]:
        out=tmp_path/"blocked.pptx"
        assert run_request(q,sources=paths,destination=out)["status"]!="succeeded" and not out.exists()
    assert run_request(Q.replace("蓝色带","#27568C色带"),sources=[src],destination=tmp_path/"exact.pptx")["status"]=="succeeded"

def test_not_reconstruction_or_quoted_example():
    assert requested("请重建科研装置图。") is None
    assert requested("图注里提到：“"+Q+"”") is None


@pytest.mark.parametrize("kind",["complete","two-piece-cover","behind","hidden","partial"])
def test_ordinary_ordinal_cannot_count_a_fully_covered_or_ambiguous_band(tmp_path,kind):
    from pptx.enum.shapes import MSO_SHAPE
    src=deck(tmp_path/"bands.pptx");p=Presentation(src);s=p.slides[0]
    target=s.shapes[1]
    def cover(left,width):
        o=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,left,target.top,width,target.height)
        o.name="Opaque foreground rectangle"
        o.fill.solid();o.fill.fore_color.rgb=RGBColor.from_string("3B3B3B");o.line.fill.background()
        return o
    if kind=="two-piece-cover":
        half=target.width//2
        cover(target.left,half);cover(target.left+half,target.width-half)
    else:
        o=cover(target.left,target.width if kind!="partial" else target.width//2)
        if kind=="behind":
            tree=o._element.getparent();tree.remove(o._element);tree.insert(2,o._element)
        if kind=="hidden":o._element.find("p:nvSpPr/p:cNvPr",N).set("hidden","1")
    p.save(src)
    out=tmp_path/"edit.pptx";result=run_request(Q,sources=[src],destination=out)
    if kind in ("complete","two-piece-cover"):
        assert result["status"]=="needs_input" and not out.exists()
        # Exact saved-name intent remains possible; ambiguity only affects
        # visible ordinal selection, not a user's explicit named target.
        exact=tmp_path/"exact.pptx"
        assert run_request('请把第1页形状“Arbitrary 3”的填充色改成 #E57532。',sources=[src],destination=exact)["status"]=="succeeded"
    else:
        assert result["status"]=="succeeded" and out.exists()


@pytest.mark.parametrize("color,word,vertical,direction",
    [("1C8248","绿色",True,"左向右"),("C62D28","红色",False,"上往下"),
     ("EA8B23","橙色",True,"右往左")])
def test_different_plain_editor_authored_palettes_not_sample_specific(tmp_path,color,word,vertical,direction):
    src=deck(tmp_path/"device.pptx",vertical=vertical,reverse=True)
    p=Presentation(src)
    for n in p.slides[0].shapes:
        if n.name.startswith("Arbitrary"):n.fill.fore_color.rgb=RGBColor.from_string(color)
    p.save(src);out=tmp_path/"changed.pptx"
    q=Q.replace("蓝色",word).replace("上往下",direction)
    result=run_request(q,sources=[src],destination=out)
    assert result["status"]=="succeeded"
    check=Presentation(out)
    expected="Arbitrary 2" if direction=="右往左" else "Arbitrary 3"
    assert [n.name for n in check.slides[0].shapes if n.fill.fore_color.rgb==RGBColor.from_string(TARGET)]==[expected]
