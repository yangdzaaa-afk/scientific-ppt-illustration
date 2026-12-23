# SPDX-License-Identifier: MIT
"""Keep real scientific requests routed to runnable, bounded workflows."""

import ast
import json
import shlex
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import query_capabilities as catalog


@pytest.mark.parametrize(
    "term,identity",
    [
        ("VESTA", "C115"),
        ("VESTA 批量", "C115"),
        ("Origin 图例 配色", "C017"),
        ("多面板", "C116"),
        ("PPT 单原子", "C117"),
        ("局部修改", "C117"),
        ("PPT Word SI 联动", "C118"),
        ("PowerPoint 投稿图", "C075"),
        ("显微图", "C119"),
        ("学术汇报", "C120"),
        ("科研动画", "C092"),
        ("期刊风格 学习", "C102"),
        ("SHAP 模型诊断", "C121"),
    ],
)
def test_practical_queries_rank_real_entry_first(term, identity, capsys):
    catalog.main(["--query", term, "--limit", "1"])
    [match] = json.loads(capsys.readouterr().out)
    assert match["id"] == identity
    assert "matched_terms" not in match
    assert (ROOT / match["doc"]).is_file()
    assert (ROOT / match["example"]).is_file()
    assert (ROOT / shlex.split(match["command"])[1]).is_file()


def test_sentence_hints_are_explicit_and_never_verified(capsys):
    for term, identity in [
        ("20多个构型排版放入SI", "C115"),
        ("只把Cu原子颜色改成绿色，别的不要动", "C117"),
        ("把第3页的多面板Figure重新排版", "C116"),
    ]:
        args = ["--query", term]
        catalog.main(args)
        rows = json.loads(capsys.readouterr().out)
        assert rows[0]["id"] == identity
        assert rows[0]["matched_terms"] and len(rows) <= 3
        for flag in ("--verified", "--full", "--exact"):
            catalog.main([*args, flag])
            assert json.loads(capsys.readouterr().out) == []
    catalog.main(["--query", "20多个构型排版放入SI", "--category", "editing"])
    assert json.loads(capsys.readouterr().out) == []
    assert not catalog.suggest(catalog.read_catalog(), "unrelated word processor")


def test_doc_examples_and_technique_entry_points():
    records = catalog.read_techniques()
    for row in records:
        if row["id"] not in {
            "origin-series-style",
            "origin-projects-batch",
            "vesta-site-revision",
            "balanced-figure-reflow",
            "powerpoint-print-pages",
            "paper-series-revision",
            "micrograph-inset",
            "research-talk",
            "scientific-motion",
            "vesta-si",
        }:
            continue
        source, func = row["entry"].split(":")
        module = ast.parse((ROOT / source).read_text("utf8"))
        assert func in {n.name for n in module.body if isinstance(n, ast.FunctionDef)}
        assert (ROOT / row["doc"]).is_file()
        assert (ROOT / row["example"]).is_file()


def test_repeated_proof_files_are_rechecked_on_the_next_request(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    row = {
        "id": "C001",
        "implementation_status": "partial",
        "validation": "powerpoint-case-passed",
        "implementation": [],
        "examples": [],
        "evidence": {"path": "proof.json", "cases": ["a"]},
    }
    (assets / "capabilities.json").write_text(
        json.dumps({"capabilities": [row, {**row, "id": "C002"}]})
    )
    proof = tmp_path / "proof.json"
    proof.write_text(
        json.dumps(
            {
                "cases": {
                    "a": {
                        "render": "pass",
                        "visual_inspection": "pass",
                        "save_reopen": "pass",
                    }
                }
            }
        )
    )
    assert len(catalog.read_catalog(tmp_path)) == 2
    proof.write_text(json.dumps({"cases": {}}))
    with pytest.raises(ValueError, match="Missing PowerPoint evidence case"):
        catalog.read_catalog(tmp_path)


@pytest.mark.parametrize(
    "term,identity",
    [
        ("Tafel", "C017"),
        ("BET 吸脱附等温线", "C017"),
        ("EXAFS 小波变换图", "C017"),
        ("DFT 自由能图", "C017"),
        ("XRD 图", "C017"),
        ("H型电解池", "C091"),
        ("带尺寸标注的反应器图", "C034"),
        ("XPS 分峰拟合", "C017"),
        ("HAT 夺氢机理", "C069"),
        ("SMILES 分子绘制", "C069"),
        ("沿曲线路径排布文字", "C057"),
        ("雷帕霉素 全合成", "C069"),
        ("ELF 等值面", "C031"),
        ("COHP", "C017"),
        ("SHAP", "C121"),
        ("二十多个吸附构型 SI", "C115"),
        ("Cu 原子颜色", "C117"),
        ("第三页 Figure 重排", "C117"),
        ("化学式 上下标", "C016"),
        ("Origin 曲线 论文图稿", "C017"),
        ("语义配色 CIEDE2000", "C123"),
        ("把正文的图 3 替换为最新版", "C118"),
        ("修正分子的电子箭头起点", "C069"),
    ],
)
def test_fine_grained_scientific_requests_route(term, identity):
    rows = catalog.query(catalog.read_catalog(), text=term)
    if not rows:
        rows = catalog.suggest(catalog.read_catalog(), term)
    assert rows and rows[0]["id"] == identity
