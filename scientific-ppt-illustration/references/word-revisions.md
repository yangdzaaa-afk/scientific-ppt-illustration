# Word 科研表格、独立公式和审稿意见

在已有 DOCX 的副本上使用[论文对象编辑](manuscript-objects.md)。先检查期刊样稿或模板生成的 DOCX，核对表头、段落样式及批注。

~~~powershell
python scripts/manuscript_objects.py styles article.docx
python scripts/manuscript_objects.py inspect article.docx
python scripts/manuscript_objects.py apply article.docx edits.json revised.docx
python scripts/manuscript_objects.py compare article.docx revised.docx
python scripts/manuscript_objects.py responses article.docx revised.docx replies.json
~~~

## 示例修订

~~~json
{
  "tables": [{
    "index": 1,
    "headers": ["Run", "Conditions", ""],
    "header_rows": 2,
    "merges": [[1,1,2,1],[1,2,1,3]],
    "numeric_columns": [2,3],
    "keep_rows": true
  }],
  "equations": [{
    "anchor": "[[current]]", "id": "current", "display": "center",
    "expression": {"aligned": [
      ["j = ", {"frac": ["I","A"]}],
      ["Q = ", {"nary": ["∫","0","t","I(t') dt'"]}]
    ]}
  }],
  "objects": [{
    "anchor": "[[title]]", "kind": "Equation", "id": "current_number",
    "caption": "Current density and charge", "paragraph_style": "Caption"
  }]
}
~~~

- `headers` 是修改前第一行各原始单元格的内容。每个合并矩形填入起始行、起始列、结束行、结束列，均从 1 开始。例中 Run 纵向跨两行，Conditions 横向跨两列，第二行后两格可分别填写温度与时长。
- 合并要求目标行的网格完整且尚未合并。矩形不能重叠或横跨表头与数据区。应保留的内容放在左上格，其余格留空，避免覆盖实验数据、域、批注和已有修订。再次修改已合并表格时，先检查最新表头，再省略 `merges`。
- 三线表自动重复指定的表头行。`keep_rows` 设为 true 时设置 Word 的行内不分页选项，false 时允许拆行，省略时保留原值。实际跨页效果用 Word 或导出 PDF 检查，特别留意过高的单行和纵向合并区。
- `display` 可选 left、center、right，生成独立 OMML 数学段落。长公式用 `aligned` 在推导关系处明确分行。后续可按 `bookmark` 替换表达式，保持独立显示。
- `styles` 列出声明的段落样式、继承来源、直接指定的字体字号及正文中的显式使用次数。主题和继承后的实际效果以 Word 为准。要复用指定的期刊样式，可从该模板开始写稿，在题注、公式或引用锚点上填写目标文档已有的 `paragraph_style` ID。指定样式或独立公式时，锚点应单独占据一个普通可编辑段落。

## 审稿意见与修改位置

`inspect` 给出批注 ID、原意见、所选可见文字及锚点段落。将作者确认的回复和修订稿书签写入 `replies.json`。

~~~json
[{"comment":"0","bookmark":"current","reply":"We added the integral definition of the accumulated charge."}]
~~~

`responses` 对照原稿批注和修订稿书签，返回原意见、原选区、修订后段落序号、书签可见文字和回复。公式文字仅供定位，以 DOCX 的原生公式为准。缺失或歧义项和未关联批注会单独列出。工具只整理映射，回复内容及是否解决问题由作者决定。

`compare` 按段落和带书签的题注报告差异，并逐个比较 `word/media/` 路径和文件指纹。重新打包或重命名图片也可能产生记录。替换图号、条件或数值后，结合实验台账复核变化。

## 页脚里有 PAGE，不等于已经单独显示页码

本地规范指定 `layout.sections[].page_number: true` 时，核实的是目标页脚里**独立保存的 Word PAGE 域**，不按缓存里的数字或指令字符串搜索。比如 `{ IF { PAGE } > 0 "Chapter" "Appendix" }` 用页码选择标签；内层 PAGE 只是计算用的参数。若没有独立 PAGE，可添加一个新的原生页码域，原 IF、指令、缓存和协作文字不动。独立的简单域、指令拆在多个 run 的完整复杂域和已有的字段开关均不需重建；PAGEREF、NUMPAGES、SECTIONPAGES 不是 PAGE。若 PAGE 只在另一域的**结果缓存**、待决修订、兼容分支或独立文本框里，不能凭此确定是否还需另加；若域起止或分隔符不配对，也不交付候选。可先在 Word 查看域代码、核对原有页脚后再决定，不要为消除提示直接接受修订。本检查不刷新、解锁或认证已有缓存的页码数值或所有显示设置。[Microsoft：复杂域的嵌套、指令和结果分隔符](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.fieldchar)
