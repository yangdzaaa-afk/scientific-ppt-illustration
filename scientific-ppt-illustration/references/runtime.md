# 执行与环境

仅在需要运行生成器、审计器、PowerPoint 导出或排错时读取。构造方法按当前对象读取对应文档，不预读全部源码。

## 环境与输出

R12 新入口为 `build_curved_field_benchmark.py`、`build_hollow_surface_benchmark.py`、`build_cylinder_bond_benchmark.py`、`build_variable_arrow_benchmark.py`、`build_shadow_feather_benchmark.py`、`build_periodic_structure_benchmark.py --records-dir <导入记录目录> --coordinated-labels` 及 `build_r12_integrated_benchmark.py`，均在 `examples/`，输出到全新 `--out-dir`。按 [作品库](figure-gallery.md)和专属 reference 选择有限域。周期源解析与原生绘图可在具备 Pymatgen、Shapely 和原生输出依赖的同一兼容环境执行；也可按任务分环境传递已校验记录，但不能借此省略 CIF 回归。POSCAR 位置子集无需 Pymatgen。非零阴影羽化和曲管内部覆盖均显式启用，默认旧行为保留；示意箭带的颜色是页面仿射场，宽度按弧长变化。原生手动修改后不自动重算几何、路由、光照或阴影。

第十一轮入口为 `build_curved_sweep_benchmark.py`、`build_hollow_revolution_benchmark.py` 和 `build_planar_shadow_benchmark.py`，均位于 `examples/`，使用 `--out-dir <全新目录>`。连续弯管可用 Office 解释器；真实空腔与阴影 prepare 需可选 Shapely/GEOS 环境，导入/注册仍保持 lazy。三者通过显式注册组合，不进入 default_registry；世界几何保留模型单位，光向保持世界坐标，Scene 页面变换只作用于相机 origin/scale。三组各六页及两个原生编辑探针的实际范围见[弯管](../assets/validation/round11-curved.json)、[空腔](../assets/validation/round11-hollow.json)、[阴影](../assets/validation/round11-shadows.json)；亮缝、分层 penumbra 和原生边界误差按专属 reference 保留。

第九轮组合入口：`examples/build_visual_region_ab.py`、`examples/build_curve_scene_ab_benchmark.py`、`examples/build_shared_color_benchmark.py --geometry-mode shared-grid-cover`、`examples/build_integrated_scientific_figure.py`，均输出到全新目录。前两项和完整组合需可选Shapely几何环境；shared-color生成器在Office解释器也可用。显式注册`register_visual_scene`／`register_curve_arrow_scene`，不改变default_registry。原生A/B、真实PowerPoint PNG与源参数已公开于[图册](figure-gallery.md)；[第九轮集成记录](../assets/validation/round9-integration.json)保留当轮回归与有限实机范围。

先核对本机环境清单、目标解释器和渲染工具。任务所需依赖缺失且用户已授权安装时，沿用该授权补齐并继续，不重复询问、不以缺依赖跳过所需验收。优先复用兼容环境，保存已装包清单和约束，保留原有版本，验证导入与依赖一致性后刷新本机清单。`requirements.txt` 为核心、`requirements-geometry.txt` 为几何扩展、`requirements-scientific.txt` 为完整科研输入/绘制与 Skill 校验入口；按实际功能配置，不用项目默认同步删除共享环境中的其他包。

`SKILL_PYTHON` 表示已核验且包含 `python-pptx`、`lxml` 的解释器，`TASK_OUTPUT` 表示任务输出目录。以下命令从 skill 根目录运行；先设置这些变量并创建输出目录，确保文件名尚未使用。不把运行产物写回 skill。macOS 的 PowerPoint 输入副本和输出使用应用自有沙盒中的固定目录，由 Python 将完成的结果复制回任务目录。

```bash
"$SKILL_PYTHON" -B examples/build_native_scenes.py --parameters examples/native-scene-parameters.json --out "$TASK_OUTPUT/native-scenes.pptx"
"$SKILL_PYTHON" -B scripts/audit_pptx.py "$TASK_OUTPUT/native-scenes.pptx" --native-only --strict --out "$TASK_OUTPUT/native-scenes-audit.json"
"$SKILL_PYTHON" -B scripts/render_powerpoint.py "$TASK_OUTPUT/native-scenes.pptx" --out-dir "$TASK_OUTPUT/native-scenes-preview" --roundtrip
```

这些生成脚本是原创能力示例；它们自身不是通用场景解析器。基础组合可使用 [可执行 Scene IR v1](scene-compiler.md)；未接入协议的专业对象仍需按部件和科学关系组合 helpers。各示例用途见 [examples.md](examples.md)。

PPTX 默认拒绝覆盖。明确重新生成自己创建的产物时才使用 `--overwrite`；PowerPoint 预览使用新的输出目录。临时解析、测试文件进入任务 `work/`，交付物进入指定输出目录。

## 按功能调用 helpers

| 要完成的操作 | 入口 |
| --- | --- |
| 路径、圆柱、投影、渐变和分组 | `scripts/pptx_primitives.py` |
| 能力状态、参数入口、技法查询和已维护枚举 | `scripts/query_capabilities.py` |
| 原生壁厚控制柄、描边/端点与简单效果 | `scripts/advanced_drawingml.py` |
| 数学相机、绕基点变换、旋转体、截面放样和原生面片 | `scripts/spatial_geometry.py` |
| 恒半径、开放平面 C1 cubic 链的连续圆截面弯曲扫掠 | `scripts/curved_sweep.py` / `scripts/scene_curved_sweep.py`，见 [curved-sweep.md](curved-sweep.md)；显式 `register_curved_sweep_scene`，受限正交视向，原生分区亮缝仍可见 |
| 共同内外分段线性截面的真实空腔、口沿、底面与角色来源 | `scripts/hollow_revolution.py` / `scripts/scene_hollow_revolution.py`，见 [hollow-revolution.md](hollow-revolution.md)；显式 `register_hollow_revolution`，prepare 需可选几何环境 |
| 同源世界网格向真实平面接收域的方向光硬影/有限方向覆盖层 | `scripts/planar_shadows.py` / `scripts/scene_planar_shadows.py`，见 [planar-shadows.md](planar-shadows.md)；显式 `register_planar_shadow_scene`，prepare 需可选几何环境，有限方向产生阶梯 penumbra |
| 显式三维结构输入、坐标/键来源与 Native 圆柱键球棍 | `scripts/structure_data.py` / `scripts/cylinder_bonds.py` / `scripts/scene_ball_stick.py`，见 [ball-stick-scene.md](ball-stick-scene.md) 与 [cylindrical-bonds.md](cylindrical-bonds.md)；默认 Scene IR `ball_stick` 发射原生圆柱键和球面，Python 直接调用旧 `prepare_ball_stick` 时保留 ribbon 计划。输入解析无需 Shapely，Native 球棍 prepare 需可选几何环境 |
| 等弧长折线采样、简化、变宽闭合带 | `scripts/path_algorithms.py` |
| 曲线极值边界估计、有误差预算的自适应折线 | `scripts/path_geometry.py`，见 [path-geometry.md](path-geometry.md) |
| 曲线填充规则、描边面积、区域布尔与原生量化预检 | `scripts/path_regions.py`，见 [path-regions.md](path-regions.md)；使用可选几何环境 |
| JSON 场景编译与显式网格适配 | `scripts/scene_compiler.py` / `scripts/scene_mesh.py`，见 [scene-compiler.md](scene-compiler.md) / [scene-mesh.md](scene-mesh.md)；可显式选择 `opaque_visibility.mode=local_depth`，省略保持 centroid |
| 正交不透明凸面局部深度、可见复合面、源边/生成边与隐线 | `scripts/mesh_visibility.py`，见 [mesh-visibility.md](mesh-visibility.md) / [mesh-visibility-index.md](mesh-visibility-index.md)；显式 local_depth 路径默认使用确定性候选索引，可选几何环境，保留来源和精确输出成本 |
| 显式截面的静态玻璃/液体层计划与原生发射 | `scripts/optical_layers.py` / `scripts/scene_optical.py`，见 [optical-layers.md](optical-layers.md)；前视开口圆柱/平板窗口，不等于物理光线追踪 |
| 跨平面、圆柱侧带、球面的原生矢量材质层 | `scripts/material_compiler.py` / `scripts/scene_material.py`，见 [material-compiler.md](material-compiler.md)；固定视图艺术近似，不是 PBR |
| 六类已声明解析面的参数点、法线、切向与受限世界反解 | `scripts/surface_coordinates.py:SurfaceMap`，见 [surface-coordinates.md](surface-coordinates.md)；不是纹理区域 warp 或遮挡证明 |
| 显式晶格、基元、整数超胞、Miller 面与双边界切片 | `scripts/crystal_geometry.py`，见 [crystal-geometry.md](crystal-geometry.md)；保留来源与倒易约定，不推断晶相/键 |
| 带孔/凹边/多岛区域内的有限宽 Voronoi 晶界墨迹 | `scripts/grain_texture.py`，见 [grain-texture.md](grain-texture.md)；概念排布，需可选 Shapely/GEOS |
| 在显式 PathRegion 内裁切拉丝线或有限纤维并输出独立可编辑路径 | `scripts/procedural_texture.py`，见 [procedural-textures.md](procedural-textures.md)；需要可选 Shapely/GEOS，无裁剪后备输出 |
| 将已放置的 RouteResult 平滑为单源/单目标 C1 曲线箭头 | `scripts/curve_arrows.py`，见 [curve-arrows.md](curve-arrows.md)；对用户提供障碍复核线宽和箭头足迹，不推断科学语义 |
| 解析曲面投影、有限渐变区与自适应发射计划 | `scripts/smooth_surface.py` / `scripts/surface_shading.py` 与 `scripts/oblique_tube_surface.py`，见 [smooth-surfaces.md](smooth-surfaces.md)；侧视 RadiusTube/BentRibbon 和有限正交相机的凸直轴锥台为两组独立域 |
| 网格诊断、显式清理、受控减面与共面合并 | `scripts/mesh_processing.py`，见 [mesh-processing.md](mesh-processing.md)；不新增第三方依赖 |
| 受限 SVG 文档与本地组件引用 | `scripts/svg_import.py` / `scripts/compile_svg.py`，见 [svg-documents.md](svg-documents.md) |
| 本地 SVG 纯色描边展开、完整仿射与裁剪 | `scripts/svg_clip.py`，见 [svg-stroke-clipping.md](svg-stroke-clipping.md)；需可选几何环境，输出为静态 paint 轮廓 |
| SVG RGB/RGBA 与受限原生渐变转换 | `scripts/svg_paint.py`，见 [svg-gradients.md](svg-gradients.md)；渐变遵循所选模式与显式近似选项 |
| PPTX 对象盘点、哈希保护、定点属性修改 | `scripts/edit_native.py` |
| 场景版本、人工改动与重生成覆盖风险分析 | `scripts/scene_diff.py` / `scripts/scene_diff_mesh.py`，见 [scene-diff.md](scene-diff.md) / [scene-diff-mesh.md](scene-diff-mesh.md)；网格实际输出与来源/处理/深度证据分别比较，不启用 mesh 更新 |
| 保留人工编辑的三方计划、有限属性应用与显式撤回 | `scripts/scene_update.py`，见 [scene-update.md](scene-update.md) |
| 连续接受基线、local override、有限源值写回与历史 bundle | `scripts/scene_baseline.py`，见 [scene-baseline.md](scene-baseline.md) |
| 保存差异逐项接受、资源完整性和运行时迁移检查 | `scripts/scene_versions.py`，见 [scene-versions.md](scene-versions.md) |
| 字体文件解析与文字度量估算 | `scripts/font_metrics.py`，见 [label-layout-routing.md](label-layout-routing.md)；需要 Pillow，复杂脚本需 RAQM 并显式 direction/language |
| 按轮廓/孔洞安排标注及局部禁区 | `scripts/label_layout.py`，见 [label-layout-routing.md](label-layout-routing.md)；需要可选 Shapely 几何环境 |
| 以显式端口和净空为约束规划引线/箭头 | `scripts/route_paths.py`，见 [label-layout-routing.md](label-layout-routing.md)；有限可见性图与 A* 预算，失败需要显式处理 |
| 复合开孔板、锚点对齐、阵列、分层容器、梳齿电极和连接符 | `scripts/scientific_components.py` |
| 形状三维、组级场景与二维组变换 | `scripts/native3d.py` |
| 连续自由轮廓与配方几何 | `scripts/contour_geometry.py` |
| 层状、蜂窝、帽状阵列和核壳示意 | `scripts/material_architectures.py` |
| 原生性、ZIP/XML、关系、枚举与参数检查 | `scripts/audit_pptx.py` |
| 任务指定参考 PPTX 的三维属性、图片依赖与组级归属 | `scripts/catalog_native3d.py` |

按需要调用 helpers；仅为修复、扩展或理解参数时读取相关实现。基础能力不足时补通用构造，保留原有模块边界。分组、坐标单位及返回值约定见 [geometry.md](geometry.md)。基础二维/原生三维组合已有 [Scene IR v1](scene-compiler.md)；JSON 场景可通过 `scripts/scene_compiler.py --scene <文件> --output <新PPTX>` 编译。它尚未接入所有既有生成器；其他对象仍可按需组合 helpers 或通过受信任的显式适配器注册。

## 标签、字体度量和路由

从几何环境运行 `examples/build_labels_routing_benchmark.py --out-dir <新目录>` 可生成空心器件、材料岛与概念网络的六种布局，以及四页字体校准探针。`FontFace`/`TextMetrics` 记录实际文件哈希、fallback、大小、ink bounds 和显式边距；这些是 FreeType/RAQM 估算，不是 PowerPoint 文本框的精确字形边界。标签使用 PolygonRegion/PathRegion 的轮廓与孔洞；路径使用显式 ports、净空和有界可见性图搜索。PowerPoint 移动对象后，布局和路由不会自动重算。完整参数、结果格式和限制见 [label-layout-routing.md](label-layout-routing.md)。

## PowerPoint 导出与编辑

`render_powerpoint.py` 通过 macOS PowerPoint 原生文档接口打开隔离副本，导出 PDF，再由 `pdftoppm` 生成 PNG；`--roundtrip` 另存往返 PPTX。默认将任务副本、PDF 和往返文件放在 `~/Library/Containers/com.microsoft.Powerpoint/Data/Documents/Codex-PowerPoint-Render/pages`，使用 UUID 文件名隔离各次运行。PowerPoint 只读写自身容器，Python 负责复制发布到 `--out-dir`，PDF 转 PNG 的打包目录也不交给 PowerPoint。成功后仅清理本次 UUID 文件，固定目录和其他运行的文件保留；失败时列出并保留副本、PDF、往返文件及预览路径。不修改应用沙盒或系统权限。

`--stage-root` 仅用于显式指定另一个已授予 PowerPoint 访问权的固定目录，PowerPoint 会使用其中的 `pages` 子目录；新建项目目录不等于已授权，仍可能触发访问弹窗。默认容器不存在时先检查 PowerPoint 安装或报告缺失，不回退到随机外部目录。输出与暂存目录不得互相包含。需要现有 Microsoft PowerPoint 与 `pdftoppm`，渲染脚本不执行点击、键盘或 computer use，不关闭用户已有文档。

逐页查看导出预览，再单独验证任务需要的编辑动作，并对往返副本重新审计。导出成功不能证明视觉或编辑已通过。结构审计、显示、编辑与保存重开分别按 [quality-gates.md](quality-gates.md) 留证。PowerPoint 或接口不可用时记录具体未验证项，不切换替代引擎冒充验收。

`render_pptx.py` 是保留的 LibreOffice 兼容性诊断工具，仅在用户明确允许时使用，输出不作为 PowerPoint 验收。用户未要求兼容性诊断时不读取或执行它。

维护 helpers 或审计/渲染脚本后，按改动运行相关测试；需要完整回归时从 skill 根运行 `"$SKILL_PYTHON" -B -m unittest discover -s tests -v`。改几何、分组或材质后还需重建受影响示例并在 PowerPoint 检查；纯文字修订不扩大成绘图验收。

第六轮示例与实机范围：`examples/build_material_benchmark.py --out-dir <新目录>` 生成跨几何材质基准，`examples/build_smooth_surface_benchmark.py --out-dir <新目录> --preview` 生成六幅侧视解析曲面案例；其记录见[材质](../assets/validation/round6-material-compiler-macos-20261203.json)、[光学](../assets/validation/round6-optical-layers-macos-20261203.json)和[侧视曲面](../assets/validation/round6-smooth-surfaces-macos-20261203.json)。第七轮 `examples/build_oblique_tube_benchmark.py --out-dir <新目录>` 生成三幅斜视直轴锥台案例，范围见[第七轮记录](../assets/validation/round7-oblique-tubes-macos-20261203.json)。集成后完整回归运行 731 项：geometry 728 通过/3 条件跳过，Office 599 通过/132 可选几何跳过；资格仍只对应各记录列出的对象和编辑动作。

需要在孔洞、凹边或多岛二维材料区域内生成拉丝/纤维标记时，使用几何解释器运行 `examples/build_procedural_texture_benchmark.py --out-dir <全新目录>`，并查看[第七轮 PowerPoint 记录](../assets/validation/round7-procedural-texture-macos-20261204.json)。当前只实现确定性的拉丝与有限纤维；纹理只是示意，实机观察到拉丝较密。Office 解释器缺少可选 Shapely/GEOS 时，这条裁剪功能应返回明确拒绝。

已有折线路由需要平滑显示时，使用 `examples/build_curve_arrow_benchmark.py --out-dir <全新目录>` 生成反应弧、器件流线和网络连接三个单终点例子；主机 PowerPoint 16.115.2 检查、C1/净空 oracle 与代表性箭头头改色保存重开见[曲线箭头验收记录](../assets/validation/round7-curve-arrows-macos-20261204.json)。此编译器不负责规划初始路线，也不处理分支、合流或反应语义。

第八轮入口分别是 `examples/build_grain_texture_benchmark.py`（可选几何环境）、`examples/build_crystal_geometry_benchmark.py` 和 `examples/build_surface_coordinate_benchmark.py`，均使用 `--out-dir <全新目录>`。原生文件、实际 PowerPoint PNG 和参数已配对放入[科研作品图册](figure-gallery.md)。最终双环境回归各799项：geometry 795通过/4条件跳过，Office 644通过/155可选依赖跳过，零失败；历史保存fixture显式启用。详见[集成记录](../assets/validation/round8-integration.json)，不将参数坐标、X-ray晶胞或概念晶界外推为纹理warp、遮挡或真实结构数据导入。

本轮新增能力探针：`"$SKILL_PYTHON" -B examples/build_capability_benchmark.py --out-dir <不存在的新目录>`，再用默认沙盒路径的 `render_powerpoint.py` 导出，实际看图、往返审计并单独记录编辑动作。生成器不自动把检索目录中的验证状态改成通过。

## 可选平面几何环境

区域布尔、网格可见性、轮廓标签/路由、纹理、空腔和投影阴影等扩展使用 Shapely/GEOS；按 `requirements-geometry.txt` 配置兼容环境，优先复用已验证解释器。用户已授权时为目标验证环境补齐依赖，保留原包版本与锁定组合。将已验证解释器赋给 `SKILL_GEOMETRY_PYTHON` 后运行；R12 补齐环境使用 Shapely 2.1.2 / GEOS 3.13.1。其他机器按其实际环境选择，不把开发机路径视为可移植依赖。

使用几何环境运行 `examples/build_general_geometry_benchmark.py --out-dir <新目录>`；PowerPoint 导出仍可由原 Office 环境执行。`examples/verify_general_geometry.py` 只验证这一专用八页基准中的目标移动、连接符自动跟随和独立保存重开，保护原文件及其他窗口。结构与显示、动态跟随分别记录。

单标量 Cube 三角面提取见 [volume-geometry.md](volume-geometry.md)；`build_general_geometry_benchmark.py` 同时含 analytic isosurface fixture。检查提取面预算、截断/闭合状态和原生投影形状预算；三角网格导出不是计算结果认证。

数据模块 `scalar_fields.py` 与 `cube_data.py` 使用标准库，无需 Shapely。`examples/build_scientific_data_benchmark.py --out-dir <新目录>` 创建解析函数和解析 Cube 测试文件，再输出原生热图、等值线和色标；这些测试数据不代表实验或电子结构结果。真实数据任务必须保留来源、坐标单位、标量单位和显示聚合方式。

`examples/build_signed_surface_benchmark.py --out-dir <新目录>` 生成解析正负双叶体与原生金属颗粒三页案例；多网格共享排序和场景编译均不依赖 Shapely。`examples/build_scene_benchmark.py --out-dir <新目录>` 用同一编译器运行 `examples/scenes/` 的三种 JSON 构造。`examples/verify_compiled_scene.py <PPTX> --out-dir <新目录> --shape <唯一顶层对象名> [--slide 1]` 仅在隔离副本上原生移动指定形状/组、保存并独立重开，不写回场景参数，不修改源文件或其他窗口。

`examples/build_anchor_benchmark.py --out-dir <新目录>` 生成两个锚点依赖场景：上游宽度相差 90 逻辑 px，其他关联对象和文字按依赖重新定位。对该专用案例原生移动 `cell` 后，`verify_compiled_scene.py` 还会核对保存文件中真实附着端点与当前连接点位置。它不在 PowerPoint 内更新 JSON 布局标签，不验证复杂避障或约束联动。

`examples/build_region_benchmark.py --out-dir <新目录>` 需使用 Shapely 几何环境，将板件真实孔洞、分流实体和多岛电极通过同一编译器生成两版。协议见 [scene-regions.md](scene-regions.md)。库函数在依赖缺失时明确拒绝，不在函数内部安装包；执行代理按本节已有安装授权补齐后继续验证。

曲线面积使用 `path_regions.fill_path` / `stroke_path` → `region_boolean` → `prepare_native`，需要绘制时调用 `draw_path_region`。填充可先变换控制点再采样；要变形原始描边时须先在局部坐标展开面积，再以 `transform_region` 变换面积，不能以页面平均线宽替代。采样、圆盘误差、布尔拓扑与原生量化分别记录。受限 SVG clipPath 通过独立 [裁剪适配器](svg-clipping.md) 和 [描边实体适配](svg-stroke-clipping.md) 复用这些接口；Scene IR 尚无通用曲线 region 表达式。使用几何环境运行 `examples/build_curve_region_benchmark.py --out-dir <新目录>`，再运行 `examples/probe_curve_region_benchmark.py <该目录>/benchmark-manifest.json`；详细预算、空结果和拒绝边界见 [path-regions.md](path-regions.md)。

`examples/build_svg_path_benchmark.py --out-dir <新目录>` 在已有 Office 环境即可运行，将 SVG path d、椭圆弧、相对平滑曲线和几何矩阵通过同一协议生成两版。见 [svg-paths.md](svg-paths.md)。路径解析仅依赖标准库，不读取外部文件、网络资源或 SVG XML。

`scripts/compile_svg.py --svg <本地文件> --output <新PPTX>` 读取受支持的 SVG 文档，保留分组/坐标/样式并生成原生路径；API与拒绝范围见 [svg-documents.md](svg-documents.md)。`examples/build_svg_document_benchmark.py --out-dir <新目录>` 提供三份原创输入及编译验证入口。未裁剪子集可复用现有 Office 环境；实际求裁剪使用可选几何环境，不另装 SVG 渲染器。

SVG 文档内的受限 `defs/use` 引用和实例来源见 [svg-local-references.md](svg-local-references.md)；`examples/build_svg_reference_benchmark.py --out-dir <新目录>` 验证独立原生实例。`symbol` 和外部引用仍拒绝。源树与展开结果均受元素、层级和路径命令预算限制。

本地 `clipPath` 使用 `import_svg(..., clip_options=ClipOptions(...))`，或 CLI 的 `--clip-tolerance / --clip-min-feature / --clip-max-points / --clip-max-instances / --clip-max-output-commands`。仅实际求裁剪时需要几何环境；支持范围与预算见 [svg-clipping.md](svg-clipping.md)。输出为纯色填充和受支持描边实体的原生复合轮廓，支持受限 nonzero/evenodd、局部 userSpaceOnUse/objectBoundingBox 及嵌套裁剪。描边先在局部坐标展开，按完整仿射矩阵变换后求交，fill→stroke 各角色保留独立 alpha、来源与空结果原因；未裁可见描边仍保持 similarity 变换限制。新增 `--stroke-round-tolerance / --clip-max-round-vertices / --clip-max-transformed-vertices / --clip-max-paint-entities` 及误差范围见 [svg-stroke-clipping.md](svg-stroke-clipping.md)。被裁渐变、dash/markers/vector-effect/paint-order/context paint、零长度点端帽仍拒绝。中心线/圆盘容差、源弧转 cubic、布尔与原生量化分别记录；输出是静态轮廓，不重算 clip 或线宽。

`examples/build_svg_clip_benchmark.py --out-dir <新目录>` 生成六个纯填充概念组件实例及独立几何比较；第三轮 `svg-clipping` 显示、视觉和保存重开记录仍限其列明案例。`examples/build_svg_stroke_benchmark.py --out-dir <新目录>` 提供三类各两变体。[第四轮记录](../assets/validation/round4-svg-stroke-macos-20261203.json) 的 `svg-clipped-strokes` 覆盖该批显示与保存重开，以及四个代表性 paint 叶在独立副本解除分组后的移动/改色和独立重开。原件保留；这些记录不代表鼠标控制点编辑、live clip 重算、全部 SVG 语义或显示等价性。

SVG 颜色语法和渐变坐标模式按 [svg-gradients.md](svg-gradients.md) 调用。RGB/RGBA 解析与渐变转换的验收分开：原生渐变的插值显示可与 SVG sRGB 不同，渐变必须按该文档列出的模式及显式近似选项启用，不能将坐标或 stop 数值一致解释为颜色忠实。相应 benchmark 仍须分别检查结构、实际色彩显示和编辑；不因使用原生 `gradFill` 就宣称完整 SVG 渲染等价。

`examples/build_mesh_scene_benchmark.py --out-dir <新目录>` 将显式网格、相机、参数与锚点接入同一编译器；`examples/build_scene_mesh_visibility.py --out-dir <新目录>` 对比 centroid 与显式 `opaque_visibility.mode=local_depth`，并复核来源映射、孔岛和实际输出成本，见 [scene-mesh.md](scene-mesh.md)。这些四个 Scene IR 对照变体的 PowerPoint 实机范围见 [第四轮独立记录](../assets/validation/round4-mesh-scene-macos-20261203.json)。`examples/build_curve_geometry_benchmark.py --out-dir <新目录>` 比较原生曲线、固定采样与自适应折线，见 [path-geometry.md](path-geometry.md)；该模块不自动替换编译器现有路径布局边界。

网格处理通过 `mesh_processing.inspect_mesh` 诊断，再显式调用 `clean_mesh` / `simplify_mesh` / `merge_coplanar_faces`，或用 `process_mesh` 运行固定顺序的选定阶段。Scene IR 可在层上指定可选 `processing`；省略时保持原网格路径。来源映射、锁定点、拓扑前后报告和 measured 误差的含义见 [mesh-processing.md](mesh-processing.md)。`examples/build_mesh_processing_benchmark.py --out-dir <新目录>` 输出原始/处理后的原生成本与几何比较，不需要 Shapely。

不透明表面局部深度切分可通过独立 `mesh_visibility.prepare_opaque_scene(layers,camera,...)` → `emit_opaque_scene(canvas,name,prepared)` / `draw_opaque_scene` 调用，也可在 JSON `mesh_scene.geometry.opaque_visibility` 显式设 `mode:"local_depth"`；需要可选 Shapely 几何环境。仅正交相机、明确不透明 RGB、可靠凸平面/三角面，支持跨层交叠/相交与可见边/隐线区间；共面归属歧义、同层自交、透视和透明合成仍拒绝。Scene IR 先执行层 processing，再求深度并发射完整可见面/源边/生成边；`scene_diff_mesh` 将实际输出与 raw/resolved/processed/depth 证据分开比较，隐藏源面改动可列为声明变化而不误报可见几何变化。`VisibilityBudget / VisibilityTolerance` 控制工作、叠加网格、深度和原生量化边界，详见 [mesh-visibility.md](mesh-visibility.md) 和 [scene-diff-mesh.md](scene-diff-mesh.md)。未提供 `opaque_visibility` 时，原 centroid 排序和默认输出保持不变；`scene_update` 仍拒绝网格重建。[第三轮证据](../assets/validation/round3-geometry-macos-20261203.json) 保留独立入口六对概念曲面的历史验收，[第四轮记录](../assets/validation/round4-mesh-scene-macos-20261203.json) 则单独记录 Scene IR 案例；有限宽描边遮挡、鼠标控制点编辑、透视和透明合成不在资格范围。

第五轮的 [确定性 AABB 索引](mesh-visibility-index.md) 只在上述局部深度路径中默认启用，低层 Python 可显式设 `execution_mode='brute_force'` 进行独立枚举对照。JSON 白名单没有增加 execution_mode/index_budget。原 logical 配对成本仍全量预扣，另设只能降低的 `VisibilityIndexBudget`，索引耗尽明确拒绝且无 fallback；新增统计位于 `/statistics/execution`，旧计划/bundle 按 runtime 指纹失效规则处理。`examples/build_mesh_index_benchmark.py --out-dir <新目录> --runs 3 --grid 41` 生成六组 indexed/brute 对照与性能、拒绝及独立射线记录。稀疏场景扫描减少，密集交叠没有稳定加速且可能更慢。

[第五轮实机证据](../assets/validation/round5-mesh-index-macos-20261203.json) 覆盖 sparse-96、ribbons-6x6、apertures-dense 三个 indexed 页面在 PowerPoint 16.115.2 的渲染、视检、保存重开，以及 sparse-96 根组移动和 apertures-dense 后板叶路径移动/改色后的独立重开。最终源码659项回归为 geometry 658通过/1条件skip、Office 538通过/121可选skip，两套启用真实PowerPoint保存fixture；结构审计、采样oracle与实机资格分别记录，不能由这些案例外推所有浮点输入或微缝误差界。

`scripts/scene_diff.py scene/pptx/analyze` 分别输出场景差分、人工编辑和重生成风险 JSON；命令与输入基线要求见 [scene-diff.md](scene-diff.md)。内置 `mesh_scene` 按 [scene-diff-mesh.md](scene-diff-mesh.md) 的版本化协议比较实际输出与源模型、处理映射、选项和深度证据；隐藏面/来源变化不会误报为当前可见几何改变。网格面片没有独立场景身份，也不能由 PPTX 反解为模型。差分命令保持分析用途并拒绝覆盖报告，mesh 自动更新仍不支持。`examples/build_scene_diff_example.py --out-dir <新目录>` 生成文件级复现，不能代替 PowerPoint 显示或编辑验收。

受限写回使用独立的 `scene_update` 三方流程，四份输入为已接受的基线 Scene IR、修订 Scene IR、基线 PPTX 和最新手改 PPTX。输出及默认同目录 journal 必须使用新路径：

```bash
"$SKILL_PYTHON" -B scripts/scene_update.py plan \
  --base-scene base.scene.json --revised-scene revised.scene.json \
  --baseline-pptx baseline.pptx --edited-pptx latest-user-edited.pptx \
  --plan update.plan.json
"$SKILL_PYTHON" -B scripts/scene_update.py apply \
  --plan update.plan.json --output updated.pptx
"$SKILL_PYTHON" -B scripts/scene_update.py revert \
  --output-pptx updated.pptx --source-journal updated.journal.json --output reverted.pptx
```

仅根级二维 `rect/ellipse/text` 的显式位置、矩形/椭圆已有纯色的 RGB 值和既有单段单 run 一行文本可进入计划。其他用户属性及非目标包内容按保留证明核对；同属性冲突、组/路径/网格重建、尺寸/层级或未分析上下文变化会阻止整批应用。apply 重新核对输入/计划/运行时哈希，revert 需精确输出和保留输入哈希；细则、journal 与拒绝原因见 [scene-update.md](scene-update.md)。涉及 region 的输入改用 `SKILL_GEOMETRY_PYTHON`。`examples/build_guarded_update_benchmark.py --out-dir <新目录>` 生成成功、冲突、保留与撤回案例。

## 连续接受基线与版本

已接受的保存状态使用 [scene-baseline.md](scene-baseline.md) 的 bundle：当前源 IR 与实际 PPTX 分开保留，绑定原始身份命名空间、逐项接受记录、local override、history/lineage、成员哈希及 runtime/依赖版本。先为可复验的生成状态 seed；保存或手改文件先 inspect、审阅具体字段和包成员 token，再 accept 到新目录。未知/重复/缺失身份或无效包资源属于硬拒绝，不能用全选 token 绕过。

```bash
"$SKILL_PYTHON" -B scripts/scene_baseline.py seed \
  --scene original.scene.json --pptx original.pptx --bundle accepted-0 \
  --actor "reviewer" --reason "Accept verified generated source"
"$SKILL_PYTHON" -B scripts/scene_baseline.py inspect \
  --bundle accepted-0 --candidate user-saved.pptx --report save.preview.json
"$SKILL_PYTHON" -B scripts/scene_baseline.py accept \
  --bundle accepted-0 --candidate user-saved.pptx --selection reviewed.selection.json \
  --output-bundle accepted-1 --actor "reviewer" --reason "Reviewed concrete save differences"
"$SKILL_PYTHON" -B scripts/scene_baseline.py plan \
  --bundle accepted-1 --revised-scene revised.scene.json --latest latest-user-edited.pptx \
  --output-plan next.plan.json
```

`reviewed.selection.json` 必须绑定 `save_report.report_sha256`、明确选择的 `selected_tokens` 和单独指定的 `writeback` 列表，例如 `[{"scene_id":"label","property":"text"}]`；允许属性只有 `position / fill_rgb / text`，且还须逐项满足 [scene-baseline.md](scene-baseline.md) 的源表示、唯一性和依赖条件。后续 plan 仍交给 `scene_update.py apply` 写新 PPTX/journal；以该 plan/journal 再 inspect/accept 才能有证据地前移源修订。覆盖保留实际 XML；有限 writeback 只支持满足条件的根级二维直接数值位置、不透明直接 RGB 或简单单 run 文本，不反推表达式、依赖、组、路径或三维参数。覆盖目标的同属性源更新会拒绝；存在 local override 或包上下文覆盖时 `full_regeneration_allowed=false`，调用 `require_regeneration_safe()` 会阻止从 IR 全量再生丢掉用户内容。

单独查看保存证据可调用 `scene_versions.py inspect-save --before <PPTX> --after <保存PPTX> --scene-sha256 <源SHA> --scene-id <ID> ... --report <新JSON>`，再用 `validate-acceptance --report <JSON> --token <已审阅token> ... --result <新JSON>`；应检查返回的 `accepted`，已知正常化也不自动接受。bundle 普通加载与计划要求成员、历史链和 runtime 精确匹配；版本变更先运行 `scene_baseline.py migration-report --bundle accepted-1 --report migration.json`，审阅后以 `migrate --bundle accepted-1 --report-sha256 <报告SHA> --output-bundle accepted-2 --actor <姓名> --reason <原因>` 建立新状态。底层 `scene_versions.py migration-dry-run --recorded <版本JSON> --result <新JSON>` 仅报告兼容性，不改写旧 bundle。哈希用于完整性与过期检查，不是签名或任意参数恢复证明。

`examples/build_baseline_benchmark.py --out-dir <新目录>` 提供多轮有限更新、接受覆盖与冲突拒绝的文件级案例；涉及 region 时使用几何解释器。本能力仍为 partial；`accepted-scene-baselines` 技法仅在 `assets/validation/round3-baseline-macos-20261203.json` 列出的两种单页 PowerPoint 案例范围内通过，不能外推为通用参数反解或全量合并。

已有基线的合格有限属性冲突使用独立 [scene_resolution.py](scene-resolution.md) 流程：`preview --bundle <B/A> --revised-scene <D> --latest <C> --report <新JSON>`，审阅 B/A/C/D 后以 `resolve --report <报告> --selection <精确token的keep/take选择> --plan <新计划>` 建立解析计划，再 `apply --plan <计划> --output <新PPTX>`。以该计划和 journal 独立 inspect/accept 才能前移源；`keep_local` 保留 C，`take_source` 只写合格叶属性 D。保存/包差异的 token 不由冲突选择批准。默认 guarded updater 仍拒绝冲突，组/路径/网格与复杂文本不反解，覆盖使全量再生继续受阻。六种显示案例及两个真实编辑后接受并继续更新的范围见 [第四轮证据](../assets/validation/round4-resolution-macos-20261203.json)。
