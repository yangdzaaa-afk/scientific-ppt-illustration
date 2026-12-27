# 已审阅参考图：用确定的原生对象连续另存三个版本

一个参考图不能自动变成完整的科学图。先独立看图、核对对象和样式，得到源指纹绑定的 **Native Scene IR v1** 计划；此入口不生成或审阅该计划。只有画布和最多 128 个扁平的 rect / ellipse / text 原语、无外部依赖、visual_review 为 false 时，才可走下面的批处理。第三版可以从第一版或第二版分支。

**可执行的操作。** 每一步只改一个已命名的原生对象的一项属性：普通单色实心填充（无颜色变换）或单段单 run 的普通文字；不改字号、对象位置或尺寸。需要明确的原值和新值、Scene IR 稳定 id 和 PPT 对象名。不是用标签文字猜对象。两个编辑步骤都必不可少；不支持的缩短、渐变、图片、组合、公式、混排、未消歧的父版本或含额外要求的原话，不要改写成这个命令冒充完成。

例如，作者已核实两个对象 gate、legend。英文原话模板（空格、标点和值均属绑定，UTF-8 请求不含行末换行）：

```text
Reconstruct an editable PPT from the reference. Keep the original; for a second version, change the fill of "gate" from #CE8042 to #26765F. Then, starting with the second version, rename the label "legend" from "Standby" to "Active". Return all three files.
```

对应中文：

```text
请按参考图重建可编辑 PPT，保留原稿；第二版把“gate”的填充从 #CE8042 改为 #26765F。然后从第二版继续，把“legend”的文字从“Standby”改为“Active”。请分别交付三份文件。
```

提交明确选择的源图片、已审阅计划和单独的绑定文件。以下是结构示例，三个 64 位 SHA-256 均须自行从实际文件字节或 UTF-8 原话计算；不能照抄占位符。

```json
{
  "schema": "reviewed-native-versions-v1",
  "image_sha256": "<reference.png 原始字节 SHA-256>",
  "reviewed_plan_sha256": "<reviewed.json 原始字节 SHA-256>",
  "request_sha256": "<完整原话 UTF-8 字节 SHA-256>",
  "deliver": "all_three",
  "steps": [
    {"version":"version_2","from":"version_1","semantic_id":"gate","name":"gate","field":"fill_rgb","before":"CE8042","after":"26765F"},
    {"version":"version_3","from":"version_2","semantic_id":"legend","name":"legend","field":"text","before":"Standby","after":"Active"}
  ]
}
```

```sh
python scripts/scientific_ppt.py --brief --request "$REQUEST" --source reference.png --source reviewed.json --version-bindings bindings.json
python scripts/scientific_ppt.py --brief --execute --request "$REQUEST" --source reference.png --source reviewed.json --version-bindings bindings.json --output new-directory
```

只交付最终版：原话末句改为 `Return only the final deck.` 或 `只给我最终版。` 并设置 `deliver: final_only`。从原稿另做第三版：原话改为 `starting with the original version` 或 `从第一版继续` 并设置第二步的 `from: version_1`；重新计算原话指纹。两步支持任一所列字段，以完全一致的句式表述。只给参数而没有与之匹配的原话，不会执行。

只读计划不会写文件，也不声称验证了尚不存在的 PPTX。执行阶段在私有临时目录生成原稿，按父文件真实指纹逐步调用现有原生编辑器，重开并检查 XML 除指定值外未改、其他包成员逐字节未变。全部通过后才一次发布到全新目录，只有请求的 3 份或 1 份 PPTX，没有未请求的中间稿。错误返回 needs_input、不发布半成品。收据列出成品和每步父/子指纹。仍需人工确认科学内容与实际 PowerPoint 外观。
