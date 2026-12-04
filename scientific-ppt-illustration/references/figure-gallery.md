# 原生科研插图作品与实机预览

图册把项目自己生成的可编辑 PPTX、Microsoft PowerPoint 导出的 PNG、生成参数和验证记录放在一起。PNG 用于查看实际显示；图中主体、纹理、点与文字在对应 PPTX 内仍是原生对象。它们是明示输入的科研概念图，不代表实验数据、真实晶相或生物结构。

第九轮新增29份原生PPTX、29张实际PowerPoint预览及逐图源参数，完整清单与SHA-256见[第九轮manifest](../assets/gallery/round9/manifest.json)。A/B保持共同几何、相机、光向、背景和输出尺寸，只改变列出的表现或路线选择。第八轮文件全部保留，历史清单见[round8 manifest](../assets/gallery/round8/manifest.json)。重建时从skill根目录运行对应示例到全新目录。

| 第九轮图组 | 原生PPTX | 实际PowerPoint预览 | 参数／验证 |
| --- | --- | --- | --- |
| 多晶支撑上的功能曲面、传递路径与自动标注 | [默认](../assets/gallery/round9/integrated/integrated-interface-default.pptx) / [尺寸与相机变体](../assets/gallery/round9/integrated/integrated-interface-variant.pptx) | [默认](../assets/gallery/round9/integrated/integrated-interface-default-slide-1.png) / [变体](../assets/gallery/round9/integrated/integrated-interface-variant-slide-1.png) | [共同源与成本](../assets/gallery/round9/integrated/integrated-interface-default-parameters.json)，[组合验收](../assets/validation/round9-integrated-figure-macos.json) |
| 同域合金：基础填色+同纹理A／协调材质与真内缘B | [A](../assets/gallery/round9/visual/alloy-full-white-A.pptx) / [B](../assets/gallery/round9/visual/alloy-full-white-B.pptx) | [A](../assets/gallery/round9/visual/alloy-full-white-A-slide-1.png) / [B](../assets/gallery/round9/visual/alloy-full-white-B-slide-1.png) | [源与成本](../assets/gallery/round9/visual/alloy-full-white-B-parameters.json)，[材质验收](../assets/validation/round9-visual-region-macos.json) |
| 带孔多晶陶瓷，同晶界与光向的材质对照 | [A](../assets/gallery/round9/visual/ceramic-full-white-A.pptx) / [B](../assets/gallery/round9/visual/ceramic-full-white-B.pptx) | [A](../assets/gallery/round9/visual/ceramic-full-white-A-slide-1.png) / [B](../assets/gallery/round9/visual/ceramic-full-white-B-slide-1.png) | 清单还含复合材料与半尺寸彩背景合金 |
| 装置路径：首个可行候选A／自然性评分B | [A](../assets/gallery/round9/curves/device-A.pptx) / [B](../assets/gallery/round9/curves/device-B.pptx) | [A](../assets/gallery/round9/curves/device-A-slide-1.png) / [B](../assets/gallery/round9/curves/device-B-slide-1.png) | [源／评分／成本](../assets/gallery/round9/curves/device-B-parameters.json)，[规划验收](../assets/validation/round9-curve-scene-macos.json) |
| 斜视微通道：旧条带A／共享颜色与量化协议B | [A](../assets/gallery/round9/shared-color/microreactor-channel-original-white-legacy.pptx) / [B](../assets/gallery/round9/shared-color/microreactor-channel-original-white-shared.pptx) | [A](../assets/gallery/round9/shared-color/microreactor-channel-original-white-legacy-slide-1.png) / [B](../assets/gallery/round9/shared-color/microreactor-channel-original-white-shared-slide-1.png) | [源／相机／光向](../assets/gallery/round9/shared-color/microreactor-channel-original-white-shared-parameters.json)，[实机与像素验收](../assets/validation/round9-shared-color-macos.json) |
| 出版尺寸、彩背景微通道，同步缩小文字与画幅 | [A](../assets/gallery/round9/shared-color/microreactor-channel-publication-color-legacy.pptx) / [B](../assets/gallery/round9/shared-color/microreactor-channel-publication-color-shared.pptx) | [A](../assets/gallery/round9/shared-color/microreactor-channel-publication-color-legacy-slide-1.png) / [B](../assets/gallery/round9/shared-color/microreactor-channel-publication-color-shared-slide-1.png) | 字号、框、外层组同比编码；无独立剖面时记录null |

第九轮实际导出/保存/独立重开共61页，公开29页代表作品；18次原生编辑探针覆盖9个根组与9个独立叶，包含真实渐变stop改色。材质、晶界、位点和传递关系均为作者声明示意。颜色残差改善、模型误差与实际视觉观察分别记录；有限A/B不代表通用无缝渲染、物理材质或陌生任务盲测通过。

| 图组 | 原生 PPTX | 实际 PowerPoint 预览 | 参数入口 |
| --- | --- | --- | --- |
| 带开窗多晶合金，两组晶界排布 | [A](../assets/gallery/round8/grain/alloy-a.pptx) / [B](../assets/gallery/round8/grain/alloy-b.pptx) | [A](../assets/gallery/round8/grain/alloy-a-slide-1.png) / [B](../assets/gallery/round8/grain/alloy-b-slide-1.png) | [晶界](grain-texture.md) |
| 凹槽陶瓷，两组晶界排布 | [A](../assets/gallery/round8/grain/ceramic-a.pptx) / [B](../assets/gallery/round8/grain/ceramic-b.pptx) | [A](../assets/gallery/round8/grain/ceramic-a-slide-1.png) / [B](../assets/gallery/round8/grain/ceramic-b-slide-1.png) | 同上 |
| 带孔活性材料岛，两组排布 | [A](../assets/gallery/round8/grain/active-islands-a.pptx) / [B](../assets/gallery/round8/grain/active-islands-b.pptx) | [A](../assets/gallery/round8/grain/active-islands-a-slide-1.png) / [B](../assets/gallery/round8/grain/active-islands-b-slide-1.png) | 同上 |
| 立方／六方／单斜度量晶胞与 Miller 截面 | [三页合并](../assets/gallery/round8/crystal/crystal-geometry-science.pptx) | [立方](../assets/gallery/round8/crystal/crystal-geometry-science-slide-1.png) / [六方](../assets/gallery/round8/crystal/crystal-geometry-science-slide-2.png) / [单斜](../assets/gallery/round8/crystal/crystal-geometry-science-slide-3.png) | [显式晶格](crystal-geometry.md) |
| 支撑颗粒表面的声明催化位点，两种姿态 | [1](../assets/gallery/round8/uv/catalysis-1.pptx) / [2](../assets/gallery/round8/uv/catalysis-2.pptx) | [1](../assets/gallery/round8/uv/catalysis-1-slide-1.png) / [2](../assets/gallery/round8/uv/catalysis-2-slide-1.png) | [解析面坐标](surface-coordinates.md) |
| 管状生物界面上的功能标记，侧视／斜视 | [1](../assets/gallery/round8/uv/biointerface-1.pptx) / [2](../assets/gallery/round8/uv/biointerface-2.pptx) | [1](../assets/gallery/round8/uv/biointerface-1-slide-1.png) / [2](../assets/gallery/round8/uv/biointerface-2-slide-1.png) | 同上 |
| 弯曲电子基底上的功能节点，两种曲率 | [1](../assets/gallery/round8/uv/flexible-device-1.pptx) / [2](../assets/gallery/round8/uv/flexible-device-2.pptx) | [1](../assets/gallery/round8/uv/flexible-device-1-slide-1.png) / [2](../assets/gallery/round8/uv/flexible-device-2-slide-1.png) | 同上 |

选择组可整体移动；进入组或在副本中解组后可独立改色晶界、点或截面。文字保持文本框。代表性原生组移动、独立叶对象移动／RGB 修改、保存和独立重开已记录于[晶界验收](../assets/validation/round8-grain-texture-macos.json)、[晶胞验收](../assets/validation/round8-crystal-geometry-macos.json)和[曲面附着验收](../assets/validation/round8-surface-coordinates-macos.json)。这些是静态原生对象；手工改动不触发几何、材质或附着关系重算。

第八轮历史视觉边界仍保留：晶胞采用X-ray层序，密集标签需要额外排版；旧斜视管体有可见渐变条带。第九轮显式shared-grid-cover改善了列出的不透明案例，不改变旧默认。球面高光、晶胞自动标注、任意曲面纹理等问题见[视觉开发清单](visual-development.md)。晶界线不能用作实测晶粒分布，图册也不作为陌生任务盲测证据。

第七轮的拉丝／纤维和 C1 箭头真实预览见[纹理记录](../assets/validation/round7-procedural-texture-macos-20261204.json)与[曲线箭头记录](../assets/validation/round7-curve-arrows-macos-20261204.json)，其原生文件仍保存在任务工作目录。
