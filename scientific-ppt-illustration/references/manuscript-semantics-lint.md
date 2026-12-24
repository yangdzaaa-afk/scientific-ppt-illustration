# 论文语义索引与格式检查

项目提供两个只读入口。

```powershell
python scripts/manuscript_semantics.py manuscript.docx semantics.json
python scripts/manuscript_lint.py manuscript.docx --spec-name sci_manuscript
```

`manuscript_semantics.py` 会读取段落角色、样式、编号、图片、OMML 公式、表格尺寸、表头、合并单元格和来源指纹。每个角色都保留分类依据，方便人工复核。

`manuscript_lint.py` 会检查 Figure、Table、Scheme 和 Equation 的题注编号、正文引用、重复编号、跳号、单位空格和结构性英文标点。检查结果使用 `scientific-manuscript-lint-v1`，发现问题时保留 `error` 或 `warning` 级别，不修改原稿。

排版规范采用 JSON，并支持 `extends` 继承。项目内置 `sci_manuscript` 和 `thesis_undergrad` 两个规范，也可以传入自己的 JSON 文件。

```json
{
  "schema": "scientific-manuscript-spec-v1",
  "name": "my_journal",
  "extends": "sci_manuscript",
  "roles": {
    "body": {"size_pt": 11},
    "Figure": {"size_pt": 9}
  }
}
```

综合审查清单可以声明 `semantics` 和 `lint`。

```json
{
  "semantics": ["main", "SI"],
  "lint": {"documents": ["main", "SI"], "spec_name": "sci_manuscript"}
}
```

这些检查不会替代 Word、投稿系统或作者对科学内容的最终确认。自动分类使用显式 XML、样式和编号证据，不根据颜色或排版推断科学结论。
