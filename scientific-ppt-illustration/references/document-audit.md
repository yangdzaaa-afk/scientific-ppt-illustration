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

`status` 为 `clean` 时，已声明的系列一致性和版本比较没有发现变化。出现修改时，`review` 会列出来源和具体比较层级，详细内容保存在 `checks.series`、`checks.word` 和 `checks.ppt`。报告只辅助定位，不替作者判断科学结论。
