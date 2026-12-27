# 论文对象、核查与汇报

复杂表头、长公式、模板与审稿回复见[Word 修订](word-revisions.md)。样品名、引用域与数值复算见[论文一致性检查](scientific-review.md)。最终文件见[PDF 质量与图像恢复](pdf-review.md)。

## Word 题注、交叉引用和公式

```powershell
python scripts/manuscript_objects.py inspect manuscript.docx
python scripts/manuscript_objects.py apply manuscript.docx edits.json revision.docx
python scripts/manuscript_objects.py refresh revision.docx numbered.docx
python scripts/manuscript_objects.py compare manuscript.docx numbered.docx
```

`compare` 输出段落、嵌入图片、题注对象、表格单元格、OMML 公式、REF/PAGEREF、书签、修订和批注的差异。它会保留每项的前后内容和位置，适合在多轮改稿中定位数据、图号、公式或审稿意见是否发生了变化。

同一段多次引用同一书签时，版本比较不会只看最后一处。若这一组已保存的 REF（或 PAGEREF）数量、缓存或核查状态发生变化，`reference_changes` 在 `ordered_occurrences_not_paired` 项列出两版各自的数量与按域起点排序的完整记录。这样即使“Figure S7a … Figure S7b”的第一个原生 REF 变成同字普通文本，也能发现活动引用减少。组内记录没有永久身份，不推断丢失的是哪个相同的域；单次出现的引用沿用原格式。不刷新域、不改文稿。

OMML 比较记录公式的结构指纹、主要运算符和段落内序号。唯一书签用于跨段落识别同一公式。没有唯一书签时按段落与段内顺序匹配。即使可见文本相同，分式变为下标也会以 `structure` 标出，书签公式移动则以 `position` 标出。

```json
{
  "objects": [
    {"anchor": "[[kinetics-caption]]", "kind": "Figure", "id": "kinetics", "caption": "O_{2} reduction."},
    {"anchor": "[[conditions-caption]]", "kind": "Table", "id": "conditions", "prefix": "S"}
  ],
  "references": [
    {"anchor": "[[see-kinetics]]", "target": "kinetics"},
    {"anchor": "[[see-conditions]]", "target": "conditions"}
  ],
  "equations": [
    {"anchor": "[[current-density]]", "id": "current_density", "expression": ["j = ", {"frac": ["I", "A"]}]}
  ],
  "tables": [
    {"index": 1, "headers": ["Sample", "Current (mA)"], "numeric_columns": [2]}
  ]
}
```

- `anchor` 在 Word 正文的普通文本中须唯一，可跨多个相邻格式片段，也可在句中使用。保留锚点所在段落样式、周围内容及 Word 修订、批注、文献管理器域。适合先在原稿副本中明确标出改动位置。
- 题注使用 Figure、Table、Equation 或 Scheme 的原生 `SEQ` 域。题注中的标签和数字由书签 `id` 标识，`REF` 指向该书签。移动或增删题注后，可用 Windows Word 的 `refresh` 更新普通编号和可解析的引用，结果写到新文件。章节重置等复杂编号可用 `number` 指定初始展示值，随后由 Word 更新。 [Word 原生题注](https://support.microsoft.com/en-gb/word/add-format-or-delete-captions-in-word) · [Word 交叉引用](https://support.microsoft.com/en-us/word/create-a-cross-reference)
- 公式节点用字符串、表达式数组，或 `frac`、`sub`、`sup`、`subsup`、`root`、`delim`、`matrix`、`aligned`、`nary`、`tensor`。例如 `{"nary":["∫","0","t","I(t') dt'"]}`。`tensor` 接收 `base`、`left_sub`、`left_sup`、`right_sub` 和 `right_sup`，适合四个显式指标。使用 `{"bookmark":"current_density","expression":...}` 修改一个已标识的原生公式。
- 反应式可用 `reaction` 明确给出 `reactants`、`products`、可选的 `conditions` 和 `arrow`，也可继续使用正体原生数学文字。例如 `{"reaction":{"reactants":{"chem":"O_{2} + 4H^{+} + 4e^{−}"},"conditions":"acid","products":{"chem":"2H_{2}O"}}}`。同一基团可写 `SO_{4}^{2−}`。反应物、计量数、电荷和反应方向由作者提供，不自动配平。
- 左侧指标用 `{"prescript":[{"chem":"C"},null,"13"]}` 表示碳同位素。三个位置依次是主体、左下标、左上标。可嵌套 `{"prescript":[{"subsup":["T","i","j"]},"k","l"]}` 生成四个指标的张量。长式按推导关系显式分行。
- `tables` 按顶层表格的一基序号和原表头定位。应用三线表、重复表头、选定数值列右对齐。现有合并格和数据原样保留。可指定 `header_rows`、`rule_pt` 和 `header_rule_pt`。
- `revisions` 可按 `id`、`kind`（`ins` 或 `del`）和 `action`（`accept` 或 `reject`）处理指定的正文文字修订。移动、表格结构和格式修订交由 Word 处理。
- `inspect` 报告批注位置、修订内容和正文的原生题注、编号和书签、引用目标、表头、公式。普通引用会提示书签缺失或缓存值与书签正文不符。分节标题、链接页号及特殊 Word 域由宿主解析。

## 文档与数据来源核查

`figure_revision.py` 的 Word 插图支持 `image: {"bookmark": "kinetics_plot", "expected_sha256": "..."}`。在 Word 中先用书签包围单个嵌入图片。路径由包关系解析，再核对旧图指纹、独占引用和比例。

```powershell
python scripts/manuscript_review.py inputs.json --output first-review.json
python scripts/manuscript_review.py inputs.json --previous first-review.json --output next-review.json
```

`inputs.json` 含 `sources`、`objects`、`documents` 三个映射。来源 ID 指向原始数据或各宿主文件，论文对象的 `inputs` 绑定来源 ID，可用 `origin: {"deck":"figures.pptx","panel":"3/kinetics"}` 和 `word: {"document":"main","bookmark":"kinetics"}` 指定下游位置。正文和 SI 的 `documents` 各自提供 `source` 和可选 `review` 词条。结果给出变化的来源、受影响对象、已知图页和引用问题，供作者决定更新内容。

可同时核对工作簿数值、单位和 PPT 样品色。可选 `cells` 数组中的每项使用来源 ID `source`、`sheet`、`cell`、`expected` 和可选数值 `tolerance`。以只读方式检查单元格和公式缓存。可选 `colors` 使用来源 ID `source`、`slide`、`name` 或 `semantic_id`，以及预期的 `rgb`。核查值为原生对象的显式纯色填充基值。

可选 `quantities` 把工作簿中的一个数值与正文、SI 的多个出现位置直接对照。工作簿中的值是每次运行的参照，`tolerance` 使用参照单位，默认零。用 `unit` 声明单位，或用 `unit_cell` 读取同一工作表的单位或列标题。Word 正文用唯一的字面 `prefix` 定位，另可用 `suffix` 限定数量的末尾。省略后缀时，普通文本中数量和单位须到实际段末（可含句号），不能把中途断开的 Word run 组误作段末。Word 表格位置使用从 1 开始的表、行和列，`unit_row` 对应同一列的单位行。表头单位可单独书写，也可放在末尾的括号或方括号中。

读取时仅跨越不会显示字符的书签、校对/批注范围边界或空 run；普通段落与普通 Word 单元格内被这类标记隔开的数值、单位和原生上标一起核对。若无后缀的已匹配片段末尾仍跟着修订、REF/其他域、链接、换行/制表或公式，或段落结尾本身存在待处理的段落标记修订，返回 `unverified_word_quantity_boundary`、文稿中段落序号和相邻元素，不计算差异，也不把片段误报一致。例如 `12 mA` 后的修订可能还有 `cm⁻²`，`250 mV` 后的 REF 可能给出电极基准。显式且在同一可核实文字范围内的真实后缀仍可限定比较，后面的独立备注不必改写。普通单元格必须完整且单段；复杂表格不猜选。此核查不接受修订、刷新域、合并单元格、改变工作簿或认证屏幕/打印显示。


```json
{
  "id": "scan_rate",
  "reference": {"source": "conditions", "sheet": "Oxygen scans", "cell": "C2", "unit_cell": "C1"},
  "observations": [
    {"document": "main", "table": 1, "row": 2, "column": 3, "unit_row": 1},
    {"document": "SI", "prefix": "Scan rate: "}
  ],
  "tolerance": 0.01
}
```

核查支持 K／°C、电位 V／mV、扫速 V/s／mV/s、常用电流与电流密度、时长和百分数。工作簿若以 0 到 1 的比例存储百分数，可显式声明单位为 `fraction`。比较电位时，参比标识须一致，如 `mV vs RHE` 与 `V vs RHE`。使用可编辑的 Word 主文档文本和顶层普通表格。合并表格行、范围、带不确定度的复合值和缺少公式缓存的工作簿单元格会进入人工复核。报告保留原值、原单位、换算值和差值，源文件只读。

如果 XLSX 数值列和 Word 单元格所在列都有明确的“指标名（单位）”或“指标名 [单位]”，会在相同物理量/参比的前提下核对指标名。例：`Onset potential (V vs RHE)` 对 `Onset potential [mV vs RHE]` 可按单位换算；对 `Half-wave potential (mV vs RHE)` 即便换算值一样也标为 `unverified_table_metric_heading`。报告保留两个原表头；`coordinate_comparison` 只说明指定单元格的数值关系，不证明科学指标一致。不会猜测缩写、改单位、交换列或修改原文件。仅指定单位而没有两个指标名时，位置核对仍不能证明指标归属。

### 两个百分比仍在，但产率和 FE 是否写反？

用同一个 `manuscript_review` 清单作只读核查，例如“根据稿件清单跨文件核查正文、图注和表格中的百分比归属，不修改文档”。不要把“两个数字都出现过”当成指标一致。每个指标分别声明一条 `quantities`，示例：

```json
{"id":"Cat-A yield","reference":{"source":"measurements","sheet":"Results","cell":"B2","unit_cell":"B1",
 "identity":{"object_cell":"A2","object":"Cat-A","object_header":"Sample","metric_header":"Yield (%)"}},
 "observations":[{"document":"main","prefix":"Cat-A yield: ","suffix":";"},
                 {"document":"SI","table":1,"unit_row":1,"match":"source_labels"}]}
```

源工作表中 `A2` 必须真是该样品，`A1` 是它的键列标题，`B1` 是同一指标列的实际标题；`B2` 是明确选定的测量值。FE 用自己的测量格和实际表头另列一项。Word 用指定顶层表和表头行内**唯一的同名列、唯一的样品行**找到交叉单元格，报告读到的行列、数值、单位和差值。整行/整列连同数值正常重排不算事实变化。改变表头却留下原数值，或只换两行样品名，可以给出具体不一致的样品和指标。反复出现的样品（如不同电位下的同一催化剂）、合并或修订表格、来源标签公式/富文本、Word 标签受域/隐藏或原生上下标影响时，须复核；不会选第一个数，不把缩写、相似名称或另一条件当成同一事实。只核已保存的普通表格及明确文字锚点，不从“分别”、图像或自由段落猜指标归属，也不认证实验结果。

仅给 `row/column` 的旧清单仍是**固定坐标的数值对照**，不证明样品身份；如果明确选择的源列和 Word 列的百分比标题文字不一致，会另报待复核并保留坐标数值比较。要让核查跟随正确的样品和指标，请使用上面的实名表格绑定，不要同时给坐标和 `match`。正文和原生图注继续使用含样品、指标和必要条件的唯一字面前后缀；普通两版 Word 差异报告只列改动，不替代这份带来源的事实核查。

## PDF 核对

```powershell
python scripts/paper_pdf_regions.py locate final.pdf --label "Figure 3" --label "Table 1"
python scripts/paper_pdf_regions.py export final.pdf 2 figure.pdf --box 50 84 480 355
python scripts/paper_pdf_regions.py compare prior.pdf final.pdf --before-region 2 50 84 480 355 --after-region 3 52 86 482 357
```

页码从 1 开始，矩形坐标使用未旋转页的 pt。按明确编号定位题注，返回相邻图片、矢量区域和表格线框的候选，使用前按版面选择。PDF 裁片保留可访问的矢量和文本资源。显示比对报告选区的物理尺寸、可提取文本及归一化 RGB 差异。期刊风格仍由 `paper_pdf_style.py` 读取图面字号、颜色与布局。

## 可编辑科研汇报

```powershell
python scripts/academic_talk.py talk.json report.pptx
```

`talk.json` 由作者给定主题顺序。每页包含 `title` 和可选 `bullets`、`artwork`、`citation`、`notes`、`appear`。图件可以是图片、带可编辑形状和 ChemDraw OLE 的 `kind:"native"`，或按 `panel:"页码/对象名"` 绑定的 `kind:"origin"`。每个图件提供 `id` 和 `source`，可加 `label` 显示温度、条件或面板名称。可用 `template` 加已有 PPTX，`layout` 指定其中使用的零基空白版式，保留原母版。Windows 上的 `appear` 按列出的顶层对象名写入逐次点击出现动画。 [PowerPoint 动画方法](https://learn.microsoft.com/en-us/office/vba/api/powerpoint.sequence.addeffect)

**Word 数值的位置不等于可见数值。** 对所选普通正文（含用于定位的前后缀）或表格数值/表头单位，检查 run 的 `w:vanish` 与只针对网页视图的 `w:webHidden`，包括已绑定样式的继承。隐藏的负号、数字、单位前缀或指数不删、不猜，也不报为与 Excel 一致或不一致；`unverified_word_quantity_visibility` 列出段号、首处相关属性、来源及表格角色。实际应用可能选择显示隐藏文本；条件表格样式、无法解析的继承或仅靠多级样式开关抵消的结果不作为可见性证据。直接设为关闭的有效属性按关闭处理，历史修订中的旧属性不取代当前属性。未完成的域、修订等截断单位/参比仍优先报结构边界待审。该检查不探测白字、遮挡、图像内文字等任意视觉现象；也不证明 Word 的最终版式。[微软：隐藏属性与样式开关](https://learn.microsoft.com/en-us/office/open-xml/word/how-to-remove-hidden-text-from-a-word-processing-document) · [WebHidden 的视图区别](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.webhidden)

**原生上、下标不能先压成一行数字。** 数量对账按已保存的 `w:vertAlign` 和样式链读取字符：`1² mA`、`1₂ mA` 不能直接对作 12 mA，下标 `cm₋₂` 也不是面积的负二次方。现有标量和单位表明确支持的 `1 × 10⁻² V s⁻¹`、`mA cm⁻²` 及完整下标的参比电极名可按原单位换算；不求任意幂，不从一个局部上标字母猜单位。不确定时返回 `unverified_word_quantity_script`、段号/表坐标及首处相关活动属性，不输出臆测的差值。仅有 `w:position` 文字偏移不能确定数学意义；非零偏移、无法解析的继承、仅靠偏移复位且跨阅读器显示未证者留待复核。此检查不改写字号、样式、OMML、域或协作修订，不替代 Word 实机预览。[Microsoft：垂直对齐](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.verticaltextalignment) · [文字位置偏移](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.position)

**正文、SI 图表核查只认本稿证据。** 外文参考文献题名中的 “Figure S1” 不证明本稿已引这张图。明确文献表段落样式、可定位参考文献章节内的编号条目，以及已识别的 Zotero/CSL/EndNote 或 Word CITATION/BIBLIOGRAPHY 保存域结果，不作为本稿题注、子图枚举或正文图号证据。混合段落保持域前、域后的作者文字；不会删文献、改引文样式或拼接隔着域的两段字符。普通 SEQ、REF 与未知插件不因“是域”就被排除。已知文献域未闭合时报告范围未证，不宣称后面的图题必缺、未引用或唯一。没有可识别来源的纯文本题名、解除链接的引文或任意自定义段落样式不能凭句意判断，请作者复核。该范围规则也防止已明确使用 Bibliography 样式的题名被 JACS 候选误排为图题；不证明引文的真实性或论文论点。[Zotero：Word 域与显示结果](https://www.zotero.org/support/kb/word_field_codes) · [Microsoft：Word 域类型](https://support.microsoft.com/en-us/word/list-of-field-codes-in-word)
