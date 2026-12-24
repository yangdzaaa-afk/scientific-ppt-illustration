# 化学图稿与复现 · Chemical drawings

[中文](README.md) · [English](index.en.md) · [绘图参数 / Styles](../../scientific-ppt-illustration/references/organic-synthesis.md) · [实测 / Host evidence](../../scientific-ppt-illustration/assets/validation/organic-depth.json)

## 电子流 · Electron flow

[八页可编辑 PPTX](output/organic-electrons/figure.pptx) · [Input JSON](../../scientific-ppt-illustration/examples/electrons.json) · [操作与限制](../../scientific-ppt-illustration/references/organic-electrons.md)

| 供体与箭头 · Donors | 机理细节 · Steps |
| --- | --- |
| [![Charge and lone pair](output/organic-electrons/page-1.png)](output/organic-electrons/page-1.png) | [![Acyl substitution](output/organic-electrons/page-2.png)](output/organic-electrons/page-2.png) |
| [![Fluoride, chloride and amide](output/organic-electrons/page-3.png)](output/organic-electrons/page-3.png) | [![Radical pair](output/organic-electrons/page-4.png)](output/organic-electrons/page-4.png) |
| [![Donor and acceptor](output/organic-electrons/page-5.png)](output/organic-electrons/page-5.png) | [![Proton transfer](output/organic-electrons/page-6.png)](output/organic-electrons/page-6.png) |
| [![Local arrows on an intermediate](output/organic-electrons/page-7.png)](output/organic-electrons/page-7.png) | [![Ir and Ni cycles](output/organic-electrons/page-8.png)](output/organic-electrons/page-8.png) |

第 1 页把甲氧负离子和甲醇放在同一亲电体旁。第 3 页换成氟离子、氯离子与氮负离子，仍然按供体所在原子的形式电荷定位。第 6 页画出参与转移的氢。第 7 页在 DMAP 循环的一个中间体上画局部电子流。第 8 页根据 [Zuo 等，Science，2014，图 2](https://doi.org/10.1126/science.1255525)的拟议路径组织两个催化循环，节点是价态简记，未推定真实配位构型。

Pages 1–7 are illustrative, with no measured yields or kinetic claims. Page 8 is a schematic of a proposed pathway. Only the chemistry supplied by the input is drawn. A circled minus is a rendering convention for a formal −1 site. A neutral heteroatom donating a pair gets two dots. A declared σ or π bond remains a bond source even on a charged molecule. PowerPoint paths can be edited directly. The circled charge may revert to plain text when ChemDraw replaces the vector preview.

After translating an ungrouped molecule in the saved PPTX, run `python scientific-ppt-illustration/scripts/origin_figures.py relink work/moved.pptx work/updated.pptx --slide 1`. This explicit command updates changed electron geometry. It cannot infer new atom mappings after a chemical edit or track live drags.

## 反应与电子守恒 · Following electrons

[可编辑 PowerPoint](output/organic-events/figure.pptx) · [JSON](../../scientific-ppt-illustration/examples/organic-events.json) · [规则与限制 / Scope](../../scientific-ppt-illustration/references/organic-electrons.md#声明式机理事件)

| 单电子与电子对 · Fishhooks and pairs | 质子与电子 · Proton and electron |
| --- | --- |
| [![Abstraction, proton transfer and substitution](output/organic-events/page-1.png)](output/organic-events/page-1.png) | [![SET and PCET](output/organic-events/page-2.png)](output/organic-events/page-2.png) |
| [![Cisplatin aquation and TEMPO oxidation](output/organic-events/page-3.png)](output/organic-events/page-3.png) | [![Ir/Ni decarboxylative arylation](output/organic-events/page-4.png)](output/organic-events/page-4.png) |

1. 第 1 页用三支鱼钩追踪夺氢中的三个电子，再对照酸碱反应和双分子亲核取代。The first page contrasts radical abstraction, acid–base chemistry and substitution, following the conventions discussed by Clayden et al., *Organic Chemistry*, ch. 37.
2. 第 2 页用简化的邻吡啶基酚和三芳胺自由基阳离子比较两种质子化状态。These formal models illustrate separate electron and proton destinations. [Schrauben et al.](https://doi.org/10.1021/ja305668h) studied substituted phenols and oxidants. The drawings omit substituents and make no claims about measured substrates or rates.
3. 第 3 页上排给出顺铂首次水合的净配体变化，下排给出 TEMPO 的阳极半反应。See [cisplatin aquation](https://doi.org/10.1021/ic000847w) and [aminoxyl electrocatalysis](https://doi.org/10.1021/acs.jchemed.0c01244). The two rows are independent. The net substitution does not assign an elementary pathway.
4. 第 4 页选用 [Zuo 等](https://doi.org/10.1126/science.1255525)的 N-Boc 脯氨酸和对碘甲苯。The top row shows the proposed decarboxylation after oxidation. The bottom row balances the overall coupling from the carboxylate, omitting the base and spectator ions. See the [proposed cycles](output/organic-electrons/page-8.png).

这四页替换了 `4146e20` 中存在守恒和箭头错误的两页示例。Please regenerate older event decks from the corrected recipe. The runtime checks compare supplied structures and do not establish chemical feasibility.

## 定宽底物拓展 · Print plate

[![34 products with yields and ee](output/organic-plate/page-1.png)](output/organic-plate/figure.pptx)

[布局 / Layout](organic-plate.json) · [结构与数值 / Structures and values](organic-pressure.json) · [Tian et al., Fig. 3 and SI](organic-pressure-study/README.md)

画幅 183 × 244 mm，4 列，两组独立对齐。模板参考 [Nature Portfolio 化学结构指南](https://www.nature.com/documents/nr-chemical-structures-guide.pdf)，把 10.8 pt 键长略调至 10.6 pt，保留 6 pt 原子标签。单栏稿需重排，不能把整页直接缩小一半。蓝色标在各自公共骨架以外。3n 按主图保留 90% ee。

The gallery builder resolves series 3 and 5 from the existing data and writes a complete CLI input under `prepared-organic-plate/plate.json`. `organic-plate.json` alone is the layout recipe. The one-page result uses a small bond-length override. The unmodified Nature preset may require a second page.

## 真实天然产物长路线 · Public natural-product route

[![Rapamycin 45-step segment](output/organic-rapamycin/page-1.png)](output/organic-rapamycin/page-1.png)

[五页可编辑 PowerPoint](output/organic-rapamycin/figure.pptx) · [自动生成配置](../../scientific-ppt-illustration/examples/organic-rapamycin.json) · [CbyD 转换器](../../scientific-ppt-illustration/scripts/cbyd_route.py)

The five-page gallery case contains a contiguous 45-step segment of the published Danishefsky synthesis of (−)-rapamycin. It was generated from the public [Chemistry by Design JSON route](https://raw.githubusercontent.com/chemistry-by-design/cbyd/main/data/routes/Rapamycin_1993_Danishefsky.json), which is released under CC BY 4.0. The converter keeps the largest product at each step, follows the exact previous intermediate when available, and rejects a continuity break. It preserves source conditions and yields exactly as supplied. The route is an editable layout stress case built from the selected public segment. The remaining source records are retained as source data and are not silently presented as one linear route.

Condition annotations are native PowerPoint text runs. Formula digits in source strings are rendered as native baseline subscripts, so `CH2Cl2`, `BF3·OEt2`, `H2O` and `Bu4NBr` remain editable and display as chemical formulas. Measurement values such as `80 °C`, `12 h` and `99%` retain their ordinary baseline.

## 路线、骨架与符号 · Routes, structures and symbols

| 图稿 · Editable file | 预览与依据 · Preview and scope |
| --- | --- |
| [咖啡因合成 / Caffeine](output/organic-route/figure.pptx) | [七步折行 / Seven steps](output/organic-route/page-1.png) · [US 2,715,625 and 2,523,496](../../scientific-ppt-illustration/references/literature-route.md). The route joins two sources and implies no overall yield. |
| [多环与大环 / Complex structures](output/organic-complex/figure.pptx) | [Tutin, 18-crown-6 and cages](output/organic-complex/page-1.png) · [Protecting groups, salts, diradical](output/organic-complex/page-2.png) · [Layout](../../scientific-ppt-illustration/references/chemical-layout.md) |
| [原生示意 / Editable PPT symbols](output/organic-bio/figure.pptx) | [D-glucose](output/organic-bio/page-1.png) · [Glycan](output/organic-bio/page-2.png) · [Insulin](output/organic-bio/page-3.png) · [Coordination](output/organic-bio/page-4.png) · [UniProt P01308, CC BY 4.0, numbering and SNFG sources](../../scientific-ppt-illustration/references/organic-biomolecules.md) |
| [三篇论文选段 / Synthesis excerpts](output/organic-pressure/figure.pptx) | [Structures, original papers and SI](organic-pressure-study/README.md). Includes selected steps towards tutin, cephanolide A and arbornamine. |
| [机理与投影 / Mechanisms and projections](output/organic-mechanism/figure.pptx) | [Seven-page guide](organic-mechanism-study/README.md). The revised acyl substitution includes chloride as a single-atom CDX. |

## 桥联与配位几何 · Coordination diagrams

[下载三页可编辑 PPT](output/organic-coordination/figure.pptx) · [桥联配体](output/organic-coordination/page-1.png) · [顺反异构](output/organic-coordination/page-2.png) · [面式与经式](output/organic-coordination/page-3.png) · [输入配置](../../scientific-ppt-illustration/examples/coordination-bridges.json)

桥联示例用虚线连接同一吡嗪配体的两个氮供体位点。每个金属中心各自成组，虚线和桥联标记另成一组。三页均可直接在 PowerPoint 内修改文字和线条。配体顺序、供体和异构体标签由输入指定。

## 如何核对 · Reading the evidence

- Clayden 等《有机化学》第 2 版第 5 章正文 118–121 页把负电荷、孤对和已有键区分为三类箭尾来源。第 119 页的溴离子与硼氢化物示例说明为什么要检查具体供电子部位。第 15 章的取代与第 20 章的质子转移用于检查哪一根 σ 键断裂。程序只解析声明的电子移动。参考图不进入软件包。
- The three [literature series and SI](organic-pressure-study/README.md) anchor the scaffold and selectivity checks. Additional visual references for crowded rings, multiple branches and groups of substituents included [palau’amine](https://doi.org/10.1038/ncomms9731), [taxanes](https://doi.org/10.1038/s41586-024-07675-8), [route layout](https://doi.org/10.1038/s41467-024-49748-2) and [series layout](https://doi.org/10.1038/s41467-024-49629-8). These were visual references only.
- 五个新增 PubChem 检查样本为孕酮、核黄素、樟脑、生物素和缬氨霉素，红霉素为历史复测。六个 InChIKey 均一致，红霉素的糖环取代基仍显拥挤。另以水、氨、硫醇盐和氢氧根检查未使用的供体组合。24 步合成排版压力测试使用几何样本，四行各放 7、6、6、6 个结构，不代表一条实验路线。
- See the [machine-readable measurements](../../scientific-ppt-illustration/assets/validation/organic-depth.json) for host tests, input sizes, CLI timings and limitations. Each command ran locally without model requests. Token counts refer to text encoded with `o200k_base`.

## 本地复现 · Reproduce locally

从仓库根目录运行，指定新的输出路径。只生成 PPTX 可省略 `--roundtrip`。导出预览、另存和检查编辑效果需要相应的桌面软件。

```sh
python -m pip install -r scientific-ppt-illustration/requirements-chemdraw.txt
python docs/gallery/rebuild.py work/chemistry --only organic-electrons organic-plate organic-route organic-complex organic-bio organic-coordination organic-mechanism organic-rapamycin --roundtrip
```

Windows output was inspected in PowerPoint 16 and edited in ChemDraw 26. The macOS evidence covers an earlier six-molecule probe. No new Mac editing claim is made. The project [license](../../LICENSE) covers original code and artwork. See each source for data terms. Figures are generated from chemical graphs, explicit relationships or symbolic inputs. Book pages, article figures and supplementary PDFs are not redistributed.
