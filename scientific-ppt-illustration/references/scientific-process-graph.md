# Explicit scientific process graph composition

`scientific_process_graph.py` adds a typed composition layer over the existing
`external_curve_geometry`, explicit curve-scene registry, `SceneCompiler`,
font/layout/visibility router and C1 arrow emitter. It does not implement a new
geometry or routing kernel and does not modify the default registry. Node
positions, filled page contours, named anchors, relations and conditions are
supplied by the author. This is not automatic DAG layout, chemical inference,
stoichiometric balancing, a material-balance proof or a transport solver.

The learning motivation is the explicit main/split/recycle structure in
DOI [10.1126/sciadv.aeg8495](https://doi.org/10.1126/sciadv.aeg8495), Fig.5F, and
the branch/condition hierarchy in DOI
[10.1021/acs.est.4c09423](https://doi.org/10.1021/acs.est.4c09423), Fig.3e.
The examples below are original authored concepts, not reconstructions of those
papers, experimental mechanisms or previously unseen held-out subjects.

## 新绘或重设计时先确认读图顺序

1. 一句话说明输入经过哪些变化、在哪里分支与汇合、最终得到什么。先画主路径，再放条件、回流、例外与次要说明。忠实复刻时保留原框、原色和布局。要求复刻又要求重设计时分清授权范围。
2. 逐节点决定画结构、标名称还是保留分区框。已知层数及冻结范围可画层叠和状态分界，并配短标签。未知层数不补齐。催化图只画已证实的位点和状态，不能自行补反应路径、能垒或电子方向。
3. 公式放在对应动作旁，核对对象、符号、条件、尺度和归一化。若原式定义正交残差，检查投影轴、垂直关系和增量起点。优先用可编辑公式，避免截图。仅在数学区检查裸命令、下标和求和范围，保留合法集合与代码。
4. 用[语义配色](semantic-palette.md)跟踪每条路径，沿线比对图例和汇合前后颜色。局部类别可以细分。用文字、形状或线型辅助识别，灰度下仍应能区分。不设颜色、框数或对象数定额。

由助手把已有证据整理为 [Scene IR](scene-compiler.md) 中的 process_graph，明确节点轮廓、端口和边，再经 scientific_ppt.py 编译。结构图形和原生公式需要分别编排。缺科学关系时先列出待确认项，不凭标签推断连线。

## 导出后逐项记录

按[质量检查](quality-gates.md)记录主线、结构、公式动作、配色、数学排版和局部可编辑性。每项写明位置、证据及通过、需改、不适用或未验证。人工在最终尺寸与缩略图上快速找入口、方向、汇合与结果，遮住说明检查核心变化。看不清时优先减弱无关底色和边框。连通性检查不能证明可读性。在副本上移动模块、改标签或公式，重开检查连线和未改区域。

## Public source protocol

```python
from scientific_process_graph import (
    GraphNode, GraphPort, GraphEdge, GraphLabel, GraphCondition,
    prepare_process_graph, emit_process_graph,
)
from planar_geometry import PolygonRegion
from font_metrics import resolve_font
from pptx_primitives import Canvas

left = GraphNode('overview', 'same-scientific-source',
    PolygonRegion(((100,250),(220,250),(220,330),(100,330))),
    (('out', (220,290)),))
right = GraphNode('detail', 'same-scientific-source',
    PolygonRegion(((500,250),(620,250),(620,330),(500,330))),
    (('in', (500,290)),))
ports = (GraphPort('out','overview','out',(244,290)),
         GraphPort('in','detail','in',(476,290)))
edges = (GraphEdge('association','author:association','out','in','association'),)
labels = (GraphLabel('scope','author:scope','Two declared views of one source',
    (30,30), fixed_top_left=(30,30), size=16),)
plan = prepare_process_graph((left,right), ports, edges, labels,
    canvas=(800,500), font_faces={'sans':resolve_font('Arial')}, draw_nodes=False)
if not plan.ready:
    print(plan.report)  # No partial graph can be emitted.
else:
    canvas = Canvas(800,500)
    root = emit_process_graph(canvas, 'Process graph', plan)
```

`GraphNode(instance_id, source_id, contour, anchors, fill='E1EBEE')` uses a
unique page **instance** identity for endpoint routing. Several overview/detail
instances may share the same scientific `source_id`. A supplied contour must be
the complete actual page ink footprint, including caller-rendered strokes or
markers, as a `PolygonRegion`. Holes, concavities and separate islands remain
scientific input. The node/edge/label/condition type namespaces are kept
separate internally, so a node and edge may have the same public ID.

`GraphPort(port_id, node_id, anchor_id, escape, corridor_radius_px=12)` binds an
actual named node anchor to an explicitly supplied outside escape. The anchor
must be in/on the original filled contour. The straight segment must leave one
connected filled component rather than jump across another island. The escape
is a direction/finite attachment declaration, not an anonymous graph endpoint.
The shaft starts at the first anchor and reaches the other with its line end
(association) or its arrowhead tip (directed relations).

`GraphEdge(edge_id, source_id, source_port, target_port, kind, ink=None)` accepts
six author-declared kinds: `transport`, `authored_conversion`, `reagent_entry`,
`product_branch`, `recycle`, `association`. Use `association` for a non-directional
link such as two views of the same sample: its ports identify endpoints,
not cause, flow or sequence. It now renders as a single editable shaft, not
an arrow. For an evidenced direction choose the matching directed relation;
if only reproducing a visible unexplained arrow, preserve the mark in a
native path rather than inferring transport. Default colors distinguish these
roles in the examples; width/color do not encode a rate, yield or amount. A
branch uses distinct named ports. Cycles are explicit and are not rejected just
because a DAG ordering is unavailable.

`GraphLabel(label_id, source_id, text, anchor, node_id=None, ...)` supplies
automatic or pinned captions and all fixed explanatory text. An optional
`leader_anchor` must resolve to one **dedicated**, otherwise unused `GraphPort`
on that label's declared node. The leader receives only that port's corridor;
it cannot borrow another node/edge attachment. Candidate leader calls reserve
their existing 180-node/12,000-visibility-edge/50,000-state legacy caps per
call, including the declared candidate upper bound for automatic labels.

`GraphCondition(condition_id, source_id, owner_kind, owner_id, text, anchor,
fixed_top_left=None, ..., max_distance_px=80)` binds a condition to an explicit
node or edge. Author-supplied anchors/pinning resolve the label-before-routing
cycle. Final text must lie within the declared distance to its owner and the
declared owner must be more than 0.5 px closer than every other owner of that
kind. Equal or nearly equal distances produce a conservative visual-association
refusal, including when another owner is only fractionally closer.
This checks the author's declared relation and its preservation. It cannot
decide that the science should instead use another valid edge, mechanism or
condition. The saved oracle compares the frozen author declaration to actual
native owner/source fields, text and geometry.

## One bounded shared planning path

All notes, conditions, automatic labels and complete leader ink enter the
existing shared preparation before C1 route fitting. Earlier complete shafts
and arrowheads protect later edges. Every declared candidate debits the same
aggregate caps, including failed routing/fitting attempts; there is no hidden
polyline fallback, clearance reduction, budget reset or silent source movement.

Finite square-ended corridors are subtracted from node **planning obstacles**.
They are never painted as holes and never change the supplied node geometry.
The cut uses only existing polygon operations, has radius at most 24 page px,
anchor-to-escape segment length at most 180 px, and square end caps extending
at most one radius beyond each end. It removes at most 35% of one original node area in
aggregate. Excessive cuts, a removed node or a line crossing a second filled
island reject. Labels and edges are then checked against the **original** ink:
each edge may use only its own incident port corridors, and a caption leader
only its dedicated port. Another edge cannot treat all port cuts as permission.
The existing shared planner may nevertheless choose an inadmissible opening;
the complete plan then reports `not_ready` rather than secretly rerouting or
relaxing ownership. These conservative refusals are part of this finite domain.

The default visibility approximation tolerance is explicitly 2 px. The reused
router constructs a conservative outward buffer, so this reduces visibility
graph vertices without reducing requested clearance. Final C1 fitting and
original-ink checks still apply. It is not a 2 px visual/scientific error bound.

Only lowerable aggregate budgets default to 12 nodes, 24 ports, 6 edges, 48 labels,
24 conditions, 12,000 input vertices, 2,000 reserved route nodes, 1,000,000
visibility edges/states, 64 attempts, 1,000 native shapes and 12,000 path commands.
Default per-route caps are 400 nodes/100,000 visibility edges/30,000 states,
with one declared margin. Five default edges consume the 2,000-node reservation;
additional candidates, leaders or a sixth edge require an explicitly smaller
per-route allocation. More complex contours may be refused even when output
shape count is small. Reserved work, successful measured work and exact native
output costs are reported separately.

Import is dependency-safe. Preparation requires the equipped Shapely geometry
environment and registered real font faces. Tests execute a subprocess with
Shapely imports deliberately blocked; that refusal is separate from normal
equipped geometry/Office executions, with no dependency-based skip cohort.

## Emission, composition and evidence

`draw_nodes=False` is the default for combining external material/region-view
emitters. It emits labels/conditions/edges once and uses supplied original
contours only as planning/provenance input. With `draw_nodes=True`, one original
compound native path per node is added, preserving holes and islands. No Scene
adapter or default registry registration is added by this module.

Emission deterministically prepares the complete bounded source again, checks
the frozen payload/cost/identities/style, and preserves old slide XML and
recursive element identity/order on exceptions or silent old-node mutations.
This is a slide-XML guarantee, not a file, relationship or Office transaction.
Native metadata contains portable instance/port/edge/condition/source IDs,
roles, scientific source IDs, source SHA and font family/style/SHA. Local font
paths are removed from the reused label metadata. `record()` preserves source
contours, named anchors, conditions, planning cuts and work reports without
embedding interpreter paths into the native deck.

```bash
python -B \
  examples/build_process_graph_benchmark.py --out-dir /new/private/directory
python -B -m unittest discover \
  -s tests -p test_scientific_process_graph.py -v
```

The four original pages cover material treatment/split/collection/carrier
return and a multiple-input interface, each in two declared layouts/backgrounds.
They use no inferred molecules, reaction yields or measurements. The benchmark
decodes saved integer paths, EMU frames and every ancestor group, then checks
actual source/target anchor coordinates, complete sampled shaft/head ink,
text protection, supplied node holes and typed condition/branch/recycle fields.
Persisted negatives change a condition to another owner, source instance, real
head position or edge kind. Their rejection proves preservation of the frozen
input, not inference of scientific truth.

PowerPoint rendering, actual node/edge/condition edits and save/reopen are owned
by the main session. Python resaving and these saved-OOXML oracles do not replace
those checks. Native edits remain static and do not automatically reroute.

On 2026-12-05, the main session completed all four pages in PowerPoint 16.115.2:
native exports, visual inspection, actual save and independent reopen. A native
arrowhead recolor and a condition-text edit both persisted. The leaf probes
ungroup only their exact ancestors in disposable copies; those group identities
are absent there, while leaf geometry/source metadata and original files remain
intact. Node movement, control-point editing and live reflow were not qualified
by these probes. Exact evidence is under `process-graph` in
[the family record](../assets/validation/literature-source-process.json), with
[original PPTX, actual previews and portable inputs](../assets/gallery/literature-source-process/manifest.json).

The integrated use exposed a source-replay omission: a caller's
`PolygonRegion.max_vertices=20000` was restored as the default 10000. Node source
records now preserve that field exactly; typed replay remains strict. A real
prepare/emit/save regression and pre-emission cap-tampering refusals cover it.

## 简短的研究方法流程：不用坐标或 JSON

作者已明确步骤与连接时，可以直接从统一入口创建一页新 PPTX：

```sh
python scripts/scientific_ppt.py --brief --execute --request '画一张可编辑的研究流程图：取样→过滤→留样。' --output method.pptx
python scripts/scientific_ppt.py --brief --execute --request '请把以下关系画成一页原生可编辑的科研流程图：输入“样品谱”→步骤“扣除背景”；输入“空白谱”→“扣除背景”；“扣除背景”→判断“残差达标”；“残差达标”[达标]→输出“保存结果”；“残差达标”[未达标]→输出“标记复核”。' --output review-flow.pptx
```

每条箭头指向所声明的下一步，同名表示同一节点。分支/汇合用分号分隔的显式箭头，判断的两条出边各写一个不同条件。普通步骤不加彩框，输入有细轮廓，判断为菱形，输出用浅底；不靠颜色推断数据或事实。每个节点的文字就是该原生节点的文本；箭头为带两端节点/连接点的原生 PPT 连接线，条件文字为可单独编辑的标注。编辑后请复核方向与条件位置，不能保证 Office 对手工移动的动态走线或标签移动方式。

只排布单连通无环图，最多五列、每列两行，节点 2–10，边不超过 12；拒绝跨列、无法消除的交叉、过长文字及附加改写。若真实方法涉及反馈/特殊端口、未说明的输入映射或混合复杂图，保留其语义并使用上文 C043 显式方案或询问缺项，不把它压平成线性步骤。此入口不根据自由叙事推断未知方法。
