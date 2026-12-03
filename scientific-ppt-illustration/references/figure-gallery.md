# 原生科研插图作品与实机预览

图册把项目自己生成的可编辑 PPTX、Microsoft PowerPoint 导出的 PNG、生成参数和验证记录放在一起。PNG 用于查看实际显示；图中主体、纹理、点与文字在对应 PPTX 内仍是原生对象。它们是明示输入的科研概念图，不代表实验数据、真实晶相或生物结构。

第八轮完整清单及逐文件 SHA-256 见 [manifest.json](../assets/gallery/round8/manifest.json)。重建时从 skill 根目录执行对应 `examples/build_*_benchmark.py --out-dir <全新目录>`；输入与科学假设保留在同名 `*_cases.py` 和图旁参数 JSON 中。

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

视觉边界仍保留：晶胞采用 X-ray 层序，密集标签需要额外排版；斜视管体仍有可见渐变条带；晶界线是概念墨迹，不能用作实测晶粒分布。图册用于检验和复用这些明确能力，不作为陌生任务盲测通过的证据。

第七轮的拉丝／纤维和 C1 箭头真实预览见[纹理记录](../assets/validation/round7-procedural-texture-macos-20261204.json)与[曲线箭头记录](../assets/validation/round7-curve-arrows-macos-20261204.json)，其原生文件仍保存在任务工作目录。
