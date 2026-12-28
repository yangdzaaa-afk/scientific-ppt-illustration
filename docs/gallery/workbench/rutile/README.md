# 金红石：只标记一处位点 · Rutile: mark one site

![Reference PNG and native drawing after a one-site color edit](preview.webp)

[原生基线 / Native reconstruction](rutile.pptx) · [蓝色位点 / Edited PPTX](one-site.pptx) · [参考 PNG / Reference](input/Rutile-unit-cell-3D-balls.png) · [作者与许可 / Credits](../SOURCES.md)

**看哪里。** 比较两个 PPTX 的上方偏右的氧位点：一个站点组里的渐变改为蓝色，表示标记，不表示新的元素。选择窗格里有 15 个站点组、14 个连接组和 12 个晶胞边组，合计 85 个原生子对象、零图片。灰色细杆是晶胞边，不是补出的化学键。

**What to inspect.** Only the upper-right oxygen site is annotated blue. Expand its group in the Selection Pane: the layers that give the sphere its shading are still editable. The figure contains 85 native shapes in 41 groups, not a picture on a slide. This is a reconstruction of the **visible projection**, not a recovered 3D crystal structure or a guarantee of pixel-perfect lighting.

**从参考图复演 / Replay from the reference.** 原图拍平了前后关系，工具不能凭单张图确定被挡住的结构。随附的[人工核对计划](plan/approved.json)绑定了这一张 PNG，不是套到其他图片上的模板。The supplied reviewed plan is bound to this source image, not automatically inferred for arbitrary images. [CLI setup](../README.md#replay)

```bash
python "$CLI" --brief --execute --request '按这张金红石球棍参考图原样重建一张可编辑的 PPT，保持原图明暗、球和杆的遮挡，不加标签，不推测隐藏的化学键。' --source input/Rutile-unit-cell-3D-balls.png --source plan/approved.json --output new-render
python "$CLI" --brief --execute --request '局部改色：只把第1页上方偏右的红色位点标为蓝色，其余原生对象、光照和遮挡保持不变，不改变元素身份。' --source rutile.pptx --operations plan/one-site.json --output new-blue.pptx
```

源图：Ben Mills，2007，公有领域。新建 PPT 保留了该视角的明暗与遮挡近似，不生成经验证的背面。 / Public-domain reference by Ben Mills, 2007. The native drawing preserves the supplied view; moving a site does not disclose experimentally verified hidden geometry.
