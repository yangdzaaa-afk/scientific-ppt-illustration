# 已审阅参考图：用确定的原生对象另存两个或三个版本

一个参考图不能自动变成完整的科学图。先独立看图、核对对象和样式，得到源指纹绑定的 **Native Scene IR v1** 计划；此入口不生成或审阅该计划。只有画布和最多 128 个扁平的 rect / ellipse / text 原语、无外部依赖、visual_review 为 false 时，才可走下面的批处理。第三版可以从第一版或第二版分支。

**可执行的操作。** 每一步只改一个已命名的原生对象的一项属性：普通单色实心填充（无颜色变换）或单段单 run 的普通文字；不改字号、对象位置或尺寸。需要明确的原值和新值、Scene IR 稳定 id 和 PPT 对象名。不是用标签文字猜对象。三版任务的两个编辑步骤都必不可少；不支持的缩短、渐变、图片、组合、公式、混排、未消歧的父版本或含额外要求的原话，不要改写成这个命令冒充完成。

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

## 一次局部修改：原稿与第二版

同一个 `--version-bindings` 入口现在可在 `steps` 中只给一项：`version_2` 的 `from` 必须为 `version_1`。若交付两份，设 `deliver: original_and_second`；只要最终版则设 `deliver: final_only`。三个指纹、稳定对象标识、旧值、新值和操作字段与上例相同；不要添加空的第三步。未给这个可选绑定时，入口仍只列待办，不写不完整文件。

不必套用上文的三版整句模板或改写作者原话。支持已明确要求复刻参考图并另做第二版的中英文请求：例如「请按这张参考图重建可编辑 PPT。然后做第二版，只把“指示块”的填充色改为 #865C9E。」；两份交付也可明确写作「请分别交付两份文件。」；只交付修改稿可写「只需交付最终版 PPT。」。英文例：`Please rebuild this figure as an editable PowerPoint. Next, create a second copy by changing only the fill of "beam" to #349978. Return both files.`第二步必须能完整匹配一个对象与一个标量；也支持原话明确把命名标签显示的旧文字换为新文字。旧值即使未在原话中写出，仍须在已审阅的绑定中给出，并在实际保存的父稿中完全一致。

当前只支持前述扁平原生图元的实心 RGB 填充和单段单 run 文字；不把名字近似、改动多处、颜色描述不明确、不同来源、未绑定的新交付要求或未知语句当成已执行。只读计划不创建文件；执行核验父稿、标量、其他 XML/包成员、重开结果后才一次发布。两份模式仅写 version_1.pptx 和 version_2.pptx；最终版模式仅写 version_2.pptx（不泄露临时原稿）。原三版绑定、交付范围和校验仍保持不变。
