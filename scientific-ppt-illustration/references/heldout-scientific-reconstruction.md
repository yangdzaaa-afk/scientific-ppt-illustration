# 陌生科研参考图的保留测试

此页记录已经执行的开发验收案例。普通绘图任务仍按用户指定的创作模式处理；不需要为每张图重复这一套基准流程。

## 多类压力测试、风格保真与留出题

能力上限验证和日常科研图的风格选择是两个不同目标。测试集至少覆盖多种相互独立的难点，而不是重复微调一张复杂光泽图：

| 案例类别 | 核对重点 |
| --- | --- |
| 具立体层次的颗粒/催化剂基底 | 前后遮挡、不同面/排、连续光照、材质分组和简洁修改 |
| 球棍/晶胞/配位结构 | 明确区别源结构与屏幕投影、键/框线、真实数据来源与身份 |
| 斜视多部件实验装置/微流控/换热器 | 层次、曲面、开口、流向和不误接；朴素装置图保持朴素 |
| 复杂曲面、电子云或多层场示意 | 相位、拓扑/等值面来源、可见性、组内局部编辑；不从图片推断定量波函数 |
| 扁平反应机理或多面板论文 Figure | 保持线稿/线宽/留白、标签关系、原始测量数据绑定及可编辑图表 |
| 同类不同画风/复杂度对照 | 不强制光泽、阴影或立体效果；只有源具有该风格或明确要求增强才启用 |

每个开发样本在第一次绘制前冻结来源、许可、原始输入字节指纹、区域、科学与风格验收要求；同类另保留至少一个未参与该轮参数选择的不同例子，先约定测试，再打开或量化。开发样本反复优化的结果只说明这一输入的改进，不能作为独立泛化通过。保留首稿与重新测试结果，不只保存最佳版本。

可视验收记录实际渲染宿主、尺寸、参考与预览、同一几何或同一输入下的对照、主观风格/科学含义差异和必要的区域指标。不能单用 RGB 误差、形状数或形式上的满分认定质量，不能因替换为更炫材质而把保真度下降说成改进。文件级验收核对原生对象、源数据或来源场景、语义/分组及一个以上真正局部再编辑，更改范围之外的内容不变。只有实际 MS Office/Origin 宿主验证才声称相应桌面实机通过。测试用外部素材和其派生图遵守许可，许可不明时只在私有环境留证，不放入公开仓库。

R12 新增另一类保留题：Möller、Filippi、Brückner、Ju、Strasser（2023）串联 CO₂ 电解装置 Figure 1c。独立会话先冻结选题、十条科学关系和评分表，执行者只用冻结 R11 `bd5bee4` 的 Canvas/原生路径/文字，未使用 R12 入口，也未添加装置专用 Skill 内核。原稿保留两个不同隔室的槽、三液罐、三气瓶、三泵、三 MFC、两 BPR、四臂汇合、色谱和两热源；所有交叉不自动解释成连接。

[原生首稿](../assets/gallery/round12/heldout/tandem-cell-figure1c.pptx)、[实际 PowerPoint 图面](../assets/gallery/round12/heldout/tandem-cell-figure1c-slide-1.png)、[源参数](../assets/gallery/round12/heldout/tandem-cell-figure1c-parameters.json)、[冻结评分表](../assets/gallery/round12/heldout/frozen-scoring-rubric.json)、[独立首评](../assets/gallery/round12/heldout/independent-attempt-1-score.json)及[实机证据](../assets/validation/round12-heldout.json)一并公开。实际导出在 180 mm 等宽及 200% 下核看，并在一个副本内完成根组 +10/-6 px、Catholyte 罐额外 +6 px、标题改字和 L3 泵轮廓改色，保存与独立重开。原稿及未编辑往返稿保留原分组。

首评 99/100：科学 35、外观 29、文字 10、原生编辑 15、成本复现 10。210 个嵌套对象含 47 组、386 条页面路径命令、0 页面渐变停靠点；主题未使用的站点另计。扣分是 Cell2 catholyte 短折线在出版尺寸较拥挤；另保留一处参数交叉注释误报，实际线路没有误接。规定的根移动令编辑副本最右气瓶越界约 8 px，罐移动也不更新静态管线；这些后果不在原始首稿中。没有在首评后修稿或把修后分数冒充首评。

这是第二个内部独立选题/执行/评分的固定视图单例；99 分不表示三维材质或任意装置已经成熟。改编图按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 署名，原文和许可检查见[来源记录](../assets/gallery/round12/heldout/source-evidence.json)及[原 Figure1](https://www.nature.com/articles/s41467-023-41278-7/figures/1)。下文保留 R11 首次案例。

R11 在实现任务开始后，由另一会话选择了一幅外部科研图，并先冻结目标范围、科学关系、评分规则和参考来源。执行会话使用未改动的 R10 `acb4ada`，只编写任务局部组合脚本，未添加装置专用 Skill 生成器。R11 的弯管、空心体、阴影或球棍实现没有参与这次重绘。首次输出随后由主会话在 PowerPoint 16.115.2 渲染、保存和独立重开，再由独立评分会话查看实际图面和编辑证据。

目标是 Mauleon、Fall、Eddington（2012）的微流控氧气装置 Figure 1B，保留灌流腔室、PDMS 膜、带支撑柱的气体通道和玻璃底板四层，以及真开口、两个气口、对齐虚线和五条科学标签。图中可见的 200 µm 标注被保留；正文另有 250 µm 的描述，差异已记录，未将视觉重绘解释为工程规格。

| 可直接查看的产物 | 链接 |
| --- | --- |
| 原生可编辑重绘 | [PPTX](../assets/gallery/round11/heldout/microfluidic-figure1B.pptx) |
| 实际 PowerPoint 图面 | [PNG](../assets/gallery/round11/heldout/microfluidic-figure1B-slide-1.png) |
| 显式轮廓、支撑阵列及文字参数 | [参数](../assets/gallery/round11/heldout/microfluidic-figure1B-parameters.json) |
| 冻结规则与逐项独立评分 | [规则](../assets/gallery/round11/heldout/frozen-scoring-rubric.json) / [首评](../assets/gallery/round11/heldout/independent-attempt-1-score.json) |
| 来源、许可、图文差异 | [来源记录](../assets/gallery/round11/heldout/source-evidence.json) |
| 实机、成本及三种编辑证据 | [验收](../assets/validation/round11-heldout.json) |

首评为 97/100：科学关系 35/35、外观 27/30、文字 10/10、原生及编辑 15/15、成本及复现 10/10，所有预先声明的硬门槛通过。保留的外观差异是气口内壁较浅、局部凹部和入口转折较折线化。没有消耗首评之后允许的一次局部修订。

原稿和 PowerPoint 保存稿均为 201 个嵌套对象（含 56 个组）、812 条路径命令、138 个渐变停靠点、零媒体。根组移动、单根支撑柱 cap 改色、标签改字分别在副本内执行，并保存和独立重开。手动移动不会重算装配、参数或路线，未验证鼠标编辑曲线控制点。

这说明已有通用原生路径、区域布尔、渐变、分组和文字能够组合完成这一幅未为其增加专用内核的固定视图科研图。它是一个内部独立选题、执行和评分的单例；不是外部双盲试验、统计泛化评估、CAD 精确还原或物理校准。后续保留题应继续选择能揭示真实缺口的对象，不从此分数推断其他科学领域均已成熟。

来源：[原 Figure 1](https://journals.plos.org/plosone/article/figure?id=10.1371/journal.pone.0043309.g001)，[Figure 许可记录](https://plos.figshare.com/articles/figure/_Schematic_of_the_microfluidic_device_/262807)。重绘选择 B 面板并修改了几何、色彩和文字表达，按图级 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 保留署名和修改说明。论文页面另标 CC0，本项目保留更严格的图级署名，不将改编作品重新声称为纯原创 MIT 图面。
