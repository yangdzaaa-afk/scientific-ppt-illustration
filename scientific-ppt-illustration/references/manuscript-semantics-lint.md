# 论文语义索引与格式检查

统一入口按用户意图分别执行提取、联查与原生排版。只读任务不传输出文件。示例中的规范由助手按已确认的要求准备。

```powershell
python scripts/scientific_ppt.py --brief --execute --request "识别全文结构并提取摘要关键词" --source main.docx
python scripts/scientific_ppt.py --brief --execute --request "仅检查 Word 正文与 SI 图号和格式" --source main.docx --source si.docx --source rules.json
python scripts/scientific_ppt.py --brief --execute --request "保护 Zotero 引用并修改全文字体" --source main.docx --source rules.json --output revised.docx
```

语义结果的 `front_matter` 保留标题、作者、摘要和关键词原文。作者行、数字标题及参考文献依赖样式和文字线索，先复核分类。格式检查结合文档默认值、段落及字符样式继承和直接格式。主题字体、表格条件样式与字体回退仍需 Word 复核。联查可省略规范或第二份 DOCX，第二份结果在 `companion` 中。两份稿件共享引用和题注匹配，分开检查各自的重复与跳号。只查一份时不会猜测另一份的内容。

排版始终使用新的 DOCX。按角色指定 `font_candidates`（应用首选字体）、`size_pt`、`bold`、`italic`、`alignment`（left、right、center、both）、`line_spacing`（倍数）、`before_pt`、`after_pt` 和首行或悬挂缩进 `first_line_indent_pt`、`hanging_indent_pt`。仅配置希望调整的角色及属性，继承预设时先核对合并后的全部规则。匹配的角色包括 body、title、author、abstract、keywords、heading1 至 heading9、Figure、Table、references_heading、reference_item 等。期刊名本身不提供规则。

执行器按原样式派生段落样式，清理所选属性的直接覆盖并写入 Word 格式修订。跳过表内段落、域及跨段域结果、含公式、图片、上下标、字符样式和已有修订等段落。检查 `applied` 和 `protected`，不可将跳过项计为完成。提交前模拟撤销并比对文档 XML、原样式和其他包部件。Word 中用“审阅”按本轮作者 Scientific PPT Illustration 逐条接受或拒绝，保留其他修订。拒绝后新增的样式定义可能仍在样式列表。需要逐字节回退时使用保留的源稿。

组合任务中，统一入口只执行首项。正文和 SI 分别排版后重做联查，图表配色及换图按明确对象绑定独立执行并复核，不能用排版结果证明图稿已同步。

也可直接调用只读脚本。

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
