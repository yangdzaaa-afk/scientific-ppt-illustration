# 科研图稿与论文联动

以最新 PPTX 和作者确认的供图为输入。更新数据时，先在 Origin 副本中用现有 `origin_figures.py build` 准备可编辑供图。面板位置和图源分别使用 PPT 对象键与内容指纹。正文与 SI 使用独立的 DOCX 输入。

~~~powershell
python scripts/figure_revision.py request.json new_revision
~~~

~~~json
{
  "base": "main-figures.pptx",
  "donor": "updated-plot.pptx",
  "panels": {"3/kinetics": "1/new-plot"},
  "preview_slide": 3,
  "documents": {
    "main.docx": {
      "source": "manuscript.docx",
      "image": {"part": "word/media/image4.png", "expected_sha256": "<existing media hash>"},
      "replacements": [{"find": "Figure 3. Original caption.", "replace": "Figure 3. Updated caption.", "expected": 1}]
    },
    "SI.docx": {
      "source": "supplement.docx",
      "review": [{"find": "10 mV", "expected": 1}]
    }
  }
}
~~~

- `chemdraw` 用现有框的键绑定供图路径 `donor`、供图对象键 `drawing` 和核验规则 `expected`（例如 SMILES）。可用 `expected_ole_sha256` 锁定当前结构，沿用原框位置并按比例缩放。
- `panels` 接受普通面板映射或带实测矩形的 Origin 替换映射。可用 `pins` 按目标键指定旧 OLE 内容指纹。若已准备原始数据和 Origin 构建配置，用 `origin_build: {"config": "build.json", "keep_projects": true}` 代替 `donor`，同一命令会先用 Origin 建立供图，可输出对应 OPJU。构建中另行引用的数据依赖可加到 `origin_build.inputs`。`native_edits` 接受局部编辑操作数组，例如同步更新该页的子图标签。
- Word 插图可以使用包部件名，也可以用包围嵌入图片的 Word 书签定位。原生题注、公式、三线表、变更核查及学术汇报入口见 [论文对象、核查与汇报](manuscript-objects.md)。
- `preview_slide` 选择一张完整 Figure，Windows PowerPoint 输出 PNG。Word 的现有 PNG 必须唯一引用且比例兼容。插图可与明确授权的图注、正文修订一起应用，沿用原尺寸和裁切。
- `review` 把配置中声明的样品名、数值或条件的命中次数记录在 `revision.json`。存在差异时仍可交付修订稿。科学结论由作者确认，脚本只应用明确写出的替换规则。
- 纯核查文档记录于报告。带修改的文档输出到同一新目录。报告保存源文件指纹、Origin 前后指纹和已修改的文档部件。
- [局部编辑](local-editing.md)的 `atom_rgb`、`group`、`fit_mm` 和 `ungroup` 可放入 `native_edits`。修订报告会记录对象 ID，以及相应的材质基色、成员 ID 或组框变化。

## 论文语义索引与格式检查

在跨文件改稿前，可以先运行[论文语义索引与格式检查](manuscript-semantics-lint.md)，记录正文、SI 和图稿中的对象角色、表格结构、题注编号与正文引用。该步骤只读，不会改变原稿。

## 按面板身份核对图注和 SI

把[现有 Figure 重排](local-editing.md)操作写入 `native_edits`，指定同一页 `preview_slide`。在每份文档中按需加入下列配置。例子只做核查。

~~~json
{
  "documents": {
    "main.docx": {
      "source": "main.docx",
      "panel_review": {"bookmark":"rde_figure","mentions":{
        "cold":"({mark}) O2 scans at 5 °C",
        "hot":"({mark}) O2 scans at 25 °C"
      }}
    },
    "SI.docx": {
      "source": "SI.docx",
      "panel_review": {"mentions":{"cold":"runs 0026–0029 at 5 °C (Figure 1{mark})"}}
    }
  }
}
~~~

`mentions` 用主对象名绑定作者给定的短语。脚本按对象 ID 回读最终标签，把一个 `{mark}` 替换为实测字母。带书签时只核对对应 Figure 题注，省略时检查可检索的 Word 文字。每个短语预期命中一次。面板标号重复、书签缺失、漏写或重复提及等情况记入 `panel_checks` 和 `review`，不阻止输出。只检查声明的映射，建议短语包含温度、样品或运行编号，避免其他段落偶然命中。 面板引用更改时保留同一原生文字片段的 Word 格式修订身份；如样式顺序的实际重排必须拆开非相邻片段，仅为新增修订副本生成不重复 ID，保留原作者、时间和先前格式。图片、原生上下标、OMML 与 Zotero 域不作平面化替换。

文档可另给 `manuscript_edits`，使用[论文对象编辑](manuscript-objects.md)相同的 JSON。先完成明确指定的图像和文字替换，再处理原生公式、题注、引用和表格，最后对修订稿做核查。只读核查不会产生额外的 Word 副本。对照来源时用 `manuscript_review.py` 复核量值，确认科学结论仍成立后再修改相关表述。

## 将同一 Figure 同步到已有汇报

在 `documents` 中另加一个 PPTX 文件，例如下例。指定 `preview_slide` 后，脚本将同一次导出的 PNG 分别放入 Word 和汇报。也可以按绑定从头[编排学术汇报](research-talk.md)。

~~~json
{
  "talk.pptx": {
    "source": "previous-talk.pptx",
    "image": {"slide":1, "name":"RDE overview", "expected_sha256":"<旧图片字节的 SHA-256>", "fit":"contain"}
  }
}
~~~

按实际页序与名称选择嵌入图片。Word 正文也可按绘图名称 `name` 或书签 `bookmark` 定位。重复使用同一张图片时在 `image` 中加 `"isolate":true`，仅给选中对象建立单独引用。保留其他页、演讲者备注、动画和 OLE 数据。默认要求同格式、相近宽高比。`fit: "contain"` 可将新图等比放入原框并居中，限未裁切、未旋转且没有关联连接线的顶层图片。若整图需要带回可编辑数据，可在学术汇报里另放单独的 Origin 面板。

多次修订可用 `manuscript_review.py --previous` 对比前次来源快照。若绑定面板消失、内容变化或 Word 编号变化，报告会提示复核。根据上一次的 Origin 内容指纹列出同内容的候选位置，保留作者原有绑定。多份拷贝、重名或图源变化时，按运行编号和实验条件核对后再决定采用哪个对象。

需连续维护同一套稿件时，使用[多轮改稿](paper-series.md)按实验身份关联原生图、图注、SI 和各份汇报。每轮记录来源指纹、已改部件和仍待作者核实的科学问题。用同一核查表按当前面板字母检查实验条件。

保存本轮版本后可运行[综合审计](document-audit.md)。它汇总主图和正文变化，并把上轮遗留的科学复核编号带入本轮。正文和图稿的文件相同性另有字段，便于区别原样复用与已检查范围内无差异。

## 开发优先级

- P0 先做好给定数据的出图质量，重点改进 Origin 曲线与标注、[VESTA 构型批量出图](vesta-si.md)、论文尺寸下的可读性、跨面板比例、留白和视觉层次。
- P0 支持高频改稿，精确修改已有 PPT 对象，稳定保留其他对象；将定稿插入正文和 SI，优先复用未变图稿和宿主会话。
- P1 深化跨组连接线、SVG/EMF、实验装置、显微图、反应路线和目标期刊风格。加强增删子图后的题注、目录与引用联动。
- P2 扩展图文摘要、汇报与动画。保留已有的文档检查工具供明确请求时调用。数据审查、实验归属判断、原始数据反查与投稿目录清理不作为绘图开发目标。

## 已有能力与使用边界

| 阶段 | 已有流程 | 仍需逐稿判断或扩展 |
| --- | --- | --- |
| 1 图稿质量与版面 | [已有页重排](local-editing.md)支持跨栏、嵌套子布局、局部放大、共享图例保留、固定对象相交提示和印刷字号估计。[显微图](micrograph-scale.md)可按已知标定更新原生比例尺 | 手工确认特殊形状、实际可见遮挡、显微图标定及图例与数据系列的对应 |
| 2 原生局部修改 | 单原子改色、跨页样式学习、层位、[附着连接线随组件局部移动](native-connections.md)、有限几何操作、[标注重建](figure-reconstruction.md)、[EMF](emf-native.md) 和 SVG 转换。[Word](word-revisions.md) 支持表头合并、跨页、样式、批注与审稿回复、独立多行公式。支持编号域、引用和[文字修订](tracked-edits.md) | 跨组连接线、受限矢量子集、复杂合并格、任意自由曲面的布尔运算及特殊域需单独处理。长公式按科学推导手动指定分行 |
| 3 数据与图稿联动 | Origin 构建或供图、[已有 OPJU 曲线定向换数据](paper-series.md)、ChemDraw 替换、原生重排、正文与汇报换图、SI 面板与指定量值核对 | X 网格或行数变化、多个数据集联动、拟合或峰统计的影响需另行核查。复制和重建面板后核实对象身份与数据源 |
| 4 论文辅助核查 | [科学核查](scientific-review.md)覆盖样品名、部分单位及条件、FE 和摩尔收率与选择性、引用域、原生公式结构、显式色彩。[PDF](pdf-review.md) 可提取可访问资源、对照 Word、检查清晰度和恢复原图 | 核对电子数、计量基础、不同电位参比、排版造成的误报及科学结论。按具体期刊复核 PDF 合规性 |
| 5 学术汇报与回复 | [论文绑定表](research-talk.md)可用于文献、组会、开题和答辩，复用指定母版、书签、来源与图页。已有逐次出现和原生运动路径 | 论证主线、图注、答辩结论和审稿回复由作者决定。每份汇报在目标宿主核对动画与换行 |

回归时覆盖多轮换序、手工改名、正文修订、重复引用、原生对象指纹与 PDF 图框。保留复杂合成路线、图文摘要、实验装置、计算化学和显微图作为视觉验收方向，外部参考图只作为设计参考。新增能力应继续复用现有科研入口，按需加载。

## 跨文档更新的写入守卫

- 读取前与写入前检查 `~$` 锁文件与文件占用，目标仍被 Word/PowerPoint 打开时直接拒绝并给出明确报错，不产生半写文件。
- 修订报告的 `changed_parts` 按源文件与结果文件的真实 zip 成员逐一比对（含 `docProps/core.xml` 与被隔离的媒体），只报实际变化的部件。
- 同一图片资源被多处引用时，仅给选中对象建立独立引用需在绑定中写 `"isolate": true`，否则拒绝并提示先隔离；替换导致宽高比变化时需重新排版，不自动拉伸。Word 中经裁剪的图片替换保留其裁剪框。
- 更新只作用于绑定目标：Origin 工程、指定原生 PPT 对象、指定 Figure 面板、正文/SI 图片或旧汇报中登记的同源对象；未指定的页、备注、动画、OLE 数据和其他图片保持不变。写入前核对最新文件指纹，陈旧 pin 或已被人工修改的文件不覆盖。
- 暂不支持：裁剪后再改宽高比的多副本、同一 base deck 多页共用一张图、按文档分别指定导出分辨率；这些情况保留原绑定并列入复核。
- `office_session` 与 `origin_session` 的同线程嵌套会话复用外层宿主，不重复启动或退出软件。


**直接换一幅 Word 原图：** 同时提供一份 DOCX、一张与原图同格式且宽高比相符的 PNG/JPEG，指定新的 DOCX 输出，例如“把 Word 图 1 换成这张新图，保留图注和交叉引用”。以主文可验证的一个阿拉伯编号 Caption（可含已缓存 SEQ Figure）及紧邻的单幅普通内联图确认实际图位；不用图片文件名或正文中的 REF 猜测。如果同一源图还被其他位置复用，只隔离本处，不改其他图片、裁剪几何、正文、既有图号/字段。相邻有多幅画、浮动对象、缺/重图号、图注或 REF 有歧义、图像格式或宽高比不适配时不写候选。此操作既不重排版，也不刷新 Word 域；复杂已注册的 Word/SI/PPT 联动仍用 paper_series。

此入口只处理普通无宏且未签名的 DOCX，不会绕过已启用的 Word 文档编辑保护、解除保护或处理 VBA。

**图片显示名重复时也不必重命名。** 例如 Word 图 1 和图 2 都叫“Picture 1”。如果题注编号、与图片的相邻关系以及唯一普通内联图都已核实，统一入口还会读取 `word/document.xml` 中该图 `wp:docPr/@id` 的数值，使用“精确显示名 + 唯一绘图 ID”绑定该次出现，而非按“图片 1/2”的列表顺序、文件名或共享媒体路径猜选。计划与执行回执的 `drawing_id` 是源文件的绘图元数据，不是论文图号。两幅图共用 PNG 时只分离选中的引用；各用不同媒体时不动邻图的媒体。仅适用于可验证的普通内联 PNG/JPEG；重复/不明 ID、图注归属不明、锁选/隐藏或域缓存管理的图均不自动换。换图不等于重新生成原生图表或刷新 REF 域；其它文档联动、按名称定位仍须满足其各自原有规则。[Microsoft 的 Word 绘图非视觉属性说明](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.wordprocessing.docproperties?view=openxml-3.0.1)。

**整图与子图区分：** “把 Word 图 2 换成这张新图”不能用 `Figure 2(a).`、`Figure 2 (a)…` 或 `Fig. 2b.` 证明紧邻的图片是完整图 2。即使另有名为 Figure 2 的幻灯片、图 2 的书签或正确的 REF 缓存，也不会用整张图覆盖疑似子图。明确的整图题注如 `Figure 2. (a) 样品；(b) 对照。`、`图 2：…` 仍可使用。未分隔的整图图注与单面板标号有歧义时，请核对实际图位，不自动改写图注、拼接面板或删除交叉引用。

**按图号换图还要核对数字本身。** 举例：题注保存的是“Figure 1”后跟一个继承上标样式的“2”，不是可直接授权换图的普通 `Figure 12`。隐藏数字、未知基线或不一致的 Word 样式表也先复核；另一个题注可能显示成所选编号时，不因旁边恰好有一张普通编号的图就任选。验证针对图号和分隔符，不要求整段题注都是无格式文字：正常着色/加粗的普通数字，或图号之后的科学上下标，不会仅因此被拒绝。不改样式、不“纠正”图号，不刷新引用。注册主图及 Word/PPT Figure/Scheme 绑定仍需分别通过原有的图位和审阅检查。

按编号换正文图片时，题注书签的 REF 缓存数字相同还不够：例如正文写着 `Table `，其后的 REF 显示 `2`，实际书签却指向 `SEQ Figure` 的 `2`，会在写候选前停下。也核对可确认的普通/S 系列冲突，以及该书签相关域的明确 dirty 或不明标志。只查看所选图注的绑定；另一幅图的待核项不据此阻止本次换图，也不据此修正它。不重新计算页码；仅锁定并不等于缓存陈旧。

**只换补充材料的 Figure S2：** 提供目标 DOCX 和一张同格式、同宽高比的新 PNG/JPEG，指定新文件，例如“把 SI 中的 Figure S2 换成这张新图，保留图注和交叉引用”。普通 `Figure 2` 和 `Figure S2` 是两个编号；支持原生 Caption 的明确整图标签，含字面 `S` 后接普通、已缓存的 `SEQ Figure`。不从 `SI 的图 2`、子图、未核实的隐藏 S 或陈旧的图号/关联 REF 猜整图。请求只写“Word 中的 Figure S2”时，单一 DOCX 可直接定位，双稿不自动猜哪一份。

同时附上正文、SI、新图时，必须点明只改哪份；标准文件名 `main.docx` 和 `SI.docx` 不靠附件顺序区分。任意文件名可逐字声明：“正文=paper-A.docx，SI=extra-B.docx；把 SI 中的 Figure S2 换成这张新图，正文不动”。预检回执列出目标文件、完整标签、物理绘图 ID 和只读配套稿哈希。只输出一份新的目标 DOCX：不改写另一份、不复制为新版本、不跨稿刷新书签或 REF，不运行 Word。
