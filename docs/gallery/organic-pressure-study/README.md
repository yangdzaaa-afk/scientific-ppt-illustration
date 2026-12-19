# 天然产物、底物拓展与合成路线 · Organic synthesis

[Gallery](../index.en.md) · [可编辑图稿 / PPTX](../output/organic-pressure/figure.pptx) · [结构与布局 / JSON](../organic-pressure.json) · [绘图参数](../../../scientific-ppt-illustration/references/organic-synthesis.md)

本组取三篇论文的特定结构、产率和步骤作为输入。每个分子独立生成二维坐标、楔键、CDX 和矢量预览。五页共 53 个嵌入对象，包含跨行重复出现的中间体。条件、箭头、编号和脚注保留为 PowerPoint 对象。点击页码查看原尺寸。

Five pages contain 53 independently editable molecular objects, including repeated intermediates. Each structure is laid out from its chemical graph. The papers supply reported facts and stereochemical references. The route panels show selected sequences and omit experimental details.

| Page | Input and interpretation |
| --- | --- |
| [1 · Polycycles](../output/organic-pressure/page-1.png) | PubChem [paclitaxel](https://pubchem.ncbi.nlm.nih.gov/compound/36314), [vinblastine](https://pubchem.ncbi.nlm.nih.gov/compound/13342), [palau’amine](https://pubchem.ncbi.nlm.nih.gov/compound/71308253) and [tutin](https://pubchem.ncbi.nlm.nih.gov/compound/75729). Compare small rings, bridged systems and adjacent stereocentres. |
| [2 · 3a–n](../output/organic-pressure/page-2.png) and [3 · 5a–t](../output/organic-pressure/page-3.png) | 34 entries from Tian et al., Fig. 3, condition A. A common core is fitted within each series. Percentages give isolated yield then ee. Superscripts on 3c, 3m and 3n denote exceptions. |
| [4 · Tutin and cephanolide A](../output/organic-pressure/page-4.png) | 19 → 20 → (+)-tutin and 10a → 24 → S1 → 25. The latter stops at an intermediate. The two panels have independent bond scales. |
| [5 · Arbornamine](../output/organic-pressure/page-5.png) | 7b → 80 → 81 → 82 → 83 → 84 → 85. Both rows show 82. The letter keys refer to Fig. 7c. Ph and tBu shorten the preview only. |

## 来源与取舍 · Source notes

- **Tian et al., Nature Communications (2024)**. [Article](https://doi.org/10.1038/s41467-024-50509-4) · [SI](https://pmc-oa-opendata.s3.amazonaws.com/PMC11289135.1/41467_2024_50509_MOESM1_ESM.pdf). Structures were transcribed from the compound assignments on S9–21. Fig. 3 supplies the displayed yield and ee. This series excludes the additional scale-up result for 3a and ent-5a. The plot retains **90% ee for 3n** from Fig. 3 even though the S14 peak areas 94.7 and 5.3 give 89.4 percentage points by subtraction. For Fig. 7c see S22, S86–90 and S96–97. The stereochemistry at the alcohol in 85 follows [PubChem 132557640](https://pubchem.ncbi.nlm.nih.gov/compound/132557640).
- **Li et al., Nature Communications (2025)**. [Article](https://doi.org/10.1038/s41467-025-59816-w) · [SI](https://static-content.springer.com/esm/art%3A10.1038%2Fs41467-025-59816-w/MediaObjects/41467_2025_59816_MOESM1_ESM.pdf). Fig. 5a and S-12–14 give acetal hydrolysis (91%), Swern oxidation (89%) and Pinnick oxidation (90%). The centrosymmetric I2/a structure for 24, CCDC 2353280, supports relative stereochemistry. It cannot establish the absolute configuration.
- **Total synthesis of 25 picrotoxanes by virtual library selection, Nature (2025)**. [Article](https://doi.org/10.1038/s41586-024-08538-y) · [SI](https://static-content.springer.com/esm/art%3A10.1038%2Fs41586-024-08538-y/MediaObjects/41586_2024_8538_MOESM1_ESM.pdf). See SI PDF pp. 62, 64, 66, 187–189 and 192–194. The structure of des-Bz-19 in CCDC 2250952 anchors the scaffold assignments for 19 and 20. Tutin was cross-checked against CCDC 2304983 and PubChem 75729. The final **100%** yield applies only to entry 2 on the 10.0 mg scale.

第 2–3 页蓝色部分表示组内的公共骨架。3n 展示主图的 90% ee，保留其与 SI 峰面积差值的区别。第 4 页上方的末步收率只适用于所列实验规模，下方的 25 仍是中间体。第 5 页沿用原文步骤代号，跨行重复的 82 只代表一次中间体。纸面尺寸需按最终栏宽确定，密集桥环还需核查投影交叉。

## 复现 · Reproduce

From the repository root, choose unused output paths. Omit `--roundtrip` for generation without desktop PowerPoint. The optional second command after the rebuild exercises five further compounds, including a macrolide and a cage structure.

```sh
python -m pip install -r scientific-ppt-illustration/requirements-chemdraw.txt
python docs/gallery/rebuild.py ../work/public-gallery --only organic-pressure --roundtrip
python scientific-ppt-illustration/scripts/origin_figures.py organic docs/gallery/organic-pressure-study/independent.json ../work/independent.pptx
```

[Additional input](independent.json) uses PubChem CIDs [6466](https://pubchem.ncbi.nlm.nih.gov/compound/6466), [12560](https://pubchem.ncbi.nlm.nih.gov/compound/12560), [11973122](https://pubchem.ncbi.nlm.nih.gov/compound/11973122), [5904](https://pubchem.ncbi.nlm.nih.gov/compound/5904) and [47936](https://pubchem.ncbi.nlm.nih.gov/compound/47936). Erythromycin exposed a straight, nearly invisible methylene. The rerun after improving the layout is a regression case. For a fresh blind evaluation, use different compounds. [Recorded host checks](../../../scientific-ppt-illustration/assets/validation/organic-chemistry.json) cover the final saved structures.

## Attribution

The project [license](../../../LICENSE) applies to original project work. Article 1 carries [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), article 2 [CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/). Consult each publisher for rights to the articles, figures and supplements and [PubChem](https://pubchem.ncbi.nlm.nih.gov/docs/usage-policies) for source-specific terms. This repository distributes fresh program output and independently encoded chemical facts. It contains no copies of the original journal figures or supplements.
