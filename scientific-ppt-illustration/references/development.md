# 下一阶段可执行开发顺序

目标是用已有模块组成通用绘图系统。优先以适配器连接现有引擎，不为每种科研装置另建模板，也不以能力条目或测试数量判断成熟度。

| 顺序 | 当前切片与验收目标 | 当前缺口 |
| --- | --- | --- |
| 1 | Scene IR v1 已接入区域与 [显式网格场景](scene-mesh.md)，声明输出成本；[曲线区域管线](path-regions.md) 提供填充/描边面积、孔岛布尔及原生量化预检；[受限 SVG 裁剪](svg-clipping.md) 与 [纯色描边展开](svg-stroke-clipping.md) 已接入同一原生轮廓接口 | 科学数据和专业组件仍需适配；Scene IR 尚无通用曲线 region 输入；被裁渐变、任意交叉填充轮廓、零长度点端帽及近顶点原生安全简化仍待专门协议；minimum_clearance 不等于科学最小壁厚证明 |
| 2 | 根对象锚点与依赖已可全场景求值；[差分](scene-diff.md) 含 [内置网格协议](scene-diff-mesh.md)；[三方更新](scene-update.md) 应用根级二维有限属性；[接受基线](scene-baseline.md) 配合 [保存/版本检查](scene-versions.md) 保留逐项覆盖与连续修订链 | 尚无通用约束、增量局部编译或实际轮廓碰撞；apply 不重建组/路径/网格；writeback 限满足条件的直接位置/RGB/简单文本，有覆盖时阻止全量再生，不反解任意参数或依赖 |
| 3 | 受限 SVG 几何、[defs/use](svg-local-references.md)、RGB/RGBA 与 [本地 clipPath](svg-clipping.md) 已接入；被裁纯色描边支持局部面积展开→完整仿射→裁剪，填充/描边独立 alpha 与来源；[原生渐变转换](svg-gradients.md) 按模式限制显式选择近似 | 原生渐变与 SVG 插值不能假定等价；描边输出是静态轮廓，未裁可见描边仍限 similarity；源弧转 cubic、采样/圆盘、布尔及原生量化误差分开。仍缺 symbol 视口、CSS 样式表、被裁渐变、dash/markers/vector-effect、零长度点端帽、文字和组透明度 |
| 4 | [路径几何](path-geometry.md) 提供双精度极值边界估计及误差预算折线；[网格处理](mesh-processing.md) 提供诊断、显式清理、受控端点减面和凸共面合并；[不透明可见性](mesh-visibility.md) 已通过 [Scene IR 显式选项](scene-mesh.md) 接入处理→局部深度→完整发射，并由 [差分](scene-diff-mesh.md) 分离实际输出与来源/处理/深度证据 | 省略选项的 centroid 路径保留；透视、透明、有限宽描边实体遮挡、共享原生量化微缝及大网格配对索引仍待实现。可见性证据重放有额外有界成本。曲线边界非严格外包区间；减面非 QEM，无全曲面 Hausdorff 严格界，数值检查不替代精确嵌入/可见性证明 |
| 5 | [字体度量、轮廓感知标签布局和端口/净空路由](label-layout-routing.md) 已作为通用二维 helper 提供 | FreeType/RAQM 不是 PowerPoint 字形边界；仅六种概念布局和代表性对象移动经过本机 PowerPoint 检查。缺少跨平台字体替换校准、动态重排、曲线路由/自动共享干线和盲测 |
| 6 | 材质适配器与可检索实测配方；按球/柱/平面/曲面选择表现 | 没有通用材质编译器或原生 PBR；不能从配方参数推断物理常数 |
| 7 | 统一科学输入协议、原生组件移植与双向编辑 | 科学文件目前仅有界输入子集，复杂资源/主题/连接关系移植尚待专项验证 |

用户新增的 C111–C150 建议纳入这些工作流的规划范围；当前能力目录继续采用原 110 项维护编号，未为尚未实现的新标题添加“完成”记录。完成一个切片后再更新相应实现、参数与实机证据，避免重复计数。

第三轮的 `svg-clipping` 与 `opaque-visibility` 保持 partial 能力切片；`assets/validation/round3-geometry-macos-20261203.json` 的同名 case 已记录所列案例的 PowerPoint 显示、视觉及保存重开通过。代表性叶路径的移动/改色在独立任务副本解除祖先分组后执行，原文件保留；该证据不包含鼠标控制点编辑、live 几何重算或全部参数组合。

第四轮 [SVG 描边裁剪记录](../assets/validation/round4-svg-stroke-macos-20261203.json) 的 `svg-clipped-strokes` 覆盖三类概念结构各两变体及四个代表性 paint 叶的原生移动、改色、保存与独立重开。实现仍为受限 partial 切片，不是完整 SVG 渲染器或理想曲线偏移证明；近顶点/原生塌缩失败明确拒绝，渐变显示等价性、live 线宽/clip 重算和未列明平台未获资格。

第四轮的 `scene-mesh-opaque-visibility` 接入仍为 partial；C064/C065 按已存在的受限数值实现与第三轮独立入口证据校正为 partial，不代表“精确”或全部视角已实现。新增 Scene IR 基准包含交叉面与处理后双孔/双岛，源证据、可见输出和成本分别核对；其 PowerPoint 状态由独立的 [第四轮验收记录](../assets/validation/round4-mesh-scene-macos-20261203.json) 逐项记录，不能由旧独立入口证据自动继承。

`accepted-scene-baselines` 已有显式 seed → inspect/accept → plan/apply → 再接受的有限流程，历史、成员哈希、运行时与依赖迁移均记录；C047 等相关能力继续 partial。两种单页变体已在本机 PowerPoint 完成三轮有限更新、逐项 token 审阅、保存/独立重开并保留不同的人工位移和注释；此范围仍不包含通用参数反解或全量合并。

第四轮 [有限冲突解析](scene-resolution.md) 以独立 B/A/C/D 报告支持受限根级二维位置、已有 RGB 和简单文本的显式 keep/take，默认更新器继续拒绝冲突。[实机记录](../assets/validation/round4-resolution-macos-20261203.json) 覆盖六变体显示和两个真实 cell 移动/改色、逐项保存接受、下一轮源更新及精确输出撤回。人工 cell 与 note 保留，全量再生继续禁止。下一项可执行改进是把逐项证据更直接呈现给审阅者；复杂组件参数反解、文件系统条件删除及通用资源移植仍需独立协议。

每批开发先检查当前边界与相关算法/官方规范，形成通用接口和最小失败回归；完成真实构造、结构审计、实际渲染、任务相关编辑与保存重开后，更新能力/技法目录和安装版，提交并推送。发现的新缺口写成具体可执行下一步。受影响代码变化时重新验证对应案例，历史证据保留其构建哈希。独立陌生任务盲测应由未接触案例实现的评估者提供并执行，不能将开发者自建示例称为盲测。

截至本轮，目录仍保留 110 项原始需求编号；C063 文本边界与度量、C071 科研网络布局仅提升为 `partial` 并关联列明的 PowerPoint 案例。逐项接受基线的三轮实机流程已记录于 `assets/validation/round3-baseline-macos-20261203.json`，但不得据此将有限根级文本/位置更新推广为通用参数反解或全量合并。
