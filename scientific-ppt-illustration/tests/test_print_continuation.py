# SPDX-License-Identifier: MIT
"""A saved *candidate*, not an arbitrary existing output, can be used for a print-only retry."""
import json
import sys
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest
from pptx import Presentation

PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG/"scripts"))
from scientific_ppt import run_request, _brief_result
from test_scene_workflow import SIMPLE_SCENE

Q = "用场景 JSON 编译出可编辑 PPTX，然后把幻灯片按 90 mm 宽导出 PDF 和 300 dpi PNG"
H = lambda p: sha256(p.read_bytes()).hexdigest()


def start(root, *, directory=False, text=Q):
    src=root/"scene.json";src.write_text(json.dumps(SIMPLE_SCENE))
    dest=root/("round1" if directory else "plate.pptx")
    deck=dest/"candidate.pptx" if directory else dest
    with patch("figure_print.print_figures",side_effect=RuntimeError("test: print unavailable")) as printer:
        r=run_request(text,sources=[src],destination=dest,allow_host=True)
        assert r["status"]=="failed" and printer.call_count==1
    rec=deck.with_suffix(".print-input.json")
    assert r["print_continuation"]["pptx_sha256"]==H(deck) and rec.is_file()
    assert Presentation(deck).slides[0].shapes
    return src,dest,deck,rec


@pytest.mark.parametrize("directory",[False,True])
def test_retry_uses_preserved_candidate_and_current_host_consent(tmp_path,directory):
    src,dest,deck,rec=start(tmp_path,directory=directory)
    prior={p:(H(p),p.stat().st_mtime_ns) for p in [src,deck,rec]}
    with patch("scene_delivery.compile_scene_ir",side_effect=AssertionError("producer ran twice")) as producer,patch(
            "figure_print.print_figures",side_effect=RuntimeError("test: native renderer unavailable")) as host:
        pending=run_request(Q,sources=[src],destination=dest)
        assert pending["status"]=="needs_input" and not host.called
        assert pending["print_continuation"]["reused_pptx"] is True
        r=run_request(Q,sources=[src],destination=dest,allow_host=True)
        assert r["status"]=="failed" and host.call_count==1 and not producer.called
        assert r["nodes"][2]["attempts"]==0 and r["nodes"][3]["attempts"]==1
        assert host.call_args.args[0]==deck and host.call_args.kwargs==dict(slides=None,width_mm=90.,formats=("pdf","png"),dpi=300)
        assert r["nodes"][3]["error"].endswith("native renderer unavailable")
    assert r["requested_deliverables"][1]=={"kind":"print_exports","status":"failed","path":None}
    assert _brief_result(r)["print_continuation"]["manual_print"]["argv"][-4:]==["--dpi","300","--width-mm","90.0"]
    assert all((H(p),p.stat().st_mtime_ns)==info for p,info in prior.items())


@pytest.mark.parametrize("what",["edited-source","edited-candidate","edited-request","removed-receipt",
                                 "malformed","large","injected","spliced-pin","receipt-symlink","deck-symlink","folder-symlink"])
def test_unmatched_or_untrusted_output_not_promoted(tmp_path,what):
    src,dest,deck,rec=start(tmp_path,directory=what=="folder-symlink");q=Q
    if what=="edited-source":src.write_text(json.dumps(SIMPLE_SCENE,indent=3))
    if what in {"edited-candidate","spliced-pin"}:
        p=Presentation(deck);p.slides.add_slide(p.slide_layouts[6]);p.save(deck)
    if what=="spliced-pin":
        data=json.loads(rec.read_text());data["pptx_sha256"]=H(deck);rec.write_text(json.dumps(data))
    if what=="edited-request":q=q.replace("用场景 JSON 编译出","请用场景 JSON 编译出")
    if what=="removed-receipt":rec.unlink()
    if what=="malformed":rec.write_text("not-json")
    if what=="large":rec.write_text("X"*1200)
    if what=="injected":
        d=json.loads(rec.read_text());d["destination"]="unrelated";rec.write_text(json.dumps(d))
    if what in {"receipt-symlink","deck-symlink","folder-symlink"}:
        target={"receipt-symlink":rec,"deck-symlink":deck,"folder-symlink":dest}[what]
        moved=tmp_path/"moved";target.rename(moved)
        try:target.symlink_to(moved,target_is_directory=what=="folder-symlink")
        except OSError:pytest.skip("symlinks unavailable")
    before=H(deck)
    with patch("figure_print.print_figures") as host,patch("scene_delivery.compile_scene_ir") as producer:
        r=run_request(q,sources=[src],destination=dest,allow_host=True)
        assert r["status"]=="needs_input" and r["print_continuation"]["state"]=="not_resumable"
        assert not host.called and not producer.called and "result_1" not in r["artifacts"]
        assert H(deck)==before


def test_failed_first_stage_never_issues_continuation_and_unknown_deck_is_preserved(tmp_path):
    src=tmp_path/"bad.json";src.write_text('{"not_a_scene":true}')
    out=tmp_path/"result.pptx"
    r=run_request(Q,sources=[src],destination=out,allow_host=True)
    assert r["status"]=="failed" and "print_continuation" not in r and not out.exists()
    p=Presentation();p.slides.add_slide(p.slide_layouts[6]);p.save(out);pin=H(out)
    with patch("figure_print.print_figures") as host:
        r=run_request(Q,sources=[src],destination=out,allow_host=True)
    assert r["status"]=="needs_input" and not host.called and H(out)==pin
    assert not out.with_suffix(".print-input.json").exists()


@pytest.mark.parametrize("kind",["render-ok","wrong-deck","wrong-page","missing-product"])
def test_only_checked_resume_outputs_can_succeed(tmp_path,kind):
    src,dest,deck,_=start(tmp_path);pin=H(deck)
    def print_adapter(source,directory,**options):
        assert options["formats"]==("png",) and options["width_mm"]==88 and source==deck
        directory.mkdir();path=directory/"page-1.png";path.write_bytes(b"test-only product")
        fsha=H(path)
        row={"format":"test-only","source_sha256":"0"*64 if kind=="wrong-deck" else pin,
             "pages":[{"slide":2 if kind=="wrong-page" else 1,"files":{"png":{"sha256":fsha}}}]}
        (directory/"print.json").write_text(json.dumps(row))
        if kind=="missing-product":path.unlink()
        return {"renderer":"protocol test; not Office"}
    # A corrected downstream scope is authorized by this new request. The
    # producer and original inputs are still pinned and must not run again.
    q=Q.replace("90 mm","88 mm").replace("PDF 和 300 dpi PNG","300 dpi PNG")
    with patch("figure_print.print_figures",side_effect=print_adapter) as host,patch("scene_delivery.compile_scene_ir") as producer:
        r=run_request(q,sources=[src],destination=dest,allow_host=True)
        assert host.call_count==1 and not producer.called
    assert (r["status"]=="succeeded")== (kind=="render-ok")
    if kind!="render-ok":
        assert not r["deliverable_ready"] and r["requested_deliverables"][1]["path"] is None
        stale=(deck.with_suffix(".print")/"print.json");prior=H(stale)
        with patch("figure_print.print_figures") as host:
            retry=run_request(q,sources=[src],destination=dest,allow_host=True)
        assert not host.called and retry["status"]=="needs_input" and H(stale)==prior
        assert retry["print_continuation"]["state"]=="print_to_new_directory"
    assert H(deck)==pin


def test_bad_export_syntax_does_not_half_create_a_candidate(tmp_path):
    src=tmp_path/"scene.json";src.write_text(json.dumps(SIMPLE_SCENE));deck=tmp_path/"plot.pptx"
    q=Q.replace("90 mm 宽","90 mm 宽、120 mm 宽")
    r=run_request(q,sources=[src],destination=deck,allow_host=True)
    assert r["status"]=="needs_input" and not deck.exists()
    assert "印刷参数" in str(r["action_registry"]["missing_parameters"])


def test_real_cif_wrong_print_page_does_not_remake_crystal_or_lose_sidecar(tmp_path):
    from test_scene_compiler_entry import HIGH_SYMMETRY_CIF
    q="用 VESTA 风格显示这个 CIF 的周期晶胞，标出 (100) 晶面，然后把 PPTX 第 2 页按 85 mm 宽导出 PDF"
    deck=tmp_path/"NaCl.pptx"; rec=deck.with_suffix(".print-input.json")
    a=run_request(q,sources=[HIGH_SYMMETRY_CIF],destination=deck,allow_host=True)
    assert a["status"]=="failed" and "existing one-based slides" in a["nodes"][3]["error"]
    side=deck.with_suffix(".sidecar.json");pin=H(deck);assert json.loads(rec.read_text())["sidecar_sha256"]==H(side)
    assert "页" in a["print_continuation"]["message"]
    with patch("figure_print.print_figures",side_effect=RuntimeError("test: no host")) as printer:
        b=run_request(q.replace("第 2 页","第 1 页"),sources=[HIGH_SYMMETRY_CIF],destination=deck,allow_host=True)
        assert b["nodes"][2]["attempts"]==0 and b["nodes"][3]["error"].endswith("no host")
        assert printer.call_args.kwargs["slides"]==[1]
        side.write_bytes(side.read_bytes()+b" ")
        c=run_request(q,sources=[HIGH_SYMMETRY_CIF],destination=deck,allow_host=True)
        assert c["status"]=="needs_input" and not c["artifacts"].get("result_1")
        assert printer.call_count==1
        splice=json.loads(rec.read_text());splice["sidecar_sha256"]=None;rec.write_text(json.dumps(splice))
        c=run_request(q,sources=[HIGH_SYMMETRY_CIF],destination=deck,allow_host=True)
        assert c["status"]=="needs_input" and printer.call_count==1
    assert H(deck)==pin
