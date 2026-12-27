# 有机结构、底物拓展与合成路线

从 Skill 根目录运行。输入为研究者提供的已知结构和反应关系，程序负责把这些科学判断稳定地编译为可编辑图稿，并对声明的结构关系做确定性校验。机理、异构体、收率和构象由研究者在输入中决定。

```sh
python -m pip install -r requirements-chemdraw.txt
python -c "from rdkit import Chem; assert Chem.HasChemDrawCDXSupport()"
python scripts/origin_figures.py organic examples/organic.json ../work/esters.pptx
```

[两页配置](../examples/organic.json)演示同系列对齐和分支反应。输出路径要用新文件名。仅生成 PPTX 无需启动 Office。Windows 桌面 PowerPoint 可用 `python scripts/origin_figures.py preview ../work/esters.pptx ../work/esters-preview --width-px 2400` 导出预览。编辑分子要有兼容的 ChemDraw。

## 风格与比例

顶层 `pages` 为列表，`size` 默认 `[800,450]`，每个画布单位为 0.8 pt。根级 `style` 和 `settings` 可在单页覆盖。单页的 `settings` 优先于根级同名字段。以下为源文件 pt，另有 `spacing` 为相对键长、`angle` 为度、`font` 为字体名、`accent` 为六位 RGB。默认 0.18、120、Arial。将整页从 180 mm 缩至 90 mm 时，10 pt 文字在纸面只剩 5 pt。优先调整画幅、分栏与分页。

| style | bond_pt | label_pt | line_pt | bold_pt | hash_pt | margin_pt | 适用 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| journal | 14.4 | 10 | 0.6 | 2 | 2.5 | 1.6 | 正文、SI、路线 |
| nature | 10.8 | 6 | 0.595 | 1.559 | 1.701 | 1.191 | 按最终栏宽绘图 |
| mechanism | 23 | 12 | 1 | 3.2 | 3.7 | 1.9 | 电子流与反应位点 |
| illustration | 32 | 16 | 1.55 | 4.6 | 4.5 | TOC、投影与讲解 |

`journal` 参考 ChemDraw ACS Document 1996。各刊要求以投稿指南为准。`angle` 写入 ChemDraw 文档，对已画出的环不强制拉成链角。CDX 使用定点 pt，双键间距字段 180 在 ChemDraw 26 另存后不变，但 COM 的 `BondSpacing` 读数为 18.5，精确交付时请在目标宿主核对。预览字体缺失时尝试 Liberation Sans 或 DejaVu Sans，字形和边距可能与编辑器不同。

## 按任务选择页型

每页给出 `kind`，通常还给出 `title` 和底部 `note`。分子的 `id` 在组内唯一，`smiles` 使用保留立体信息的 SMILES，`label` 用于图注。用 `H_{2}O`、`Fe^{3+}` 写原生基线文字。`yield_text`、`selectivity_text` 和 `footnote` 都是用户提供的字符串。

- **plate** 在根级用 `print_mm: [183,244]` 或 `[89,115]` 指定纸面宽高，与 `size` 二选一。采用 [Nature 化学结构指南](https://www.nature.com/documents/nr-chemical-structures-guide.pdf)时用 `style: "nature"`。同一页给出 `entries` 和分类字段 `group_by`，或用多个 `groups`，每组带 `heading`、`entries` 和可选 `core`。自动骨架在各组内分别计算。按列测骨架两侧宽度，按行测上、下空间，续页重复分组名。用 `metrics: ["yield_text","ee","dr","footnote"]` 指定对齐顺序，数据为含单位的字符串，可写未反应或未测。用 `caption_pt` 控制图注大小，`emphasis` 可填 `core`、`changes` 或 `none`。差异色表示指定骨架之外的原子，不能据此判定反应位点。
- **scope** 用 `entries` 声明一个系列，`columns` 指定最多几列。按公共骨架中心及四边实际包络测量，必要时减列、分页。系列分组可拆成多个命名页。需要标示同源部分时用 `highlight_core: true`。
- **route** 用 `nodes` 和 `edges`。边给出 `source`、`target`，可加 `conditions`、`label` 及产率、选择性、脚注。`conditions` 会作为可编辑化学文本绘制，`CH2Cl2`、`BF3·OEt2`、`H2O` 等普通数字按化学式规则使用 PowerPoint 原生 baseline 下标，温度、时间、步骤编号和产率中的测量数字保持普通基线。需要更精确控制时仍可写 `H_{2}O`、`Fe^{3+}`。`relation: "retro"` 画逆合成双杆箭头，源和目标按图示方向填写。分支可用整数 `stage` 和 `branch` 指定列与上下顺序。汇聚及发散按有向无环图组织。可拆分的长路线会重复交界中间体，过宽的不可拆分支需增加画幅。
- **network** 见[共享节点、跨环边与回流](organic-networks.md)。单链 route 可折行，参考[咖啡因七步实例](literature-route.md)。
- **biomolecules** 见[糖、肽、配位几何](organic-biomolecules.md)。投影和符号用原生 PPT 图形。
- **cycle** 延用节点与边，单环每节点一入一出。从第一个节点出发，`center` 放中心标题。**panels** 的 `panels` 是多条 route 或 cycle，按等高分区放在同一页，子图不能再分页。
- **mechanism** 用 `steps`，每步给出 `reactants`、`products`、`label`，可加 `conditions`、`arrows`。游离氯离子用 `smiles: "[Cl-]"`。文字标签没有原子锚点。供体、显式氢和移动后重排见[电子流](organic-electrons.md)。箭头 `from` 和 `to` 分别用 `["id",i]` 指原子或 `["id",i,j]` 指已有键。`electrons` 为 2 或 1，单电子用鱼钩。`side` 可选 1 或 -1 控制弯曲侧。控制点按原子、键、相邻弧线和可用空间择优，仍需目检密集箭头。不要对机理步缩写。更改分子取向或结构后需检查独立箭头的落点。
- **projections** 用 `entries` 给出一至三幅示意，画幅限默认 800 × 450。支持 `chair`、`boat` 的 `substitutions`，`newman` 的 `front`、`back` 三个标签及 `dihedral`，`interaction` 的 `hydrogen_bond`、`partial_bond`、`contact`。生成可解组的 PPT 路径和文字，不生成 CDX 或三维能量结果。

以下是一页独立的单电子示例。原子和键按**输入 SMILES 的 RDKit 原子顺序从 0 开始**，仅引用同一步的分子，不能沿用换序前的索引。

```json
{
  "style": "mechanism",
  "pages": [{
    "kind": "mechanism", "title": "Peroxide homolysis",
    "steps": [{
      "label": "Homolysis",
      "reactants": [{"id":"p","smiles":"COOC"}],
      "products": [{"id":"a","smiles":"C[O]"},{"id":"b","smiles":"C[O]"}],
      "arrows": [
        {"from":["p",1,2],"to":["p",1],"electrons":1},
        {"from":["p",1,2],"to":["p",2],"electrons":1}
      ]
    }]
  }]
}
```

## 骨架、取向与局部改动

`layout` 默认 `auto`。比较 RDKit 环模板、扭转采样及 CoordGen 候选，按交叉、键长分布、支链折叠、直线隐藏碳和标签净空择优。拥挤多环可以二维软约束微调。最终 CDX 必须能回读出相同的规范异构 SMILES。指定 `rdkit` 或 `coordgen` 可单用一种后端。`rotation` 单位为度。`highlight` 是按输入顺序给出的原子下标列表，两个端点均标记的键也着色。

`core` 可指定连通骨架 SMILES。`scope` 与路线还支持 `"auto"`，用至少两个分子寻找完整环的公共子结构，限时 3 秒，至少 3 个原子。跨成环反应可用 `"orient:骨架SMILES"` 只做旋转匹配，不镜像。指定的骨架必须存在，对称位点或成键变化需核对匹配。`abbreviations` 可选 Me、Et、Ph、Boc、Ac、OMe、tBu 等，完整名单和限制见[复杂结构](chemical-layout.md)。仅压缩预览副本，涉及被保护核心、标记、同位素、电荷、自由基或立体信息时保留展开形式。编辑器刷新可能恢复全结构。

```sh
python scripts/origin_figures.py molecule ../work/esters.pptx ../work/edited.pptx --key "1/Compound B" --match "COC(=O)c1ccc(Cl)cc1" --smiles "COC(=O)c1ccc(Br)cc1" --keep-core
```

`--keep-core` 从旧 CDX 读取共享骨架。新生成对象有锚点和足够净空时优先保留位置，空间受限时原框居中并报告 `fit_scale`。替换仅涉及指定结构及其预览，独立图注和实验数据不会自动改写。只处理有独立部件的顶层对象。复杂桥环、配位几何、未指定的手性和机理推断需要独立化学依据。

[CDX 与 OLE 范围](chemdraw-ole.md) · [单对象核查](chem-scheme.md) · [Windows 实测](../assets/validation/organic-chemistry.json) · [RDKit 描绘](https://www.rdkit.org/docs/source/rdkit.Chem.rdDepictor.html) · [CoordGen](https://www.rdkit.org/docs/source/rdkit.Chem.rdCoordGen.html) · [官能团缩写](https://www.rdkit.org/docs/source/rdkit.Chem.rdAbbreviations.html) · [ACS 投稿指南](https://researcher-resources.acs.org/publish/author_guidelines?coden=joceah)

## 作者原图和化学结构是不同输入

已有作者 SVG 时，明确要**按原图转成可编辑图形**，例如“把这张化学机理 SVG 原样转成可编辑原生 PPT”，可把兼容的 SVG 作为统一入口唯一 source，输出新 PPTX 或场景目录，直接使用现有严格矢量编译器。原始矢量的线、面和可支持的文字仍为原生对象；如果作者将文字转曲，输出仍是可编辑轮廓而非可输入字符串。用 `svg:原始id` 精确选择原作者命名的对象；相同定义被多处 use 时须指明所在组，不能依赖第一个匹配。SVG 不包含分子拓扑、立体化学或作用机理证据时不补猜。DTD、外链、虚线等不支持的输入仍拒绝；不要关闭校验，必要时由作者导出干净的无 DTD、px 或带合法 viewBox 的本地矢量副本。

若要改化学键、原子或电子移动，而非直接调整外观，使用经核对的显式 SMILES、原子/键定位、反应步骤和条件走 `organic_synthesis_route`/`organic_mechanism`。该通道可生成带可回读 CDX 的 ChemDraw 对象和 PowerPoint 原生箭头，不是每个原子都在 PowerPoint 中是独立文本。R¹/R² 这样的通式占位不能默认替换为具体取代基。对源图原样转换和化学模型再排版分别验收，也可一并交付。

若只附 PNG/JPEG，说“把图中的反应机理用原生 PPT 重绘，所有箭头与分子都可编辑”，统一入口先返回带原图哈希的审阅交接；“可编辑”是新图要求，并不表示已提供可局改的 PPT。按原图做**外观可编辑**的交付，由代理核对可辨的分子轮廓、文字、箭头方向和分组，将原图和审阅计划作为两个 source 继续同一请求。模糊的键、化学身份、立体化学和电子方向不补猜。若要在 ChemDraw 改键级或重新连接原子，另用可核对的作者结构/SMILES 和机理定位输入上面的化学路线；仅有像素或原生轮廓并不满足这一要求。原图和既有 PPTX 同时提供时应先区分参考和修改目标，不把第二个文件误当对象计划，也不默默忽略原有 PPT。

同一步需要两个共同反应物时，不要用两根独立反应箭头替代“甲 + 乙 → 丙”。可用现有的普通反应行（`kind: mechanism`，`steps` 逐行给出完整 `reactants`、`products`、`label`；分子给稳定 ID 和带立体信息的 SMILES）。这不表示绘制了电子机理。将已核的自包含配方附给统一入口，说“按已核实的结构与反应关系，绘制一页可编辑有机反应路线图，之后我想双击回 ChemDraw 改其中一根键。” 两个共同反应物各是独立 ChemDraw 对象，加号和这一根反应箭头是 PPT 对象；跨行重复的中间体不宣称自动同步编辑。声明一页时以实际生成页数为准，放不下不交付溢出的多页稿。含电子流、额外操作或已有稿件的键修改不是这个普通反应行入口。
