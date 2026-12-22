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
