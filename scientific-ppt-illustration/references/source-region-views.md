# 同源区域与多个原生视图

`scripts/source_region_views.py` 从一个有来源身份的二维区域和一个选区，实际派生 overview 与多个 detail。它是显式 Python 入口，不改 `default_registry`，不新增 Scene JSON 类型，也不读取论文图片。模块导入不要求 Shapely；实际准备复用已验证的几何环境。

## 输入与视图合同

```python
from planar_geometry import PolygonRegion
from source_region_views import (
    SourceRegion, SourceFeature, Selection, View,
    prepare_region_views, emit_region_views,
)

region = PolygonRegion(((10,10),(110,10),(110,80),(10,80)),
    holes=(((40,30),(60,30),(60,50),(40,50)),))
source = SourceRegion('sheet', region, 'planar', 'um (schematic)',
    features=(SourceFeature('site-A', (75,45)),),
    provenance=('Original authored concept; not measured microstructure',))
selection = Selection('ROI', 'sheet',
    PolygonRegion(((35,20),(95,20),(95,70),(35,70))), 'planar', 'um (schematic)')
views = (
    View('overview','sheet','ROI','overview',(2,0,0,2,50,160),'2 page px / source unit; schematic'),
    View('detail','sheet','ROI','geometric-planar',(4,0,0,4,450,120),'4 page px / source unit; schematic'),
)
prepared = prepare_region_views(source, selection, views)
root = emit_region_views(canvas, 'Sheet views', prepared)
```

`SourceRegion.geometry` 与 `Selection.geometry` 接受已有 `PolygonRegion` 或 `PathRegion`，保留孔、凹域和多岛。`PathRegion` 是已经采样/布尔后的面积快照；其历史进入来源记录，不重新恢复理想曲线。需要从曲线构造面积时先按 [path-regions.md](path-regions.md) 提供显式容差。输入必须有效；空源、空交集、仅线/点的接触结果拒绝，不修复或补洞。

source/selection 的 `source_id`、`coordinate_kind` 和 `units` 必须一致。view 必须声明对应 `source_id`、`selection_id` 和唯一 `view_id`。单位是调用者提供的坐标说明，不能证明输入为实验尺寸。每个视图都须提供非空 `display_scale_note`。

矩阵约定为 `(a,b,c,d,e,f)`：`x'=a*x+c*y+e`，`y'=b*x+d*y+f`，输出为最终页面 logical px。

| 源坐标 | 允许的视图 | 变换与含义 |
| --- | --- | --- |
| `planar` | `overview`、`geometric-planar` | 只接受相似变换：平移、旋转、统一缩放、反射；拒绝剪切与非等比缩放。有限浮点判据为列长度相对差和归一化内积不超过 `1e-12` |
| `parameter` | `overview`、`parameter-chart` | 接受明确声明的有限可逆仿射；没有保长、保面积、等距展开或三维相机放大的承诺 |

矩阵各值绝对值上限 `1e6`，两列长度须在 `[1e-6,1e6]`；归一化行列式绝对值须至少 `1e-10`。实际原生尺寸/精度仍可继续拒绝极小或塌缩输出。参数图只重表达提供的二维参数域，模块不提供 UV 到三维曲面的反解或度量。

## 同一个交集如何传播

准备时只做一次 `source ∩ selection`。overview 的 `body` 是全源，另有 `selected` 交集角色；每个 detail 的 `body` 都是该交集经各自矩阵的像。共同源、选区和样式的输入变更会重算所有视图，不是复制已画图形。各视图原生量化独立，因此反变换后的边界可能有有限网格差，不承诺各 viewport 的浮点轮廓逐点相等。

`SourceFeature(feature_id, point)` 只是显式来源点，点必须属于源的填充区域，不能位于孔内。所有视图复用这个源点。overview 显示所有点，detail 只显示交集覆盖的点；落在交集外的点仍以 `in_view=False` 留在公开 anchors 中。`RegionViewStyle` 统一控制三个纯色 RGB 和点标记的页面半径；默认标记为 16 边形显示符号，半径不是材料尺寸或原子半径。设 `feature_radius_px=0` 可不绘制符号而保留 anchors。

## 给外部标签或流程 planner 的公开结果

```python
detail = prepared.view('detail')
obstacle_region = detail.ink_contour  # PolygonRegion; final page px
material_region = detail.page_contour
selected_region = detail.selection_contour
for anchor in detail.anchors:
    if anchor.in_view:
        print(anchor.feature_id, anchor.page_point)
frame_points = dict(detail.selection_frame_anchors)
```

每个 `PreparedView` 公开 `source_id/selection_id/view_id`、`coordinate_kind/units/view_kind`、`transform`、`display_scale_note`、`source_bounds`、`selection_bounds`、以上三种轮廓及 anchors。bounds 是源坐标中的全源与**交集**包围盒，不是选择器自身边界；frame anchors 是这个交集包围盒角点/中心经视图变换的页面点，可能落在孔或空白中，不能冒充材料位点。

`page_contour` 与 `selection_contour` 来自实际 `Canvas.path` 整数网格及 EMU 映射的重建。`ink_contour` 是所有实际层的并集，包含可能伸出主体边缘的点标记；当前无描边。外部 planner 可直接使用 `.polygons` 或 `.to_geometry()`，无需本模块私有函数。科学 `source_id` 可以跨视图共享；外部图节点应另用自己的 instance/view 身份，避免把多个页面实例合并。没有动态注册、路由或自动放大引线。

`PreparedRegionViews` 还公开 `selected_region`、`source_bounds`、`selection_bounds`、`cost`、`source_sha256`，以及返回可序列化副本的 `record()` 和完整计划 `sha256`。来源 SHA 绑定输入区域、已有 PathRegion 历史、显式点、单位和来源说明；计划 SHA 另绑定选区、视图、样式、预算、所有实际轮廓与输出命令。它不是文献科学正确性或任意运行时版本兼容证书。

## 原生编辑与成本边界

`emit_region_views` 在第一次 Canvas 调用前以相同有限预算重准备并核对完整计划，不信任 frozen 对象中的成本或轮廓。发射一个真实 root，子组名为 `root / view_id`；叶为 `body`、overview 的 `selected` 和 `feature:feature_id`。原生描述记录 source/selection/view 身份、来源 SHA 和计划 SHA。根/子组可以独立移动，单层可改色；手改不会反推源坐标、刷新其他视图、重建 anchors 或更新外部 planner 轮廓。

固定上限只可降低：8 views、64 features、4096 输入顶点、20000 发射顶点、600 含组对象、20000 路径命令、2000000 声明 work units；零渐变 stop。精确成本包含 root、每视图组、所有填充层和标记。work 计入输入顶点配对容量、点归属检查容量和变换/原生准备顶点，不是实际 GEOS 指令、FLOP 或运行时间。prepared JSON 上限 8 MB。`min_feature` 为 `[.0001,1]` 页面 px 的既有原生最小净距判据，不是一般壁厚证书。

异常或静默修改旧内容时，发射器恢复原 slide XML 节点及 children identity/order，保留旧嵌套叶句柄。这是局部发射保护，不扩展为文件、关系、其他页或 Office 事务。无依赖时明确拒绝实际准备，不以跳过测试或替换图片完成任务。

## 四个原创建模案例与验证

```sh
python -B examples/build_source_region_views_benchmark.py --out-dir /absolute/new/directory
python -B -m unittest discover -s tests -p test_source_region_views.py -v
```

两类材料各两变体：带两个孔和凹口的 catalyst sheet、含孔/凹域的三个分离 active domains。每页 1 overview + 2 detail，含原点偏移、部分裁剪、孔裁开、反射相似变换以及明示 affine parameter chart；一个变体以 `PathRegion` 输入。案例均为原创概念，不重画论文。

保存后的独立 oracle 不调用生产矩阵/布尔/原生解码器：从源多边形重建交集，逆解实际 DrawingML path 整数坐标、EMU viewport 与组映射，比较面积/孔岛/边界/点位置、RGB 和来源身份，并核成本。位置、颜色、来源身份被损坏的文件必须检出；聚焦测试也验证源、选区、选点与样式的多视图传播、预算和旧节点保护。误差是保存网格相对已采样输入的测量，不能扩为理想曲线、全局拓扑或 PowerPoint 像素误差界。

2026-12-05 主会话已在 PowerPoint 16.115.2 完成四页实际导出、视觉检查、保存及独立重开，并对 `Source views` 做原生整体移动、对 `Source views / detail-main / body` 做独立改色。后者仅在任务副本中解组两个祖先；原稿分组保留，副本中的两个组身份不再存在。逐例范围见 [实机记录](../assets/validation/literature-source-process.json) 的 `region-views`，原生文件与真实预览见 [作品清单](../assets/gallery/literature-source-process/manifest.json)。子组单独移动、控制点编辑和编辑后自动联动没有在本轮取得资格；生成或 Python readback 仍不能代替实际显示检查。
