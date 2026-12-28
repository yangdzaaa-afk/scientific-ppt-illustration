# 海缆：放大切口 · Submarine cable: inspect the cutaway

![Native cable cross-section and enlarged tip from the same exported slide](preview.webp)

[原生 PPTX / Editable cross-section](cable.pptx) · [只改一个色标 / One edited stop](one-gradient.pptx) · [原始 SVG / Original](original.svg) · [规整的 SVG / Prepared input](prepared.svg) · [署名与许可 / Credits](../SOURCES.md)

原图有 25 个裁剪对象。原始 SVG **不是直接可转换**的文件：先在外部规整编辑器记录、渐变引用、文字和重叠填边的透明度，再对其中两个曲线路径进行几何相交。规整后的输入保留了另外 23 个裁剪供严格转换器处理。PPT 有 185 个自定义几何、8 个文字框和 5 处渐变。形状组反映图形和画序，不代表已经辨认并按八种物理材料自动分好组。

The original drawing is not a one-click import. Preparation resolves editor metadata, gradient references, text and overlapping paint, and externally intersects two curved clipping paths. The other 23 clips remain in the prepared SVG for the strict importer. The cutaway contains 185 native paths and 8 text boxes; the enlarged thumbnail is a crop of its rendered slide. Thin-fiber anti-aliasing may differ from the source.

**试一个局部编辑 / Try a local edit.** 比较第二个文件中外护层的一个渐变色标；其他五金件不随之变色。The edit changes one stop in the named shape, not an entire physical material. The verified command below uses the supplied baseline. [CLI setup](../README.md#replay)

```bash
python "$CLI" --brief --execute --request '将这份SVG原样复刻为原生可编辑的PPT，只对原图中已有的渐变使用原生渐变近似' --source prepared.svg --output new-cable.pptx
python "$CLI" --brief --execute --request '只把第1页形状“svg_8”的第2个渐变色标的颜色改为 #93C6A5' --source cable.pptx --output new-gradient.pptx
```

如需从[原件](original.svg)核对规整过程，提供仅适用于该文件哈希的[可选脚本](prepare_source.py)：`python prepare_source.py original.svg new-prepared.svg`。It uses Inkscape 1.4 and lxml for this supplied source only; neither is newly required for opening the downloadable PPTX. Do not apply the recipe to an unrelated SVG or flatten all 25 clips.

Original: Oona Räisänen (Mysid), revisions by Omegatron. Public-domain source, modern native reconstruction.
