# 按实验身份维护多轮论文改稿

同一张 Figure 在正文、SI 和多份报告中反复改动时，给每个面板分配稳定的实验键。首次从原始数据核对样品、条件、运行编号与图内文字，尤其检查历史对象名与实际内容是否一致。图内标签字母和选择窗格里的名字都可能改变。

统一入口中，“修改 Figure 1 后同步正文和 SI 的图注和面板引用”与“把 Figure 1b 替换成新的谱图，再更新正文与补充材料的图注和交叉引用”都使用已有的登记系列与变更。传入现有 `series.json` 和本轮变更，不再另建工作流。只有实际修改图稿并明确要求更新两个 Word 文档时才采用此识别；只调图注格式、只审查或明确不联动不属于此入口。登记范围若还包括汇报稿，本轮不会替用户替换汇报。宿主和指纹校验不变。

**编号不是幻灯片页码。** 明确选择编号图稿时，统一入口在渲染、写候选前核对当前登记主文 DOCX 内绑定的题注：优先用既有题注书签，未绑定题注时仅接受指定图片唯一相邻的 Caption 样式段落。可读普通 Figure／Fig.／图＋阿拉伯编号或普通 SEQ Figure；无法证明、号码冲突、来源过期或提述实体不清时停下复核，不在全稿搜一个相同数字代替。SI 使用自己的编号，不需要与正文相等。无明确编号时沿用既有绑定。

**指定子图时核对当前字母，而不是沿用旧字母。** 如“把 Figure 5b 替换成新图，再更新正文和 SI”，单子图联动先验主文 Figure 5，再从已登记幻灯片的原生标签找到当前 b 对应的实验键。变更文件只给该键的一项 `artwork`（下例择一）；错键、多目标、混入重排/配色/其他编辑或未声明的文档不写候选。只把“同步正文和 SI”这类明确的文档列表作为授权；“SI 保持不变”或示例中的 SI 不是联动目标。若登记包含未获授权的文档则停下，不改它。已批准换号或重排后使用最新登记。源文件 SHA 和目标内容前后指纹、稳定的页/图框/标签 ID 见 `changes.json → figure_identity.panel`；各份 `documents → figure_image` 报告实际绑定图片的位置和前后媒体指纹。这是已提供图稿版本的替换，不重算原始数据，也不自动改写科研解释或 REF 域。需要批量改稿、从原始数据重绘或更换 Origin 图时使用对应的显式登记流程，不把一般变更计划当作单子图授权。

## 只换一个面板并同步正文、SI 和汇报

登记后，`paper_series.py step baseline.json changes.json revised` 的 `changes.json` 可以只列要替换的实验键。下例的 `shell` 是顶层 PNG 图片，`pathway` 是独立的原生组。只改其中一项时删去另一项即可。相对路径按变更文件定位。

```json
{
  "artwork": {
    "shell": {"image": "layer-v2.png"},
    "pathway": {"native": "mechanism-v2.pptx", "source_slide": 1, "compact_native": true}
  }
}
```

- 图片沿用 PNG 或 JPEG 原格式及宽高比。共用媒体时只拆出指定出现位置。确需改变宽高比，可对未裁切、未旋转、没有连接线的独立图片指定 `"fit":"contain"`。
- 原生组保留外框、顶层 ID、名称和层级。导入指定幻灯片中的独立原生图形，在内侧等比缩放并居中，重连内部连接线。优先按唯一语义 ID 匹配旧子对象，再使用唯一名称。仅有独立图形的源页可用，不能包含链接、位图、占位符、动画或 OLE。主题继承按目标稿处理，需检查实际字体和颜色。保留原生组外的手工标签。要改组里单个对象时优先用 `native_edits` 或机理 `refresh`。
- `source_sha256` 可选，用来锁定指定源文件。登记时自动记录可替换图片和原生组内容指纹。若该面板已被手改，先检查并登记认可的新版。其他面板仍可正常改稿。无变化的同源图片或已登记的同源原生页可复用已有预览。变更时只导出登记的那一页。
- `layout.flow="publication"` 的 `evidence_layout` 使用登记的实验键作为 ID，自动解析改名后的对象。`order` 显式指定的顺序优先。组图规则见[印刷排版](evidence-layout.md)。

只操作 PPTX 时，先执行 `python scripts/edit_native.py inventory figure.pptx --slide 1 --panel-hashes` 获取目标的 `expected_sha256`。在 `figure_revision.py request.json revised` 中提供 `base` 和 `artwork`，把上例的键改为 `1/对象名`，在各条内补充 `expected_sha256`。省略 `preview_slide` 就不启动 Office。只提供独立 PNG 的面板属于 Rendered，原生图形组属于 Native，组合图版属于 Hybrid。

### Incremental artwork replacement

Use registered experiment keys for `paper_series.py step`. Replace just the specified PNG/JPEG occurrence or import an independent slide into an existing native group. Shared pictures are isolated. Keep the raster format and aspect ratio, or request `fit: contain` for a plain uncropped picture. The native group's ID, outer window and stacking position stay fixed. Unique semantic IDs or unique shape names retain child identities and internal connectors are rebound. The donor must contain independent native drawings without embedded media, OLE, external links, placeholders, slide backgrounds or animations. Inherited styling uses the destination theme.

Optionally pin `source_sha256`. Register the approved version again after manual changes to target content. Unrelated revisions remain possible. Evidence descriptors in a series refer to stable experiment keys and explicit order takes precedence. For a PPTX-only edit, use the inventory command above, then supply `base` and `artwork` keyed by `slide/name` with `expected_sha256` in each entry to `figure_revision.py`. Omitting `preview_slide` avoids Office startup.

### Windows 快速交付

```shell
python scripts/paper_series.py step baseline.json changes.json revised --quick
python scripts/figure_revision.py request.json revised-single --quick
```

Windows 下，`--quick` 会等到预览、文档联动、原件复核和整轮文件发布完成才返回。独立工作进程继续关闭自有 PowerPoint，返回值中的 `report` 指向本轮详情。`ready_seconds` 只计工作进程内的就绪时间，不包含启动该进程的耗时。下一次启动 Office 前核对 `cleanup_file`。空文件表示清理尚未确认，`cleanup=complete` 表示完成，`failed` 需要查看错误。普通同步命令会等待清理结束。

On Windows the optional `--quick` flag returns after publishing the complete revision. The worker keeps ownership of PowerPoint through shutdown. Read `report` for the full result. The worker's `ready_seconds` excludes process launch. Check `cleanup_file` before another Office job. An empty receipt is pending, `complete` confirms cleanup and `failed` carries the error. The default command waits for shutdown.

## 登记当前版本

下例的 `cold` 和 `warm` 各指一张顶层 Origin 原生图。图题是独立文本框，以字母开头。常规形状、组或图片也可用作面板。附属对象填 `also` 名称列表，跨栏和另起一行分别使用 `span` 和 `break_before`。在 `recipe.json` 同目录解析素材路径。

~~~json
{
  "base":"figure.pptx", "slide":1,
  "panels":{
    "cold":{"name":"Run26","label":"Title26"},
    "warm":{"name":"Run58","label":"Title58"}
  },
  "layout":{"columns":2},
  "semantic_palette":"palette.json",
  "documents":{
    "main.docx":{
      "source":"article.docx","image":{"bookmark":"plot3"},
      "links":[{"bookmark":"fig3","reorder":true,
        "mentions":{"cold":"({mark}) O2 at 5 °C.","warm":"({mark}) O2 at 25 °C."}}]
    },
    "SI.docx":{"source":"SI.docx",
      "links":[{"mentions":{"cold":"Run 26 (Figure 3{mark})","warm":"Run 58 (Figure 3{mark})"}}]},
    "talk.pptx":{"source":"meeting.pptx",
      "image":{"slide":1,"name":"Overview","fit":"contain"},
      "origin":{"2/Cold data":"cold","2/Warm data":"warm"}}
  }
}
~~~

`semantic_palette` is optional. It points to a result from
`semantic_palette.py` relative to `recipe.json`, pins the source, and carries
the entity colors and visual encodings into `series.json`. A later step can
submit another palette result with the same field. The report records the
before/after mapping for review and labels this metadata update explicitly.
This field does not recolor existing slide, Word or OLE objects by itself.

`image` 指向一张已有整图。Word 用包围图片的书签或正文绘图名称 `name`，PPT 用页号和图片名称。共用同一媒体时可加 `"isolate":true` [单独替换选中位置](office-provenance.md)。`origin` 指向需要跟随主图的原生图表，首次同步也会替换绑定位置内容不同的图。登记前先确认该对应关系。每份文件可有多组 `links`。

~~~powershell
python scripts/paper_series.py register recipe.json baseline.json
python scripts/paper_series.py inspect baseline.json
python scripts/paper_series.py step baseline.json 01.json round-01
python scripts/paper_series.py step round-01/series.json 02.json round-02
~~~

## 从正文与 SI 自动绑定颜色

完成登记后，在改动 JSON 中用 `{"auto_bind_manuscript":true}`，可同时给 `word_styles`。通过统一入口执行“全文科学实体自动识别并自动绑定配色”，输入登记文件、改动文件和新目录，加 `--allow-host`。扫描正文和 SI 的段落证据、化学式、登记别名、样品名称，匹配目标页有明确 RGB 填充的原生形状名称、文字、替代文字以及 Origin 工作表列长名。在现有色板中匹配，或按命中实体生成色板。歧义对象保留原色。查看 `changes.json` 中的 `manuscript_bindings`，逐项检查来源和漏配项。不要和手动绑定同时请求。

## 原生图表和嵌入工作簿的来源变化

主对象是原生组、或 `also` 明确登记了图表/组时，登记会沿该组内实际的原生图表框和关系读取内嵌 XLSX。以后核查 `detected` 中的实验键、稳定页 ID、主框和图表框 ID、组路径及变化分量；换表、只动图表缓存、移动到另一组、共用同一图表部件的多个登记对象，意义不同。发现变化或归属不明时先核实，再登记认可的版本；普通联动不会把这种变化自动推入 Word。旧登记没有子图表基线时不倒推。正文/SI 中列出的是登记的整图图片供复核，不证明某张渲染图对应某次测量；也不按附近未登记的形状猜归属，或从 XLSX 指纹推断哪个数值改过。该检查不启动 Office/Origin。

## 逐轮改动

`01.json` 给出改名、新顺序和一个 Origin 供图位置。只换一张图时仅保留 `donor` 和 `panels`。参照[供图流程](manuscript-workflow.md)从原始数据准备原生图，供图文件相对本轮请求定位。长宽比变化时等比放入原框，另行检查绘图区、字号和边距。

~~~json
{
  "rename":{"cold":"Oxygen_0026"},
  "rename_labels":{"cold":"Oxygen_0026_title"},
  "order":["warm","cold"],
  "donor":"updated.pptx","panels":{"cold":"1/Oxygen"}
}
~~~

- `order` 须列全本页登记的键。它或 `layout` 会触发重排与重新标号。局部改色、标签或线宽用[原生编辑](local-editing.md)的 `native_edits`，位置选择按改名和重排后的状态填写。ChemDraw 沿用单轮流程的 `chemdraw`。图稿更改时需要可用的渲染宿主。
- 每个匹配模板写一个 `{mark}` 和足够唯一的上下文。Word 用正文和表格的可编辑片段，书签限制到所在段落。PPT 只查幻灯片。普通引用仅改字母，Word 图注的 `reorder` 仅在同一书签所在段落内、各片段间只有空白时按完整短句重排。域、修订和受保护片段可能无法匹配。找不到或多处命中时保留该组内容与上次标号，在 `changes.json` 查看提示，核实后修正绑定或文字。
- 面板引用如 `Figure 1{mark}` / `Figure S1{mark}`，数字部分可以是本工具 `manuscript_objects.py` 生成的 Word 简单 `REF` 域；只在其缓存与同一文档、唯一书签包住的 `Figure` 前缀和 `SEQ Figure` 缓存完全匹配时，以它为只读定位上下文，改紧随域后的普通面板字母。不会改写域或重算图号；复杂域、域内字母、脏缓存、保护文字和歧义项保留人工复核。该边界不适用于以域为一部分的图注片段重排。
- 允许已有对象改名和普通文稿编辑。脚本按幻灯片及形状 ID 跟踪，核对类型、标题、字母、Origin 内容及指定插图指纹。对象重建、手工换图、重命名汇报中的目标框等应重新核实并登记。重新登记前单独保留未决复核项。ID 被复用时仍需看图确认。

`02.json` 只修改稿件。图稿和渲染图的指纹一致时直接复用。对文字的直接替换用 `replacements`，需要保留痕迹的修改按[Word 修订](tracked-edits.md)填写。

~~~json
{"documents":{"main.docx":{"manuscript_edits":{
  "tracked_edits":[{"anchor":"The comparison in","replace":"The comparison shown in"}]
}}}}
~~~

## 替换已有 Origin 工程中的一条测量曲线

本轮请求用 `origin_data` 按稳定面板键选图。示例见 [定向更新和量值复核](../examples/origin_panel_update.json)。`project` 指向和当前嵌入图对应的独立 OPJU，`graph`、`book`、`sheet`、`x`、`y` 用 Origin 短名称定位，`dataset` 使用图层中的数据集名称。已有供图的 `donor` 和定向更新分轮提交。

- `data` 为带表头的两列 CSV 或 TSV，沿用现有曲线的 X、Y 单位。X 值、行数和采集顺序必须与现有曲线完全匹配。每个面板指定一个可直接写入的测量 Y 列。源图和当前嵌入图的曲线及已核对样式必须一致。共享给其他图页的测量列、公式列、变动的 X 或行数需另行准备供图。
- 图层、坐标范围、曲线绑定和已核对样式沿用原图。更新后的图放回原框。新目录的 `origin-projects/` 保存可再次编辑的 OPJU，`changes.json` 按面板键记录文件名、指纹和变动点数。登记的正文插图、汇报图片和原生 Origin 面板走已有同步流程。
- 可用 `claims` 指定待核查的测量值。每项的 `row` 从首条数据起计为 1，`unit` 是 Y 的实际单位，`tolerance` 用该单位表示。Word 观察位置沿用[量值核查](manuscript-objects.md)的正文前后缀或顶层表格坐标，支持 `{mark:面板键}`。报告列出旧值、新值和每份文档的实际读数。超出容差、单位不匹配及定位歧义进入 `pending`。
- 运行需要 Windows 桌面 Origin 和 PowerPoint。数据核验覆盖选定曲线、相邻曲线、保存重开和 OLE 回读。用导出页核对固定轴范围内的可见曲线。科学表述仍由作者审定。[Windows 实测记录](../assets/validation/origin-panel-data-windows-20261222.json)

## 核对正文、SI 和来源

以[原有核查表](manuscript-objects.md)为基础，在 `bindings.json` 中把文档来源写成登记的输出名，`origin` 写实验键。量值观察位置的 `prefix` 和 `suffix` 可用 `{mark:cold}` 跟随当前面板字母。外部来源相对核查表定位。

~~~json
{
  "sources":{"conditions":"conditions.xlsx"},
  "objects":{"oxygen":{"inputs":["conditions"],"origin":"cold",
    "word":{"document":"article","bookmark":"fig3"}}},
  "documents":{"article":{"source":"main.docx"},"supplement":{"source":"SI.docx"}},
  "quantities":[{"id":"temperature",
    "reference":{"source":"conditions","sheet":"Runs","cell":"B2","unit_cell":"B1"},
    "observations":[{"document":"supplement","prefix":"Run 26 at ","suffix":" (Figure 3{mark:cold})"}]}]
}
~~~

**Word 里粘贴的是可编辑 Origin 对象时**，同一 `objects` 记录已明确绑定 `origin` 面板和 `word` 题注书签，且该书签完整包住一个普通 Origin OLE 时，核查会直接比对 Word 和 PPT 实际嵌入的项目 `Contents`；两边都是 EMF 时，另报预览是否逐字节相同。只包编号的书签仍可仅作编号核查。图与题注分开时，可显式写 `"word":{"document":"article","bookmark":"fig3","origin_bookmark":"editablePlot3"}` 指明同一文档里包围可编辑副本的第二个书签，不会搜索最近的图或在另一份 SI 里借用同名书签。明确指定、或上轮已看见的可编辑副本丢失、链接、冲突时均待复核；不同格式的预览不冒充视觉一致。这里核对的是保存的副本，不是测量数值等价、独立 OPJU 工程文件等价或 Windows 宿主可打开的证明；不更换图、不刷新域、不启动 Origin。

这里的量值例句另有温度记录。按实稿调整上下文。核查会复查登记的引用组，文件和图稿均保持原样。

~~~powershell
python scripts/paper_series.py audit round-01/series.json bindings.json --output check1.json
python scripts/paper_series.py audit round-02/series.json bindings.json --previous check1.json --output check2.json
~~~

各轮使用新目录。`series.json` 用于续改，`revision.json` 记录主图操作，`changes.json` 记录各文件的实际改动、来源指纹和本轮提示。Origin 内容或 ChemDraw 更换后，`pending` 跨轮保留科学复核项。仅在作者明确确认后，才在下一份请求的 `resolved` 中按编号填写确认说明。普通核查提示可独立处理，脚本不推断或改写结论。交付前按[PDF 核对](pdf-review.md)检查版位、清晰度和公式。

## 定向跨文档更新的守卫

- 读取前与写入前检查 `~$` 锁文件与占用：目标仍被 Word/PowerPoint 打开时拒绝输出并报明确错误，不产生半写文件。
- `changed_parts` 按源文件与结果文件真实 zip 成员比对（含 `docProps/core.xml` 与被隔离的媒体），只报告实际变化的部件；对比未改动部件的字节即可确认"其他地方保持不变"。
- 同一图片资源被多处引用时，仅给选中对象建立独立引用需在绑定写 `"isolate": true`，否则拒绝；替换导致宽高比变化时需重新排版，不自动拉伸；Word 中被裁剪的图片替换保留裁剪框。
- 写入前核对最新文件指纹；陈旧 pin 或已被人工修改的文件不覆盖，保留原绑定并列入复核。
- 暂不支持：裁剪后再改宽高比的多副本、同一 base deck 多页共用一图、按文档分别指定分辨率。


## 多轮连续修改的实测边界

`tests/test_multi_step_revision_e2e.py` 在单个已登记系列上连续跑四轮：改名 + 换序 + 配色绑定；应用期刊 Word 样式；一条原生文字修订；空轮复查。每轮都核对上一轮的决定仍然生效、源文件字节不变、未改动的文档/图稿部件不变；空轮复用渲染而不重新开启 Office。另有 `tests/test_journal_formatting_e2e.py`（JACS/Science/Angew 规范直接落到真实 DOCX；仅推荐规则的 Nature 不授权改写；只检查请求走只读 lint）。期刊样式在 run 上留下 `w:rPrChange` 追踪格式修订后，正文、提述与图注更新仍须能找到这些文字：`office_text._editable` 只保护修订历史本身，不把它当作不可编辑。
