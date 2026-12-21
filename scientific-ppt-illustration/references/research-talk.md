# 从论文及图稿编排学术汇报

先确定汇报主线、可直接引用的原文、应展示的图和来源。复用[论文核查](manuscript-objects.md)的输入表，根据作者指定的顺序组装页面。综述判断、数据解释、下一步安排和答辩结论由作者提供。

~~~powershell
python scripts/research_talk.py request.json draft --plan-only
python scripts/research_talk.py request.json delivery
~~~

两个命令均需要新的输出目录。`plan.json` 是可交给 `academic_talk.py` 的汇报计划，`sources.json` 记录源文件路径和指纹、引用段落、对象与图页位置及待复核事项。完整构建还生成 `talk.pptx`。仅计划模式不会打开 Origin 图页或验证模板版式。完整构建时才检查相应图稿能否导入，已有 Origin 面板还会核对嵌入数据指纹。

## 来源与绑定

已有 `manuscript_review.py` 的输入文件可直接用作 `bindings`。例如 `inputs.json` 文件如下。

~~~json
{
  "sources": {"scan": "runs/oxygen.csv"},
  "documents": {"main": {"source": "article.docx"}},
  "objects": {
    "cold": {
      "inputs": ["scan"],
      "word": {"document": "main", "bookmark": "oxygen_figure"},
      "origin": {"deck": "figures.pptx", "panel": "1/oxygen_cold"}
    }
  }
}
~~~

以上路径相对于绑定文件。Word 书签需要在正文同一段落内。若选的是题注编号书签，默认只摘取书签中的可见编号，例如 Figure 1。选 `scope: "paragraph"` 则引用所在整段，包括图注。已存在的上标、下标由 Word 直接格式转换为 PowerPoint 原生文字格式。含图片、数学对象或脚注引用的选区需要另行选取文字。引用使用现有域缓存，改稿后先核对编号和科学表述。

## 组会示例

~~~json
{
  "mode": "group",
  "bindings": "inputs.json",
  "citations": {"cold": "Oxygen scan · 0026–0029"},
  "slides": [
    {"section": "question", "title": "如何比较不同温度下的氧气扫描？"},
    {
      "section": "results",
      "title": "氧气扫描条件",
      "bullets": [{"object": "cold", "scope": "paragraph"}],
      "artwork": ["cold"],
      "notes": "核对同一组扫描的运行编号和实验条件。"
    }
  ]
}
~~~

| 用途 | mode | 可选 section |
| --- | --- | --- |
| 文献汇报 | literature | question、method、results、discussion |
| 组会 | group | question、progress、results、next |
| 开题 | proposal | background、question、method、feasibility、next |
| 答辩 | defense | background、question、method、results、conclusion |

- 可以按需选用或重复章节。提供 `title` 时使用作者标题，省略时使用相应章节标题。`bullets` 可混合作者文字和指定的 Word 摘录。显式给出的逐页 `citation` 与对象对应的 `citations` 合并去重，写入页脚和备注。
- 页面中的 `artwork` 按对象 ID 排序。默认使用对象已绑定的 Origin 面板。也可在请求顶层提供 `"artwork":{"cold":{"source":"cold.png","kind":"image","label":"5 °C"}}`，或用 `kind: "native"` 和 `slide` 指向兼容的可编辑示意图页。请求中的路径相对于请求文件。
- 用 `figure_styles.py deck.pptx --masters` 盘点主题和可用空白版式。传入 `template`、零基母版 `master` 和该母版内的零基空白版式 `layout` 和 `font` 可沿用已有汇报母版。已有幻灯片保留在前，实际页码见完整报告。Windows 上可用逐页 `appear` 数组指定逐次出现的顶层对象名。
- 长段落和未注明来源的绑定页会得到提示。发布前核对字体、换行、图面内容、引用和结论，尤其检查文献原文与当前汇报主线是否一致。计划和来源清单包含本机绝对路径，供本地复核。
