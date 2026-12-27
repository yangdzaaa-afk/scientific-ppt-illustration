import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import plan_request


def test_unified_entry_returns_capabilities_and_composite_route():
    plan = plan_request("重绘文章图稿并整理图表，同时同步正文和 SI", limit=5)
    assert plan["schema"] == "scientific-ppt-task-plan-v1"
    assert plan["route"]["advisory"] is True
    assert plan["route"]["route"] == "reference_figure_reconstruction"
    assert any(item["route"] == "figure_reflow" for item in plan["route"]["suggestions"])
    assert plan["capabilities"]


def test_unified_entry_falls_back_to_catalog_for_unseen_wording():
    plan = plan_request("把已经画好的 PPT 中所有箭头统一成相同线宽", limit=5)
    assert plan["route"]["advisory"] is True
    assert plan["capabilities"]
    assert any(item["id"] == "C117" for item in plan["capabilities"])


def test_unified_entry_discovers_unregistered_natural_language_fragments():
    plan = plan_request("把图中所有箭头线宽统一，其他对象不要动", limit=5)
    assert plan["route"]["matched"] is True
    assert plan["route"]["route"] == "localized_style_edit"
    assert plan["capabilities"][0]["id"] == "C117"
    assert "箭头" in plan["capabilities"][0]["matched_terms"]


def test_unified_entry_emits_declared_resumable_workflow_without_claiming_execution():
    plan = plan_request("修改 Figure 3 后同步正文、SI 和汇报", limit=5)
    workflow = plan["workflow"]
    assert workflow["schema"] == "scientific-ppt-workflow-v1"
    assert workflow["plan_only"] is True
    assert workflow["execution_ready"] is False
    assert workflow["status"] == "pending"
    node_ids = [row["id"] for row in workflow["nodes"]]
    assert node_ids[:2] == ["freeze_sources", "resolve_entities"]
    assert "delivery_gate" in node_ids
    route_nodes = [row for row in workflow["nodes"] if row["id"].startswith("route_")]
    assert route_nodes
    assert route_nodes[0]["metadata"]["support"]["required_inputs"]
    assert all(row["status"] == "pending" for row in workflow["nodes"])


def test_unified_entry_freezes_real_source_artifacts(tmp_path):
    source = tmp_path / "input.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    plan = plan_request("用给定表格生成曲线", sources=[source], limit=3)
    assert plan["sources"] == [str(source.resolve())]
    workflow = plan["workflow"]
    assert workflow["metadata"]["source_count"] == 1
    freeze = next(row for row in workflow["nodes"] if row["id"] == "freeze_sources")
    assert freeze["inputs"] == ["request", "source_1"]
    assert workflow["artifacts"]["source_1"]["path"] == str(source.resolve())
    assert workflow["artifacts"]["source_1"]["sha256"]


def test_unified_entry_passes_explicit_entity_labels_to_resolver(tmp_path):
    source = tmp_path / "notes.txt"
    source.write_text("Sample-A\n", encoding="utf-8")
    plan = plan_request(
        "确认样品身份",
        sources=[source],
        entity_labels=["Sample-A"],
        entity_aliases={"Cu-1": ["Sample-A"]},
        limit=3,
    )
    resolve = next(row for row in plan["workflow"]["nodes"] if row["id"] == "resolve_entities")
    assert resolve["metadata"]["labels"] == ["Sample-A"]
    assert resolve["metadata"]["aliases"] == {"Cu-1": ["Sample-A"]}


def test_execute_plan_reports_handoff_without_host_action():
    from scientific_ppt import execute_plan

    plan = plan_request("用给定表格生成曲线", limit=3)
    state = execute_plan(plan)
    assert state["status"] == "needs_input"
    assert state["execution_ready"] is False
    assert state["completion_claim"] == "direct_script_handoff_only"


def test_execute_plan_uses_safe_handoff_until_host_action_is_registered():
    from scientific_ppt import execute_plan
    from workflow_actions import MissingWorkflowAction

    plan = plan_request("修改 Figure 3 后同步正文、SI 和汇报", limit=3)
    state = execute_plan(plan)
    assert state["status"] == "needs_input"
    assert state["execution_ready"] is False
    assert "result_1" not in state["artifacts"]
    with pytest.raises(MissingWorkflowAction):
        execute_plan(plan, require_host_actions=True)


def test_scene_cli_and_read_only_comparison(tmp_path, capsys):
    import json
    from pptx import Presentation
    from scientific_ppt import main, run_request
    recipe = Path(__file__).resolve().parents[1] / "assets/site-mechanism-example.json"
    output = tmp_path / "candidate"
    main(["--request", "双位点表面迁移与体相脱附对照机理图", "--execute",
          "--source", str(recipe), "--output", str(output)])
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "succeeded" and not result["deliverable_ready"]
    first = output / "scenes.pptx"
    assert Path(result["artifacts"]["result_1"]["path"]) == first
    deck = Presentation(first)
    assert len(deck.slides) == 1
    deck.slides[0].shapes[0].name = "revised"
    second = tmp_path / "revised.pptx"
    deck.save(second)
    compared = run_request("比较两个 PPT 版本的对象变化", sources=[first, second])
    assert compared["artifacts"]["result_1"]["metadata"]["report"]["slide_changes"]


def test_unavailable_action_cannot_publish_or_claim_success(tmp_path):
    from scientific_ppt import execute_plan
    plan = plan_request("修改 Figure 3 后同步正文和 SI")
    nodes = plan["workflow"]["nodes"]
    nodes[2]["metadata"]["execution"] = {"source": "untrusted.json"}
    nodes[-1]["metadata"]["delivery"] = {"manifest": str(tmp_path / "delivery.json")}
    state = execute_plan(plan)
    assert state["status"] == "needs_input" and not state["deliverable_ready"]
    assert not list(tmp_path.iterdir())


def test_changed_source_aborts_before_edit(tmp_path):
    from scientific_ppt import execute_plan
    source = tmp_path / "input.pptx"
    source.write_bytes(b"original")
    plan = plan_request("批量改色", sources=[source])
    output = tmp_path / "candidate.pptx"
    plan["workflow"]["nodes"][2]["metadata"]["execution"] = {
        "source": str(source), "destination": str(output), "operations": [{"slide": 1}]}
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="artifact changed"):
        execute_plan(plan)
    assert not output.exists()


def test_exact_atom_request_with_exclusion_and_refusals(tmp_path):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Mm
    from scientific_ppt import run_request
    from edit_native import read_inventory

    src = tmp_path / "original.pptx"
    out = tmp_path / "changed.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i in range(25):
        shape = slide.shapes.add_shape(MSO_SHAPE.OVAL, Mm(5 + 8*i), Mm(20), Mm(6), Mm(6))
        shape.name = f"O / {i+1}" if i < 24 else "Cu / 1"
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string("123456")
    deck.save(src)
    original = src.read_bytes()
    request = "把 24 个氧原子改成 #0055BB，保留 O / 24 不变"
    state = run_request(request, sources=src, destination=out)
    assert state["status"] == "succeeded", state["nodes"]
    result = state["artifacts"]["result_1"]["metadata"]["report"]["changes"][0]
    assert (result["selected_count"], result["count"], result["excluded_count"]) == (24, 23, 1)
    assert src.read_bytes() == original
    expected = read_inventory(src)["slides"][0]["shapes"]
    for row in expected[:23]:
        row["fill"].update(rgb="0055BB", color_value="0055BB")
    assert read_inventory(out)["slides"][0]["shapes"] == expected
    bad = tmp_path / "rejected.pptx"
    for text in [request.replace("24 个", "25 个"), request.replace("O / 24", "O / 25"),
                 request + "，但不要改颜色", request + "，再改线宽"]:
        assert run_request(text, sources=src, destination=bad)["status"] == "needs_input"
        assert not bad.exists()
    from pptx.enum.dml import MSO_THEME_COLOR
    slide.shapes[22].fill.fore_color.theme_color = MSO_THEME_COLOR.ACCENT_1
    themed = tmp_path / "theme.pptx"
    deck.save(themed)
    assert run_request(request, sources=themed, destination=bad)["status"] == "needs_input"
    operations = [{"slide": 1, "batch_edit": {"select": {"element": "O"}, "expected": 24,
                                               "set": {"fill_rgb": "224466"}}}]
    state = run_request("批量改色", sources=themed, destination=bad, operations=operations)
    assert state["status"] == "failed" and not bad.exists()


def test_word_action_lint_and_comparison(tmp_path):
    import json
    from docx import Document
    from scientific_ppt import run_request
    source, revised = tmp_path / "before.docx", tmp_path / "after.docx"
    document = Document()
    document.add_paragraph("@caption")
    document.add_paragraph("See Figure 2.")
    document.save(source)
    changes = tmp_path / "changes.json"
    changes.write_text(json.dumps({"objects": [{"id": "fig", "kind": "Figure",
                                                "anchor": "@caption", "caption": "Results."}]}))
    state = run_request("修改 Word 图注", sources=[source, changes], destination=revised)
    assert state["status"] == "succeeded", state["nodes"]
    checked = run_request("检查 Word 题注和交叉引用", sources=revised)
    meta = checked["artifacts"]["result_1"]["metadata"]
    assert meta["report"]["summary"]["errors"] and meta["review_required"]
    assert not checked["deliverable_ready"]
    comparison = run_request("比较两版 Word 的图注", sources=[source, revised])
    assert comparison["status"] == "succeeded", comparison["nodes"]


def test_compact_cli_loads_catalog_once_and_never_reports_missing_input_as_success(monkeypatch, capsys):
    import json
    import task_router
    from scientific_ppt import main
    from unittest.mock import Mock
    reader = Mock(wraps=task_router.read_catalog)
    monkeypatch.setattr(task_router, "read_catalog", reader)
    main(["--request", "检查 Word 题注", "--brief"])
    data = json.loads(capsys.readouterr().out)
    assert data["entry"] == "scripts/manuscript_lint.py" and "workflow" not in data
    reader.assert_called_once()
    with pytest.raises(SystemExit) as error:
        main(["--request", "批量改色", "--brief", "--execute"])
    assert error.value.code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "needs_input" and data["missing"] and not data["result"]


def test_molecule_roundtrip_without_desktop(tmp_path):
    import json
    from scientific_ppt import run_request
    chem = pytest.importorskip("rdkit.Chem")
    if not getattr(chem, "HasChemDrawCDXSupport", lambda: False)():
        pytest.skip("requires CDX support")
    pytest.importorskip("olefile")
    config = tmp_path / "scope.json"
    config.write_text(json.dumps({"pages": [{"title": "Scope", "kind": "scope",
        "entries": [{"id": "A", "smiles": "CC(=O)N"}, {"id": "B", "smiles": "CCO"}]}]}))
    state = run_request("按给定 SMILES 绘制分子结构", sources=config, destination=tmp_path / "scope.pptx")
    assert state["status"] == "succeeded", state["nodes"]
    report = state["artifacts"]["result_1"]["metadata"]["report"]
    assert sorted(report["drawings"]) == ["1/Compound A", "1/Compound B"]
    json.dumps(state)


def test_origin_build_requires_permission_and_leaves_no_partial_output(tmp_path, monkeypatch):
    from scientific_ppt import run_request
    import origin_figures
    calls = []
    def reject(source, destination):
        calls.append(source)
        destination.mkdir()
        (destination / "figures.pptx").write_bytes(b"partial")
        raise RuntimeError("host rejected write")
    monkeypatch.setattr(origin_figures, "build", reject)
    recipe = tmp_path / "recipe.json"
    recipe.write_text("{}")
    out = tmp_path / "build"
    text = "用 Nyquist 数据绘制 EIS 图"
    assert run_request(text, sources=recipe, destination=out)["status"] == "needs_input"
    assert not calls
    state = run_request(text, sources=recipe, destination=out, allow_host=True)
    assert calls == [recipe] and state["status"] == "failed"
    assert not out.exists() and not state["deliverable_ready"]


@pytest.mark.parametrize("route", ["microscopy", "field_panels"])
def test_prepared_panels_are_not_published_figures(tmp_path, route):
    import json
    from PIL import Image
    from scientific_ppt import run_request

    if route == "microscopy":
        request = "为显微图添加比例尺"
        Image.new("L", (80, 40)).save(tmp_path / "source.png")
        recipe = dict(source="source.png", roi=[10, 0, 40, 40], step=0.1, unit="nm", bar=2)
        expected = "microscopy.pptx"
    else:
        request = "准备 NEB 能量路径"
        (tmp_path / "e.csv").write_text("d,E\n0,2\n1,4\n2,1\n")
        recipe = {"jobs": [dict(id="e", mode="neb", source="e.csv", coordinate="d", energy_eV="E")]}
        expected = "request.json"
    source = tmp_path / "job.json"
    source.write_text(json.dumps(recipe))
    out = tmp_path / "prepared"
    state = run_request(request, sources=source, destination=out)
    assert state["status"] == "succeeded", state["nodes"]
    meta = state["artifacts"]["result_1"]["metadata"]
    assert meta["route"] == route and meta["status"] == "prepared"
    assert meta["bundle"] and not state["deliverable_ready"]
    assert (out / expected).is_file()


def test_unified_entry_executes_reconstruction_path_scene_and_palette(tmp_path):
    import json
    from hashlib import sha256
    from PIL import Image
    from pptx import Presentation
    from scientific_ppt import run_request

    image = tmp_path / "reference.png"
    Image.new("RGB", (160, 100), "white").save(image)
    spec = {
        "source": image.name,
        "sha256": sha256(image.read_bytes()).hexdigest(),
        "region_px": [0, 0, 160, 100], "width_mm": 80,
        "objects": [{"id": "box", "kind": "rect", "box_px": [10, 10, 120, 70],
                     "stroke": "315965", "width_pt": 0.8}],
    }
    request = tmp_path / "reconstruct.json"
    request.write_text(json.dumps(spec), encoding="utf-8")
    result = run_request("重绘参考图", sources=request, destination=tmp_path / "reconstructed")
    assert result["status"] == "succeeded", result["nodes"]
    assert (tmp_path / "reconstructed" / "figure.pptx").is_file()

    scene = tmp_path / "scene.json"
    scene.write_text(json.dumps({"slides": [{"components": [{"kind": "h_cell"}]}]}), encoding="utf-8")
    result = run_request("画一个电催化 H 型池", sources=scene, destination=tmp_path / "scene")
    assert result["status"] == "succeeded", result["nodes"]
    assert Presentation(tmp_path / "scene" / "scenes.pptx").slides

    palette = tmp_path / "palette.json"
    palette.write_text(json.dumps({"entities": [{"id": "Cu", "role": "catalyst"},
                                                  {"id": "Ag", "role": "catalyst"}]}), encoding="utf-8")
    result = run_request("全文图稿配色统一", sources=palette, destination=tmp_path / "palette-result.json")
    assert result["status"] == "succeeded", result["nodes"]
    assert json.loads((tmp_path / "palette-result.json").read_text(encoding="utf-8"))["colors"]


def test_unified_entry_executes_native_path_text(tmp_path):
    import json
    from pptx import Presentation
    from scientific_ppt import run_request

    source = tmp_path / "path-text.json"
    source.write_text(json.dumps({"page": [600, 400], "labels": [{
        "id": "flow", "text": "CO2 flow", "points": [[80, 280], [240, 180], [460, 250]],
        "size": 16, "spacing": 3,
    }]}), encoding="utf-8")
    result = run_request("让流路标签沿折线保持可编辑", sources=source,
                         destination=tmp_path / "path-text.pptx")
    assert result["status"] == "succeeded", result["nodes"]
    assert len(Presentation(tmp_path / "path-text.pptx").slides[0].shapes) == 8

def test_new_route_recipe_vs_saved_chemdraw_revision(tmp_path):
    import json
    from pptx import Presentation
    from scientific_ppt import run_request

    src=tmp_path/'reviewed.json'
    page={'kind':'route','title':'Keto and enol','nodes':[
        {'id':'k','label':'ketone','smiles':'CC(C)=O'},{'id':'e','label':'enol','smiles':'CC(O)=C'}],
          'edges':[{'source':'k','target':'e','relation':'equilibrium'}]}
    src.write_text(json.dumps({'pages':[page]}))
    q='按已核实的两种结构与双向平衡关系，绘制可编辑有机反应路线图'
    future='，结构后续可以在 ChemDraw 中改键。'
    for text in (q+'。',q+future,'绘制有机反应路线图，后续可在 ChemDraw 中改键。'):
        p=plan_request(text,sources=[src])
        assert p['route']['route']=='organic_synthesis_route' and p['route']['source_context']=='declared_new_organic_route'
        assert p['route']['required_mode']=='hybrid' and not p['route']['support']['missing_inputs']
        assert not p.get('source_role_issue')

    # The source role and scope, not proximity to the word "ChemDraw", decide.
    deck=tmp_path/'existing.pptx';Presentation().save(deck)
    p=plan_request('请在现有 PPT 的 ChemDraw 对象中修改这个键。',sources=[deck])
    assert p['route']['route']=='chemdraw_revision'
    for text in ('不要'+q+future, q+'，现在把单键改成双键。',q+future+'然后导出PNG。',
                 '检查'+q+future, '能否'+q+future):
        assert plan_request(text,sources=[src])['route'].get('source_context')!='declared_new_organic_route'
    for paths in ([deck],[src,deck],[]):
        assert plan_request(q+future,sources=paths)['route'].get('source_context')!='declared_new_organic_route'
    for i,(text,paths) in enumerate(((q.replace('两种','三种')+future,[src]),(q+future,[src,src]))):
        dst=tmp_path/f'blocked{i}.pptx'
        assert plan_request(text,sources=paths).get('source_role_issue')
        assert run_request(text,sources=paths,destination=dst)['status']!='succeeded' and not dst.exists()
    page['edges'][0]['relation']='reaction'
    src.write_text(json.dumps({'pages':[page]}));dst=tmp_path/'unbound.pptx'
    assert plan_request(q+future,sources=[src]).get('source_role_issue')
    assert run_request(q+future,sources=[src],destination=dst)['status']!='succeeded' and not dst.exists()

    page['edges'][0]['relation']='equilibrium'
    del page['nodes'][0]['smiles']
    src.write_text(json.dumps({'pages':[page]}))
    assert 'SMILES' in plan_request(q+future,sources=[src])['source_role_issue']
    assert run_request(q+future,sources=[src],destination=dst)['status']!='succeeded' and not dst.exists()


def test_new_route_with_future_desktop_edit_not_an_instruction_to_change_any_bond(tmp_path):
    import json
    from scientific_ppt import run_request
    src=tmp_path/'declared.json'
    page={'kind':'route','nodes':[{'id':'a','smiles':'CC=O'},{'id':'b','smiles':'C=CO'}],
          'edges':[{'source':'a','target':'b','relation':'equilibrium'}]}
    src.write_text(json.dumps({'pages':[page]}))
    future='之后我想双击回 ChemDraw 改其中一根键。'
    q='两种分子和反应关系我都放在附件里了。帮我画成一页反应路线，'+future
    for v in (q,'画一条有机反应路线，之后我想双击回 ChemDraw 改键。'):
        p=plan_request(v,sources=src)
        assert p['route']['source_context']=='declared_new_organic_route' and not p.get('source_role_issue')
    dst=tmp_path/'no.pptx'
    for v in (q.replace('两种','三种'),):
        assert run_request(v,sources=src,destination=dst)['status']!='succeeded' and not dst.exists()
    for v in (q.replace('之后我想双击回','现在用'),q.replace('改其中一根键','把指定的 C1–C2 单键改成双键'),
              q+'然后导出PNG。','不要'+q):
        assert plan_request(v,sources=src)['route'].get('source_context')!='declared_new_organic_route'
        assert run_request(v,sources=src,destination=dst)['status']!='succeeded' and not dst.exists()
    src.write_text(json.dumps({'pages':[page,page]}))
    assert plan_request(q.removeprefix('两种分子和反应关系我都放在附件里了。'),sources=src).get('source_role_issue')

def test_new_route_preserves_joint_reactants_and_real_page_count(tmp_path):
    import json
    from copy import deepcopy
    from pptx import Presentation
    from scientific_ppt import run_request
    q='按已核实的四种结构与反应关系，绘制一页可编辑有机反应路线图，之后我想双击回 ChemDraw 改其中一根键。'
    a,b,c,d=[{'id':i,'smiles':s}for i,s in [('diene','C=CC=C'),('ethene','C=C'),('ene','C1=CCCCC1'),('ane','C1CCCCC1')]]
    rows=[{'label':'Joint inputs','reactants':[a,b],'products':[c]},
          {'label':'Intermediate to product','reactants':[c],'products':[d]}]
    src=tmp_path/'rows.json';spec={'pages':[{'kind':'mechanism','title':'Route','steps':rows}]}
    def write(s):src.write_text(json.dumps(s))
    write(spec);p=plan_request(q,sources=[src])
    assert p['reaction_rows']['molecule_occurrences']==5 and p['reaction_rows']['declared_id_count']==4
    assert not p.get('source_role_issue') and p['route']['route']=='organic_synthesis_route'
    assert p['source_binding']['state']=='bound_not_executed' and p['source_binding']['parameters']['step_count']==2
    chem=pytest.importorskip('rdkit.Chem')
    if not getattr(chem,'HasChemDrawCDXSupport',lambda:False)():
        pytest.skip('Actual embedded molecule read/write requires CDX support')
    dst=tmp_path/'clean.pptx';r=run_request(q,sources=src,destination=dst)
    assert r['status']=='succeeded',r['nodes']
    ppt=Presentation(dst);assert len(ppt.slides)==1
    shapes=ppt.slides[0].shapes;assert sum(s.name.startswith('Plus ') for s in shapes)==1
    assert len(ppt.slides[0]._element.xpath('.//p:graphicFrame'))==5 and sum(s.name.endswith(' / arrow') for s in shapes)==2
    assert all(s.name not in ('Step 1 / ane','Step 2 / ethene') for s in shapes)
    blocked=tmp_path/'extra.pptx'
    assert run_request(q,sources=src,destination=blocked,operations=[],allow_host=True)['status']!='succeeded' and not blocked.exists()

    for change in ('unknown_event','wrong_role','now_edit','wrong_count','identity','equilibrium','unrelated','suppressed_plus','dot_joined','page_overflow'):
        cfg=deepcopy(spec);cmd=q;page=cfg['pages'][0];st=page['steps'][0]
        if change=='unknown_event':st['arrows']=[{'electrons':2}]
        elif change=='wrong_role':st['reactants'][0]={'id':'diene','text':'diene'}
        elif change=='now_edit':cmd=q.replace('之后我想双击回 ChemDraw 改其中一根键','现在请把指定的 C1–C2 单键改成双键')
        elif change=='wrong_count':cmd=q.replace('四种','五种')
        elif change=='identity':page['steps'][1]['reactants'][0]=dict(id='ene',smiles='CC')
        elif change=='equilibrium':cmd=q.replace('与反应关系','与双向平衡关系')
        elif change=='unrelated':page['steps'][1]['reactants']=[dict(id='ketone',smiles='CC(C)=O')]
        elif change=='suppressed_plus':st['complex']=True
        elif change=='dot_joined':st['reactants'][0]['smiles']='C=CC=C.C=C'
        elif change=='page_overflow':page['steps']*=8
        write(cfg);out=tmp_path/f'{change}.pptx'
        assert run_request(cmd,sources=src,destination=out)['status']!='succeeded' and not out.exists(),change



def test_installed_cli_missing_base_keeps_plan_and_returns_dependency(tmp_path):
    import json, os, subprocess
    entry = Path(__file__).resolve().parents[1] / 'scripts' / 'scientific_ppt.py'
    bare = [sys.executable, '-S', str(entry), '--brief', '--request',
            '画一张可编辑的研究流程图：取样→过滤→留样。']
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    env.pop('PYTHONPATH', None)
    def command(*more):
        return subprocess.run(bare + list(more), cwd=tmp_path, env=env,
                              capture_output=True, text=True, encoding='utf-8')
    plan = command()
    assert plan.returncode == 0 and json.loads(plan.stdout)['route'] == 'scene_compile'
    output = tmp_path / 'not-generated.pptx'
    execute = command('--execute', '--output', str(output))
    result = json.loads(execute.stdout)
    assert execute.returncode == 2 and result['status'] == 'needs_dependency'
    assert result['dependency']['module'] in {'lxml', 'pptx'}
    assert result['dependency']['distribution'] in Path(result['dependency']['requirements']).read_text()
    assert not result['deliverable_ready'] and not output.exists() and not execute.stderr


@pytest.mark.parametrize('missing', ['not_a_base_dependency', 'pptx.internal_typo', 'originpro'])
def test_cli_does_not_reclassify_other_missing_imports(monkeypatch, missing):
    import scientific_ppt as api
    error = ModuleNotFoundError(f"No module named '{missing}'", name=missing)
    def broken(*_):
        raise error
    monkeypatch.setattr(api, '_cli_request', broken)
    with pytest.raises(ModuleNotFoundError) as raised:
        api.main(['--execute','--request','example'])
    assert raised.value is error


def test_cli_never_recommends_missing_or_undeclared_requirements(tmp_path, monkeypatch):
    import importlib.util
    import scientific_ppt as api
    monkeypatch.setattr(api, '__file__', str(tmp_path / 'scripts' / 'scientific_ppt.py'))
    monkeypatch.setattr(importlib.util, 'find_spec', lambda name: None)
    assert api._base_dependency('lxml') is None
    (tmp_path / 'requirements.txt').write_text('other-package>=1\n')
    assert api._base_dependency('lxml') is None
