# 论文级综合审计

`document_audit.py` 将系列绑定核查、Word 版本比较和 PPT 版本比较合并成一份 JSON 报告。它适合在每轮改稿结束时保留一个交付记录。

```json
{
  "series": "final/series.json",
  "bindings": "bindings.json",
  "previous": "run-3/consistency.json",
  "word": {"before": "run-3/manuscript.docx", "after": "final/manuscript.docx"},
  "ppt": {"before": "run-3/figure.pptx", "after": "final/figure.pptx"}
}
```

```powershell
python scripts/document_audit.py audit-request.json --output audit.json
```

命令中的相对路径以请求 JSON 所在目录为基准。可单独提交 Word 或 PPT 比较请求。系列核查需要 `series` 和 `bindings`，`previous` 指向上轮一致性报告。

| 状态 | 含义 |
| --- | --- |
| `review_required` | 有已检出的变化或待确认事项，详情见 `review` 和 `checks` |
| `identical` | 所有比较文件均逐字节相同，且当前检查无待确认事项 |
| `no_findings` | 当前检查范围内无发现。比较文件的逐字节结果单独记录在 `byte_identical` |

新版以这些状态替换旧版的 `clean`。系列清单中跨轮保留的科学复核事项会带着原编号进入总报告，便于追踪确认记录。

**原生图源有没有变，不能只看图框。** 例如：`scientific_ppt.py --brief --execute --request "合并系列绑定、Word 版本和 PPT 版本的论文级审计" --source audit-request.json`。在已登记的普通 PPT 原生图表里，表格数据源和图中保存的系列缓存是不同证据：`workbook` 表示内嵌 XLSX 成员内容变化；`series_data` 表示系列身份、数据引用或缓存 XML 变化；`definition` 还包括图表的其他配置。仅凭工作簿哈希变化不能断定哪一格改了，或静态图必须更换。详细的文件/部件、页序、稳定 slide/shape ID、需复核的已登记正文/SI 图片及其当前哈希见 `checks.series.detected`、`checks.ppt.native_chart_changes`。旧登记缺该基线而图稿已变、外链/源部件不明时，会说未核实而不是冒充没有变化。本入口只读、不重算和换图；先核对来源，再决定是否另行更新稿件。

### 单独比较两个 Word 版本，不用登记系列

```sh
python scripts/scientific_ppt.py --execute --brief --request '只对比两版 Word 补充材料，第一份是旧稿，第二份是新稿。报告嵌入 Origin 图的变化，不修改文档。' --source old.docx --source new.docx
```

默认附件顺序是旧稿、新稿。也可明确写“第一份是新稿，第二份是旧稿”或“旧稿=old.docx，新稿=new.docx；”。核对报告中的 `source_file`、`revised_file` 和两份 SHA-256；多余附件、相互矛盾或与附件不符的明确角色不会任选。传一个 `{"word":{"before":"old.docx","after":"new.docx"}}` 给原有论文级审计，也会使用同一比较。

对普通嵌入的 Origin 对象，`origin_copy_changes` 将通过 Word 内部关系实际读取的项目 `contents_sha256` 与预览 `preview_sha256` 分开。只对照同一主文档部件中、两版都单独唯一且相互关联的原生 `ObjectID + ShapeID`；不以预览相似、文件名、编号、同名题注、段落/页面位置或附件时间猜对象。只有一版出现的身份只列作该版记录，不能据此认定科学图被添加、删除或换成另一幅。保留身份的相对次序可以核对，但不是分页、几何或排版比较。缺失、链接、歧义、受域/修订管理等情况列入 `unverified_origin_copies`，不是“数据已变”。源文档与修订保持原样；不等同于 Origin 打开验证、数值比较、图像像素等价或跨文档注册绑定。

普通嵌入图片也要检查**图位实际指向的内容**。例如，比较两版主稿或 SI 时，两份 PNG 都留在 Word 包内，但第一图误用了第二张 PNG：此时 `media_part_changes` 可以为空，`picture_binding_changes` 仍会列出保存的绘图 ID、名称、前后媒体部件和各自的 SHA-256。只重排 rId 或重新压缩 DOCX，不等于图位的图片字节有变化。只对照两版都唯一的主文档普通内嵌图片绘图 ID 和名称；同名不等于同一图。未能核实的身份、外链、备选图像或受域管理的图片另列在 `unverified_picture_bindings`，不访问外部文件。此项不是图注与科学对象的自动绑定，也不判断裁剪、可见像素或内容是否科学正确。
