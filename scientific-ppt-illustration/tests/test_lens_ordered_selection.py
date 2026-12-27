# SPDX-License-Identifier: MIT
"""Keep explicit series selection and delivery promises intact through the user-facing route."""
from pathlib import Path
import sys
from unittest.mock import patch
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import run_request
from route_support import _lens_columns, _lens_handoff, ExplicitLensWindowError

PREFIX="在 Origin 中将 XANES 的"
END="作可拖动联动放大，能量范围 8980 至 8982 eV。"
HEADERS=["Energy (eV)", "near", "unused", "high"]
@pytest.fixture
def source(tmp_path):
    f=tmp_path/"source.csv"
    f.write_text(",".join(HEADERS)+"\n"+
                 "\n".join(f"{x},{1+k},{90000+k},{100+k}" for k,x in enumerate(range(8979,8984)))+"\n")
    return f


@pytest.mark.parametrize("selector",["第4列和第2列","第４、２列","第四列与第二列","columns 4 and 2","column 4, column 2"])
def test_order_and_all_selected_limits_reach_real_prehost_entry(source,selector):
    seen=[]
    def stop(path, output, region, window, **opts):
        assert path==source
        seen.append((opts.get("columns"),region))
        raise ValueError("stop before creating a native project")
    before=source.read_bytes()
    with patch("origin_lens.build",side_effect=stop):
        run_request(PREFIX+selector+END,sources=[source],destination=source.with_suffix(".opju"),allow_host=True)
    assert len(seen)==1 and seen[0][0]==[0,3,1]
    # 2..103 in the selected slice; the unrelated channel at >90,000 is excluded.
    assert seen[0][1]==pytest.approx([8980,8982,2-(103-2)*.06,103+(103-2)*.06])
    assert source.read_bytes()==before and not source.with_suffix(".opju").exists()


@pytest.mark.parametrize("selector",["第2列和第3列及第9列","第2列和第2列","第1列和第2列","除第2列外","第2列到第4列",
                                     "第2至4列","第2列和第A列","column 2 as the reference","columns 2, 10","columns 2 to 4","columns 2 through 4","第2列不要用、第3列做参考","第2列不画","第2列做主图，第4列做另一图"])
def test_unbound_columns_never_get_partially_selected(selector):
    with pytest.raises(ExplicitLensWindowError):_lens_columns(selector,HEADERS,"source.csv")


def test_first_x_clause_and_quoted_literals_do_not_become_y_selections():
    assert _lens_columns("columns 4, 2, and 3",HEADERS,"source.csv")==[0,3,1,2]
    assert _lens_columns("第1列为 X，画第4列与第2列，图题“第3列”",HEADERS,"source.csv")==[0,3,1]
    assert _lens_columns("只放大近边，标为“第3列”",HEADERS,"source.csv") is None


@pytest.mark.parametrize("suffix,missing",[
    ("并作为可编辑 Origin 对象嵌入新建 PPT","嵌入 PPT 的 Origin OLE"),
    ("将曲线原生分组，组内批量换色","原生曲线组"),
    ("保留原生曲线组和 PPT 中的 OLE","原生曲线组、嵌入 PPT 的 Origin OLE")])
def test_no_partial_native_build_even_with_host_authorized(source,suffix,missing):
    q=PREFIX+"全部曲线"+END+suffix
    for dest in (source.with_suffix(".opju"),source.parent/"bundle"):
        with patch("origin_lens.build") as build:
            state=run_request(q,sources=[source],destination=dest,allow_host=True)
            assert state["status"]=="needs_input" and missing in str(state["action_registry"]["missing_parameters"])
            assert not dest.exists();build.assert_not_called()
        record=state["nodes"][2]["metadata"]["execution"]
        assert record["region"][:2]==[8980,8982] and record["raw"]==str(source)
        assert record["origin_lens_handoff"]["status"]=="planned_not_executed"
        if "OLE" in missing:
            assert any("origin_figures.build" in step for step in record["origin_lens_handoff"]["steps"])


@pytest.mark.parametrize("only",["原生联动，输出新 OPJU","不用 PPT，只输出 OPJU","no PowerPoint","参考 PPT 的配色，仅输出 OPJU","参考 PPT 中的 OLE 外观","参考旧 PPT 原生曲线组的配色","图题“原生曲线组和 PPT”"])
def test_unrequested_group_and_deck_not_invented(only):
    assert not _lens_handoff(only)

@pytest.mark.parametrize("source_name",["lens.json","lens.opju"])
def test_existing_spec_or_project_not_reinterpreted_as_an_ole_delivery(tmp_path,source_name):
    src=tmp_path/source_name
    src.write_bytes(b"CPYUA-only-an-identity-sentinel" if source_name.endswith("opju") else b'{"source":"absent.csv"}')
    q="请保留 Origin 的 XANES 近边可拖动联动放大窗，并将它嵌入新的 PPT。"
    with patch("origin_lens.origin_session") as host:
        dest=tmp_path/"out.opju"
        r=run_request(q,sources=[src],destination=dest,allow_host=True)
        assert r["status"]=="needs_input" and "嵌入 PPT" in str(r["action_registry"]["missing_parameters"])
        assert not dest.exists();host.assert_not_called()


@pytest.mark.parametrize("reverse", [False,True])
def test_attached_real_deck_is_not_a_spectrum_or_lens_spec(source,reverse):
    deck=Path(__file__).resolve().parents[2]/"docs/gallery/output/xas/figure.pptx"
    files=[source,deck]
    q="参考 PPT 的配色，只输出 OPJU。"+PREFIX+"第4列与第2列"+END
    with patch("origin_lens.origin_session") as host:
        out=source.with_suffix(".opju")
        r=run_request(q,sources=files[::-1] if reverse else files,destination=out,allow_host=True)
        args=r["nodes"][2]["metadata"]["execution"]
        assert r["status"]=="needs_input" and "不是数值参考谱" in args["source_role_issue"]
        assert "origin_lens_handoff" not in args
        assert args["lens_input_roles"]=={"numerical_tables":[str(source)],"visual_references":[str(deck)]}
        assert not out.exists()
        host.assert_not_called()
