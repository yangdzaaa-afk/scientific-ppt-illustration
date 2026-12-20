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

## 声明式机理事件 · Declarative events

[![HAT and PCET](output/organic-events/page-1.png)](output/organic-events/page-1.png)

[事件配置 / Event recipe](../../scientific-ppt-illustration/examples/organic-events.json) · [PowerPoint](output/organic-events/figure.pptx) · [事件与电子锚点说明 / Event reference](../../scientific-ppt-illustration/references/organic-electrons.md#声明式机理事件)

The two-page synthetic case expands explicit HAT, PCET, SET and ligand-exchange events. Formal singly negative donors use a circled minus in compact mode, neutral donors use a participating lone pair, and all arrows remain editable PowerPoint paths. It is a public schematic validation case rather than a claim about a measured reaction.

## 定宽底物拓展 · Print plate

[![34 products with yields and ee](output/organic-plate/page-1.png)](output/organic-plate/figure.pptx)

[布局 / Layout](organic-plate.json) · [结构与数值 / Structures and values](organic-pressure.json) · [Tian et al., Fig. 3 and SI](organic-pressure-study/README.md)

画幅 183 × 244 mm，4 列，两组独立对齐。模板参考 [Nature Portfolio 化学结构指南](https://www.nature.com/documents/nr-chemical-structures-guide.pdf)，把 10.8 pt 键长略调至 10.6 pt，保留 6 pt 原子标签。单栏稿需重排，不能把整页直接缩小一半。蓝色标在各自公共骨架以外。3n 按主图保留 90% ee。

The gallery builder resolves series 3 and 5 from the existing data and writes a complete CLI input under `prepared-organic-plate/plate.json`. `organic-plate.json` alone is the layout recipe. The one-page result uses a small bond-length override. The unmodified Nature preset may require a second page.

## 路线、骨架与符号 · Routes, structures and symbols

| 图稿 · Editable file | 预览与依据 · Preview and scope |
| --- | --- |
| [咖啡因合成 / Caffeine](output/organic-route/figure.pptx) | [七步折行 / Seven steps](output/organic-route/page-1.png) · [US 2,715,625 and 2,523,496](../../scientific-ppt-illustration/references/literature-route.md). The route joins two sources and implies no overall yield. |
| [多环与大环 / Complex structures](output/organic-complex/figure.pptx) | [Tutin, 18-crown-6 and cages](output/organic-complex/page-1.png) · [Protecting groups, salts, diradical](output/organic-complex/page-2.png) · [Layout](../../scientific-ppt-illustration/references/chemical-layout.md) |
| [原生示意 / Editable PPT symbols](output/organic-bio/figure.pptx) | [D-glucose](output/organic-bio/page-1.png) · [Glycan](output/organic-bio/page-2.png) · [Insulin](output/organic-bio/page-3.png) · [Coordination](output/organic-bio/page-4.png) · [UniProt P01308, CC BY 4.0, numbering and SNFG sources](../../scientific-ppt-illustration/references/organic-biomolecules.md) |
| [三篇论文选段 / Synthesis excerpts](output/organic-pressure/figure.pptx) | [Structures, original papers and SI](organic-pressure-study/README.md). Includes selected steps towards tutin, cephanolide A and arbornamine. |
| [机理与投影 / Mechanisms and projections](output/organic-mechanism/figure.pptx) | [Seven-page guide](organic-mechanism-study/README.md). The revised acyl substitution includes chloride as a single-atom CDX. |

## 如何核对 · Reading the evidence

- Clayden 等《有机化学》第 2 版第 5 章正文 118–121 页把负电荷、孤对和已有键区分为三类箭尾来源。第 119 页的溴离子与硼氢化物示例说明为什么要检查具体供电子部位。第 15 章的取代与第 20 章的质子转移用于检查哪一根 σ 键断裂。程序只解析声明的电子移动。参考图不进入软件包。
- The three [literature series and SI](organic-pressure-study/README.md) anchor the scaffold and selectivity checks. Additional visual references for crowded rings, multiple branches and groups of substituents included [palau’amine](https://doi.org/10.1038/ncomms9731), [taxanes](https://doi.org/10.1038/s41586-024-07675-8), [route layout](https://doi.org/10.1038/s41467-024-49748-2) and [series layout](https://doi.org/10.1038/s41467-024-49629-8). These were visual references only.
- 五个新增 PubChem 检查样本为孕酮、核黄素、樟脑、生物素和缬氨霉素，红霉素为历史复测。六个 InChIKey 均一致，红霉素的糖环取代基仍显拥挤。另以水、氨、硫醇盐和氢氧根检查未使用的供体组合。24 步合成排版压力测试使用几何样本，四行各放 7、6、6、6 个结构，不代表一条实验路线。
- See the [machine-readable measurements](../../scientific-ppt-illustration/assets/validation/organic-depth.json) for host tests, input sizes, CLI timings and limitations. Each command ran locally without model requests. Token counts refer to text encoded with `o200k_base`.

## 本地复现 · Reproduce locally

从仓库根目录运行，指定新的输出路径。只生成 PPTX 可省略 `--roundtrip`。导出预览、另存和检查编辑效果需要相应的桌面软件。

```sh
python -m pip install -r scientific-ppt-illustration/requirements-chemdraw.txt
python docs/gallery/rebuild.py work/chemistry --only organic-electrons organic-plate organic-route organic-complex organic-bio organic-mechanism --roundtrip
```

Windows output was inspected in PowerPoint 16 and edited in ChemDraw 26. The macOS evidence covers an earlier six-molecule probe. No new Mac editing claim is made. The project [license](../../LICENSE) covers original code and artwork. See each source for data terms. Figures are generated from chemical graphs, explicit relationships or symbolic inputs. Book pages, article figures and supplementary PDFs are not redistributed.
