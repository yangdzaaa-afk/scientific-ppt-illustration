# 穿带：跨遮挡换材质 · One material across two depths

![Blue and warm-brown versions of the same ribbon through two guides](preview.webp)

[改前 / Before PPTX](ribbon.pptx) · [改后 / After PPTX](warm.pptx) · [原创 SVG / Source design](design.svg) · [显式材质归属 / Author’s bindings](author-bindings.json) · [许可 / License](../SOURCES.md)

左侧导向件在带前，右侧导向件在带后。蓝灰带和定位片原有相同颜色，但定位片不是带的一部分。作者在源图上标出两个带段共六个部件；改变两段的材质不会破坏遮挡顺序，也不会把定位片一起改掉。

The left guide sits **in front of** the ribbon; the right guide sits **behind** it. Open the Selection Pane to inspect the five groups and 24 native shapes. In the warm version, inspect both spans and the separate registration chip at the foot of the slide. The chip stays blue. The material binding is author-specified, not guessed from matching colors. This is a native 2D drawing, not a mechanical or CAD model.

**给下列基线换色 / Recolor the supplied baseline.** 文件中的两个 Ribbon 组分属不同遮挡层，不是 PowerPoint 的单个动态材料控件。[精确操作表](operations.json)只匹配已有材质标签；其他稿件要重新确认对象。 / The edit selects the tagged faces, sides and edges on this deck only. [CLI setup](../README.md#replay)

```bash
python "$CLI" --brief --execute --request '只把第1页作者标记的同一条聚合物带换成暖棕色，保持前后遮挡、边线、各自明暗和渐变，独立的定位色块不动。' --source ribbon.pptx --operations operations.json --output new-warm.pptx
```

Source and palette: original synthetic design, CC0. No third-party material data.
