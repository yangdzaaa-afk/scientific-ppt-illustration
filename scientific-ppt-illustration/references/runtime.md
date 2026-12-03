# 执行与环境

仅在需要运行生成器、审计器、PowerPoint 导出或排错时读取。构造方法按当前对象读取对应文档，不预读全部源码。

## 环境与输出

先核对本机 Office / Codex bundled Python 和渲染工具；有 Python 环境清单时遵循清单。仅当所选环境确实缺依赖且任务允许时，在隔离环境安装 `requirements.txt`，不自动升级共享环境或安装可选工具。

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
| 等弧长折线采样、简化、变宽闭合带 | `scripts/path_algorithms.py` |
| 曲线极值边界估计、有误差预算的自适应折线 | `scripts/path_geometry.py`，见 [path-geometry.md](path-geometry.md) |
| JSON 场景编译与显式网格适配 | `scripts/scene_compiler.py` / `scripts/scene_mesh.py`，见 [scene-compiler.md](scene-compiler.md) / [scene-mesh.md](scene-mesh.md) |
| 受限 SVG 文档与本地组件引用 | `scripts/svg_import.py` / `scripts/compile_svg.py`，见 [svg-documents.md](svg-documents.md) |
| PPTX 对象盘点、哈希保护、定点属性修改 | `scripts/edit_native.py` |
| 场景版本、人工改动与重生成覆盖风险分析 | `scripts/scene_diff.py`，见 [scene-diff.md](scene-diff.md) |
| 复合开孔板、锚点对齐、阵列、分层容器、梳齿电极和连接符 | `scripts/scientific_components.py` |
| 形状三维、组级场景与二维组变换 | `scripts/native3d.py` |
| 连续自由轮廓与配方几何 | `scripts/contour_geometry.py` |
| 层状、蜂窝、帽状阵列和核壳示意 | `scripts/material_architectures.py` |
| 原生性、ZIP/XML、关系、枚举与参数检查 | `scripts/audit_pptx.py` |
| 任务指定参考 PPTX 的三维属性、图片依赖与组级归属 | `scripts/catalog_native3d.py` |

按需要调用 helpers；仅为修复、扩展或理解参数时读取相关实现。基础能力不足时补通用构造，保留原有模块边界。分组、坐标单位及返回值约定见 [geometry.md](geometry.md)。基础二维/原生三维组合已有 [Scene IR v1](scene-compiler.md)；JSON 场景可通过 `scripts/scene_compiler.py --scene <文件> --output <新PPTX>` 编译。它尚未接入所有既有生成器；其他对象仍可按需组合 helpers 或通过受信任的显式适配器注册。

## PowerPoint 导出与编辑

`render_powerpoint.py` 通过 macOS PowerPoint 原生文档接口打开隔离副本，导出 PDF，再由 `pdftoppm` 生成 PNG；`--roundtrip` 另存往返 PPTX。默认将任务副本、PDF 和往返文件放在 `~/Library/Containers/com.microsoft.Powerpoint/Data/Documents/Codex-PowerPoint-Render/pages`，使用 UUID 文件名隔离各次运行。PowerPoint 只读写自身容器，Python 负责复制发布到 `--out-dir`，PDF 转 PNG 的打包目录也不交给 PowerPoint。成功后仅清理本次 UUID 文件，固定目录和其他运行的文件保留；失败时列出并保留副本、PDF、往返文件及预览路径。不修改应用沙盒或系统权限。

`--stage-root` 仅用于显式指定另一个已授予 PowerPoint 访问权的固定目录，PowerPoint 会使用其中的 `pages` 子目录；新建项目目录不等于已授权，仍可能触发访问弹窗。默认容器不存在时先检查 PowerPoint 安装或报告缺失，不回退到随机外部目录。输出与暂存目录不得互相包含。需要现有 Microsoft PowerPoint 与 `pdftoppm`，渲染脚本不执行点击、键盘或 computer use，不关闭用户已有文档。

逐页查看导出预览，再单独验证任务需要的编辑动作，并对往返副本重新审计。导出成功不能证明视觉或编辑已通过。结构审计、显示、编辑与保存重开分别按 [quality-gates.md](quality-gates.md) 留证。PowerPoint 或接口不可用时记录具体未验证项，不切换替代引擎冒充验收。

`render_pptx.py` 是保留的 LibreOffice 兼容性诊断工具，仅在用户明确允许时使用，输出不作为 PowerPoint 验收。用户未要求兼容性诊断时不读取或执行它。

维护 helpers 或审计/渲染脚本后，按改动运行相关测试；需要完整回归时从 skill 根运行 `"$SKILL_PYTHON" -B -m unittest discover -s tests -v`。改几何、分组或材质后还需重建受影响示例并在 PowerPoint 检查；纯文字修订不扩大成绘图验收。

本轮新增能力探针：`"$SKILL_PYTHON" -B examples/build_capability_benchmark.py --out-dir <不存在的新目录>`，再用默认沙盒路径的 `render_powerpoint.py` 导出，实际看图、往返审计并单独记录编辑动作。生成器不自动把检索目录中的验证状态改成通过。

## 可选平面几何环境

核心绘图、空间扫掠、阵列和连接符沿用现有 Office Python。只有二维布尔/offset/stroke展开依赖 Shapely；首次环境配置按 `requirements-geometry.txt` 在独立虚拟环境中安装，不修改共享 Office 或科学计算环境。将已验证的几何环境解释器赋给 `SKILL_GEOMETRY_PYTHON` 后运行；本轮验证版本为 Shapely 2.1.2 / GEOS 3.13.1。其他机器按其实际环境选择，不把开发机路径视为可移植依赖。

使用几何环境运行 `examples/build_general_geometry_benchmark.py --out-dir <新目录>`；PowerPoint 导出仍可由原 Office 环境执行。`examples/verify_general_geometry.py` 只验证这一专用八页基准中的目标移动、连接符自动跟随和独立保存重开，保护原文件及其他窗口。结构与显示、动态跟随分别记录。

单标量 Cube 三角面提取见 [volume-geometry.md](volume-geometry.md)；`build_general_geometry_benchmark.py` 同时含 analytic isosurface fixture。检查提取面预算、截断/闭合状态和原生投影形状预算；三角网格导出不是计算结果认证。

数据模块 `scalar_fields.py` 与 `cube_data.py` 使用标准库，无需 Shapely。`examples/build_scientific_data_benchmark.py --out-dir <新目录>` 创建解析函数和解析 Cube 测试文件，再输出原生热图、等值线和色标；这些测试数据不代表实验或电子结构结果。真实数据任务必须保留来源、坐标单位、标量单位和显示聚合方式。

`examples/build_signed_surface_benchmark.py --out-dir <新目录>` 生成解析正负双叶体与原生金属颗粒三页案例；多网格共享排序和场景编译均不依赖 Shapely。`examples/build_scene_benchmark.py --out-dir <新目录>` 用同一编译器运行 `examples/scenes/` 的三种 JSON 构造。`examples/verify_compiled_scene.py <PPTX> --out-dir <新目录> --shape <唯一顶层对象名> [--slide 1]` 仅在隔离副本上原生移动指定形状/组、保存并独立重开，不写回场景参数，不修改源文件或其他窗口。

`examples/build_anchor_benchmark.py --out-dir <新目录>` 生成两个锚点依赖场景：上游宽度相差 90 逻辑 px，其他关联对象和文字按依赖重新定位。对该专用案例原生移动 `cell` 后，`verify_compiled_scene.py` 还会核对保存文件中真实附着端点与当前连接点位置。它不在 PowerPoint 内更新 JSON 布局标签，不验证复杂避障或约束联动。

`examples/build_region_benchmark.py --out-dir <新目录>` 需使用可选 Shapely 几何环境，将板件真实孔洞、分流实体和多岛电极通过同一编译器生成两版。协议见 [scene-regions.md](scene-regions.md)。基础场景仍可在没有 Shapely 的 Office 环境运行；区域 prepare 会明确提示可选依赖，不自动安装或替换共享环境。

`examples/build_svg_path_benchmark.py --out-dir <新目录>` 在已有 Office 环境即可运行，将 SVG path d、椭圆弧、相对平滑曲线和几何矩阵通过同一协议生成两版。见 [svg-paths.md](svg-paths.md)。路径解析仅依赖标准库，不读取外部文件、网络资源或 SVG XML。

`scripts/compile_svg.py --svg <本地文件> --output <新PPTX>` 读取受支持的 SVG 文档，保留分组/坐标/样式并生成原生路径；API与拒绝范围见 [svg-documents.md](svg-documents.md)。`examples/build_svg_document_benchmark.py --out-dir <新目录>` 提供三份原创输入及编译验证入口。均复用现有 Office 环境，不另装 SVG 渲染器。

SVG 文档内的受限 `defs/use` 引用和实例来源见 [svg-local-references.md](svg-local-references.md)；`examples/build_svg_reference_benchmark.py --out-dir <新目录>` 验证独立原生实例。`symbol` 和外部引用仍拒绝。源树与展开结果均受元素、层级和路径命令预算限制。

`examples/build_mesh_scene_benchmark.py --out-dir <新目录>` 将显式网格、相机、参数与锚点接入同一编译器，见 [scene-mesh.md](scene-mesh.md)。`examples/build_curve_geometry_benchmark.py --out-dir <新目录>` 比较原生曲线、固定采样与自适应折线，见 [path-geometry.md](path-geometry.md)；该模块不自动替换编译器现有路径布局边界。

`scripts/scene_diff.py scene/pptx/analyze` 分别输出场景差分、人工编辑和重生成风险 JSON；命令与输入基线要求见 [scene-diff.md](scene-diff.md)。它只分析且拒绝覆盖报告，不替换 PPTX、不合并人工修改；当前场景类型白名单不含 `mesh_scene`。`examples/build_scene_diff_example.py --out-dir <新目录>` 生成文件级复现，不能代替 PowerPoint 显示或编辑验收。
