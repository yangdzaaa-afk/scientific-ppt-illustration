# Graphical Abstract

`scripts/graphical_abstract.py` assembles one new, single-slide graphical abstract from user-supplied image panels and selected slides from existing native PPTX files.

## 独立原生稿直接组为论文 Figure

每个源文件只有一页、已明确输入顺序时，直接给自然语言与多个 PPTX；无需用户写 JSON：

```bash
python scripts/scientific_ppt.py --brief --execute --request "把四个 PPT 合成一页 2×2 文章 Figure，按顺序加 a–d 面板标签" --source A.pptx --source B.pptx --source C.pptx --source D.pptx --output Figure.pptx
python scripts/scientific_ppt.py --brief --execute --request '把面板 b 中名为“site”的形状填充改为 #CC7722' --source Figure.pptx --output Figure-revised.pptx
```

**附件顺序与明确点名的顺序。** 默认沿用提供的单页 PPTX 次序。若想换序，把完整而且唯一的文件名放在请求末尾，例如 `把这两份单页 PPT 组装成 1×2 论文 Figure，图宽为 180 mm，从左到右依次为“线图.pptx”、“示意图.pptx”`。单列可用“从上到下依次为”，多行多列可写“按行阅读顺序为”。每份附件须恰好出现一次；同名、缺名、重名、多名、顺序相互矛盾或阅读方向与网格不符时不输出。不会按图的外观或“重要的放上面”自行辨认文件。`--brief` 可读回绑定的文件名顺序。

显式给出图宽时，`print_type_review.status=not_measured_no_final_pdf` 只提示**最终 PDF 还没有量过**；原生对象完整不等于可读性达标。先按实际使用宽度导出，再附上完整 PDF，使用[最终 PDF 小字检查](pdf-review.md)。可按需要自己换网格列数或图宽重新导出比较；本提示不改任何字体、坐标轴、图例与数据，也不默认应用期刊阈值。

按行依次排入格网，按比例放入每个框，为编号单独留白，不覆盖原画。若不想编号可说“不加标签”。默认画幅宽 180 mm，高度取源页比例与行数；可直接说“图宽为 85 mm”或“图宽为 8.5 cm”，宽度允许 50–500 mm，矛盾的尺寸不输出。指定其他物理布局、混合图像、从多页稿中选页，使用下面的审阅配置；数据或样式修改另行绑定，不能被组版请求静默忽略。`native_publication_grid` 回执给出每个来源、位置、保留下来的图表、系列数据验证、整本 XLSX 的 SHA-256。后续限定单个面板且给出原生对象的确切显示名称与十六进制填色时，只修改唯一匹配的实色形状；找不到、重名或渐变形状时不猜测也不产生版本。此窄入口不解释任意自然语言数据点修改，也不表示已在 PowerPoint/Origin 宿主交互验收。

支持保留原生组、文字与上下标、连接线、图表系列缓存、独立可编辑工作簿和原始遮挡顺序。图表保持顶层原生 chart，不是截图；原来在图表前/后的普通形状分别保持在其后/前的原生组。复杂 OOXML 不能盲拷：支持一张可见无隐藏行列、直接引用数据范围的内部数据工作表；拒绝外链、仅缓存图、公式、未引用的非标题单元格、注释或额外/隐藏工作表。匹配的独立 ChartStyle/ColorStyle XML 可复制，其他依赖明确拒绝；参见微软 [ChartStyle](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-odrawxml/4019845e-6b38-47b0-88b9-c6d739e7292f) 与 [ColorStyle](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-odrawxml/cbc9320a-ecf8-4dc2-80dc-4e4bda8f9045) 定义。合并时不把供体的无关批注、备注、母版或其他幻灯片导入目标稿。自然语言组图采用各源共同的自含主题与有效色图；彼此主题冲突、特殊主题资源、嵌套图表、SmartArt 等需要先整理源图，不静默换色/栅格化。图表可能随新框尺寸重新排布，因此仍需比较实际预览。

### 带原始照片的文章组图

当独立单页 PPT 供体中恰有一张带原生标注的局部照片，其余含可核的原生数据图，可在格网请求中单独写“保留原始照片像素”。例如“把四个 PPT 组装成一页 2×2 文章 Figure，图宽 180 mm，按顺序加 a–d 标签。保留原始照片像素，示意图和两张数据图保持原生可编辑。”有明确张数时会核对实际图表数。该路径输出 Hybrid：照片作为独立顶层图片，保留原嵌入字节、裁剪、位置与叠放顺序，其他受支持的内容不栅格化。回执给出照片来源、像素尺寸和原/新图框；验证的是供体内保存的像素，不是对采集真实性的证明。

不注明保留照片时，原格网仍要求全原生。此窄路径不接受整页或接近整页截图、无原生覆盖对象的单纯截图、第二张未绑定图像、图片填充、外链、旋转/拉伸、未知特效及跨新分组的绑定连接线。它也不会从图例外观自动合并不同样品标识；先在源图中明确公共图例、样品映射与数值，再组版、导出核印刷字号。

## Input

The request is a JSON file next to the supplied panel files. `page_mm` is `[width, height]` in millimetres. Every panel requires a unique `id`, a relative `source`, and a `[x, y, width, height]` `box_mm` inside the page. Image panels use `kind: "image"`. Native panels use `kind: "native"` and a one-based `slide` number.

```json
{
  "page_mm": [180, 100],
  "title": "CO₂ reduction",
  "subtitle": "Supplied panels only",
  "panels": [
    {"id": "data", "source": "curve.png", "kind": "image",
     "box_mm": [8, 28, 78, 55], "caption": "NO_{3}*"},
    {"id": "model", "source": "model.pptx", "kind": "native",
     "slide": 1, "box_mm": [94, 28, 78, 55], "caption": "Cu_{1} site"}
  ],
  "arrows": [{"from": "data", "to": "model", "label": "H^{+}"}]
}
```

Run:

```powershell
python scripts/graphical_abstract.py request.json graphical-abstract.pptx
```

Titles, captions and arrow labels are native text. Chemical-style braces and Unicode scientific text are converted through the existing scientific text helper. Arrows are native connectors with a DrawingML triangle tail. Native source panels preserve their copied shape tree and remain editable within the supported import boundary. Image panels remain image objects.

## Scope and limits

The script only uses supplied files and labels. It does not invent scientific content, infer a mechanism, train a model, or change source panel files. It creates a new presentation and does not modify a donor deck. Panel sources must remain under the request directory. `box_mm` values use page coordinates, while internal source bounds are derived from the source dimensions so mixed image and native panels can be assembled safely.

The current layout is explicit. It does not automatically infer a publication grid, resolve caption collisions, or export a journal-specific PDF. Use `figure_panels.py`, `origin_figures.py print`, or the relevant quality gate after the abstract is approved.

The JSON result includes measured `timing_ms` values for validation, panel assembly, decoration, saving and the total build. These are local wall-clock measurements for the supplied request and are useful for regression comparisons. They are not fixed performance guarantees and do not include a later Office rendering or PDF export.

Validation currently covers mixed image/native assembly, native text labels and arrows, output shape identities, and path containment. PowerPoint desktop rendering has not been separately qualified for every Office build.

### 不让科研组图的深底、暖底或原生线性渐变掉成白色

直接给单页 PPT 供稿，说“将附件中的两张独立 PPT 科研图合成一页 1×2 文章 Figure，保留原生图形和可编辑对象”。每份图依次从**幻灯片、版式、母版**查其真实页面背景。在这条已校验共同主题与色图的入口，支持不透明纯色、首尾完整的有限线性渐变，以及能解析到这些填充的主题样式矩阵引用。循用普通共同纸面不会为每格新添白色矩形；不引入整页位图、母版、品牌标志或额外“高级”光效。

与组图纸面不同的合格背景会成为该面板第一层的可编辑原生矩形（例如 `panel-b.background`），只覆盖原始画布在图中的实际矩形，不铺到标签、间隙和其他面板。源颜色、主题色和线性渐变色站保留；半透明科学图元仍在它上面。提交后的简报可区分来源是 slide/layout/master；这些是文件/结构核查，不等于 Office 实机视觉验收。单面板纯 RGB 背景可在最新的已保存图上说：`只把面板 b 的背景颜色改为 #E4EAD9`。没有独立底板、已不是整幅框、主题色或多色站渐变时，不会把其他对象/渐变偷偷改成单色。要编辑特定渐变色站，请保留原生对象并给出单独的明确操作。

此范围不导入可见的非占位版式/母版图稿。页面明确隐藏继承图形时，不把已隐藏的对象误当作背景；版式仅隐藏母版图形时，版式自己的图形仍需核对。显示开关不取消独立声明的页面背景填充。位图/图案/路径渐变背景、透明页底、依赖主题之外的资源、复杂背景特效或尚不能安全复制的继承图稿，需在源稿先整理成已审定的本页原生图形或单独确认；不默默用纯白代替。不是跨面板隐含遮挡的推断，也不重排图表的数据/坐标。参考：[python-pptx 背景继承规则](https://python-pptx.readthedocs.io/en/latest/dev/analysis/sld-background.html)，[Open XML 样式矩阵填充引用索引](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.fillreference)。

**同一份科研 PPT 选页组版。** 只附一次源稿，说明完整页码、先后和版式，例如：`把同一份 PPT 的第4、2、5、3页按所列顺序拼成一页 2×2 论文 Figure，保留原生图表和可编辑对象。` 也可写“从附件中抽取第二至第五页排成一页 2×2 论文组图，不加标签”。页码按源文件保存的幻灯片顺序（从 1 起，隐藏页也占一个位置），**不是** XML 文件名的数字；按所列次序逐行排版，不按数字重排。一次支持 2–26 个不同的可见页。简报给出源文件指纹、选中页及稳定页 ID，完整回执还有各页关系目标和 XML 指纹。

这是制作新的可编辑 Figure，不是实时链接到原稿，也不修改原稿。图表仍属各自面板，保留原生系列和工作簿；未选页的对象、图表、图片和备注不随页组版。既有背景、可导入原生对象和共享主题的限制同上。不存在、重复、隐藏、主题/颜色映射不兼容或未明确的页不能用第一页顶替。多个文件各取不同页、分段重排或同时改图时，请给出审核过的逐面板计划或拆成分别执行的步骤。输出仍需检查最终发表尺寸和桌面 Office 外观。

### 带命名原生画框的参考布局（不是规则网格）

已有一页论文 Figure 的**布局参考 PPTX**时，不用手填坐标，也不必用 2×2 网格凑一个跨行主面板。将不同文件名的参考稿和每个单页原生供图一起传给 `scientific_ppt.py --brief --execute --request … --source … --output 新稿.pptx`。例如：**按“版式.pptx”的命名矩形框拼成一页原生 Figure；panel-a=“过程.pptx”；panel-b=“光谱.pptx”；panel-c=“细节.pptx”；保留参考标签。** 不需编号时明确说“不加标签”。建议给唯一、完整的准确文件名；映射不靠附件顺序、相似颜色或对内容的推断。

模板中 `panel-a`、`panel-b` 等必须是**选择窗格名称**，连续且唯一、不相交、在页内的顶层真实矩形，不能是图中写了 a 的任意图形。只读这些框的 EMU 与模板真实页尺寸；保留每份供图整个页面（包括作者留白），在框内居中等比容纳，不拉伸、不裁切。需要标签时，另取 `label-a` 等单字母原生文本框的位置和原生文字样式。支持透明、无装饰、显式字体/字号/实色的自包含标签；不复制标签隐藏说明、参考母版、背景、框线、导线或无关内容。重叠/旋转/藏页、缺框/重复名称、歧义来源、需要额外样式和数据修改时，不交付猜测版。照片、任意未命名参考图、PDF 裁切或复杂标签层叠不属于这一入口。

原生曲线箭头、文字、分组和可支持的原生图表沿用既有组图器；图表仍是独立顶层图表而非可拖动组内图片，嵌入工作簿字节和 series 数据缓存校验。参考布局模式下，仅按实际统一缩放比调整图表明示的字号、线宽、标记点大小，以免缩小图框却保留过大的刻度/图例文字；标记点是整数 pt，自动轴/图例位置和主题或宿主默认仍可能略异，须看导出。不会为了相似度重绘数据曲线。参考版布局的可比性不等于目标期刊或原生桌面 Office 验收。

若同名色块出现在几个面板，可在保存好的组图副本用完整对象路径，例如：`只把第1页 panel-c 的“Reader head”组内名为“phase-chip”的色块填充改为 RGB(182,111,82)。` 仅对该面板内含指定直接父组的一个可改实色对象生效；缺失/重复不选近邻。也可沿用只指定面板和唯一对象名的旧命令。
