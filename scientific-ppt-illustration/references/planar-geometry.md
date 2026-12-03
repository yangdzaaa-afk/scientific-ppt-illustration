# 二维区域布尔运算与偏移

`scripts/planar_geometry.py` 使用可选 Shapely 计算二维区域，再由已有 `Canvas.path()` 写成原生复合路径。模块导入与空区域不要求 Shapely；实际构造和计算使用已核验的独立几何环境。不要为此升级 Office 共享环境。Shapely/GEOS 负责坐标计算，不代替 PowerPoint 实际渲染或科学结构判断。

## 输入与区域结果

通过 JSON 场景调用布尔、孔洞、偏移和描边实体时，使用 [region 适配器](scene-regions.md)。它复用本内核，并接入参数、嵌套坐标、样式、锚点和全场景命令预算；以下 Python API 保持不变。

```python
from planar_geometry import PolygonRegion, difference, offset, draw_region

plate = PolygonRegion(((0,0),(180,0),(180,120),(0,120)))
window = PolygonRegion(((45,35),(135,35),(135,85),(45,85)))
frame = difference(plate, window)
draw_region(canvas, 'Plate / true window', frame, '9FBBC8', origin=(200,180))
```

`PolygonRegion(outer, holes=(), max_vertices=10000)` 接受外环和显式孔洞，各环可首尾闭合，也可省略重复终点。坐标采用 Canvas 逻辑绘图单位，不是物理设备尺寸。环必须有效、面积为正；孔必须位于外环内且拓扑有效。自交、越界孔、非有限值和超出顶点预算均拒绝，不自动捕捉、平滑或修复输入来掩盖结构问题。

`PolygonRegion.from_polygons(polygons, max_vertices=...)` 从多个 `(outer, holes)` 部件建立受验证、不可变区域；`from_geometry(geometry, max_vertices=...)` 将有效 Shapely `Polygon`/`MultiPolygon` 快照转换回来，并对空结果显式返回 empty，对线、点和混合低维结果拒绝。`to_geometry()` 为现有区域提供新建的 Shapely 几何视图，几何操作仍须在调用方显式处理返回类型和预算。这几个接口供独立曲线区域适配器重用，不改变现有构造器、Scene IR 或绘图命令。

每个二维点及输出 `origin` 最多读取三个坐标以判断维度，超出二维时立即拒绝；环和全部孔洞受总顶点预算约束，无限输入不会被无界物化。

运算结果可包含多个分离区域或为空。用 `.polygons` 取得不可变的 `(outer, holes)` 元组，用 `.area`、`.island_count`、`.hole_count`、`.vertex_count` 和 `.is_empty` 检查预期。`PolygonRegion.empty()` 明确表示空结果。结果只表达二维面积；两个区域仅接触边或点时，交集降为线/点，接口明确报错，不静默丢弃。当前不提供自动 `make_valid` 修复；若后续添加，必须单独报告拓扑和维度变化。

## 操作入口

| 函数 | 作用与边界 |
| --- | --- |
| `union(*regions)` | 合并一个或多个区域；分离输入保留多个岛。 |
| `intersection(a, b)` | 求面积交集；不相交返回空，非空低维结果明确拒绝。 |
| `difference(a, b)` | 从 a 剪除 b，可形成真实孔洞或空结果。 |
| `xor(a, b)` | 对称差集，保留两者非重叠面积。 |
| `offset(region, distance, join='round', quad_segs=8, mitre_limit=5)` | 正值扩张、负值收缩；收缩可使区域消失。 |
| `stroke_to_region(polyline, width, cap='round', join='round', quad_segs=8, mitre_limit=5)` | 将有宽度中心折线展开为区域；width>0，闭合折线须显式重复首点。 |
| `simplify(region, tolerance)` | 非负容差简化，固定 `preserve_topology=True`；仍须检查重要结构是否被过度简化。 |

端帽接受 `round`、`flat`、`square`；转角接受 `round`、`mitre`、`bevel`。`quad_segs` 为每个四分之一圆的分段数，限制 1–64。圆角为多段直线近似，精度由分段数和最终使用尺寸决定；它不改变设备实际曲率。各操作可显式传 `max_vertices`；省略时沿用最严格输入预算，输出超预算时拒绝。几何有效不等于设计或科学正确，最小壁厚、孔距与连接关系仍由任务场景检查。

## 原生输出与验收

`region.to_commands(origin=(0,0), scale=1)` 或 `to_commands(region, ...)` 返回 M/L/Z 命令；外环与孔洞使用相反绕向，多个岛保留独立子路径。`scale` 必须为正，位置与尺寸变化同时作用于所有环。

`draw_region(canvas, name, region, fill, stroke=None, width=1, origin=(0,0), scale=1)` 生成一个原生复合路径对象；空区域返回 `None` 且不新增形状。用户可在 PowerPoint 编辑该对象的轮廓、填充和孔洞，但它不是可拖动的布尔运算历史，也不自动关联已用掉的操作数。保留原始区域参数才能重新计算。

非空输出在创建形状前检查填充、描边及线宽；非法样式不留下半成品对象。线宽沿用 `Canvas.path()` 的逻辑绘图单位且必须处于 DrawingML 合法范围；空区域不使用样式，不因无效的闲置样式创建对象。

结构审计及 Python 读回只能证明保存的对象和路径存在。对新构造，在孔后放置异色测试对象，用 PowerPoint 导出并检查孔贯通、岛分离、描边、接缝和透明层，再验证任务相关的编辑动作。不可用白色形状覆盖冒充孔洞。

算法及参数依据：[Shapely 2.1.2 用户手册](https://shapely.readthedocs.io/en/2.1.2/manual.html)。本模块实现的是有限、受预算约束的区域操作；不提供完整 SVG clipPath/mask、任意曲线布尔、三维实体布尔或无损 CAD 参数历史。
