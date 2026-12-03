# Cube 数据等值面

需要把一个有限的单标量 Gaussian Cube 数据集转换为可编辑矢量面片时，按需使用 `scripts/volume_geometry.py`。该模块只提取调用者提供的 Cube 标量值，不执行 DFT、插值求解、平滑、数据修复或数值扰动。

```python
from cube_data import read_cube
from volume_geometry import extract_isosurface
from spatial_geometry import Camera, draw_mesh

# 单标量文件应由用户或计算流程明确提供；标量单位不会被推测。
cube = read_cube('charge-density.cube', scalar_unit='e/Angstrom^3')
surface = extract_isosurface(cube, 0.012, high_inside=True,
                             max_faces=100000, max_vertices=100000)
print(surface.metadata['boundary_status'])
draw_mesh(canvas, 'Isosurface', surface,
          Camera(origin=(390, 310), scale=12), fill='527D9A')
```

## API 与网格约定

`extract_isosurface(cube, level, *, high_inside=True, max_faces=100000, max_vertices=100000)` 只接受 `cube_data.CubeData`，返回 `IsosurfaceMesh`，它是 `spatial_geometry.Mesh` 的子类，並具有唯讀 `metadata` 映射。立方格各轴都至少需要两个样点。阈值及两个预算必须有效；任何一个原始样值恰好等于阈值时明确拒绝，而不扰动输入科学数据或采用含混的等值节点规则。恒定场、超出数据范围的层级和无交叉面均清晰拒绝。

Cube 样点沿用解析器的 `x-outer/y-middle/z-inner` 数据顺序和完整仿射坐标。可以是有限、可逆的非正交网格；等值面顶点由连续索引坐标转换回 Cube 的世界坐标（长度单位遵循 Cube 解析器的 angstrom 约定）。不会将斜网格伪装为轴对齐坐标，也不会改写或重排 `cube.values`。

每个小立方体依三个轴的六种排列分成六个 Freudenthal 四面体。相邻小立方体共享相同面对角线。所有四面体交点边——包括网格面和立方体体对角线——均按全局端点样点 ID 去重。因此多个四面体共享同一输出顶点，形成拓扑连接的三角面网格，而不是每个四面体各自复制顶点。

## 方向、边界状态与元数据

`high_inside=True` 把高于层级的部分视为内部；`False` 则把低于层级部分视为内部。每个三角形根据内部与外部四面体质心方向单独定向，在世界坐标空间朝外。该策略考虑网格仿射手性，左手或右手坐标系皆按外部方向确定绕序。

样点体积边界不会自动封盖。边界上的网格边保留为开放边，并通过状态记录：

| `surface.metadata['boundary_status']` | 含义 |
| --- | --- |
| `truncated_at_volume_boundary` | 等值面到达采样体积边界；三角面保持开放。 |
| `closed_within_sampled_volume` | 输出网格在当前离散样点体积内闭合，网格边均由两片三角面共享。 |

“在采样范围内闭合”只描述离散网格拓扑，不代表真实材料或分子表面必然封闭。其余元数据包含边界边数、层级、内外约定、输入文件名与 SHA-256、长度/标量单位、网格计数、仿射基向量和提取方法。来源说明不会声称输入计算已经独立复核。

内部边界边、边被超过两片三角形共享、重复世界顶点、退化三角形或非有限坐标都会被拒绝；模块不会填补洞、做布尔运算或修复网格。`Mesh` 适合固定视角的面片表达，不是具有法线/材质/拓扑编辑界面的三维实体模型。

## 预算与渲染边界

提取分两遍执行。第一遍逐四面体精确统计将生成的三角面，以及唯一穿越网格边的数量；任一预算超限会在创建顶点/面数组前失败。默认最多 100,000 张三角面和 100,000 个交点顶点。边插值利用输入浮点数的精确有理表示，避免极端有限标量范围相减溢出；若交点无法以有限浮点坐标表达，则明确拒绝。

预算约束的是三角网格拓扑。调用 `spatial_geometry.draw_mesh(..., max_shapes=...)` 时，投影面片数量仍受独立 PPT 形状预算控制；一个三角面通常需要一个原生路径，复杂等值面可能需要降采样输入或提高预算并确认文件性能。该操作不得静默删面或转换成整图位图。

测试覆盖非正交及左手仿射平面的世界平面方程与朝外法向、封闭球面的顶点共享与双面邻接、边界截断状态、精确层级节点、恒定/空表面、非法数值、极端有限标量、逐遍预算和 Cube 输入不变性。Python 测试验证数据拓扑及网格结构；它不等同于 PowerPoint 跨平台渲染或科学计算结果的独立验证。
