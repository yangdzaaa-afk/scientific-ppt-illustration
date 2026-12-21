# 从论文图中继承成稿字号

## 统一出版风格

新建论文组图可以直接在 JSON 顶层指定：

```json
{
  "publication_style": "nature",
  "publication_column": "double",
  "figures": [{"panels": [{"id": "a", "source": "data.csv"}]}]
}
```

内置风格位于 `assets/publication-styles.json`，包含 `nature`、`jacs`、`angew` 和 `compact`。它们提供图页宽度、Origin 字体/字号/线宽以及面板间距的初始值。用户的 `request`、`journal`、`profile` 和学习到的来源参数具有更高优先级，因此可以在同一风格下局部调整单栏宽度、面板间距或轴线。

这些名称表示项目内的可复用起始配置，不代表期刊官方排版规则。提交前仍应按目标期刊指南和最终印刷尺寸复核。

在绘图请求中指定 `"learn_from":"paper.pdf","learn_pages":[3,6]`。页码从 1 开始，优先选择与目标版面相近的图页。独立查看线索仍可用 `python scripts/paper_pdf_style.py paper.pdf report.json --pages 3,6`。独立报告包含文字片段，自动绘图路径只保留摘要。

- 识别局部图框与图像边界，按对齐的数字刻度定位坐标轴，再寻找相邻轴标题。过滤大幅背景、页框、图注、段落及较小的上下标。字体按图中文字的权重汇总，刻度与轴标题分别按字符数取加权中位数。
- 假设检测到 7.5 pt 刻度、9.5 pt 标题，自动继承的目标为顶层 `"publication_pt":{"tick_pt":7.5,"title_pt":9.5}`。这两个值表示论文页面上的物理字号。绘图请求的 profile 只继承图内字体。原有 profile 中的源字号保留，显式指定的成稿字号按字段优先。
- 没有识别到可靠的轴文字时保留项目默认设置。纯照片、转曲文字、非数字刻度、复杂多栏图和旋转刻度可能无法推断。不同面板混排时，检查 report.json 中的 figure_role_counts 和 figure_text_role_sizes，再选择更有代表性的学术图页。
