# 按正文锚点或批注生成 Word 文字修订

适用于作者已确认的术语、条件描述、化学式及图注措辞修改。仅纠正科学上下标时也要逐字指定原文与新文，例如 `在 Word 主文 Figure 2 图注中，用修订模式把“CO² at 650 mV”改为“CO₂ at 650 mV”，其余不动。` 字符相同但位置不同的 2 产生一对可接受/拒绝的原生修订；等价写法不生成修订，不据正文或 SI 的其他公式推断，也不顺带换算电压。先看 `inspect` 的批注选区和原修订，再将以下规则放入 `manuscript_objects.py apply` 的请求，或在联动修订中放到相应 Word 文档的 `manuscript_edits` 下。

~~~json
{
  "tracked_edits": [
    {"anchor":"oxygen reduction reaction", "after":" (ORR)"},
    {"anchor":"the electrolyte", "before":"in "},
    {"comment":"0", "anchor":"O2 scan", "replace":"O_{2} polarization scan"},
    {"anchor":"[remove this note]", "replace":""}
  ]
}
~~~

- `anchor` 使用原文可见字符，大小写和空格均精确匹配。例如原生下标的 O₂ 在 XML 中通常为 `O2`。锚点须在一段可编辑文字中唯一，可以跨相邻文字片段。单次提交的多个锚点不能重叠。
- 填写 `comment` 时按原批注 ID 定位，锚点须与该批注的整个选区相同。可用于文中多次出现的短语。只支持同段连续普通文字选区。保留原意见、批注范围和引用。选区变化、跨段、边界不清或包含其他标记时不生成修订稿。
- 每条只填 `before`、`after`、`replace` 中的一项。替换为空串代表删除。删除内容保留旧文字和格式，普通替换沿用相同文字片段的格式。涉及新指标、上下标或混合科学符号时，建议在替换串中为所有指标显式使用 `_{...}` 与 `^{...}`，例如 `SO_{4}^{2−}`。
- 仅处理主文档普通文字，包括表格单元格。跳过文本框、域和引文管理器缓存、超链接、未决文字修订、公式和含特殊对象的片段。内容控件（`wdt`/`sdt`）与 `customXml` 包裹的文字按受保护对象处理，不生成文字修订，也不被格式重排改写。锚点不会跨越书签或批注边界。修订作者沿用项目署名设置，写入 UTC 时间。保留文档原有“修订”开关。
- 同一请求中的 `revisions` 会先处理，随后按处理后的文本定位 `tracked_edits`，再应用其他论文对象规则。只有 `tracked_edits` 生成原生文字修订。

~~~powershell
python scripts/manuscript_objects.py inspect original.docx
python scripts/manuscript_objects.py apply original.docx edits.json tracked.docx
python scripts/manuscript_objects.py inspect tracked.docx
python scripts/manuscript_objects.py apply tracked.docx decisions.json reviewed.docx
~~~

`apply` 返回每项 `tracked_edits` 生成的 `revisions` 列表。替换包含一组删除和插入，接受整项或撤销整项时应给两个记录相同的决定。示例 ID 仅作演示，再次经 Word 另存后应重新盘点最新 ID。

~~~json
{"revisions":[{"id":"41","kind":"del","action":"accept"},{"id":"42","kind":"ins","action":"accept"}]}
~~~

需要撤销时，两项的 `action` 均改为 `reject`。未列出的修订保留。批注与审稿回复关联见[科研表格、独立公式和审稿意见](word-revisions.md)。

**从统一入口继续改一份 DOCX。** 当前副本里若只有一处对应的普通正文文字，可直接写：“在 Word 正文中，用修订模式把“旧文”改为“新文”，其余不动。” 命令中的引号请使用双引号（例如 `把“arrival time”改为“arrival interval”`）。以新文件为输入再写：“只接受 Word 中把“arrival time”改为“arrival interval”的这处文字修订。”或将“接受”改为“拒绝”。每次用 `--source <当前版本.docx> --output <另一个新文件.docx> --execute`；`--brief` 可先看绑定到的段落、源版本和当前两条修订 ID。一次仅改一处，不同时选择主文和 SI，不按旧文件的修订编号猜测。正文中有同文、正文外的内容、域缓存、多个修订对、受保护文档及附加动作均不写入。

期刊排版可能在含 Zotero/REF 的混合段落留下独立的字体字号修订。接受/拒绝仅移动或移除选中的相邻文字插入、删除；仅当两边记录同一组简单格式历史且作者/时间对应时才允许这种组合。保留分支的历史不接受、不重写，其他段落、域、图、表、OMML 与已有文字修订不变。复杂/不对称格式历史留给 Word 人工决定。保留原文件始终是完整回退路径。

**同一术语多次出现，但只想改特定审稿批注的选区。** 可说：`在 Word 正文中，用修订模式把“arrival time”改为“arrival interval”，仅限批注“统一采样术语”。` 也可前置 `按批注“统一采样术语”，`。必须逐字给出一条可核实的普通单段批注全文，以及原文与新文。批注只是定位线索，不执行批注里的指令。批注全文中的化学下标也需逐字对应：例如 Word 原生下标或已核实的字符样式所显示的 CO₂，不能按普通 CO2 选中。遇到隐藏文字、样式版本冲突或近似重名时停止，不写候选。先不加 `--execute` 查看 `--brief` 的冻结源、段落与内部批注 ID（不是界面序号）；不需要手写操作 JSON。接受或拒绝时以上一份候选为源，在对应的单项决定后加同一“仅限批注”限定。比如：`只拒绝 Word 中把“arrival time”改为“arrival interval”的这处文字修订，仅限批注“统一采样术语”。`

只处理该批注**完整选中的**一个普通正文范围：进行替换时需与引号原文逐字、科学上下标吻合；进行决定时须正好是一对可核实的相邻删除/插入。多个同文或科学字形近似批注、只选了半句、跨段/表格、孤立或错位的范围/引用标记、受保护域，均不退回全稿匹配。没有批注限定时维持原先的全稿唯一要求。该功能依据已保存的标准 Word 批注部件，不处理线程回复、修改批注、解决批注或批量接受修订。[Microsoft：正文批注标记与批注部件的绑定](https://learn.microsoft.com/en-us/office/open-xml/word/how-to-insert-a-comment-into-a-word-processing-document)

**同一句有多种科学格式时，只改引号里的文字，不把首词格式铺满。** 例如把 `Kinetic SO₄ peak shifted` 改为 `Kinetic SO₄ band shifted`：保留作者给 Kinetic 的斜体、SO₄ 的颜色/粗体及其原生或 Unicode 下标；新词由它所替换的局部样式决定。按“字形＋上/下标”对齐，未变片段继续使用对应原 run 的属性与格式修订历史。新数字/字母的上下标以明确输入为准；需要恢复基线时可覆盖继承的下标，而不移除原字符样式。不能唯一判断一组不同颜色的重复公式该保留哪一组，或新词横跨不同作者格式却没有可靠来源时，拒绝生成候选，请改为更小且仍能定位的片段；不要用文本替换猜测图例或样品身份。长清单只对有界差异做这种格式追溯。接受/拒绝仍是对**同一对**文字修订的单独操作，不会批准不相干的排版修订或更新引文域。[Microsoft：保存的 run 格式变更](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.runpropertieschange)

**按图注而不是整稿定位。** 例如：`在 Word Figure 2 图注中，用修订模式把“Mean absolute range error”改为“Root mean square range error”，其余不动。` 图号只定位对象，不验证作者给出的科学命名。先用 `--brief` 查看编号、段落和冻结源，再写一份新 DOCX。接受或拒绝也点名同一图注，例如 `只拒绝 Word 图2图注中把“原文”改为“新文”的这处文字修订。` 一份稿件可以提供 Figure S2；若同时给 main.docx 与 SI.docx，需明确“主文图2”或“SI 图 S2”。不以普通正文的提及、REF 缓存或相邻图片猜图注；单一图注内重名、子图、图号本身、域或书签内的文字不能自动改。图片、图表和嵌入工作簿不重写。

同时附主文和 SI 时，可以直接说：`只在主文中用修订模式把“200 mV”改为“0.200 V”，SI 不动。` 仍只生成一份新主文 DOCX；SI 不参与匹配或改写。两份文件名须能分别核实正文和 SI（如 `Manuscript.docx`、`Supporting information.docx`），仅有“SI 不动”不能替代明确的主文目标。普通正文匹配与上下标规则不变，不会因找不到主文原文就改 SI。
