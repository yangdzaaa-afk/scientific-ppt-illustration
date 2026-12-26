# SPDX-License-Identifier: MIT
"""Synthetic source-bound entry checks. Only the private host calls are stand-ins."""
from pathlib import Path
from zipfile import ZipFile
import json

import pytest
from PIL import Image, ImageDraw

from test_figure_sync import sample
import figure_sync
from peer_sync_request import bind, PEER, SYNC, route_for
from scientific_ppt import main, run_request, plan_request

UPDATE = "用我指定的已保存主图 PPT 更新 Word 中的 Scheme 1 和 Figure 1"
PREP = UPDATE + "，先看原图和局部，正文、图注和 SI 别动。"
STYLE = "参照 c.opju 和 f.opju 两个同类单层线图的实际绘图区、字号和线宽调整 new-a.opju，另存为新 OPJU。"
digest = figure_sync.digest


def approve(sha):
    return UPDATE + "，已查看全图和局部，批准生成候选稿，审阅指纹 SHA256=" + sha


def cli(request, paths, dest, capsys, host=False):
    main(["--execute","--brief","--request",request,"--output",str(dest),
          *[x for p in paths for x in ("--source",str(p))], *(["--allow-host"] if host else [])])
    text = capsys.readouterr().out
    assert len(text.encode()) < 14500 and "iVBORw0KGgo" not in text
    return json.loads(text)


def fake_render(deck, out, *, page_widths):
    """PIL replay only: mimic synthetic slide's original full image plus a mark."""
    out.mkdir()
    for i, width in page_widths.items():
        with Image.open(deck.parent / f"in-{i-1}.png") as source:
            img = source.convert("RGB")
        assert img.width == width
        ImageDraw.Draw(img).rectangle((100,1000,500,1070), fill="#90cbbb", outline="black", width=4)
        img.save(out / f"page-{i}.png")
    return dict(host="synthetic PIL stand-in; NOT Windows", source_sha256=digest(deck),
                visual_export="pass", output_dir=str(out), pages=[f"page-{i}.png" for i in page_widths])


def test_public_entry_review_and_approved_candidate(tmp_path, capsys, monkeypatch):
    d,f,labels,folder = sample(tmp_path)
    original = [digest(d),digest(f)]
    monkeypatch.setattr(figure_sync,"review",fake_render)
    result = cli(PREP,[f,d],folder,capsys,True)
    assert (result["status"],result["route"]) == ("succeeded",SYNC)
    report = result["result"]["metadata"]["report"]
    assert report["visual_status"] == "unconfirmed" and not report["candidate_written"]
    receipt=folder/"review.json"; record=json.loads(receipt.read_bytes())
    assert record["pins"] == original and record["inputs"] == {"word":str(d),"pptx":str(f)}
    assert record["host"]["output_dir"]==str(folder/"slides")
    assert digest(receipt)==report["review_sha256"] and len(record["preview_sha256"])==20
    assert [p["label"] for p in report["images"]]==labels
    assert {path.relative_to(folder).as_posix() for path in folder.rglob("*.png")}==set(record["preview_sha256"])
    assert report["input_sha256"] == {"word":digest(d),"pptx":digest(f)}
    for pair in report["images"]:
        assert pair["old_sha256"]==digest(folder/pair["old"]) and pair["new_sha256"]==digest(folder/pair["new"])
    for name,sha in record["preview_sha256"].items():
        assert digest(folder/name)==sha
    assert not (folder/"candidate.docx").exists()
    sha=report["review_sha256"]; paths=[receipt,d,f]; dst=folder/"candidate.docx"
    monkeypatch.setattr(figure_sync,"review",lambda *a,**kw:pytest.fail("candidate must be host-free"))
    for q,used,h in [(approve(sha).replace("已查看全图和局部，",""),paths,False),
        (approve(sha).replace("批准生成候选稿，",""),paths,False),
        (approve("0"*64),paths,False),(approve(sha),paths,True),(approve(sha),[d,f],False),
        (approve(sha).replace("Scheme 1 和 Figure 1","Figure 1 和 Scheme 1"),paths,False),
        (approve(sha)+"，同时改写引言",paths,False),
        (PREP,paths,False)]:
        res=run_request(q,sources=used,destination=dst,allow_host=h)
        assert res["status"]!="succeeded" and not dst.exists()
    for path in [folder/"old-2-roi-1.png", folder/"slides/page-1.png", d, f]:
        saved=path.read_bytes()
        try:
            path.write_bytes(saved+b"changed")
            assert run_request(approve(sha),sources=paths,destination=dst)["status"]!="succeeded"
            assert not dst.exists()
        finally:
            path.write_bytes(saved)
    result=cli(approve(sha),paths,dst,capsys)
    assert result["status"]=="succeeded" and not result["result"]["metadata"]["host_started"]
    assert result["result"]["metadata"]["report"]["word_render"]=="unconfirmed"
    with ZipFile(d) as old, ZipFile(dst) as new:
        assert set(old.namelist())==set(new.namelist())
        diff={n for n in old.namelist() if old.read(n)!=new.read(n)}
        assert diff-{"docProps/core.xml"} == {r["original_part"] for r in record["rows"]}
        assert old.read("word/document.xml")==new.read("word/document.xml")
        for row in record["rows"]:
            assert new.read(row["original_part"])==(folder/"slides"/f"page-{row['slide']}.png").read_bytes()
    assert [digest(d),digest(f)]==original and digest(receipt)==sha
    assert run_request(approve(sha),sources=paths,destination=dst)["status"]!="succeeded"


def test_prepare_rejects_unbound_or_unauthorized(tmp_path, monkeypatch):
    d,f,labels,folder=sample(tmp_path)
    monkeypatch.setattr(figure_sync,"review",lambda *a,**kw:pytest.fail("must not start host"))
    plan=plan_request(PREP,sources=[d,f])
    assert plan["route"]["route"]==SYNC and plan["source_binding"]["labels"]==labels
    assert run_request(PREP,sources=[d,f],destination=folder)["status"]!="succeeded"
    alias=tmp_path/"other.docx"; alias.write_bytes(d.read_bytes())
    for q,paths,extra in [(UPDATE+"，再改写题注",[d,f],{}),(UPDATE+"，不要用 PowerPoint",[d,f],{}),
        (UPDATE.replace("Scheme 1","Scheme 1a"),[d,f],{}),
        (UPDATE.replace("Figure 1","Figure 2"),[d,f],{}),
        (UPDATE.replace("Figure 1","Scheme 1"),[d,f],{}),
        (PREP,[d,f,alias],{}),(PREP,[d],{}),(PREP,[d,f],{"operations":[]}),
        (PREP,[d,f],{"renderer":"direct"}),(PREP,[d,f],{"assemble":True})]:
        result=run_request(q,sources=paths,destination=folder,allow_host=True,**extra)
        assert result["status"]!="succeeded" and not folder.exists(),q


def test_discovery_does_not_claim_generic_inspection_or_export():
    from test_word_xanes_report import Q
    for q in ["只核对 Word 和 PPT 中 Figure 1 的图号，不需要换成新版",
              "只核对 Word 和 PPT 中 Figure 1 的图号，不换图",
              "请将 PPT 的 Figure 1 导出成 PNG，再对照 Word 正文",
              "预览 Word 中的 Scheme 1 和 PPT 中的图注，不做修改",Q]:
        assert route_for(q) is None
        assert plan_request(q)["route"]["route"] not in {SYNC,PEER}
    assert plan_request(Q)["route"]["route"]=="word_xanes_briefing"


def test_explicit_range_only():
    paths=[Path("paper.docx"),Path("deck.pptx")]
    q="用 deck.pptx 更新 paper.docx 中的 Figure 2–4 和 Scheme 3"
    native="把主图 PPT 的 Figure 2 和 Scheme 3 同步到 Word 正文中"
    assert route_for(native)==SYNC and bind(SYNC,native,paths)["labels"]==["Figure 2","Scheme 3"]
    assert bind(SYNC,q,paths)["labels"]==["Figure 2","Figure 3","Figure 4","Scheme 3"]
    for bad in ["Figure 1a","图 1–99","Scheme 1 至 Figure 3","图 3 至图 1","Figure 1,2,3"]:
        with pytest.raises(ValueError):
            bind(SYNC,q.replace("Figure 2–4 和 Scheme 3",bad),paths)


def test_explicit_peer_host_and_placement_not_ppt_writeback(tmp_path, monkeypatch, capsys):
    import origin_peer_style
    target,c,f,deck=[tmp_path/x for x in ("new-a.opju","c.opju","f.opju","saved.pptx")]
    for path in (target,c,f,deck): path.write_bytes(path.name.encode())
    out=tmp_path/"matched.opju"; sources=[f,target,c]
    # No fake host should be reached before execution is explicitly authorized.
    calls=[]
    def style(t,file,refs,d=None):
        calls.append((t,refs,d));file.write_bytes(b"isolated mock output")
        inputs=[t,d] if d else [t,*map(Path,refs)]
        return dict(output_sha256=digest(file),sources=list(map(digest,inputs)),place_full_page_mm=[123,45])
    monkeypatch.setattr(origin_peer_style,"run",style)
    assert run_request(STYLE,sources=sources,destination=out)["status"]=="needs_input"
    for q in (STYLE.replace('c.opju','new-a.opju'), STYLE.replace('f.opju','c.opju'),
              STYLE.replace('c.opju','1a占位'), STYLE+"然后把 1a 换回 PPT",
              STYLE.replace('同类单层线图','来自不同图组的复合插图'), STYLE.replace('c.opju','@src0')):
        assert run_request(q,sources=sources,destination=out,allow_host=True)["status"]!="succeeded"
    assert not calls and not out.exists()
    r=cli(STYLE,sources,out,capsys,True)
    assert r["status"]=="succeeded" and calls==[(target,[str(c),str(f)],None)]
    assert not r["result"]["metadata"]["report"]["ppt_written"]
    assert r["result"]["metadata"]["report"]["place_full_page_mm"]==[123,45]
    q="按 saved.pptx 中的“1/C”和“1/fF”同组线图的实际绘图区调整 new-a.opju，另存新 OPJU。"
    assert run_request(q,sources=[target,deck],destination=tmp_path/"matched2.opju",allow_host=True)["status"]=="succeeded"
    assert calls[-1] == (target,["1/C","1/fF"],deck)
    for other in [q.replace("1/fF","3/fF"),q.replace("1/fF","1/inset"),q.replace("1/C","1/占位图")]:
        assert run_request(other,sources=[target,deck],destination=tmp_path/"bad.opju",allow_host=True)["status"]!="succeeded"
        assert not (tmp_path/"bad.opju").exists()


def test_natural_preview_focus_and_scope(tmp_path, monkeypatch, capsys):
    d,f,labels,folder = sample(tmp_path)
    monkeypatch.setattr(figure_sync,"review",fake_render)
    q = (f"{tmp_path} 里是仿真论文。用 figures.pptx 更新 main.docx 中的 Scheme 1 和 Figure 1，"
         "先看原图和局部，正文、图注和 SI 别动。仅允许私有 PowerPoint 验证，先不换图。"
         "先把审阅包放到这个目录下的新文件夹，简单告诉我晶面标注和放大圈原来有没有，附上审阅指纹。")
    nested = tmp_path/"other"
    nested.mkdir()
    for bad, dest in [(q,nested/"review"), (q.replace(str(tmp_path), "wrong-folder"), folder),
                      (q+"补画放大圈",folder),(q+"改写正文",folder),
                      (q.replace("原来有没有","全部删除"),folder)]:
        assert run_request(bad,sources=[d,f],destination=dest,allow_host=True)["status"] != "succeeded"
        assert not dest.exists()
    assert bind(SYNC, q.replace(str(tmp_path), tmp_path.name), [d,f]) == bind(SYNC, q, [d,f])
    with pytest.raises(ValueError):
        bind(SYNC, q.replace(str(tmp_path), tmp_path.name+"-old"), [d,f])
    result=cli(q,[f,d],folder,capsys,True)
    assert result["status"]=="succeeded"
    meta = result["result"]["metadata"]["report"]
    record = json.loads((folder/"review.json").read_bytes())
    assert record["visual_checks"] == meta["visual_checks"] == {"晶面标注":"unconfirmed","放大圈":"unconfirmed"}
    assert not meta["candidate_written"]
    assert bind(SYNC, UPDATE+"，先把审阅包放到指定的新文件夹，检查晶面标注和放大圈原来有没有，附上审阅指纹。",[d,f])["mode"]=="review"
    with pytest.raises(ValueError):
        bind(SYNC, approve(meta["review_sha256"])+"，检查放大圈原来有没有",[d,f,folder/"review.json"])

PPT_RETURN = '参照 base.pptx 中的“1/Left”和“1/Right”同组单层线图的实际绘图区、字号和线宽调整“1/Target”，只将该 Origin 图写回新 PPT 副本。'


def test_peer_ppt_return_is_explicit_and_single_scope(tmp_path, monkeypatch, capsys):
    import origin_peer_style
    deck = tmp_path/"base.pptx"
    deck.write_bytes(b"test fixture")
    target = tmp_path/"result.pptx"
    calls = []

    def stub(source, dest, panel, refs, pin):
        calls.append((source, dest, panel, refs, pin))
        dest.write_bytes(b"fixture only")
        return dict(stage="peer_ppt", target_panel=panel, ppt_written=True, activation="not tested",
                    edit_writeback="not tested", output_sha256=digest(dest))

    monkeypatch.setattr(origin_peer_style, "return_to_deck", stub)
    for bad in (PPT_RETURN.replace("1/Left", "1/Target"), PPT_RETURN.replace("1/Right", "2/Right"),
                PPT_RETURN.replace("1/Left", "1/Right"), PPT_RETURN.replace("Left", "inset1"),
                PPT_RETURN.replace("1/Left", "Left"), PPT_RETURN + "同时改数据。",
                PPT_RETURN.replace("副本", "原件"), PPT_RETURN.replace("只将", "不要将")):
        with pytest.raises(ValueError):
            bind(PEER,bad,[deck])
    assert run_request(PPT_RETURN,sources=[deck],destination=target)["status"]=="needs_input"
    for p in [deck, tmp_path/"wrong.opju"]:
        assert run_request(PPT_RETURN,sources=[deck],destination=p,allow_host=True)["status"]!="succeeded"
    assert not calls
    r = cli(PPT_RETURN,[deck],target,capsys,True)
    assert calls == [(deck,target,"1/Target",["1/Left","1/Right"],digest(deck))]
    assert r["result"]["metadata"]["report"]["activation"] == "not tested"


def test_peer_return_refuses_wrong_source_and_unknown_target_before_host(tmp_path, monkeypatch):
    import origin_peer_style as peer
    from test_origin_grouped_ole_delivery import DECK
    dest = tmp_path/"new.pptx"
    monkeypatch.setattr(peer,"origin_session",lambda:pytest.fail("must not start Origin"))
    for key,pin in [("1/xanes","0"*64),("1/unknown",digest(DECK))]:
        with pytest.raises(ValueError,match="changed|Unknown"):
            peer.return_to_deck(DECK,dest,key,["1/edge","1/exafs"],pin)
    assert not dest.exists()
    assert peer._page_slot([1,2,80,60],[60,50]) == [11,7,60,50]
    for size in [[81,50],[50,61],[float("nan"),5]]:
        with pytest.raises(ValueError):
            peer._page_slot([1,2,80,60],size)
