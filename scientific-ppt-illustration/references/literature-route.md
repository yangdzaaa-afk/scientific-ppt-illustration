# 文献路线复现 · 经茶碱合成咖啡因

[八个结构的绘图配置](../examples/literature-route.json)把两份公开专利在中间体 **4** 处衔接。结构编号和步骤编号为本图所编，均从 1 起算。两份文献分别报告了不同工艺，合图仅用于追踪分子结构的变化。部分中间体直接用于后续转化，不能把七根箭头理解成七次独立分离，也不能用这两份资料推算全程收率。

## 来源与结构对应

1. C. E. Maxwell III、C. J. Salivar，[*Method of preparing 4-amino uracils*，US 2,715,625 A](https://patents.google.com/patent/US2715625A/en#description)，1955 年 8 月 16 日。说明书中论述氰乙酰脲和六元环闭合的段落，以及 Example I，支持图中 1 → 4。该例的 2 和 3 继续在反应体系中转化。
2. K. N. Campbell、B. K. Campbell，[*Method of preparing xanthine and methylated xanthines*，US 2,523,496 A](https://patents.google.com/patent/US2523496A/en#description)，1950 年 9 月 26 日。说明书中依次讨论还原、甲酰化、咪唑环闭合和 7 位氮甲基化的段落，以及权利要求前的实例，支持图中 4 → 8。其早期成环方式没有用于本图。

| 图中编号 | 结构 | 分子式 | 对应关系 |
|---|---|---|---|
| 1 | 1,3-二甲基脲 | C₃H₈N₂O | 两个氮各带一个甲基，氰乙酸写在首根箭头上 |
| 2 | N-氰乙酰基-N,N′-二甲基脲 | C₆H₉N₃O₂ | 氰乙酰化所得开链中间体 |
| 3 | 6-氨基-1,3-二甲基尿嘧啶 | C₆H₉N₃O₂ | 2 的六元环闭合产物 |
| 4 | 6-氨基-1,3-二甲基-5-亚硝基尿嘧啶 | C₆H₈N₄O₃ | 5 位亚硝化，两份资料在此衔接 |
| 5 | 5,6-二氨基-1,3-二甲基尿嘧啶 | C₆H₁₀N₄O₂ | 亚硝基还原为氨基 |
| 6 | 6-氨基-5-甲酰氨基-1,3-二甲基尿嘧啶 | C₇H₁₀N₄O₃ | 甲酰基在 5 位外侧的氮上 |
| 7 | 茶碱（1,3-二甲基黄嘌呤） | C₇H₈N₄O₂ | 咪唑环闭合 |
| 8 | 咖啡因（1,3,7-三甲基黄嘌呤） | C₈H₁₀N₄O₂ | 茶碱的 N7 甲基化 |

两份历史资料使用的编号和互变异构式有差异。第一份将 3、4 的氨基写作 4-amino，第二份将 4 称为 1,3-dimethyl-4-imino-violuric acid，采用亚氨基与肟的表示。本图按嘧啶-2,4-二酮统一编号，采用氨基与亚硝基式绘制 4，未指认溶液中的优势互变异构体。甲酰化中间体同样使用氨基式。图中省略了盐型、后处理细节及未逐步核实的产率。

## 重建和检查

在技能根目录用具备 ChemDraw CDX 支持的 RDKit 环境运行，指定尚不存在的输出文件。

```sh
python scripts/origin_figures.py organic examples/literature-route.json ../work/caffeine-route.pptx
python scripts/check_chemdraw.py ../work/caffeine-route.pptx
```

900 × 455 逻辑像素画布采用 journal 样式。第一行从左到右为 1–4，右侧向下连接 4 和 5，第二行从右到左为 5–8。3–8 的共同骨架用于统一取向，1 和 2 单独布局。校验时应有 1 页、8 个独立的 ChemDraw 对象和 7 根可编辑的箭头，显示键长均为 14.4 pt。条件文字和脚注可在 PowerPoint 中单独修改。
