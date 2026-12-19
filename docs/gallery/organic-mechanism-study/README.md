# 机理、配位与构象 · Mechanisms and projections

[Gallery](../index.en.md) · [可编辑图稿 / PPTX](../output/organic-mechanism/figure.pptx) · [输入 / JSON](../organic-mechanism.json) · [配置指南](../../../scientific-ppt-illustration/references/organic-synthesis.md)

这七页由仓库中的结构、电子流和几何声明生成。前四页含 15 个 ChemDraw 对象，后三页由 PowerPoint 路径和文字组成。所有机理均为说明绘图约定的示例，无实验收率或能垒。论文的真实结构和步骤另见[合成路线案例](../organic-pressure-study/README.md)。

| Page | What to inspect |
| --- | --- |
| [1 · Acyl substitution](../output/organic-mechanism/page-1.png) | Methoxide adds to benzoyl chloride. The tetrahedral intermediate collapses to methyl benzoate and chloride. Each curved arrow moves two electrons. Chloride has its own single-atom CDX. The methoxide arrow starts at a circled minus. |
| [2 · Acetyl transfer](../output/organic-mechanism/page-2.png) | DMAP, acetylpyridinium and two tetrahedral species form one illustrative cycle. Temporary stereocentres are left unspecified. The large arrows indicate transformations. |
| [3 · Homolysis](../output/organic-mechanism/page-3.png) | Two half-headed arrows leave the peroxide bond. Each tert-butoxy radical has one unpaired electron. |
| [4 · Coordination](../output/organic-mechanism/page-4.png) | Formal N and chloride donation into metal centres. This tests charge labels and arrowheads. The projection makes no cis/trans, solution speciation or coordination-geometry assignment. |
| [5 · Chair and boat](../output/organic-mechanism/page-5.png) | The two chairs illustrate separate substituent choices at C1. A ring flip would preserve up/down. The boat shows the flagpole pair. |
| [6 · Newman](../output/organic-mechanism/page-6.png) | View along the central bond of butane with declared methyl dihedrals of 60° and 180°. |
| [7 · Interactions](../output/organic-mechanism/page-7.png) | Hydrogen bond and partial bond with charge labels. These distances are schematic. |

## 复现 · Reproduce

Use the repository root and a new output directory. With Windows desktop PowerPoint add `--roundtrip` to export PNG pages and a separate saved copy.

```sh
python -m pip install -r scientific-ppt-illustration/requirements-chemdraw.txt
python docs/gallery/rebuild.py ../work/public-gallery --only organic-mechanism
```

`arrows` use `[id, atom]` or `[id, atom, neighbour]` with indices in the original SMILES order, starting at zero. Set `electrons` to 1 for a fishhook or 2 for an electron pair. Moving an embedded molecule later does not automatically move the independent PowerPoint arrows. After translating an unchanged structure, run [relink](../../../scientific-ppt-illustration/references/organic-electrons.md) and review the endpoints. Use `_{...}` and `^{...}` in annotations for native subscript and superscript runs.

编辑时用 ChemDraw 打开单个分子。电子箭头按输入的原子或键定位，生成后为可修改的 PowerPoint 曲线。人工移动分子后要检查相邻箭头。第 5–7 页可直接解组，不能作为测量或计算构象使用。

[Windows 实机记录 / Host checks](../../../scientific-ppt-illustration/assets/validation/organic-depth.json) · [项目原创示例许可 / License](../../../LICENSE)
