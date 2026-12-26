# SPDX-License-Identifier: MIT
import json
import hashlib
import os
import sys
from pathlib import Path
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image
from docx import Document

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL/'scripts'))
from manuscript_lint_brief import compact
from reference_observations import inspection_scope, observe
from reference_reconstruction import inspect_reference
from scientific_ppt import main, run_request
from readonly_report_file import save

Q = "只读核查正文和 SI 的图表交叉引用，检查 REF 域和书签，不修改任何文档。"


def test_compact_only_confirmed_repetitions_and_keep_complete_exception_records():
    passed = [{"status":"exact_caption", "paragraph":i} for i in range(19)]
    unusual=[{"status":v,"paragraph":40+i,"label":"S1"} for i,v in enumerate(("parent_only_unverified","not_found","ambiguous","future_status"))]
    native=[{"status":"saved_text_matches","paragraph":i} for i in range(15)]
    diff={"status":"caption_kind_mismatch","target_sequence_kind":"Table","saved_value":"1"}
    report={"schema":"scientific-manuscript-lint-v1","status":"review","source_sha256":"x","summary":{"errors":1},
            "citation_bindings":passed+unusual, "findings":[{"severity":"error","paragraph":40}],
            "native_word_references":{"fields":native+[diff],"counts":{"saved_text_matches":15,"caption_kind_mismatch":1},"unbalanced_fields":1,"scope":"same saved file only"},
            "cross_document_duplicate_captions":[{"label":"S1"}],"rule_coverage":{"pending":["author scope"]}}
    report["companion"]=deepcopy(report);report["companion"]["source_sha256"]="y"
    before=deepcopy(report)
    r=compact(report);assert report==before
    for doc,full in ((r,report),(r["companion"],report["companion"])):
        assert doc["schema"]=="scientific-manuscript-lint-brief-v1" and "citation_bindings" not in doc
        assert doc["source_sha256"]==full["source_sha256"] and doc["findings"]==full["findings"]
        assert doc["rule_coverage"]==full["rule_coverage"] and doc["cross_document_duplicate_captions"]==full["cross_document_duplicate_captions"]
        cit=doc["citation_bindings_brief"]
        assert cit["total"]==23 and cit["by_status"]["exact_caption"]==19
        assert cit["all_other_rows"]==unusual and cit["omitted_matching_rows"]+len(cit["examples"])==19
        n=doc["native_word_references"];assert n["counts"]==full["native_word_references"]["counts"] and n["unbalanced_fields"]==1 and n["scope"]
        assert n["fields_brief"]["all_other_rows"]==[diff] and n["fields_brief"]["by_status"]["saved_text_matches"]==15
    small={**report,"citation_bindings":unusual,"native_word_references":{}}
    small.pop("companion")
    assert compact(small) is small


def test_exact_new_json_is_exported_once_and_sources_are_untouched(tmp_path,capsys):
    docs=[];hs=[]
    for name,prefix in [('main',''),('si','S')]:
        d=Document();d.add_paragraph(f'Figure {prefix}1. Test caption.',style='Caption')
        for _ in range(21):d.add_paragraph(f'See Figure {prefix}1.')
        d.add_paragraph('See Figure 999.')
        f=tmp_path/(name+'.docx');d.save(f);docs.append(f);hs.append(f.read_bytes())
    args=['--brief','--execute','--request',Q,'--source',str(docs[0]),'--source',str(docs[1])]
    main(args);brief=json.loads(capsys.readouterr().out);assert set(tmp_path.iterdir())==set(docs)
    dest=tmp_path/'records.json';main(args+['--audit-json',str(dest)])
    r=json.loads(capsys.readouterr().out)
    assert r['result']==brief['result'] and r['audit_json']['sha256']==hashlib.sha256(dest.read_bytes()).hexdigest()
    inner=run_request(Q,sources=docs)['artifacts']['result_1']['metadata']['report']
    assert json.loads(dest.read_bytes())==inner
    assert [f.read_bytes() for f in docs]==hs
    with pytest.raises(SystemExit):main(args+['--audit-json',str(dest)])
    assert json.loads(dest.read_bytes())==inner
    for suffix in (['--output',str(tmp_path/'should-not-exist.docx')],['--allow-host']):
        with pytest.raises(SystemExit):main(args+['--audit-json',str(tmp_path/'unused.json'),*suffix])
    assert not (tmp_path/'unused.json').exists() and not (tmp_path/'should-not-exist.docx').exists()


def test_missing_execution_never_writes_report_and_no_symlink_overwrite(tmp_path,capsys):
    requested=tmp_path/'unused.json'
    with pytest.raises(SystemExit):main(['--brief','--execute','--request',Q,'--audit-json',str(requested)])
    assert not requested.exists()
    old=tmp_path/'old';old.write_text('keep');link=tmp_path/'link.json';link.symlink_to(old)
    with pytest.raises(ValueError):save(link,{"bad":True})
    assert old.read_text()=='keep'
    with pytest.raises(ValueError):save(tmp_path/'old.docx',{})
    with pytest.raises(ValueError):save(tmp_path/'nonexistent'/'old.json',{})


def test_observation_nested_exception_parallel_and_measure_identity():
    calls=[]
    def measure(b):calls.append(b);return {'record':[b]}
    with inspection_scope():
        x=observe(b'a',measure);x['record'].append(b'mutated')
        assert observe(b'a',measure)=={'record':[b'a']} and calls==[b'a']
        assert observe(b'a',lambda _: {'different':1})=={'different':1}
        with pytest.raises(RuntimeError):
            with inspection_scope():
                observe(b'b',measure);raise RuntimeError
        def other(_):
            with inspection_scope():
                return (observe(b'a',measure),observe(b'a',measure))
        with ThreadPoolExecutor(max_workers=2)as pool:
            assert len(list(pool.map(other,range(2))))==2
        assert calls.count(b'a')==3
    observe(b'a',measure);observe(b'a',measure)
    assert calls.count(b'a')==5


def test_same_size_mtime_changed_bytes_invalidate_pixel_observation(tmp_path,monkeypatch):
    import reference_reconstruction as rr
    f=tmp_path/'plot.png';img=Image.new('RGB',(64,64),'white');img.save(f,compress_level=0)
    first_bytes=f.read_bytes();stamp=f.stat().st_mtime_ns;real=rr.decompose;calls=[]
    def tracked(data):calls.append(1);return real(data)
    monkeypatch.setattr(rr,'decompose',tracked)
    with inspection_scope():
        first=inspect_reference(f);first['scene_candidates']['requires_review']=False
        assert inspect_reference(f)['scene_candidates']['requires_review'] and len(calls)==1
        img.putpixel((25,24),(20,80,12));img.save(f,compress_level=0)
        assert f.stat().st_size==len(first_bytes)
        os.utime(f,ns=(stamp,stamp))
        changed=inspect_reference(f);assert changed['sha256']==hashlib.sha256(f.read_bytes()).hexdigest()!=first['sha256']
        assert len(calls)==2
    inspect_reference(f);assert len(calls)==3
