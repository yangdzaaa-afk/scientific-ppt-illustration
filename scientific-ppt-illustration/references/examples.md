# 原创案例与验证范围

仅在选择示例、参数对照或核对既有证据时读取。示例不是模板要求或通用场景 DSL，不把它们的尺寸、配色和布局套用到所有任务。运行方式见 [runtime.md](runtime.md)。

需要直接查看原生文件、真实 PowerPoint 预览及参数时，先用[科研作品图册](figure-gallery.md)。第八、九轮历史作品保留；第十轮新增受限曲面纹理、同源完整组合和固定科学几何标注的原生 A/B。生成器是通用能力实例，不是必须套用的装置模板。

## 按任务选择一个入口

先选择 [创作模式](creation-modes.md)：同一组几何 helpers 可服务高还原、风格借鉴、照片转写实和示意图，但输入依据与验收方式不同。

| 任务 | 示例或检查器 |
| --- | --- |
| 从同一带孔 UV 区域生成曲面标记、参数域细节和有来源的关联线 | `examples/build_literature_composition_study.py --out-dir <新目录>`；两组声明参数变体，参数图不是相机局部放大或保长展开，标记缺口不是实体贯穿孔；方法见 [文献图例学习](literature-figure-methods.md) |
| 同源 cubic/半径/相机/光照的 Mesh 与连续弯管原生 A/B | `examples/build_curved_sweep_benchmark.py --out-dir <新目录>`；输送管、导线和纤维各两变体，细小分区亮缝保留为显示限制 |
| 真正贯通/带底旋转体、实际内壁及假孔对照 | `examples/build_hollow_revolution_benchmark.py --out-dir <新目录>`；导管、变径套筒和带底空腔各两变体，含背后物体与出版尺寸检查，需可选几何环境 |
| 相同世界几何和接收域的无影/方向光投影阴影对照 | `examples/build_planar_shadow_benchmark.py --out-dir <新目录>`；支撑颗粒、悬空桥和含孔/多岛接收域各两变体，有限方向覆盖不是连续物理软影，需可选几何环境 |
| 在共同世界/相机/光向下组合真实空腔、弯曲扫掠、接收域、标签和阴影 | `examples/build_r11_integrated_benchmark.py --out-dir <新目录>`；两源变体的有影/无影对照，见 [r11-integrated-figures.md](r11-integrated-figures.md)，源离散阴影与连续表面误差分开 |
| 显式结构数据的同源旧球棍/有限宽 ribbon 球棍 A/B | `examples/build_ball_stick_benchmark.py --out-dir <新目录>`；三类各两视向，共同坐标/拓扑/相机/半径/宽度/多键间距，旧 A 保留固定渐变/阴影，不能称同光照比较；来源/单位/显式键表保留，需可选几何环境 |
| 同一解析管体、相机、材质下比较有限宽UV区域与点/线基线 | `examples/build_surface_texture_benchmark.py --out-dir <新目录>`；24对A/B和3幅含位点/自动标签/C1箭头的组合图 |
| 保持科学晶格与Miller面不动，协调标签、保护文字和引线 | `examples/build_crystal_annotation_benchmark.py --out-dir <新目录>`；6对A/B及同家族Regular/Bold Italic字体探针，实际范围见专用reference |
| 球面法向、高光域及原生插值候选的单变量检查 | `examples/build_sphere_material_benchmark.py --out-dir <新目录> --review-probes`；候选资格须按版本及真实渲染判断 |
| 新增控制柄、描边效果、统一相机、旋转体/放样、变宽带、局部编辑的八页独立探针 | `examples/build_capability_benchmark.py --out-dir <新目录>`；全部新参数组合仍需按实际PowerPoint结果核对 |
| 记录部件、关系与锚点 | `examples/scene-plan.json`，仅为规划示例 |
| 化学式原生上下标与坐标驱动球棍模型 | `scripts/chemistry.py`、`scripts/molecules.py` 与 `examples/build_chemistry_demo.py` |
| 原图屏幕坐标分子、原子选择性吸附、球面光照及可复现表面纹理 | `scripts/projected_illustration.py` 与 `examples/build_cn_coupling_redrawn.py`；构象/晶格均明确为示意时才使用 |
| 从 SMILES 准备近似 3D 坐标 | `examples/prepare_molecule_model.py`，仅在已有 RDKit 的环境中按需运行 |
| 基础路径、投影与分组 | `examples/build_primitives.py` |
| 统一投影、真实开口与六部件装配 | `examples/build_exploded_cell.py` |
| 自绘器皿口、共享轮廓、多液位、样式与刻线 | `examples/build_glassware.py`，标记不代表容量标定 |
| 文字驱动开孔板、零挤出颗粒、三电极池、爆炸组件、重复层与组级场景 | `examples/build_native_scenes.py` 与 `examples/native-scene-parameters.json` |
| 19 页三维参数对照：倒角、材质、相机、光照、FOV | `examples/build_3d_learning_atlas.py` |
| 开放宽曲线、闭合薄片、环壁、径向与波纹轮廓 | `examples/build_3d_recipes.py` |
| 蜂窝孔阵列、帽状阵列、固定视图核壳剖面 | `examples/build_material_architectures.py` |
| 同一开孔板的旋转/背景探针、非对称顶底倒角的斜视/侧视对照 | `examples/build_native_probes.py --out-dir <新目录>`，生成 PPTX、参数和审计，不启动 PowerPoint |
| 六页 native scenes 的 PowerPoint 编辑、恢复、保存、独立重开及结构比对 | `examples/verify_native_scenes.py` 与 `examples/verify_native_scene_edits.applescript`，输出目录必须不存在，视觉检查另行记录 |
| 二维布尔/offset、空间扫掠、阵列、最小间隙颗粒、附着连接符及解析 Cube 等值面 | `examples/build_general_geometry_benchmark.py --out-dir <新目录>`；平面运算使用可选几何环境 |
| 八页通用几何中的原生目标移动、连接符自动跟随和保存重开 | `examples/verify_general_geometry.py <基准.pptx> --out-dir <新目录>`，只接受指定基准对象，不调用 UI 或重新路由 |
| 解析标量网格、鞍点/闭合等值线和有来源的 Cube 物理切片 | `examples/build_scientific_data_benchmark.py --out-dir <新目录>`；测试文件明确为解析数据，不能作为真实计算结果 |
| 解析正负双等值面、共同面片排序与有预算的原生金属颗粒 | `examples/build_signed_surface_benchmark.py --out-dir <新目录>`；只用解析测试场与概念颗粒排列 |
| 同一编译器的微流控分流、折叠光路、层状传感器 | `examples/build_scene_benchmark.py --out-dir <新目录>`，读取 `examples/scenes/*.json`，没有专用装置 Python 模板 |
| 任一指定顶层原生对象/组的隔离副本移动、保存和独立重开 | `examples/verify_compiled_scene.py <PPTX> --shape <名称> --out-dir <新目录>`，不表示场景参数反向同步 |
| 根对象锚点定位、前向/嵌套目标依赖、参数改动联动和原生连接符 | `examples/build_anchor_benchmark.py --out-dir <新目录>`，基准/加宽两版均读取 `examples/scenes/anchored-flow.json` |
| JSON 区域布尔、真实孔洞、描边实体、分离岛及参数/锚点组合 | `examples/build_region_benchmark.py --out-dir <新目录>`，读取 `examples/scenes/region-geometry.json` 并生成两版 |
| SVG 路径命令、相对/平滑曲线、椭圆弧孔洞及矩阵几何变换 | `examples/build_svg_path_benchmark.py --out-dir <新目录>`，读取 `examples/scenes/svg-path-geometry.json` 并生成两版 |
| SVG 文档坐标、分组、继承样式、基本几何和实际描边 | `examples/build_svg_document_benchmark.py --out-dir <新目录>`，读取 `examples/svg/` 的三份原创 SVG |

不依赖参考图也能构造新场景；按科学含义组织部件、几何母本、样式、连接和文字，而不是复制示例整机。只在当前任务需要时查看所选示例源码。

## v1.5 既有证据的边界

helpers 支持 `extrusionH`、独立 `bevelT`/`bevelB`、`prstMaterial`、`scene3d`、`camera`、`lightRig`、FOV、光照旋转、组级场景和 `sp3d.z`。三维参数是绘图参数，不是物理材料参数或实物尺寸；具体语义见 [native-3d.md](native-3d.md)。

原创 19 页 atlas、4 页 recipes 和 2 页 material architectures 已通过 PowerPoint 16.115.2 导出并完成代表性看图。已验证的变化包含厚度、独立顶底倒角、零挤出倒角、材质、相机、光照、FOV、组级场景、重复层距和爆炸间距。核壳和孔阵列是固定视图示意轮廓，不自动成为布尔实体或真实三维曲面。

这些历史记录只覆盖对应文件和动作。新建或修改文件必须重新检查受影响的几何、显示和编辑行为。`audit_pptx.py` 与 `catalog_native3d.py` 分别提供结构审计和属性盘点，不能证明高光、孔壁、父子场景继承或编辑便利性。

公开包包含通用方法与原创示例，不附带第三方参考文件、导出图或对象目录；许可证与第三方边界见 skill 根目录的 `LICENSE` 和 `THIRD_PARTY_NOTICES.md`。
