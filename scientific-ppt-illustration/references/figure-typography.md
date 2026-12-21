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

`assets/publication-styles.json` 中的单栏和双栏宽度包括两侧页边距。例如 `nature` 双栏的成稿宽为 183 mm。用 `request.page` 明确指定整页宽高。原有 `width` 字段仍表示可用内容宽度。

组图的统一字体、面板编号和间距可由全局设置提供，单幅 Figure 可在同级别覆盖。显式 `request`、`journal`、`profile`、`project` 和 `layout_defaults` 优先于内置预设，已学习的参考样式也优先。内置刻度、轴标题、轴线和数据线宽按新建 Origin 数据图的成稿物理尺寸计算。显式 Origin 源字号与成稿字号若指定同一项，使用源字号。已有嵌入图、原生供图与图片的图内样式由各自来源控制。

这些名称表示项目内的可复用起始配置，不代表期刊官方排版规则。提交前仍应按目标期刊指南和最终印刷尺寸复核。

在绘图请求中指定 `"learn_from":"paper.pdf","learn_pages":[3,6]`。页码从 1 开始，优先选择与目标版面相近的图页。独立查看线索仍可用 `python scripts/paper_pdf_style.py paper.pdf report.json --pages 3,6`。独立报告包含文字片段，自动绘图路径只保留摘要。

- 识别局部图框与图像边界，按对齐的数字刻度定位坐标轴，再寻找相邻轴标题。过滤大幅背景、页框、图注、段落及较小的上下标。字体按图中文字的权重汇总，刻度与轴标题分别按字符数取加权中位数。
- 假设检测到 7.5 pt 刻度、9.5 pt 标题，自动继承的目标为顶层 `"publication_pt":{"tick_pt":7.5,"title_pt":9.5}`。这两个值表示论文页面上的物理字号。绘图请求的 profile 只继承图内字体。原有 profile 中的源字号保留，显式指定的成稿字号按字段优先。
- 没有识别到可靠的轴文字时保留项目默认设置。纯照片、转曲文字、非数字刻度、复杂多栏图和旋转刻度可能无法推断。不同面板混排时，检查 report.json 中的 figure_role_counts 和 figure_text_role_sizes，再选择更有代表性的学术图页。
