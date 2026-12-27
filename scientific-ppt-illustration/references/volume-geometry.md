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

## 同一标量场的正负双等值面

`extract_signed_isosurfaces(cube, magnitude, *, max_faces=100000, max_vertices=100000)` 同时提取 `+magnitude` 与 `-magnitude` 两个层级，`magnitude` 必须为有限正数。返回冻结的 `SignedIsosurfaces`，`positive` 与 `negative` 分别为独立的 `IsosurfaceMesh`；`magnitude`、`total_faces`、`total_vertices` 供调用者记录阈值及总复杂度。两个成员各自保留层级、符号标签 `signed_region`、输入 SHA-256、单位及边界状态，不将两种符号合为一个没有区分的网格。

正面围绕 `value > +magnitude` 的区域向外，负面围绕 `value < -magnitude` 的区域向外。因此负面的内外约定为 `low`，与正面相反，不能对两个层级都使用 `high_inside=True` 后将其当作两个实体表面。正负号只表示输入标量的符号；轨道相位、电荷积累/耗尽及其他科学含义需要由数据来源明确，不由配色推断。

```python
from volume_geometry import extract_signed_isosurfaces

surfaces = extract_signed_isosurfaces(cube, 0.012,
                                    max_faces=8000, max_vertices=6000)
print(surfaces.total_faces, surfaces.total_vertices)
# 为两种符号分别命名和配色。输入数据及视角必须共同管理。
positive_mesh = surfaces.positive
negative_mesh = surfaces.negative
```

`max_faces` 与 `max_vertices` 在这个函数中是两面合计预算，默认 100,000，不能理解为每面各 100,000。相同网格边上两个不同层级的交点分别计数；它们不是可合并的同一顶点。两面的预扫描与精确层级样点检查全部完成后才创建任意输出顶点数组或 Mesh，所以第二面超预算或不存在时不会先构造第一面。两面都必须非空；只有单个符号表面时应明确使用单层级 API。任一原始样点恰好为正阈值或负阈值都会拒绝，既不加噪声也不移动数据值。

极端标量范围可能使两个不同层级的交点在最终浮点世界坐标中坍缩到同一顶点；双面函数会检查跨面的共享世界坐标并拒绝，避免将本应分离的层级绘为重合面。它不通过移动阈值或更改原始值来掩盖精度不足。

该 API 只提取网格，不添加 PPT 对象。分别绘制两组时须保证全局遮挡关系；逐组绘制不等于面片之间已全局排序。两面在当前相机投影中有重叠时，应由支持多网格统一深度排序的绘制入口处理，或选择明确分开的视图，不让后一组无条件盖住前一组。双面的合计 PPT 形状预算仍由绘制层独立限定。

## 预算与渲染边界

提取分两遍执行。第一遍逐四面体精确统计将生成的三角面，以及唯一穿越网格边的数量；任一预算超限会在创建顶点/面数组前失败。默认最多 100,000 张三角面和 100,000 个交点顶点。边插值利用输入浮点数的精确有理表示，避免极端有限标量范围相减溢出；若交点无法以有限浮点坐标表达，则明确拒绝。

预算约束的是三角网格拓扑。调用 `spatial_geometry.draw_mesh(..., max_shapes=...)` 时，投影面片数量仍受独立 PPT 形状预算控制；一个三角面通常需要一个原生路径，复杂等值面可能需要降采样输入或提高预算并确认文件性能。该操作不得静默删面或转换成整图位图。

测试覆盖非正交及左手仿射平面的世界平面方程与朝外法向、封闭球面的顶点共享与双面邻接、边界截断状态、精确层级节点、恒定/空表面、非法数值、极端有限标量、逐遍预算和 Cube 输入不变性。双面测试另检查正负闭合双叶各自的外向法线、符号与来源记录、非正交/左手平面的两符号绕向，以及超合计预算或缺失任一符号时在顶点插值前失败。Python 测试验证数据拓扑及网格结构；它不等同于 PowerPoint 跨平台渲染或科学计算结果的独立验证。

## 从自然语言和真实 Cube 生成原生 PPT

同一正负幅值可写成“阈值 +0.03 和 −0.03”或“±0.03”。两个数必须明确异号且十进制绝对值完全相等；范围、不同幅值、冲突单位或未确认的源坐标单位不能据此推断。

在 Skill 根目录运行。输入必须是单标量 `.cube` 或 `.cub`；下例数值仅演示写法，实际等值面阈值必须来自用户或已确认的科研流程。无需 VTK/PyVista，也不需要手工写三角面或把截图放进 PPT。

```sh
python scripts/scientific_ppt.py --brief --execute --request '把 Gaussian Cube 电子密度等值面做成原生可编辑 PPT，阈值 0.024' --source density.cube --output density-deck
python scripts/scientific_ppt.py --brief --execute --request '按 Cube 的正负等值面 ±0.036 生成原生 PPT，方位角 45，仰角 20' --source signed.cube --output signed-deck
```

文件夹内 `scenes.pptx` 是同一固定视角下可编辑的原生面片，`scene.record.json` 保存可重新编译的 Scene IR、完整网格、视角及源指纹（单文件输出亦支持 `.pptx`，但无该单独记录）。保留原始 Cube；改阈值需要从它重新提取，不是从 PPT 逆推。单层级默认非负值取高侧、负值取低侧；对称双层级分别取高/低侧，颜色只是显示约定。各层面片在同一组中按共享深度排序，不是两个可任意前后覆盖的独立群组，也不是可拖转的三维实体。可在 `edit_native` 先清点后用 `within_semantic_id=cube-surface` 加 `name_prefix="cube-surface / positive / "` 限定正面，`expected` 检查实际可见面数。颜色修改不改变源场。

默认正交方位角 35°、仰角 25° 自适应页面边框，不重写源坐标。默认合计 4,000 个输入面；最大可指定 10,000 面，实际输出仍受 Scene IR 的 5,000 原生对象、20,000 路径命令和 2 MB 源场景限制。超额或阈值恰等于网格结点会拒绝，不擅自调阈值、平滑、减面或转 PNG。缺阈值请提供可信数值；负轴计数的长度单位必须显式确认，标量单位不从文件名/标题推断。显式选项可在第二个 `--source` 提供小型 JSON，例如：

```json
{"source_sha256":"<original Cube file SHA-256>","magnitude":0.036,"scalar_unit":"source-declared units","length_unit":"bohr","colors":["BB6B51","527D9A"],"azimuth":35,"elevation":25,"max_faces":4000}
```

`level` 和 `magnitude` 二选一，单层级可用 `inside:"high"` 或 `"low"`；显式选项和请求有冲突则拒绝。闭合单层级仍沿用平均面深，未据此证明任意自遮挡。闭合双符号层先按当前相机的投影和深度范围检查：若某轴严格分离，两个符号的面内部不会因层间排序盖错；这不是同层遮挡验证。若范围重叠且合计不超过 512 面，用 Shapely 2 深度核逐一确定投影重叠处的前后关系，还用原始剔除背面后的面片、填充和同色描边绘制，只改绘制顺序。交叉、循环或精度不足会拒绝，不猜顺序。超过 512 面或缺少该可选依赖时，兼容输出仍是可编辑草案，但简短回执会标明 `depth_not_verified` 并提醒平均深度可能把符号盖错，不应据此判读。上述保证仅限生成时的固定视角和面内部，不保证描边、抗锯齿或实机像素；若改变视角，请从原 Cube 重新运行。若任一等值层在采样边界截断，开放薄面不能按闭合外壳剔除背面。此时保留原坐标、面片编号和科学绕序，不封盖、不加透明，使用可选的 Shapely 几何环境逐一核对投影重叠区域的深度关系，然后为整张三角面排序；遮挡后的面仍可通过选择窗格编辑。截断场景另受深度核验的 **512 个输入面合计**及既有配对、精度和输出预算限制。交叉、循环遮挡、不确定深度或超预算时拒绝出图，不以任意排序或隐藏一层替代。需要真实渲染或混合版时沿用 [Rendered/Hybrid 场景](rendered-3d.md)，不要将单张渲染图称为原生面片。此流程没有推断化学键或凭截图还原计算场。
