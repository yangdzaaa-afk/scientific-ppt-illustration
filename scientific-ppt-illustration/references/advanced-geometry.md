# 高级构造的开放入口

当前模块是可组合的有限几何工具，保留现有 Canvas 与路径语法。先查询 [capabilities.md](capabilities.md) 决定已有方法和验证范围；新的通用模块仍需按任务实机检查。

## 可调几何与高级格式

`advanced_drawingml.adjustable_frame(canvas, name, x, y, w, h, wall_fraction=.15, fill=..., stroke=...)` 生成真实内孔的矩形框，`avLst` 保存壁厚比例、`gdLst` 根据短边计算几何、`ahXY` 提供控制柄、`cxnLst` 定义连接点。比例范围 .03–.45，位置尺寸沿用 Canvas 的逻辑 px。`wallAdj` 是 3000–45000 的归一化值，改变该值后路径重新求值；这与生成后只能整体缩放的普通自由路径不同。

此矩形框已在 PowerPoint macOS 16.115.2 用原生脚本接口读到一个 adjustment，并从约 .15 改为 .30；保存、独立重开及实际预览均通过。鼠标拖动黄色控制柄没有实测，极坐标控制柄及其他参数化形状仍需自己的探针。

`set_stroke(shape, color=..., width=..., cap=..., join=..., dash=..., head=..., tail=..., compound=...)` 设置有限合法的线条样式，线宽采用 pt。端点方向要以实际箭头渲染核对，不把普通线段叫附着连接符。`set_effects(shape, shadow=..., glow=..., soft_edge=...)` 设置原生外阴影、发光和柔边，长度均为 pt；它完整替换对象现有的 effectLst/effectDag，包括未在新配方中提供的反射等效果，不做局部追加。用户稿只有在当前任务授权替换整套效果时才调用，不表示已支持任意效果DAG。精确参数和枚举以实现签名及异常为准。

## 空间、曲面与路径

`spatial_geometry.Camera` 提供共同的正交或透视数学相机；`transform_points()` 支持围绕指定 pivot 的旋转、缩放与平移。`revolve_profile()` 将半径/高度轮廓旋转成网格；`loft_sections()` 连接对应顶点数和方向一致的截面；`draw_mesh()` 计算面法向和有限的平面明暗，把可见面输出成语义组内的原生路径。旋转体、放样均是外部数学构造，不是 PowerPoint 内可任意旋转的完整CAD。非相交不透明面的深度排序不等于相交透明体的精确隐藏面消除，复杂相交应拆分或改用更合适表示。

不透明面片之间的细白缝可用 `draw_mesh(..., seam_width=.4)` 缓解：为每个面添加与自身填充色一致的细描边。宽度采用 Canvas 逻辑 px（90 px/in），合法范围 0–0.5，默认 0.4；设为 0 可关闭。外轮廓最多会向外扩展半个描边宽度，最终需在目标出版尺寸检查。该处理仅用于不透明面，不能套用于半透明材质，否则重叠的填充和描边可能使接缝变深；透明图层应共享边界、合并区域或调整表示方法。

`path_algorithms.resample_polyline()` 按弧长采样，`simplify_polyline()` 根据容差减少冗余点，`variable_width_outline()` 将中心线与宽度序列/函数生成闭合带轮廓。它可用于变宽箭头、纤维与流线，不能当作闭合空间圆管。有效二维多边形的布尔、偏移和描边展开见 [planar-geometry.md](planar-geometry.md)，开放三维路径扫掠见 [sweep-geometry.md](sweep-geometry.md)。这些工具都不自动修复任意自交，也没有NURBS求解器。

生成网格或重复结构前先限定面/对象预算，突出轮廓与功能区域，不把大量三角面数量当作精度证明。相邻面复用同一顶点来源；半透明片不能一律用重叠消白缝，以免颜色变深。几何变更后重新计算锚点和标注，再统一材质与主光方向。

## 官方属性依据

- [CustomGeometry](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.customgeometry)：几何列表、guide、handle、连接点、文字区域和路径。
- [AdjustHandleXY](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.adjusthandlexy)：XY 调整引用、范围与位置。
- [EffectList](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.effectlist)：简单效果容器。

规范只证明属性可表达。新参数组合需要在目标 PowerPoint 版本实际生成、导出、修改和重开，才能记录对应案例通过。
