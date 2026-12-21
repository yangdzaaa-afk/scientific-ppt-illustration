# 保护人工修改的局部编辑

用户给回手动调整过的 PPTX 时，以这份最新文件为来源。先盘点实际页序、对象ID、名称、父组、文本和属性，再定位唯一目标及必要连接。不要从旧源码重新生成整页覆盖用户微调；不确定对象身份时先报告歧义。任意读取和修改始终写新副本。

`scripts/edit_native.py` 提供 `read_inventory(pptx)` 和 `patch_pptx(source, destination, operations, expected_sha256=None)`。清单同时报告对象的显式填充类型、颜色类型、RGB 或主题值、原有颜色变换以及是否允许保守改色，不把主题或继承样式解析成猜测的 RGB。操作明确给出 `slide` 和唯一 `shape_id`、`name` 或自有 `semantic_id`，可修改有限的 `fill_rgb`、`opacity`、顶层 `move_mm` 和单 run 的 `text`。例如把电极下移 2 mm，使用 `[0,2]` 的局部位移，只核对这一对象及相关关系。复杂 runs/组内坐标的危险操作会拒绝，不能通过把公式压平来强行编辑。

`fill_rgb` 和 `opacity` 仅支持已经具有显式 `solidFill/srgbClr` 的原生形状。改 RGB 只改颜色的 `val`，原有 alpha、tint、shade、亮度与其他变换保持原样；显式调整 `opacity` 时只替换 alpha/alphaMod/alphaOff 合成，保留非透明度颜色变换。渐变、主题色、继承填充、图片填充和无填充均拒绝，不会为了执行普通改色把它们转换为纯色。需要改变这些填充的表达方式时，先独立分析并设计专门的修改方法。

用 `inventory --slide 1 --metadata '{"kind":"sphere_material_layer"}'` 列出本页球面材质层和渐变色标。现有球棍图可以用 `within` 指定原子组，再按 `metadata` 匹配层的 `role`。`gradient_stops` 的一基索引和 RGB 只改变选中色标，原有位置、透明度和光照层保留。

~~~json
[
  {"slide":1,"within":"Molecule / atom 12","metadata":{"role":"diffuse"},"gradient_stops":[{"index":2,"rgb":"4278A0"}]},
  {"slide":1,"semantic_id":"electron-flow","line_pt":1.2,"line_rgb":"286C75"}
]
~~~

`line_pt` 修改已有原生轴线、箭头或连接线的显式描边，`line_rgb` 适用于显式 RGB 实色描边。原有箭头端点、路径和连接关系保留。多个对象匹配同一条件时，补充对象 ID 或父组名称。

工具用 ZIP/XML 定点修改目标 slide part，不用 python-pptx 重存整个包。整批操作在内存中逐项校验和修改，全部完成、候选审计及来源哈希复查通过后才原子发布新副本；目标文件已存在或哈希变化则拒绝。报告列出变更对象和part。未修改包成员保持原始内容字节，目标页的非目标对象属性和语义保持原状。目标 slide XML 会重新序列化，PPTX ZIP 排列或压缩流字节可以变化，不能据此宣称整个二进制完全相同。

`set_semantic_metadata()` 把自有标识存到专用扩展中，保留现有替代文字。语义ID辅助选择和映射，不会自动赋予科学正确性、对象锁定或CAD参数联动。已有自定义属性、动画、媒体、关系和说明均属于原件，未经当前操作授权不得丢弃。

定点编辑支持有限属性的保守继续修改，不是任意编辑后无损恢复生成参数的双向系统。更新后核对报告中的变更范围、重跑审计并在 PowerPoint 导出检查。多 run 化学式、高级主题色、动画或复杂嵌套目标需要专门处理；跨文件移植必须迁移资源、主题依赖和关系ID，不能简单复制 shape XML。

同一局部编辑操作也可使用 `rename` 改形状名称，或用 `z_order` 在同一层的兄弟对象之间移动，取值 `back`、`backward`、`forward` 和 `front`。组内层次按原分组处理，形状 ID 可继续用于后续编辑。
