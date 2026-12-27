# 论文语义索引与格式检查

统一入口按用户意图分别执行提取、联查与原生排版。只读任务不传输出文件。示例中的规范由助手按已确认的要求准备。

```powershell
python scripts/scientific_ppt.py --brief --execute --request "识别全文结构并提取摘要关键词" --source main.docx
python scripts/scientific_ppt.py --brief --execute --request "仅检查 Word 正文与 SI 图号和格式" --source main.docx --source si.docx --source rules.json
python scripts/scientific_ppt.py --brief --execute --request "保护 Zotero 引用并修改全文字体" --source main.docx --source rules.json --output revised.docx
```

语义结果的 `front_matter` 保留标题、作者、摘要和关键词原文。作者行、数字标题及参考文献依赖样式和文字线索，先复核分类。格式检查结合文档默认值、段落及字符样式继承和直接格式。主题字体、表格条件样式与字体回退仍需 Word 复核。联查可省略规范或第二份 DOCX，第二份结果在 `companion` 中。两份稿件共享引用和题注匹配，分开检查各自的重复与跳号。只查一份时不会猜测另一份的内容。 联查同时核对正文和 SI 图注、表注内除自身声明号以外的交叉引用；不存在的目标标为 `missing_caption` 且 `context=caption`。图注间的提及不冒充正文引用。句首编号范围（例如 Figure S1-S3 show ...）不当作 S1 题注。

只查一稿的原生引用时，例如“按 JACS Article 投稿要求只读检查 SI 的标题与图注，核查原生 Word REF 域，不检查主文，不修改文档”，只需附选定的 `SI.docx`。按请求绑定该稿角色；若明确叫 `main.docx` 的文件与 SI 角色相反，不读取后冒作 SI。输出只反映已保存的本地书签与域缓存，不刷新域，也不跨文档绑定。

排版始终使用新的 DOCX。按角色指定 `font_candidates`（应用首选字体）、`size_pt`、`bold`、`italic`、`alignment`（left、right、center、both）、`line_spacing`（倍数）、`before_pt`、`after_pt` 和首行或悬挂缩进 `first_line_indent_pt`、`hanging_indent_pt`。仅配置希望调整的角色及属性，继承预设时先核对合并后的全部规则。匹配的角色包括 body、title、author、abstract、keywords、heading1 至 heading9、Figure、Table、references_heading、reference_item 等。

仅给 JACS 名称时按无模板 Article 的字体和行距规则处理并说明假设。依据 [ACS 作者指南](https://researcher-resources.acs.org/publish/author_guidelines?coden=jacsat) 2026-12-18 版，默认正文 Times，保留显式 Symbol，原稿 1.5 倍和双倍行距均保留。字号沿用原稿。其他类型按匹配的期刊规范处理，明确提供的规范优先。排版结果仍需检查字体替换及投稿要求。

## 合规判断

正文、短标题、图注、图中标签分别识别。标题和表格列名可为不含角色名称的指南条款提供上下文。生成的规范保留原句、约束类别和强制程度。以下示例对正文接受两个字号，只检查摘要字数。字数使用按词估计的结果，投稿系统可能有不同的计算口径。

~~~json
{
  "constraints": [
    {"role":"body","property":"size_pt","kind":"allowed","value":[11,12],"strength":"required"},
    {"role":"abstract","property":"words","kind":"maximum","value":250,"strength":"required"}
  ]
}
~~~

固定值、允许集合、闭区间、上下限分别用 fixed、allowed、range、minimum、maximum，另支持 recommended（推荐值）、prohibited、conditional（需 `condition`）、exception/`except_roles` 例外和 `inherits` 角色继承；计数属性含 `words`、`characters`、`characters_with_spaces`、`references`。角色可区分 `title`、`running_title`、`heading1`、`heading2`、`subtitle`、`body`、`abstract`、`keywords`、`figure_title`、`table_title`、`Figure`、`Table`、`figure_lettering`、`table_footnote`、`reference_item`、`supplementary`。检查和修改共用同一套判断：合规值不改写（11 pt 与 12 pt 同为允许集合时，原稿 11 pt 保持不动），`should` 等推荐值只提示不强制，"no smaller than 12 pt" 是最小值而不是固定值，"no more than 250 words" 是上限，"single- or double-spaced" 是合法集合；运行标题的字体规则只作用于 running_title，不作用于正式标题。中文条款（如"不超过…词/字""小四号""1.5 倍"）按同一引擎解析。只自动改有明确强制要求的可执行属性，同段混用 11 和 12 磅时均保留，超限字号按最近的合法值修正。建议只提示，条件、例外、冲突、禁用项和作用范围不明的条款保留复核。继承时按角色和属性覆盖。联查默认只将主稿规范用于第一份文档，第二份可用 supplement_spec 指定单独的内置规范名或 JSON 对象。自由格式投稿政策（初投免排版）必须记录为政策，不得把接收后的正式版式当作初投强制要求。

普通段落派生原生样式并写入 Word 格式修订。混合段落按文字片段改字体、字号、粗斜体，保留 Zotero 域及跨段结果、图片、公式、上下标、链接、显式字符样式和已有修订。样式级属性支持 `keep_with_next`、`keep_together`、`widow_control`、`page_break_before`（布尔值校验）；`headingN` 样式写入 `outlineLvl` 而不覆盖用户已有直接格式，重复执行结果不变。混合段中的段落级属性保留并列在 `deferred`。表格内部及已有段落格式修订跳过。内容控件（`sdt`）与 `customXml` 内的文字按受保护对象处理。查看 `applied` 和 `protected`。输出前模拟撤销并比对文档 XML、原样式和其他包部件。Word 中按作者 Scientific PPT Illustration 逐条接受或拒绝。拒绝后新增的样式定义可能仍在样式列表，完整回退可用保留的原稿。

## 查刊和复用

```powershell
python scripts/scientific_ppt.py --execute --request "检索期刊规范并生成规则" --source search.json --output journal.json
python scripts/scientific_ppt.py --execute --request "按规范统一 Word 全文排版" --source article.docx --source journal.json --output revised.docx
```


内置离线期刊规范库 `assets/journals/catalog.json`（50 本常用化学、材料、能源与综合期刊，`journal_library.py`）按刊名、缩写、ISSN 和中文刊名精确识别，按稿型、投稿阶段、正文或 SI 分层返回规则，并区分 required、recommended、optional、prohibited、conditional、unspecified 及出版社继承。50 本刊的规则均来自官方投稿规范（`method: "full"`）：ACS 13 本为其共享与分刊规则，其余 37 本按官方指南原文提取，规则带 `quote` 原文依据、`source.documents` 官方网址与快照日期，`pending` 记录"官方未规定"或"旧快照需复核"的条款，不编造缺失项。规则按阶段分层，初投自由格式（format-free）政策单独记录；接收后（accepted/AIP/final）才要求的排版不会当作初投强制要求。正文/标题/短标题等可结构化规则可直接进入合规判断（见[合规判断](#合规判断)），其余以文字规则保留供人工核对。`python scripts/journal_library.py "按照 JACS 的投稿要求整理这篇论文"` 直接离线查询；`{"journal":"JACS","library":true}` 作为 `journal_guidelines` 的输入即可不联网生成可复用规范。`journal_library.profile()` 仅在请求明确写出刊名且该刊规范含强制正文排版规则时返回可用规范（JACS 仍返回旧 ID `jacs_article`），推荐类规则不授权自动改动。更新时用 `journal_library.py --compare 新目录.json` 比较新旧目录并保留版本。
`search.json` 可用 `{"journal":"PLOS ONE"}`，或加 `url` 指定官方 HTTPS 指南。也可将第一条命令的输入换成指南 HTML、PDF、DOCX、TXT、Markdown。按精确刊名或 ISSN 从 OpenAlex 定位官网并寻找唯一投稿链接，遇到限流、多解或动态页面时用出版方原文。核对出处、日期、稿型、原句和 `review`。自动提取常见字体、字号和行距，空规则不能用于自动排版。确认后的规范可直接复用或通过 `extends` 继承。

## 分节、目录和复杂表头

在规范 JSON 顶层添加 `layout`。以下规则按 1 起算选择节、顶层表和正文直接段落。章节需逐字核对原文，表内段落不计入章节序号。

```json
{"layout":{"sections":[{"index":1,"header":"Draft","page_number":true,"margins_mm":[20,20,20,20]},{"index":2,"header":"Results","start":1}],"tables":[{"index":1,"header_rows":2,"keep_rows":true}],"chapters":[{"paragraph":1,"level":1,"text":"Introduction","page_break":true}],"toc":3}}
```

页边距按上右下左排列。现有独立页眉页脚保留并追加文字。为继承节明确指定文字会新建独立的默认页眉或页脚。设置 `layout.toc` 时，沿用唯一可核实的全文章节目录（不强改其原层级），没有时才插入一个待更新域。原生图目录、表目录（`TOC \c` 或 `\a`）保留，不能代替章节目录；多个章节目录、自定义或局部来源、条件域或修订范围内的目录先人工确认。离线不计算目录或页码；源文档自己的打开时更新设置不变。单独提供 `--allow-host` 不会刷新。只有确实要在私有 Word 更新时，在 `layout` 同时指定 `"refresh_chapter_toc":true`、请求另起明确分句“仅刷新章节目录”，并加 `--allow-host`。只有唯一章节目录、没有图表目录或既有修订且未开启跟踪等前提满足才允许启动；有冲突会停下，不会自动去重或关闭跟踪。结构修改用原稿回退，不能依靠拒绝格式修订还原。逐页检查分页、首奇偶页差异和域内容。

各节可按毫米指定纸张宽高、等宽分栏及连续行号间隔。行号间隔为 0 时关闭。下例保持相邻的独立图片和下方图注、上方表题与表格同页，并对正文直接段落启用孤行控制。分页约束需要在 Word 中回看，跨页大图和手动分页仍可能影响结果。

~~~json
{"layout":{"sections":[{"index":1,"page_mm":[210,297],"columns":1,"line_numbers":5}],"pagination":{"keep_captions":true,"center_figures":true,"widow_control":true}}}
~~~

图片排版在 `layout` 中加 `figures`：`fit`（布尔，按 `max_width_ratio`/`max_height_ratio` 等比缩小到版心比例以内）、`align`（left/center/right），只处理正文顶层的内联图片，跳过浮动图、表内图、带裁剪或旋转的图片并在报告中列出；缩放后校验媒体字节与图片尺寸。示例：`{"layout":{"figures":{"fit":true,"align":"center","max_width_ratio":0.9}}}`。

有的 DOCX 只在主样式表中保存作者自定义段落样式。如果投稿规则要求固定行距，可明确写“正文段落采用单倍行距，保留作者样式定义”。仅当用户给出的值和规范一致、继承关系可核时，在副本中直接调整符合条件的段落并保留可撤回的格式修订；不会凭空复制缺失样式，也不把段落覆盖当作批量改写样式定义。含跨段域、既有修订或不确定结构的内容不在此回退路径内。

## 科学上下标

通过科学文本修改入口传入 DOCX 和以下修改规则，转换正文中的 Unicode 上下标和 V_RHE、V_Ag/AgCl 等明确的参比电极标记。已识别参考条目、跨段引文域、修订和公式保持原样。正文中连续的 URL、DOI 和文件名按可见文本保护，即使 Word 把标识符拆成不同字体的 run，同段其余化学式和单位仍可转换。含空格文件名可用引号明确边界。返回结果中的 native_scripts 包含转换片段数量和剩余需复核的 Unicode 上下标节点数。无法从普通数字可靠判断价态或化学计量时，使用明确的上下标标记。文本拆分依靠原稿恢复。

~~~json
{"normalize_scripts":true}
~~~

## 一次执行图稿和文档修改

按照 [论文系列](paper-series.md) 登记图页、面板、正文与 SI 的图片位置及角色 main 和 si。助手根据实际登记对象和已核准的颜色准备修改请求。例中 data 为登记面板名，Book2_B 为 Origin 数据集，EntityKey 为 PPT 原生图形。重复图层中相同数据集使用同一颜色。不同文稿可分别用内置规范或相对请求文件的 JSON 路径。

```json
{
  "semantic_palette":{"schema":"scientific-ppt-semantic-palette-v1","colors":{"A":"#C77E29"}},
  "palette_bindings":[{"entity":"A","select":{"names":["EntityKey"]},"expected":1}],
  "origin_palette":{"data":{"Book2_B":"A"}},
  "word_styles":{"main.docx":"jacs_article","SI.docx":"sci_manuscript"}
}
```

```powershell
python scripts/scientific_ppt.py --execute --brief --allow-host --request "统一 Origin、PPT 全文配色，Word 正文与 SI 格式一起修改" --source series.json --source changes.json --output revised
```

主流程回读已改工程和嵌入对象，导出 PPT 指定页，回填已绑定图片，再应用格式并联查题注。可同时传 `origin_data` 更新原始数值。需要匹配原图框比例和源数据，不接受与外来 donor 混用。遇到错误整批停止，核查提示见新目录 `changes.json`。自动化覆盖已绑定图页，未登记对象不自动改色。

也可直接调用只读脚本。

```powershell
python scripts/manuscript_semantics.py manuscript.docx semantics.json
python scripts/manuscript_lint.py manuscript.docx --spec-name sci_manuscript
```

`manuscript_semantics.py` 会读取段落角色、样式、编号、图片、OMML 公式、表格尺寸、表头、合并单元格和来源指纹；对缺规范样式的旧稿可依据 `outlineLvl`、文本框与文本线索识别标题、作者、单位、通讯作者和关键词，文本框内容不再进入正文 lint。结果还列出 `fields`（域代码类型）、`embedded_objects`（MathType、Origin、ChemDraw 等 OLE `kind`）、`hyperlinks`、`text_boxes` 和 `notes`（脚注/尾注）。每个角色都保留分类依据，供人工复核；无样式标题的启发式置信度约 0.72，需复核。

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


### 校验覆盖与边界

以具体刊名执行只读检查时，入口采用 `lint_profile`，而非用于授权排版写入的 `profile`。正文与 SI 作为两个 DOCX 传入时分别选择对应部分的规则。报告的 `rule_coverage.evaluated` 只列出实际比较过的角色和属性；`pending`、`manual_policies` 及 `source_review` 保留未自动检查或仍需核对的条件。`succeeded` 表示检查运行完毕，不是符合所有投稿要求。JACS Communication 总字数只报告可核正文、摘要、题注等文字的小计；超出上限可提示，未超过也仍需核对图形文字和图脚注，不把“≤2200”视为合规证书。不明计数范围和未确定稿件阶段不得授权改写。

标题可按含空格或不含空格的字符数校验。单独的 Abstract 标题可接空段及多段摘要，至下一已识别的章节边界；普通内联 `Abstract:` 只标记所在段，不猜测任意后续正文。图号检查支持 `Figures 1 and S2`、`Figs. S1–S3` 之类的编号并列及有界数字范围。跨段/栏的实际页面位置仍需在桌面 Word 复核。

### 正文排版并联合检查 SI

以已有正文排版权限的 JACS Article 为例，在技能根目录运行：

```text
python scripts/scientific_ppt.py --execute --request "把这篇论文按照 JACS 的投稿要求整理好，正文和 SI 一起检查。" --source main.docx --source SI.docx --output journal-review
```

按**正文在先、SI 在后**传入两份不同的 DOCX；`--output` 是不带扩展名、之前不存在的新目录，不是单个 Word 路径。交付包括按已授权样式修订的 `main.docx`、字节不变的 `SI.docx`、以及对**输出正文**和 SI 分别按适用范围核查的 `journal-review.json`。报告可包含待人工判断的规则，运行成功不代表期刊合规或已在桌面 Word 验收。没有可用的正文排版权限、缺少 SI 或另行要求改写 SI 时，不按正文样式强行处理；仅检查时可把请求改为“按 JACS 的投稿要求检查正文和 SI”，不提供 `--output`。

**正文和 SI 的只读引用定位**：联合核查默认依次传入正文 DOCX 和 SI DOCX，不凭文件名猜顺序。若请求开头明确声明两个实际附件名，例如“正文=Experiment-A.docx，SI=Protocol-B.docx；按 JACS Communication 投稿要求检查正文和 SI 的标题与图注，另核查 SI 的原生 Word REF 域”，两份文稿可反序上传。文件名须逐字、区分大小写地匹配；重复、冲突、缺失或含糊的显式声明不会退回位置顺序。名称是文件元数据，不是期刊、稿型、阶段或原生域检查指令。发现和报告均按科学角色列出真正选中的文件、哈希和各自规范；只有明确选择的稿件加做原生 REF 审查。若另附一份规则 JSON，规范文件独立列出，默认仅约束正文；只有其 `supplement_spec` 另有规定时才会将专门规范用于 SI。显式绑定文稿时，JSON 可独立放在任一附件位置；仅按顺序时仍是正文、SI、可选 JSON。不把附件规则与另行明确请求的内置规则冒充已合并。每个正文或题注中的对象引用给出来源段落和可能的题注位置：完整编号直接匹配、父题注显式列出该 panel、只找到父图未核实字母、重复/歧义、或真正缺少题注。支持常见单字母形式、短范围：`Fig. 1b`、`Fig. 1(b)`、`Fig. S1a–c`。连续或离散的括号子图号也逐项定位：例如 `Fig. S3(a)–(d)` 查 a、b、c、d；`Fig. 7(a), (c), and (e)` 只查 a、c、e。跨父图或倒序区间只列能辨认的端点，并保留待复核告警；不把孤立的 `(c)` 接到前文图号。对父题注只认明确枚举如 `(a) Signal; (b) Control.`；不把单位 `(s)` 或文中“see (b)”自动当作子图声明。缺少可解析的枚举只是“未核实”，不是证明图中没有该 panel。Word 原生目录（含图表目录）的缓存行也不是稿件题注：旧目录里列有 S7 不能证明 SI 真有图 S7。缓存的子图字母、引用和标题不作本稿证据；同段域外作者文字照查。目录指令/结束位置无法确定时，报告范围未核实，不断言缺图或从未引用。此检查不删除或刷新目录。上述题注匹配只针对已解析的文字，不代表检查图像、Word REF 域落点或实验真实性；原生域采用下面单列的检查。

单份已保存的 DOCX 可直接交给统一入口：“只读提取这份 Word 的摘要与关键词，不改稿”。返回所选字段、来源摘要及未识别的字段；不会附带正文索引、脚注或批注。标题、作者等已支持的前置字段可显式并列。要完整段落及对象索引，应另说“提取 Word 的全文结构和段落角色”。两种都是只读文件操作，不刷新 Word 域、不推断缺失内容。发现阶段只核对 Word 主文档部件，不冒充已完成提取或校稿。

仅有独立的 Abstract/摘要标题、其后多个普通段落直到文末且没有可辨认结束标记时，限定提取会给出 `needs_review.abstract`，不猜哪一段是正文。明确标成 Abstract 样式或有关键词、后续章节等边界的多段摘要仍完整返回；完整索引保持原分类，供人工检查。

**原生题注不必靠冒号或句点识别。** 若正文层段落确实使用文档自带的 Caption（题注）样式，有通常可见的 Figure/Table/Scheme/Equation 标签和同类别的原生 SEQ，保存的是常规十进制编号，编号后只用空格或 Tab 接文字题名（或只有编号），可作为题注文字位置。支持直接简单域或可确认成对的复杂域、显式 S 前缀以及已有的题尾子图枚举。联合报告标注 `declaration_basis: saved SEQ + explicit Caption style`；自身编号不会当成正文引用，题名中的“see Table S2”仍单独核查。按期刊或已授权本地规范排版时，选择该题注类型对应的规则，不按正文样式擅改；原字段/书签和科学脚本仍受原有保护。

这不是新的通用文本匹配规则。普通段落以“Figure 7 shows…”开头、只有样式没有编号字段、用 REF 引用了别处的编号、标签/SEQ 类别冲突、仅见于删除内容或带隐藏/上标的编号、章节或未支持的域开关、表格目录外层复杂域、紧接的子图/区间等，不能凭这项证据建立新题注。数值仅是源文件中保存的字段显示值：不重算字段，不据此断言实物图件绑定、不授权按猜测替换图片，也不把这一排版习惯说成期刊强制要求。[Microsoft Word 题注说明](https://support.microsoft.com/en-us/word/add-format-or-delete-captions-in-word)。

**核对原生 Word 域而不是仅匹配文字**：例如“只读检查正文和 SI 的图注与交叉引用，核对 REF 域和书签，不改稿”，依次传入两份 DOCX。两份报告各自的 `native_word_references` 将同一文档主文档部件中的 REF/PAGEREF 定位到段落、书签和（若包含）SEQ；普通行内 REF 可比较已保存的域结果与书签文本。在当前文件主文档正文范围内未找到目标（`not_found_in_main_story`）、书签不唯一或保存结果不一致都会提示复核。目标也可能在同文件未检查的故事范围，如页眉、页脚；这不是全文件书签丢失或域一定断裂的结论。另一份文档的同名书签不能补救。PAGEREF 页码、位置类开关及复杂书签的结果不靠文字猜；本检查既不刷新域，也不证明 SEQ 编号重算无误、与作者意图一致或图像内容正确。原有 `citation_bindings` 仍然只是题注文字匹配；明确只查图注、不要查书签时不运行这项附加检查。

**两稿普通检查与单稿原生域核查可以同时要求。** 例如：“按 JACS Communication 投稿要求检查正文和 SI 的图号与题注，另核查 SI 的原生 Word REF 域与书签，不修改原稿。”两份报告均保留题注、文字引用及各自适用的期刊规则；额外的本地 REF/PAGEREF 审查只在 SI 运行。计划的 `native_ref_roles` 与结果中的 `document_scope.native_ref_roles` 列出实际选择；不把“保留这些域”或题注里的引号文字当成另一次审查。“不检查 SI 的书签”不同于“不检查 SI（整份稿件）”；后者不会变成两稿联查授权。如果另要求刷新域，只读报告不算完成，原件不更新。此操作不预测 Word 的页码或期刊是否接收。

一个容易漏看的反例：正文显示 **Figure S1**，SI 文本里也确有 Figure S1，但正文原生 REF 所指本文件书签只围住 **Figure 1** 的数字。题注检索可以为 exact_caption，域缓存也可以等于书签文本“1”；两者都不能证明跳转到 SI。对可核实的普通同类题注，新增 caption_series_mismatch，并列给出 literal_label（引用旁的字面 S 与缓存组合）和 target_label（本地题注的 S 与已保存 SEQ 编号组合），保留段落与书签名称。S 在书签内或外均可处理，但不把上/下标 S、书签名字或文件名当作编号证据。不自动改字、改域、重绑书签或接受修订。

**缓存相同，不等于字段仍有效。** 明确核查原生 Word 域时，检查其实际 `fldSimple` 或复杂域起始 `fldChar` 的 `w:dirty`（保存者指出缓存已失效）和 `w:fldLock`（不应重算）。对于可直接比对保存文字的本地 REF，还检查其书签内完整、独立、唯一的 SEQ，而不从正文和 SI 之间同名书签借结果。已标失效但文字相同仍保留 `cache_text_matches=true`，单列 `cache_marked_dirty`；无效布尔值是“状态无法确认”，不强行解释。只有锁定、或显式 dirty=false，本身不说明数字错。若同时存在缓存文字不一致、图/表类型不符或书签缺失，原告警与域状态提示都保留。
联合审阅显示哪份文稿的引用本身或书签内的 SEQ 被标记，以及受影响引用行中是否有锁，不是猜测应换成哪个图号。真实核查一次可加 `--audit-json new.json` 获取全量行/来源；短回执不会把待复核项抽入常规匹配样本。只锁未标失效的普通匹配行在全量报告保留实际锁属性，不被当作错误。此检查不把全局“打开时更新”、PAGEREF 的目标编号、外层 ADDIN、邻近域或已删除故事误认为该字段失效；不会自动刷新、解锁、接受修订或认证投稿。[微软字段失效属性](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.fieldchar.dirty)；[微软字段锁定属性](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.simplefield.fieldlock)。

**先排版，再核对产物。** 例如“先按 JACS 投稿要求排版正文，然后核查正文和 SI 的表注与 Word 交叉引用”。仍使用上面的新目录交付：只格式化主文，SI 保留原字节；核查对象是输出主文和 SI，不是排版前的旧文件。“随后和 SI 一起核查表号和 REF 域”可沿用前一步的主文，无须再建清单。明确核对原生引用时，报告除题注文字外，还按所指定的文稿列出 REF 缓存与本地书签证据；只要求保留或不核对书签不会开启这项附加检查。检查不同于刷新：另外要求刷新域、输出 PDF 或改写 SI 时，未绑定的操作不得默认为已完成。此流程不启动桌面 Word，不提供实际刷新或投稿合规证书。

## JACS Communication 联合审阅

例如“按 JACS Communication 投稿要求只读核查正文和 SI 的标题、摘要、图注、表格、原生 Word REF 域和书签，不修改原稿。”按正文、SI 的顺序传入两份 DOCX。检查 journal_scope 和 rule_coverage，另存完整审查记录。只有已识别的主标题才核对禁用词。摘要按多段合计，约 250 词为建议。2,200 词总限需另核实图中文字和脚注。按 [JACS 官网](https://researcher-resources.acs.org/publish/author_guidelines?coden=jacsat) 复核题注位置、表题、首次提及位置和图内标识。

如果联合排版因缺少适用的正文样式而停下，先交付只读检查。已有明确排版授权和独立样式时，用同一入口以原稿和已确认的 JSON 样式为输入另存候选 DOCX。再用候选稿和原 SI 重跑只读核查，核对两个文件的 SHA-256。不要将 Article 无模板排版套到 Communication。若要核对主图，另以候选稿和指定 PPT 按 [预览流程](peer-figure-sync.md) 生成审阅包。核对图内编号与题注，只有明确授权换图才继续写稿。

### JACS Communication：本地样式和投稿检查分开

需要同时排版和核查时，按正文 DOCX、不同的 SI DOCX、独立的本地样式 JSON 的顺序给文件，并在请求中点名样式。例：

```powershell
python scripts/scientific_ppt.py --brief --execute --request "用本地样式 style.json 排版正文，按 JACS Communication 投稿要求核查正文和 SI 的标题、摘要、原生 Word REF 域和书签，不修改 SI。" --source main.docx --source SI.docx --source style.json --output review-bundle
```

如 `{"roles":{"body":{"size_pt":12,"line_spacing":1.5}}}`。这个组合入口只收明确授权的角色排版属性，不加载继承文件，不接受布局、投稿规则或编辑操作。报告区分本地偏好及其指纹与 JACS 主文/SI 各自的核查依据。新目录内的 `main.docx` 是保留修订的审阅候选稿，`SI.docx` 与输入完全相同。没有替换图片、刷新域或运行 Word。后续换图仍按独立审阅流程绑定新候选的版本。

[ACS JACS 指南](https://researcher-resources.acs.org/publish/author_guidelines?coden=jacsat)区分投稿稿件与供审阅的标注稿。`submission_markup` 分开报告主文/SI 的跟踪设置、保存的修订元素（按类型、作者、所在部件）及批注数量；元素数并非 Word 界面的修订项数。已有修订不因关闭跟踪或切换「无标记」而消失，参见 [Microsoft 的说明](https://support.microsoft.com/en-us/word/accept-or-reject-tracked-changes-in-word)。本工具不接受、不拒绝修订；`no_detected_markup` 只表示检查范围内没有发现，不是可投稿证明。此核查也不能判断图内文字或替代人工核图。

**候选包先分清正文与 SI。** 两份 DOCX 按已说明的正文、SI 顺序提供，样式 JSON 仍需单独点名。如果顺序与明确的文件名角色矛盾（如先给 `SI.docx`、再给 `main.docx`），不自动交换，也不生成错标候选。使用上面的本地样式组合入口时，可在原请求开头加 `正文=main.docx，SI=SI.docx；`，此时两份 DOCX 可按任意先后附上。这也适用于明确点名的自定义名称，文件名区分大小写；两个文件同名、实为同一文件或内容完全相同、声明与明确的文件名身份相反时需复核。对于不透露角色的文件名，不从实验数值、题名或摘要猜测正文。新候选包中 `input_roles` 分开记录两份输入的文件名和 SHA-256，可与 `main.docx` 的排版来源及 `SI.docx` 的完整文件指纹对照；不能用这个记录证明稿件可直接投稿。

**按表序号排版前先确认定位。** 用“提取 Word 的全文结构和段落角色”读取 `table_position_review`（仅有风险时出现）。`first_unmapped_table_container.before_direct_index` 表示从哪个直接表序号开始，前面或目标位置有控件/未展开结构，不能把随后一张表当作目标；`tables_with_unverified_grid` 指出直接表中无法定位的行/单元格或结构修订。已有索引里的直接行数、列数不是这些表的完整可见网格证明。按用户明确提供的 `layout.tables` 规则设置三线表、重复表头和数值列时，或按表头核实后做原生表格编辑时，遇到这种情况不交付部分修改的稿件。稍后的未选控件或单元格中的嵌套小表不会挪动前面普通表的序号。请在 Word 内核对实际表与修订，再手工处理，或提供经作者确认、目标结构明确的另存副本。工具不会自动解除控件、接受/拒绝修订，也不把三线表当作所有期刊的强制规则。

**多节长稿：指定节并不等于独占页眉/页脚。** 上述 `header`、`footer`、`page_number` 针对所列节的默认类型，不同时授权首页、偶页或后续未列节。若旧稿“链接到上一节”，先按保存的内部关系定位：已经有完整的目标文字或所需页码域时不为了这条要求断开继承；只在末节加页码不会给之前的空白节产生页脚。明确独立目标仍可追加文字，结构复杂的既有段落/表格后另起段落；若需断开一个含图、域、修订或多段标签的继承来源，不将其当成普通文本丢弃。多个显式引用共用普通、无关系和持久 ID 的单行部件时，可只给目标默认引用创建私有原生副本。若仍会传到未授权节，或无法安全区分关系/分节修订，直接不交付候选，不悄悄重连未选节；需要整组变更时明确列出相关节的相同规则，或由作者在另存副本中手工核对分节链接。保存后按节及默认/首页/偶页三种已存引用复核；`layout.section_story_scope` 是保存结构的检查结果，不证明实时页码或所有分页视图。[Microsoft：HeaderReference](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.headerreference) · [python-docx：继承页眉和页脚](https://python-docx.readthedocs.io/en/latest/user/hdrftr.html)

**独立子图题注和数字 REF。** 若作者明确核查原生域，正文显示的 `Figure 3a` 可以在文字目录找到正确的 3a，却通过数字 REF 实际指向独立题注 `Figure 3b.`。数字缓存和书签文本都等于 3，并不能证明这个落点正确。对于显式 Caption 样式的 Figure/Scheme 题注、同一段内的普通数字 SEQ/REF，以及两处紧邻的单字母（在域外，后接明确的标点，或在引用段末），`caption_panel_mismatch` 单列所示标签、所指题注和本地段落；一致的 REF、普通父题注加 (a)/(b) 枚举、范围/列表或不确定的格式不会据此报错。这是对保存文字与链接落点的提示，不猜测图中内容或自动更换书签。

**表格里的标题不等于文稿标题。** 提取前置信息或按期刊核查时，表格数据中的 Title / Abstract 样式和“Abstract:”等前缀不参与文稿标题禁词、摘要词数等判断。若只有排版表格里的候选，需要作者核对具体单元格，不把它自动判为缺失、超限或合规。若联合排版明确指定的本地样式只在表格里有该前置字段候选，不会部分生成审阅稿。原始表格、单元格角色、图注和交叉引用仍可单独检查。

**多轮修订的样式身份。** 排版新建的段落样式会同步登记到正文原已关联的 Word 效果样式表（如有），保留各表既有样式、视觉效果、依据的样式与文件其他部件。这样后续逐字修订能在两份已保存的样式定义中核实同一段落；不会把缺定义当成普通基线，也不会为未关联的样式文件补写内容。若依据样式缺失、歧义或外链，不生成无法核验的候选稿。不刷新域、修改 SI 或以此证明 Word 屏幕/打印呈现。

**小标题属于所在的原生文字范围。** 研究表中的 “References” 列名不把表格后的正文步骤变成参考文献；参考文献章节中某个单元格的 “Results” 也不结束正文的参考文献范围。需要结合编号判断时，保留单元格内的局部章节状态，不能改变兄弟单元格或外层正文。带明确文献样式、原生文献域的条目按原有规则处理。此区分也用于本地排版候选：正文样式不因表内章节词而误用于真实的编号文献。

**带括号的公式引用。** 正文的 `Eq. (1)`、`Equation (S2)` 跟公式题注匹配，不会因为同号图或表存在就算找到；`Eqs. (S1)–(S3)` 可核对同一系列的有界范围。未匹配表示未定位到所识别的公式题注，不等于文中没有数学式；不把裸的 `(2)`、数学操作数或文献域缓存当成本稿公式。若另查原生 REF，还区分数字缓存一致与落点正确：例如字面 `Eq. (1)` 指向本地 Table 的 SEQ 1，会标出类别不同，而不是重绑书签。只核对已保存的编号，不验证等式、图片或域刷新。

本地样式联合流程可明确写“只排版正文的图注”（或“表注”），前提是指名的独立 JSON 只有 `Figure`（或 `Table`）这一角色；多出正文等规则不执行。可接“按 JACS Communication 投稿要求核查正文和 SI 的图号、表号与公式编号，另核查正文的原生 Word REF 域和书签，不修改 SI。”本地偏好不是期刊强制要求；另行核查的 REF 仅在指名的文稿运行。

**从摘要正文而非标题页开始逐行编号。** 如果作者已核对目标刊、稿型、阶段和主文规则，可以附主文与一个独立的规范 JSON（可另附明确命名的 SI.docx，仅保护，不修改）。例如如下结构；此处站点及名称只是格式示例，不是任何刊物的投稿要求。

~~~json
{"schema":"scientific-manuscript-spec-v1","name":"My verified article scope","roles":{},
 "provenance":{"journal":"Verified target","article_type":"Article","stage":"initial","part":"main","url":"https://example.invalid/confirmed-guide"},
 "layout":{"line_numbers_from":{"after_heading":"Abstract","paragraph_prefix":"Background and Aims"}}}
~~~

统一入口可请求：`按我附的期刊规范排版这篇 Word 主文，只改行号：从摘要正文的“Background and Aims”段开始连续逐行编号，前面的标题页和摘要标题不编号。其余格式、文献域、公式、图和 SI 保持不变。` 用中文双引号或英文双引号包住段首；其他已核标题可用 `从“标题全文”标题后的“段首”段起连续逐行编号`。这不是按刊名猜稿型；原生 w:lnNumType 和前文段落排除须同时检查。若继续沿用只列节的旧 profile，其中所有节必须恰好覆盖起首段所在节直到主文末、每行计数且无额外布局改动。新副本含本次段落/节属性修订，接受后保留编号、拒绝可还原原属性。预先存在的修订、隐藏/不唯一或不紧邻标题的定位、后文段落直接或继承的行号抑制均不强行覆盖。Word 标准不把表内每行、文本框和页眉页脚逐行编号；需在目标 Word 版本复核最终分页。
