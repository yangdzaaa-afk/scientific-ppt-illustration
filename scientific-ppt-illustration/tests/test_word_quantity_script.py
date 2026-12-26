# SPDX-License-Identifier: MIT
"""Do not read raised or lowered scientific glyphs as extra baseline digits."""
import json
from decimal import Decimal
from pathlib import Path
import sys
from docx import Document
from docx.enum.style import WD_STYLE_TYPE as Style
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import Workbook
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from manuscript_quantities import compare_measured_value
from scientific_ppt import main


def node(tag, **attrs):
    n=OxmlElement("w:"+tag)
    for k,v in attrs.items(): n.set(qn("w:"+k),v)
    return n


def styled(d, p, text, level, mode):
    r=p.add_run(text)
    if mode=="direct":
        r._r.get_or_add_rPr().append(node("vertAlign",val=level))
    else:
        key="Base"+level
        if key not in d.styles:
            base=d.styles.add_style(key,Style.CHARACTER);base.element.get_or_add_rPr().append(node("vertAlign",val=level))
            child=d.styles.add_style("Leaf"+level,Style.CHARACTER);child.base_style=base
        r.style="Leaf"+level
    return r


def obs(tmp_path,d,value=12,unit="mA",**loc):
    d.save(tmp_path/"main.docx")
    return compare_measured_value(value,unit,[{"document":"main",**(loc or {"prefix":"Value: "})}],
                                 root=tmp_path,documents={"main":{"source":"main.docx"}})["observations"][0]


def uncertain(row,level):
    assert row["status"]=="unverified_word_quantity_script"
    assert row["script"]["level"]==level and not {"value","converted","difference","raw"} & row.keys()


@pytest.mark.parametrize("level",["superscript","subscript"])
@pytest.mark.parametrize("mode",["direct","inherited"])
def test_positional_digit_is_not_a_baseline_digit(tmp_path,mode,level):
    d=Document();p=d.add_paragraph("Value: 1");styled(d,p,"2",level,mode);p.add_run(" mA.")
    uncertain(obs(tmp_path,d),level)


@pytest.mark.parametrize("mode",["direct","inherited"])
def test_full_scientific_exponent_unit_and_electrode(tmp_path,mode):
    d=Document();p=d.add_paragraph("Value: 1 × 10");styled(d,p,"−2","superscript",mode)
    p.add_run(" V s");styled(d,p,"−1","superscript",mode);p.add_run(".")
    r=obs(tmp_path,d,10,"mV/s");assert r["status"]=="found" and Decimal(r["converted"])==10
    d=Document();p=d.add_paragraph("Value: 850 mV");styled(d,p,"RH","subscript",mode)
    styled(d,p,"E","subscript",mode);p.add_run(".")
    r=obs(tmp_path,d,850,"mV vs RHE");assert r["status"]=="found" and r["unit"]=="mVRHE"


def test_exact_native_label_is_not_the_quantity(tmp_path):
    d=Document();p=d.add_paragraph("H");styled(d,p,"2","subscript","inherited");p.add_run("O value: 12 mA; ")
    styled(d,p,"2","superscript","inherited");p.add_run(" text ")
    styled(d,p,"other","superscript","inherited")
    assert obs(tmp_path,d,prefix="H₂O value: ",suffix="; ²")["status"]=="found"


def test_word_visibility_and_structure_remain_first(tmp_path):
    d=Document();p=d.add_paragraph("Value: 1");styled(d,p,"2","superscript","inherited").font.hidden=True
    p.add_run(" mA");assert obs(tmp_path,d)["status"]=="unverified_word_quantity_visibility"
    p._p.append(node("fldSimple",instr="REF extra_unit"))
    assert obs(tmp_path,d)["status"]=="unverified_word_quantity_boundary"


@pytest.mark.parametrize("kind",["partial_exponent","raised_unit","partial_electrode","double_raised"])
def test_a_supported_dimension_does_not_excuse_wrong_script_geometry(tmp_path,kind):
    d=Document();p=d.add_paragraph("Value: 12 ")
    if kind=="partial_exponent":
        p.add_run("mA cm");styled(d,p,"−","superscript","inherited");p.add_run("2.");unit="mA/cm2"
    elif kind=="raised_unit":
        styled(d,p,"m","superscript","inherited");p.add_run("A.");unit="mA"
    elif kind=="partial_electrode":
        p.add_run("mV");styled(d,p,"R","subscript","inherited");p.add_run("HE.");unit="mV vs RHE"
    else:
        p.add_run("mA/cm");styled(d,p,"²","superscript","inherited");p.add_run(".");unit="mA/cm2"
    uncertain(obs(tmp_path,d,12,unit),"subscript" if kind=="partial_electrode" else "superscript")


def test_direct_baseline_beats_style_not_rprchange(tmp_path):
    d=Document();p=d.add_paragraph("Value: 1");r=styled(d,p,"2","superscript","inherited");pr=r._r.get_or_add_rPr()
    pr.append(node("vertAlign",val="baseline"));hist=node("rPrChange",id="8",author="Collaborator")
    old=node("rPr");old.append(node("vertAlign",val="subscript"));hist.append(old);pr.append(hist);p.add_run(" mA.")
    assert obs(tmp_path,d)["status"]=="found"


@pytest.mark.parametrize("kind",["unknown","duplicate","conditional"])
def test_unproven_alignment_is_never_plain_table_digit(tmp_path,kind):
    d=Document();tb=d.add_table(2,1);tb.cell(0,0).text="Current (mA)";p=tb.cell(1,0).paragraphs[0];r=p.add_run("12")
    if kind=="conditional":
        st=d.styles.add_style("First",Style.TABLE);tb.style=st
        region=node("tblStylePr",type="firstRow");rp=node("rPr");rp.append(node("vertAlign",val="subscript"));region.append(rp);st.element.append(region)
    else:
        pr=r._r.get_or_add_rPr();pr.append(node("vertAlign",val="wrong" if kind=="unknown" else "baseline"))
        if kind=="duplicate":pr.append(node("vertAlign",val="subscript"))
    out=obs(tmp_path,d,table=1,row=2,column=1,unit_row=1);uncertain(out,"unresolved");assert out["cell_role"]=="value"


def test_actual_joint_entry_retains_source_and_warns_only_one_doc(tmp_path,capsys):
    w=Workbook();w.active.append(["Current (mA)"]);w.active.append([12]);w.save(tmp_path/"ref.xlsx")
    for k in ("main","si"):
        d=Document();p=d.add_paragraph("Value: 1")
        if k=="main":styled(d,p,"2","superscript","inherited")
        else:p.add_run("2")
        p.add_run(" mA.");d.save(tmp_path/(k+".docx"))
    m={"documents":{k:{"source":k+".docx"} for k in ("main","si")},"sources":{"raw":"ref.xlsx"},"objects":{"control":{"inputs":["raw"]}},
       "quantities":[{"id":"v","reference":{"source":"raw","sheet":"Sheet","cell":"A2","unit_cell":"A1"},
                      "observations":[{"document":k,"prefix":"Value: "} for k in ("main","si")]}]}
    path=tmp_path/"review.json";path.write_text(json.dumps(m));before={f:f.read_bytes() for f in tmp_path.iterdir()};out=tmp_path/"full.json"
    main(["--request","把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值","--source",str(path),"--execute","--brief","--audit-json",str(out)])
    b=json.loads(capsys.readouterr().out);assert b["status"]=="succeeded" and not b["result"]["metadata"]["host_started"]
    q=json.loads(out.read_bytes())["checks"]["quantities"][0];assert q["status"]=="review"
    uncertain(q["observations"][0],"superscript");assert q["observations"][1]["status"]=="found"
    assert all(f.read_bytes()==v for f,v in before.items())


@pytest.mark.parametrize("val",["8","-3","unknown","0"])
def test_explicit_position_is_not_proof_of_a_semantic_exponent(tmp_path,val):
    d=Document();p=d.add_paragraph("Value: 1");r=p.add_run("2");s=d.styles.add_style("Shift",Style.CHARACTER)
    s.element.get_or_add_rPr().append(node("position",val="-3"));r.style=s
    r._r.get_or_add_rPr().append(node("position",val=val));p.add_run(" mA.")
    o=obs(tmp_path,d)
    uncertain(o,{"0":"offset_reset_unverified","unknown":"unresolved"}.get(val,"nonzero_offset"))
    assert o["script"]["property"]=="w:position"


def test_plain_zero_shift_is_not_a_script(tmp_path):
    d=Document();p=d.add_paragraph("Value: 1");r=p.add_run("2")
    r._r.get_or_add_rPr().append(node("position",val="0"));p.add_run(" mA.")
    assert obs(tmp_path,d)["status"]=="found"


def test_format_resolution_is_shared_for_all_observations(tmp_path,monkeypatch):
    from word_quantity_visibility import WordQuantityVisibility
    original=WordQuantityVisibility.run_state;calls=[]
    def counted(self,context,run):
        calls.append(run)
        return original(self,context,run)
    monkeypatch.setattr(WordQuantityVisibility,"run_state",counted)
    d=Document();p=d.add_paragraph("Value: ");p.add_run("12 mA.");d.save(tmp_path/"same.docx")
    select={"document":"main","prefix":"Value: "}
    out=compare_measured_value(12,"mA",[select]*5,root=tmp_path,documents={"main":{"source":"same.docx"}})
    assert out["status"]=="found" and len(calls)==2
