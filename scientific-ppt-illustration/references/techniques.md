# 科研绘图技法索引

按目标或构造难点搜索本表，只读匹配项。

| 当前需要 | 读取文档 |
| --- | --- |
| Origin 轴框对齐组图、联动层与矩阵编辑、出版导出、双 Y 轴、XRD 瀑布图、BET、WT-EXAFS、EIS 拟合、混合分峰、DFT 和机器学习图型 | [原生工程和数据分析](origin-research.md)。仅选所需子命令，纯绘图不执行分析 |
| 仅需单图 OPJU、明确列映射、独立 X、多工作表、误差棒、Tafel、Bode、XANES、EXAFS、图例避障或样式提取 | [origin-curves.md](origin-curves.md)。使用同一 build 入口，单个原生图直接写新 .opju。普通 XY 不加载复杂数据流程。绘图不隐含数据处理 |
| Origin 原生图、期刊或个人版式、正文与 SI 组图、数据追溯、局部更新 | [origin-figures.md](origin-figures.md)，先区分外部工程与 PPT 内嵌版本，再实测绘图区和内容边界。按变量选择谱图或电化学图型，跨图按物质身份配色，汇报按投影字号分页 |
| 检索已实现能力、技法、参数入口、平台状态或建立能力探针 | [capabilities.md](capabilities.md)，优先查询脚本而非预读全部数据库 |
| 选择复刻、风格借鉴、照片转写实、示意图或纯文字创作模式 | [creation-modes.md](creation-modes.md) |
| 按示范图重绘、精确复现，或用户指出画得不像 | [reference-reproduction.md](reference-reproduction.md) |
| 从文献插图学习多尺度关联、同源对照、材料过程状态或反应流程的组织方法 | [literature-figure-methods.md](literature-figure-methods.md)，按图例选择方法；读图经验与已实现接口、实机资格分开 |
| 用同一二维源区域、选区和特征点生成多个材料概览/细节或参数图 | [source-region-views.md](source-region-views.md)，planar 几何放大与 parameter 图分别声明，保留孔岛与来源 |
| 用显式节点、端口和条件组织科研物料分支、汇合、回流或视图关联 | [scientific-process-graph.md](scientific-process-graph.md)，节点位置和科学关系由输入给定，复用共同标签/C1 规划 |
| 将材料概览/选区细节与作者声明的分支、收集及回流放入同一原生图 | [source-process-composition.md](source-process-composition.md)，页面实例与共享科学来源分开，外部材料轮廓只绘制一次 |
| 从文字新建、孔位/轴线/投影、装配或爆炸结构 | [geometry.md](geometry.md) |
| 从 JSON 参数、嵌套局部坐标、锚点依赖、连接符与样式继承编译原生对象，或注册扩展生成器 | [scene-compiler.md](scene-compiler.md) |
| 在 JSON 场景中组合区域布尔、孔洞、偏移和描边实体，并保持参数/锚点联动 | [scene-regions.md](scene-regions.md) |
| 从 SVG path d 接入完整路径命令、椭圆弧、相对/平滑曲线和几何矩阵 | [svg-paths.md](svg-paths.md) |
| 对最终页面坐标的 M/L/C/Q/Z 路径估计曲线边界，或按有界误差自适应转为折线 | [path-geometry.md](path-geometry.md) |
| 从闭合曲线填充或描边生成面积、按 nonzero/evenodd 保留孔与岛，再做布尔及原生量化预检 | [path-regions.md](path-regions.md)，使用可选几何环境 |
| 将受支持的 SVG 文档、viewBox、嵌套组、基本几何和继承样式导入原生图形 | [svg-documents.md](svg-documents.md) |
| 将受限本地 SVG clipPath 的纯色填充和支持的实心描边裁成原生轮廓/孔岛 | [svg-clipping.md](svg-clipping.md)；描边在局部空间实体化后经完整仿射变换再裁剪，误差/预算/拒绝范围见 [svg-stroke-clipping.md](svg-stroke-clipping.md)，需可选几何环境；被裁渐变仍拒绝 |
| 展开 SVG 文档内受限的 defs/use 本地组件引用 | [svg-local-references.md](svg-local-references.md) |
| 解析 SVG RGB/RGBA 或将受限渐变转换为原生填充 | [svg-gradients.md](svg-gradients.md)，渐变按模式限制显式选择近似转换，不能据原生结构认定 SVG 颜色忠实 |
| 动态控制柄、描边/简单效果、统一数学相机、旋转体、放样或变宽路径 | [advanced-geometry.md](advanced-geometry.md) |
| 二维布尔、带孔轮廓、偏移、描边转轮廓或保持拓扑的简化 | [planar-geometry.md](planar-geometry.md) |
| 沿三维路径生成管线、变径截面或扭转凸截面 | [sweep-geometry.md](sweep-geometry.md) |
| 沿受限非平面 C1 中心线生成连续正变径实体和 Bishop 标架 | [spatial-sweep-surfaces.md](spatial-sweep-surfaces.md)，世界/屏幕前进锥、曲率与半径斜率受限；显式 Scene IR 入口见 [scene-spatial-sweep.md](scene-spatial-sweep.md)，不是任意自遮挡或空心扫掠 |
| 从开放平面 C1 cubic 中心线生成连续圆截面弯管、弯导线或弯纤维 | [curved-sweep.md](curved-sweep.md)；若要改善不透明分区亮缝，再读 [curved-color-fields.md](curved-color-fields.md)，显式 interior-cover 有额外编辑成本和残留暗痕；不是任意空间扫掠 |
| 用共同内外半径截面生成真正贯通或带底的空心旋转体 | [hollow-revolution.md](hollow-revolution.md)，分段线性径向源、真实内壁/口沿/底面，复用受限不透明可见性；需可选几何环境 |
| 对等径真实空腔的内外壁生成连续法向颜色场 | [hollow-surfaces.md](hollow-surfaces.md)，同源闭合网格、角色合并及共享原生边界；仅恒定内外径，不能替代任意变径轮廓 |
| 对单方向真实平面投影阴影作有限原生柔边 | [shadow-feather.md](shadow-feather.md)，page-px 半径与逐分量核心保护；为艺术羽化，不是面积光源或 AO |
| 矩形/交错/径向/沿路径阵列，或具有种子与最小间隙的概念颗粒 | [arrays.md](arrays.md) |
| 原生附着连接符、连接点次序、已有装置图组件和附着连接线联合移动 | [native-connections.md](native-connections.md) |
| 已知二维网格的热图、等值线、数值色标与坐标轴 | [scalar-fields.md](scalar-fields.md) |
| 读取本机字体文件、测量 FreeType/RAQM 字形范围，或给标签在真实轮廓/孔洞周围寻找候选位置 | [label-layout-routing.md](label-layout-routing.md)；度量是布局估算，不是 PowerPoint 字形边界，需分别检验文本渲染 |
| 为标注引线、流程图箭头或科研网络规划带端口和净空的避障折线路径 | [label-layout-routing.md](label-layout-routing.md)，需可选几何环境；显式预算失败时返回未安放/路由失败，不暗中使用直线替代 |
| 将已规划折线路由转为 C1 贝塞尔科研箭头并校验整条描边与箭头头净空 | [curve-arrows.md](curve-arrows.md)，端口/障碍需调用方明确给出；单起终点，不推断化学语义 |
| 从 Scene IR 显式注册轮廓感知标签/引线/路线适配器 | [label-scene.md](label-scene.md)，不修改 default_registry，需调用方注册 |
| 从同一轮廓/孔/文字框规划 C1 箭头、比较候选自然性或保护其他完整引线 | [curve-arrow-scene.md](curve-arrow-scene.md)，显式注册；有限候选排序，独立记录标签布线预算 |
| 读取单标量 Cube、保留单位/来源、仿射坐标或物理切片 | [cube-data.md](cube-data.md) |
| 单标量 Cube 等值面、面片预算、开放采样边界或网格方向 | [volume-geometry.md](volume-geometry.md) |
| 多个不透明网格共享相机、光源与面片排序 | [mesh-scenes.md](mesh-scenes.md) |
| 将显式世界网格按方向光投影到含孔/多岛平面接收域 | [planar-shadows.md](planar-shadows.md)，硬影或有限等权方向覆盖层；显式安排接收面→阴影→遮挡物，不是物理连续软影或全场景阴影 |
| 在固定正交视图中按局部深度切分不透明凸面、计算可见边和遮挡边界 | [mesh-visibility.md](mesh-visibility.md)；Scene IR 显式选择入口见 [scene-mesh.md](scene-mesh.md)，需可选几何环境；省略选项保留 centroid 路径 |
| 对不透明可见性选择确定性索引、独立暴力参考或降低配对索引工作预算 | [mesh-visibility-index.md](mesh-visibility-index.md)，低层默认 indexed；不提高原逻辑预算，密集交叠无普遍加速承诺 |
| 在 Scene IR 中用显式顶点/面、参数与相机编译原生网格场景 | [scene-mesh.md](scene-mesh.md)，可显式选择 `opaque_visibility.mode=local_depth`；来源/处理/深度证据与实际输出的差分见 [scene-diff-mesh.md](scene-diff-mesh.md) |
| 诊断索引网格、显式清理、受控端点减面或合并凸共面邻面，并保留来源与误差记录 | [mesh-processing.md](mesh-processing.md) |
| 科学关系与来源、多方案构图、多尺度、图例、文章一致性或细节预算 | [scientific-design.md](scientific-design.md) |
| 继续编辑人工修改过的 PPTX、按对象定位或检查变更范围 | [local-editing.md](local-editing.md) |
| 比较场景版本、识别 PPTX 人工改动，或分析重新生成的覆盖风险 | [scene-diff.md](scene-diff.md)；内置显式网格的比较协议见 [scene-diff-mesh.md](scene-diff-mesh.md) |
| 将源修订中的根级二维位置、已有纯色 RGB 或单 run 文本应用到最新手改 PPTX 的新副本 | [scene-update.md](scene-update.md)，先生成三方计划；冲突或超出白名单时拒绝，保留其他用户内容 |
| 逐项接受保存差异、保留 local override、有限写回直接源值，或连续前移接受基线 | [scene-baseline.md](scene-baseline.md)，新 bundle 绑定源/PPTX/历史与哈希；有覆盖时阻止全量再生，不反解任意参数 |
| 对已接受基线的有限属性冲突逐项选择保留人工值或采用修订源 | [scene-resolution.md](scene-resolution.md)，核对 B/A/C/D 后显式 keep/take；默认更新仍拒绝冲突，保存差异另行审阅 |
| 检查 PowerPoint 保存字段与包资源差异、review token、运行时指纹及版本迁移 dry-run | [scene-versions.md](scene-versions.md)，具体变化逐项接受，已知正常化也不自动忽略 |
| 自由曲线、语义分组、组件复用、阵列、机理连接或吸收新实例 | [components.md](components.md) |
| 器皿口、前后壁、液面、内部电极、玻璃与刻度 | [glassware.md](glassware.md) |
| 从显式前视截面参数生成可编辑玻璃、液体、液面、厚度和内部插入物层 | [optical-layers.md](optical-layers.md)，限开口圆柱/平板窗口；透明效果含外部视觉近似 |
| 跨平面、圆柱侧带与球面生成参数化原生矢量材质层 | [material-compiler.md](material-compiler.md)，固定视图着色近似，不是 PBR 或任意三维材质引擎 |
| 从同一球面法向、视向与世界光向构造明暗、高光域和边缘层 | [sphere-material.md](sphere-material.md)，显示资格按具体版本与实机案例判断；原生渐变不是校准的物理着色器 |
| 由单一区域协调材质、高光/内缘、纹理或晶界及出版密度 | [visual-region.md](visual-region.md)，目前限派生 plane fill frame，保留真孔与多岛 |
| 在六类已声明解析面上放置功能点、求外法线/切向与世界反解 | [surface-coordinates.md](surface-coordinates.md)，参数坐标不等于纹理映射、遮挡可见性或任意网格 UV |
| 将有限宽、含孔及跨周期缝的概念纹理区域映射到不透明斜视圆柱/线性锥台侧面 | [surface-texture.md](surface-texture.md)，复用同一解析面、相机与材质；guard/inset 排除端盖与剪影，需可选几何环境；不是任意 Mesh unwrap |
| 以解析轮廓与有界渐变表达侧视变径管体/弯曲薄带，或斜视直轴锥台管体 | [smooth-surfaces.md](smooth-surfaces.md)，各入口有独立的几何合同、相机限制及验收证据 |
| 改善斜视不透明锥台的颜色跳变、原生量化暗缝和分区暗楔 | [shared-color-fields.md](shared-color-fields.md)，显式 shared-grid-cover；不扩展透明对象或像素插值校准 |
| 化学式上下标、电荷、分子坐标、键级或球棍模型 | [chemistry.md](chemistry.md) |
| 有机合成、底物拓展、反应机理、配位与构象 | [organic-synthesis.md](organic-synthesis.md) 的 `organic` 页型、四种风格、按栏宽排版和 `molecule --keep-core` |
| 圈负号、孤对、氢转移、鱼钩、移动后更新 | [电子供体与箭头](organic-electrons.md)及 `relink` |
| 拥挤桥环、耦合双环、长路线、糖链、肽与金属几何 | [骨架](chemical-layout.md) · [网络](organic-networks.md) · [糖肽与配位](organic-biomolecules.md) |
| ChemDraw 嵌入、单文件 OLE 或 Windows 编辑二维结构 | [chemdraw-ole.md](chemdraw-ole.md) 的混合输出。Windows 正常编辑视图实测一个对象的 COM 激活与回写，其他环境按宿主核对 |
| 读取显式三维结构坐标/键表并生成共享相机的原生球棍图 | [ball-stick-scene.md](ball-stick-scene.md)，严格 3D V2000 或单帧 XYZ 加显式键；需要真实圆柱键杆时读 [cylindrical-bonds.md](cylindrical-bonds.md)，按全宽局部深度及显式分离条件求遮挡，不推断键/构象 |
| 导入 POSCAR/CONTCAR 位置或受限 P1 CIF，组合晶胞/Miller 面及有限结构选择 | [periodic-structures.md](periodic-structures.md)，保留晶格、原始分数/笛卡尔坐标、占位率、PBC、标量不确定度和来源；CIF 可在既有 Pymatgen 环境读入后传递冻结记录，不自动展开一般对称性 |
| 按原始 CIF 显式对称操作展开非 P1 位点，并组合周期像、有限圆柱键杆与原生球面 | [periodic-solids.md](periodic-solids.md)，保留源位点/操作/整数平移/占位率；键与边界策略必须显式给出，不从空间群名称推断操作，不推断化学键或无序占位实现 |
| 绘制连续变宽、单一渐变的科研箭带并与标签/实际轮廓共同规划 | [variable-arrows.md](variable-arrows.md)，宽度按箭杆弧长，颜色为页面仿射场；单条闭合原生路径，受限 C1，非分支/电子语义推断 |
| 将显式晶格、基元和超胞转换为晶胞边、Miller 面/切片与声明缺陷符号 | [crystal-geometry.md](crystal-geometry.md)，不推断真实晶相、空间群、键或缺陷 |
| 双位点协同、多位点转移、变壁厚孔道剖面 | [双位点示例](../examples/paired_sites_demo.py) 用 active_sites 声明每步的基元标签和晶胞索引，保持晶格投影不变。[孔壁网格](../scripts/porous_shell.py) 按高度、内外半径和切开角建立内壁、外壁、端面与剖面。固定视角输出可编辑面片，复核遮挡和接缝，不从示意孔壁推断吸附构型 |
| 同一催化位点在不同状态下的局部投影、原生公式、示意多孔载体 | [晶体与材料状态示例](../examples/catalyst_states_demo.py) 调用 [draw_site_sequence](../scripts/catalyst_states.py)。用基元标签与晶胞索引定位，逐步传入状态和来源。仅显示给定顺序，不推断键、吸附构型或动力学 |
| 在固定晶格、位点与 Miller 几何上协调科学标签、保护文字与引线 | [crystal-annotations.md](crystal-annotations.md)，仅移动标签和引线；保留并报告 X-ray 网格交叉，无法安放时明确返回 unplaced |
| 厚度、顶底倒角、颗粒体积、相机、光照、深度或组级三维 | [native-3d.md](native-3d.md) |
| 材质与透明度，或标注与构图 | 按需选 [materials.md](materials.md) 或 [composition.md](composition.md) |
| 在材料 PathRegion 的孔、凹边或多岛区域内生成可编辑拉丝/纤维纹理 | [procedural-textures.md](procedural-textures.md)，需可选 Shapely/GEOS；参数为概念标记 |
| 在孔洞、凹域和多岛材料中裁剪有限宽 Voronoi 晶界纹理 | [grain-texture.md](grain-texture.md)，需可选几何环境；概念排布不代表实测晶粒统计 |
| 查看可复现的原生作品、真实 PowerPoint 预览及编辑说明 | [figure-gallery.md](figure-gallery.md)，按列出的案例资格选用，不外推为通用视觉质量证明 |
| 将材质/晶界、曲面位点、空间实体、自动标签与箭头组合为完整科研图 | [integrated-scientific-figures.md](integrated-scientific-figures.md)；涉及共同接收域、弯曲扫掠、真实空腔和同源投影阴影时读 [r11-integrated-figures.md](r11-integrated-figures.md)；从真实图面选择后续改进见 [visual-development.md](visual-development.md) |
| 需要判断原生、混合与完整三维模型的交付边界 | [export-policy.md](export-policy.md) |
| 要直接编写或修复高级 DrawingML/XML | [drawingml.md](drawingml.md) |
| 要执行生成、审计、PowerPoint 导出或排查环境 | [runtime.md](runtime.md) |
| 要选择可运行案例或核对既有验证范围 | [examples.md](examples.md) |
| 要验证或交付新建/修改后的图 | [quality-gates.md](quality-gates.md) |
