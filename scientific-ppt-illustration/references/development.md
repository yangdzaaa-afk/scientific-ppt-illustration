# 下一阶段可执行开发顺序

目标是用已有模块组成通用绘图系统。优先以适配器连接现有引擎，不为每种科研装置另建模板，也不以能力条目或测试数量判断成熟度。

2026-12-05 的[六篇文献图例学习](literature-figure-methods.md)把下一项组合瓶颈具体化为：同源主体/选区/局部视图、弯曲空心与截面、带分支/回流/条件文字的科学关系、界面相对场，以及保留共同几何的过程/对照状态。优先让现有几何、材质、UV 区域和注释消费同一份显式源，按原创组合练习检查身份、孔洞、比例声明与文字/引线保护；这些是设计方法和有边界的组合目标，不是新增通用场景求解器。

同日第二批已落地[同源二维视图](source-region-views.md)与[显式过程图](scientific-process-graph.md)，并在[完整组合](source-process-composition.md)共用实际墨迹与锚点；10页原创建模和5个代表编辑探针完成实际 PowerPoint 资格，见[家族记录](../assets/validation/literature-source-process.json)。后续优先研究同源三维细节/相机、整体路径自然性、复杂多边过程的预算成本及显式物理场组合。不要重做已完成二维交集派生，也不要把参数图、声明条件或过程回流推广为几何展开、机制推断和守恒求解。新题应另取未参与学习的参考，保留首次结果。

弯曲壳体、非线性曲面区域 UV、一般分支机理规划和界面输运求解仍需各自的输入/误差合同。文献的粗糙表面、反应路径和概念颗粒不提供可推断的科学坐标、孔网或速率。已学习的六篇记为 known reference，后续独立陌生题另选未接触图例，保留先前失败和首评记录。

第十三轮本地集成增加[显式非 P1 对称与周期实体闭环](periodic-solids.md)及[连续非平面变径扫掠](spatial-sweep-surfaces.md)，后者有[显式 Scene IR 适配器](scene-spatial-sweep.md)。周期源保持原始 CIF、对称操作、特殊位点全部别名和周期整数平移，显式选定的连接才生成圆柱杆；无序实现、键推断和按空间群名称补操作均不属于此入口。空间扫掠使用 Bishop 标架、连续半径和真实端盘，世界及投影前进锥、曲率、半径斜率和无非局部遮挡域保持受限。实现与数值证据、实际 PowerPoint 渲染/真编辑/保存重开分别记录；本地回归不等于 GitHub Actions。下文“本轮”未扩非平面或非 P1 的段落是 R12 历史边界。

第十二轮在保持默认接口的前提下深化六项可组合切片：[等径真实空腔连续着色](hollow-surfaces.md)、[弯管内部场覆盖](curved-color-fields.md)、[有限圆柱键杆](cylindrical-bonds.md)、[周期结构输入](periodic-structures.md)、[变宽渐变箭带](variable-arrows.md)和[单方向原生阴影羽化](shadow-feather.md)。新入口仍按调用方显式注册。下文 R11 及更早段落是对应版本的历史边界；当前适用范围以这些专属 reference 和逐例实机记录为准。

本轮没有扩展非平面平行移动标架、变径弯管、一般非 P1 对称展开、透明空心器壁或曲面承接阴影。实际图面显示等径空腔的分面颜色与纵缝明显减少，但原有多边形外轮廓保留；弯管 interior-cover 减少亮缝而增加独立可编辑覆盖路径，局部暗痕仍在。圆柱键杆恢复体积明暗，原子显示球和外部杆体仍需满足明确分离域。原生 softEdge 仅按 1.2 page px 案例取有限艺术柔化，不升级为连续物理软阴影/AO。

科学输入使用真实开放 COD NaCl 原文及可审计的显式全胞 P1 编码，另有声明的选择性约束和部分占位示例；编码变换不等于改变原始 Fm-3m 物理空间群。POSCAR/CONTCAR 为位置子集；速度、MD 重启尾段和未知语义拒绝。一般对称展开、重合无序位点显示、协方差传播、任意曲面 UV、透明遮挡和物理像素校准继续作为下一项独立合同。

第十一轮增加三项受限几何组合入口：[平面 C1 圆截面弯曲扫掠](curved-sweep.md)、[真实内外壁旋转体](hollow-revolution.md)及[平面接收域方向光阴影](planar-shadows.md)。各入口保持显式 Scene 注册和独立预算，默认 registry 不变。连续弯管的真实图面仍有底部细小放射亮缝；有限等权方向阴影仍呈阶梯 penumbra，不是连续物理软影。空心旋转体复用既有可见性私有内核的窄桥接，几何源与原生量化分别核验，不升级为任意 CAD/CSG 或透明材质。目录继续保留 110 个需求编号，不以新模块数改变成熟度统计。

三组分别有六页 PowerPoint 显示/保存/独立重开及两个原生编辑探针，证据分为[弯管](../assets/validation/round11-curved.json)、[空腔](../assets/validation/round11-hollow.json)和[阴影](../assets/validation/round11-shadows.json)。后续应保持同源科学几何处理可见亮缝、有限采样层界与接收域边界分区，保留当前失败外观和成本；不通过静默增加预算、改视向或改变科学结构来声称通用改善。

[显式结构输入与球棍场景](ball-stick-scene.md)另将严格 3D V2000、单帧 XYZ/显式键 sidecar、来源 SHA 和单位带入共享相机的原生球面与有限宽三维平面 ribbon。显示半径/宽度为示意控制，不是实测原子尺寸或圆柱键；不推断键、加氢、构象优化或周期晶格。该切片记入 C018/C019，二维结构另见 [C069 实验性 ChemDraw OLE](chemdraw-ole.md)，周期输入见 [CIF 与 POSCAR](periodic-structures.md)。外部理想水分子保留原文与显式转录；其余结构是已声明概念，不作为真实物相或实验结构。

[球棍证据](../assets/validation/round11-ball-stick.json)覆盖六页与三个原生编辑探针，保留旧 A 固定照明与新 B 材质/世界光向差异。[共同世界完整图](r11-integrated-figures.md)的[四页实际证据](../assets/validation/round11-integrated-figure.json)验证有影/无影组合及三个编辑探针；内壁面片/细白缝和弯曲主体细亮缝仍可见，不能称为精致无缝渲染或连续物理阴影。

[陌生科研参考图保留测试](heldout-scientific-reconstruction.md)已按预先冻结规则完成独立首评 97/100 与原生编辑/往返。[该单例证据](../assets/validation/round11-heldout.json)使用冻结 R10 内核，未使用 R11 新模块；它说明既有接口可组合完成这一个对象，不推定领域泛化，也不替代上述新入口各自的实机验收。

第十轮已把[有限UV纹理区域](surface-texture.md)接到同一斜视解析侧面、相机和材质，并以三幅含位点、自动标签和C1箭头的组合图验证。51页实际PowerPoint导出/保存/独立重开及6次原生编辑通过。[晶胞科学标注](crystal-annotations.md)在固定站点/Miller几何上协调文字、glyph、固定参数框和整条引线，最终12页及字体样式探针通过实机；另有6次原生编辑。公开15份代表PPTX、15张真实PNG及参数。球面近轴光向与既有内容保护已修复；高光的shape填充候选未消除硬边，alpha-support候选仅按实际案例推进，不登记为通用物理着色。

第九轮已将三项组合切片落实并完成真实PowerPoint验收：[共同区域材质/纹理](visual-region.md)、[标签/完整引线/C1候选规划](curve-arrow-scene.md)、[共享颜色及原生接缝](shared-color-fields.md)。[完整科研图](integrated-scientific-figures.md)把空间面、真孔支撑、材质/晶界、曲面位点、自动标签和箭头接入同一SceneCompiler，两组参数通过传播与实际图面检查。公开29份PPTX/29张真实PNG，实机共61页，代表性原生编辑18次。当前目录2 implemented、64 partial、29 workflow、15 planned；C051仅按受限共享标量渐变切片由planned校正为partial。

后续工作从[实际视觉问题清单](visual-development.md)选择：球面高光和曲面材质协调、晶胞标签/边线避让、任意曲面纹理、全局多路径协调和原生连续曲线微尾瓣。旧轮次的独立helper限制按当时版本保留；最新组合能力与实机范围以上述reference和[第九轮集成记录](../assets/validation/round9-integration.json)为准。不将当前三套接口称为自动选择任意渲染策略的完整引擎。

| 顺序 | 当前切片与验收目标 | 当前缺口 |
| --- | --- | --- |
| 1 | Scene IR v1 已接入区域与 [显式网格场景](scene-mesh.md)，声明输出成本；[曲线区域管线](path-regions.md) 提供填充/描边面积、孔岛布尔及原生量化预检；[受限 SVG 裁剪](svg-clipping.md) 与 [纯色描边展开](svg-stroke-clipping.md) 已接入同一原生轮廓接口 | 科学数据和专业组件仍需适配；Scene IR 尚无通用曲线 region 输入；被裁渐变、任意交叉填充轮廓、零长度点端帽及近顶点原生安全简化仍待专门协议；minimum_clearance 不等于科学最小壁厚证明 |
| 2 | 根对象锚点与依赖已可全场景求值；[差分](scene-diff.md) 含 [内置网格协议](scene-diff-mesh.md)；[三方更新](scene-update.md) 应用根级二维有限属性；[接受基线](scene-baseline.md) 配合 [保存/版本检查](scene-versions.md) 保留逐项覆盖与连续修订链 | 尚无通用约束、增量局部编译或实际轮廓碰撞；apply 不重建组/路径/网格；writeback 限满足条件的直接位置/RGB/简单文本，有覆盖时阻止全量再生，不反解任意参数或依赖 |
| 3 | 受限 SVG 几何、[defs/use](svg-local-references.md)、RGB/RGBA 与 [本地 clipPath](svg-clipping.md) 已接入；被裁纯色描边支持局部面积展开→完整仿射→裁剪，填充/描边独立 alpha 与来源；[原生渐变转换](svg-gradients.md) 按模式限制显式选择近似 | 原生渐变与 SVG 插值不能假定等价；描边输出是静态轮廓，未裁可见描边仍限 similarity；源弧转 cubic、采样/圆盘、布尔及原生量化误差分开。仍缺 symbol 视口、CSS 样式表、被裁渐变、dash/markers/vector-effect、零长度点端帽、文字和组透明度 |
| 4 | [路径几何](path-geometry.md) 提供双精度边界估计及预算折线；[网格处理](mesh-processing.md) 提供诊断、显式清理、受控端点减面和凸共面合并；[不透明可见性](mesh-visibility.md) 经 [Scene IR](scene-mesh.md) 接入完整发射，[差分](scene-diff-mesh.md) 分离输出与来源；[确定性索引](mesh-visibility-index.md) 减少稀疏配对扫描，保留暴力参考 | centroid 路径保留；透视、透明、有限宽描边实体遮挡、共享量化微缝仍待实现。密集区域由GEOS/量化支配，索引无普遍加速承诺。可见性重放有额外有界成本；减面非 QEM，无全曲面 Hausdorff 严格界，数值检查不替代精确嵌入/可见性证明 |
| 5 | [字体度量、轮廓感知标签布局和端口/净空路由](label-layout-routing.md) 已作为通用二维 helper 提供 | FreeType/RAQM 不是 PowerPoint 字形边界；仅六种概念布局和代表性对象移动经过本机 PowerPoint 检查。缺少跨平台字体替换校准、动态重排、曲线路由/自动共享干线和盲测 |
| 6 | [跨几何原生矢量材质编译器](material-compiler.md)、[玻璃/液体光学分层](optical-layers.md)、[侧视解析曲面](smooth-surfaces.md) 和独立斜视直轴锥台 helper 已提供四种受限视觉切片，并完成列出范围的 PowerPoint 验收 | 材质不是 PBR；光学为固定截面视觉 proxy；曲面分段渐变有细微可见带界，误差是预量化路径支撑实测和单独native位移，不是全域连续误差界或任意扫掠支持 |
| 7 | [PathRegion 程序化拉丝/纤维纹理](procedural-textures.md) 与[净空核验的 C1 科研箭头](curve-arrows.md) 已提供独立 Canvas helper，均有明确预算、拒绝和 PowerPoint 案例 | 纹理是二维概念标记且裁剪依赖可选 Shapely/GEOS；箭头只接受调用方给定 RouteResult 与单源/单目标，不规划新路线、不推断反应语义、不处理分支合流；两者都不自动随 PowerPoint 手工编辑重算 |
| 8 | [晶界墨迹](grain-texture.md)、[显式晶格与 Miller 面](crystal-geometry.md)、[六类解析面参数坐标](surface-coordinates.md) 已形成受限构造入口；[作品图册](figure-gallery.md) 配对原生 PPTX、真实 PowerPoint PNG 和参数 | 晶界不是实测微结构；晶胞是 X-ray 示意而非遮挡求解；曲面坐标不是纹理 warp 或 Mesh unwrap。材质/纹理/曲面仍需统一编排，斜视渐变带界仍可见 |
| 7 | 统一科学输入协议、原生组件移植与双向编辑 | 科学文件目前仅有界输入子集，复杂资源/主题/连接关系移植尚待专项验证 |

用户新增的 C111–C150 建议纳入这些工作流的规划范围；当前能力目录继续采用原 110 项维护编号，未为尚未实现的新标题添加“完成”记录。完成一个切片后再更新相应实现、参数与实机证据，避免重复计数。

第三轮的 `svg-clipping` 与 `opaque-visibility` 保持 partial 能力切片；`assets/validation/round3-geometry-macos-20261203.json` 的同名 case 已记录所列案例的 PowerPoint 显示、视觉及保存重开通过。代表性叶路径的移动/改色在独立任务副本解除祖先分组后执行，原文件保留；该证据不包含鼠标控制点编辑、live 几何重算或全部参数组合。

第四轮 [SVG 描边裁剪记录](../assets/validation/round4-svg-stroke-macos-20261203.json) 的 `svg-clipped-strokes` 覆盖三类概念结构各两变体及四个代表性 paint 叶的原生移动、改色、保存与独立重开。实现仍为受限 partial 切片，不是完整 SVG 渲染器或理想曲线偏移证明；近顶点/原生塌缩失败明确拒绝，渐变显示等价性、live 线宽/clip 重算和未列明平台未获资格。

第四轮的 `scene-mesh-opaque-visibility` 接入仍为 partial；C064/C065 按已存在的受限数值实现与第三轮独立入口证据校正为 partial，不代表“精确”或全部视角已实现。新增 Scene IR 基准包含交叉面与处理后双孔/双岛，源证据、可见输出和成本分别核对；其 PowerPoint 状态由独立的 [第四轮验收记录](../assets/validation/round4-mesh-scene-macos-20261203.json) 逐项记录，不能由旧独立入口证据自动继承。

`accepted-scene-baselines` 已有显式 seed → inspect/accept → plan/apply → 再接受的有限流程，历史、成员哈希、运行时与依赖迁移均记录；C047 等相关能力继续 partial。两种单页变体已在本机 PowerPoint 完成三轮有限更新、逐项 token 审阅、保存/独立重开并保留不同的人工位移和注释；此范围仍不包含通用参数反解或全量合并。

第四轮 [有限冲突解析](scene-resolution.md) 以独立 B/A/C/D 报告支持受限根级二维位置、已有 RGB 和简单文本的显式 keep/take，默认更新器继续拒绝冲突。[实机记录](../assets/validation/round4-resolution-macos-20261203.json) 覆盖六变体显示和两个真实 cell 移动/改色、逐项保存接受、下一轮源更新及精确输出撤回。人工 cell 与 note 保留，全量再生继续禁止。下一项可执行改进是把逐项证据更直接呈现给审阅者；复杂组件参数反解、文件系统条件删除及通用资源移植仍需独立协议。

每批开发先检查当前边界与相关算法/官方规范，形成通用接口和最小失败回归；完成真实构造、结构审计、实际渲染、任务相关编辑与保存重开后，更新能力/技法目录和安装版，提交并推送。所需依赖缺失时按已有授权补齐重跑，不把因此产生的 skip 当作完工；刻意验证无依赖拒绝行为的测试独立记录。发现的新缺口写成具体可执行下一步。受影响代码变化时重新验证对应案例，历史证据保留其构建哈希。独立陌生任务盲测应由未接触案例实现的评估者提供并执行，不能将开发者自建示例称为盲测。

截至本轮，目录仍保留 110 项原始需求编号。C013/C020 现在也明确包含显式 Scene IR 标签/引线/路线适配器；C020 从 workflow 校正为 partial。第三轮helper与第六轮适配器各有自己的证据；不表示通用自动构图、平滑路由或动态重排已实现。第六轮六页实际显示及 root/标签编辑见 [验收记录](../assets/validation/round6-label-scene-macos-20261203.json)，其中字体/P2身份声明与multipart孔预算已修复并进入集成回归。索引的实际三页与代表性编辑见 [第五轮证据](../assets/validation/round5-mesh-index-macos-20261203.json)。逐项接受基线的三轮流程见 `assets/validation/round3-baseline-macos-20261203.json`，有限叶更新不推广为通用参数反解或全量合并。

后续优先改进这些已验收切片的显示质量与适用范围，并继续开发可互组合的陌生科研图构造能力。固定视图矢量材质、光学层、解析曲面和离散网格应按科学含义、误差、文件成本与编辑方式选择；它们是独立接口，尚未形成自动选渲染策略的统一引擎。几何安全和版本保护继续作为支持条件，不占据主要新功能开发比例。

第六轮补齐静态光学层、跨几何原生矢量材质编译器和两类解析连续曲面。第七轮增加斜视正交下凸直轴圆锥台的可见曲面投影与原生端盖，并通过三页 PowerPoint 检查。实机记录分别见[光学](../assets/validation/round6-optical-layers-macos-20261203.json)、[材质](../assets/validation/round6-material-compiler-macos-20261203.json)、[侧视曲面](../assets/validation/round6-smooth-surfaces-macos-20261203.json)和[斜视锥台](../assets/validation/round7-oblique-tubes-macos-20261203.json)。主线集成回归 731 项：geometry 728 通过/3 条件跳过，Office 599 通过/132 可选几何跳过。条带边界在当前 PowerPoint 尺寸仍略可见；透视、透明、自遮挡和一般扫掠保持未实现，示意光照参数也不代表真实材料常数。

第七轮随后补齐[区域纹理](../assets/validation/round7-procedural-texture-macos-20261204.json)与[曲线箭头](../assets/validation/round7-curve-arrows-macos-20261204.json)两份实机证据：三种材料域在 PowerPoint 中保存重开，纹理组及单根纤维可编辑；三类单终点 C1 箭头视觉/净空检查通过，代表性箭头头改色保存重开。材料拉丝较密，Office 缺少 Shapely 时纹理裁剪会明确拒绝；曲线箭头仅对显式障碍与用户给定路线生效。上述范围均保持 partial。

纹理预算前置检查与箭头发射重放/终端切线缺陷已在第七轮并行集成前关闭。该轮全套回归为 752 项：geometry 通过 748、4 条件跳过；Office 通过 605、147 可选几何跳过；两套均零失败。测试数不能代替对应的 PowerPoint 外观、编辑和保存重开范围。

第八轮的下一批应优先组合现有模块：单一区域驱动材质/纹理/晶界，标签/折线路由/C1箭头共用障碍与身份，以及斜视曲面的共享颜色场。连续变宽、分支、任意曲面纹理、真实科学数据导入仍须分别建立可验证的合同，不以当前图册案例外推。

第八轮最终集成回归运行 799 项：geometry 795 通过/4 条件跳过，Office 644 通过/155 可选依赖跳过，两套零失败，并显式启用历史 PowerPoint 保存 fixture。四处真实边界缺陷已修复：切片长标签、缩放平移端点、薄带轴域的源平移依赖、无关法向误差污染面内反解。最终源码重建的19份基准与已实机检查版本在全部非core包成员上逐字节一致；[集成记录](../assets/validation/round8-integration.json)和[图册](figure-gallery.md)分别记录测试与有限实机范围。110项主目录保持2 implemented、63 partial、29 workflow、16 planned。
