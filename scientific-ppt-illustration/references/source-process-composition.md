# 同源材料视图与科研过程图的组合

当同一张图需要材料概览、选区细节和作者明确给出的物料分支/回流时，组合 [source-region-views](source-region-views.md) 与 [scientific-process-graph](scientific-process-graph.md)。本页的例子是原创二维材料示意，不从文献图片恢复孔网、反应机理或流量。

## 先准备唯一源，再给页面实例命名

用一份 `SourceRegion`、`Selection` 和显式 `SourceFeature` 生成全部视图。`planar` 源的细节为相似变换；`parameter` 源的 chart 为声明的仿射显示，二者的单位、尺度和视图含义分别保留。

`prepared.view(view_id)` 给出实际原生网格/EMU 重建的页面轮廓和同源 anchors。把每个视图的 `ink_contour` 传入一个 `GraphNode`，用 `view_id` 作为唯一页面实例 ID；多个实例仍可共享同一科学 `source_id`。端口绑定实例及其命名锚点，不能用共享科学 ID 代替实例 ID。先检查 anchor 的 `in_view` 和 `in_selection`，再将其作为所选区域的关联点。

```python
views_plan = prepare_region_views(source, selection, views)
overview = views_plan.view('overview')
node = GraphNode('overview', overview.source_id, overview.ink_contour,
                 (('P', selected_anchor.page_point),))
graph_plan = prepare_process_graph(nodes, ports, edges, labels, conditions,
    canvas=page, font_faces=font_faces, draw_nodes=False)
if not graph_plan.ready:
    raise ValueError(graph_plan.report)
emit_region_views(canvas, 'Material views', views_plan)
emit_process_graph(canvas, 'Material process', graph_plan)
```

上例中的 `selected_anchor`、其余实例、端口及科学关系由调用者明确给出。普通二维图形也可以成为节点，但其轮廓须对应实际绘制的填充、描边和标记。外加阴影、纹理或装饰超出已有 `ink_contour` 时，要同步提供实际保护域；本接口不自动读取整页其他对象。`draw_nodes=False` 保留材料自身的绘制与语义组，过程层只添加文字、条件和边，不重复绘制材料。

## 关联、过程与条件各有归属

概览到细节的 `association` 不表示反应或物料输送。其他边按作者输入声明 transport、authored conversion、reagent entry、product branch 或 recycle。分支和汇合表现为多个明确的端口关系；recycle 可以组成过程环，不是布局依赖循环。

内部点到外部路线需要 `GraphPort` 明确的 anchor、escape 和有限 attachment corridor。原始节点画面不被挖去；每条最终边只能使用自身 incident 端口的通道，其他箭头和文字仍保护原始节点墨迹。选择穿过另一个岛或重复出入材料的 attachment 可能拒绝，应修改声明的附着位置/路径，不能扩大为整个节点豁免。

条件先声明 edge/node owner 及布局 anchor，再与标题、固定说明和标签共同规划。保存 metadata 能验证声明是否保留，几何近邻检查能发现部分视觉错绑；二者都不证明科学上应该选择哪一条合法边。调用方应保留未安放、路由和归属失败报告，不以直线替代失败结果。

## 原创组合例子

运行 `examples/build_source_process_composition.py --out-dir <新目录>`，生成两组源孔宽/背景变体。相同源、选区、P 点和显示矩阵同时产生概览与平面细节；源开口宽度变化应影响两者的实际原生面积。过程部分共用这两个实例的真实轮廓，再接入声明的处理、收集及回流。

这只是已有输入协议的完整组合，不是膜处理实验、反应/输运求解或物料守恒证明。科学尺寸和显示比例保持分开；不从颜色、箭头宽度或标记大小推导数值。重新 prepare 会传播输入变化，PowerPoint 内手工移动、改色或改字不会自动重算源、选区或路由。按 [quality-gates](quality-gates.md) 为本次输出分别验证结构、实际显示、编辑及保存重开。

## 已完成的组合资格

两变体已在同一实现提交 `a85d1ef` 生成，完成 PowerPoint 16.115.2 实际导出、视觉检查、保存和独立重开。孔宽 26→38 使 overview 的实际孔宽 44.2→64.6 px、detail 的孔宽 78→114 px；各保留一个真孔。独立保存 XML 检查确认，两视图实际墨迹与图节点输入一致，四条边的实例/科学源/端口/锚点和四项条件的归属均保留。整体原生移动也已保存并独立重开；不据此宣称局部手改后仍有动态连接。

第一版五边组合触及每路线 400 节点上限，保留其失败记录，发布例子改为四条明确的关系，预算与净空未放宽。实际箭头仍呈有限圆角折线路径，布局是作者给定节点加有界规划，不是整体视觉最优。逐例数据、首次问题及编辑范围见 [组合实机记录](../assets/validation/literature-source-process.json) 的 `composition`；[公开作品](../assets/gallery/literature-source-process/manifest.json)含两份原生 PPTX、实际 PNG 和输入。
