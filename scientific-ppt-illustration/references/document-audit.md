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
