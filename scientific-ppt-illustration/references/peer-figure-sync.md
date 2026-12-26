# 按同组原图定规格，再同步已确认的组图

“1a 是占位，参照 1c、1f 的实际绘图区调整新图。用我指定的已保存主图 PPT 更新 Word 中 Scheme 1 和 Figure 1，正文、图注和 SI 别动。”

分清只核查、仅改子图、同步整幅图三种权限。先确认唯一的保存版本和对应面板。不能依据时间戳猜哪份是最新稿，不能取未保存的窗口内容。文件冲突、源图不全或任务中还包含未绑定的改写要求时先停下。只在授权的可信副本上调用私有宿主。

## 首选统一入口

只要主图 PPT 和 Word 原件各一份，先用统一入口规划；去掉 `--execute` 不会启动宿主、不会产生文件。不接受“自动找最新稿”、从打开的 Office 窗口读取未保存内容或按页码猜图。若还要排版、改写或回写 PPT，请另开明确步骤。

    python scripts/scientific_ppt.py --brief --execute --source figures.pptx --source main.docx --output review --allow-host --request "用我指定的已保存主图 PPT 更新 Word 中的 Scheme 1 和 Figure 1，先看原图和局部，正文、图注和 SI 别动。"

审阅前逐图比较 Word 内嵌图和 PPT 预计导出图的像素宽高比。相对偏差超过 0.5% 时整批保留原样，返回不匹配图号、页码、尺寸和偏差，不索要批准。可以按原图比例重新制作对应图，或明确只审阅兼容图号。不得通过分别修改横纵 DPI、拉伸或裁剪绕过检查。实机导出后和生成候选稿时再次核对。

新目录下 `review.json` 绑定原文件路径、SHA256 和全部预览图 SHA256。简报按图号列出两张全图和八个局部文件（同一位置两两对照，不传输 Base64），状态固定为未确认。只有私有 PowerPoint 能完成这一步；没有它不能改用缩略图冒充。仅导出请求页，不导出全稿 PDF。仅审阅未获换图许可，就到此为止。

用户还可以说“先把审阅包放到这个目录下的新文件夹，简单告诉我晶面标注和放大圈原来有没有，附上审阅指纹”。此时新目录必须直接位于两份来源所在目录。visual_checks 是待核清单。打开原图和新版的全图、对应局部，按图号说明实际所见。无法辨认就保留未确认，不能自动补画或进入写稿阶段。

人工看过并批准后，保留原文件、新目录、图号和顺序；从上一步复制实际指纹替换示例占位符，不再传 `--allow-host`：

    python scripts/scientific_ppt.py --brief --execute --source main.docx --source figures.pptx --source review/review.json --output review/candidate.docx --request "用主图 PPT 更新 Word 中的 Scheme 1 和 Figure 1，已查看全图和局部，批准生成候选稿，审阅指纹 SHA256=<实际64位指纹>。"

批准只对这一份收据、这组全图和局部、这两个未变的原文件有效。生成候选稿不需要 Word/PowerPoint；候选稿不是已审定终稿。需要核对局部文字是否可读或裁剪能否保持时，请再用 Word 实机查看。没有看到/识别到标注不代表标注不存在，绝不据此擅自补画。

给独立目标工程匹配已有同类曲线的规格（不能用被替换的 1a 占位尺寸作依据）：

    python scripts/scientific_ppt.py --brief --execute --allow-host --source new-a.opju --source c.opju --source f.opju --output matched.opju --request "参照 c.opju 和 f.opju 两个同类单层线图的实际绘图区、字号和线宽调整 new-a.opju，另存为新 OPJU。"

也可只提供目标与已保存 PPT，在请求中指定精确页号和有区分大小写的对象名，例如“按 figures.pptx 中的「1/C」和「1/F」同组线图的实际绘图区调整 new-a.opju，另存新 OPJU”（对象名请用中文双引号 `“1/C”` 或 ASCII 双引号）。来源不明、不同图组、插图等不能自动识别为可比，必须由研究者明确选择同类对象；支持度和实机限制见下文。不写回 PPT，也不声称在 PPT 中已经完成替换。

## 同类曲线图

已有独立目标工程时用以下方式。明确指定至少两个同类单层线图，不选目标、占位、插图、拼图、不同物理类型或其他图组。工具不能从同一坐标类型推断实验相同。

    python scripts/origin_peer_style.py --allow-host --target new-a.opju --peer c.opju --peer f.opju --output matched-a.opju

记录输出 JSON。独立工程按原生尺寸计。若要按已保存 PPT 的实际排版测量，可将两个 peer 换为 --deck main.pptx --peer 1/c --peer 1/f，斜线前是页号，后是唯一的 Origin 对象名称。公开电化学样例的同页 oxygen5、oxygen25 已通过 Windows Origin 实机读取。读取已保存的嵌入工程，不激活或写回 PPT。仅有图层而不含工作表时只能证明样式，不能据此证明来源数据完整。须核对对象未裁剪、无旋转、无组合变换。功能以真实图层毫米数和页面边距计算有效框，按页面缩放及 layer.factor 折算字号与线宽。同组差异超过 2% 时暂停。脚本只生成新 OPJU，保存重开比对表格、分组和样式，按 place_full_page_mm 放置整页。reopened.frame_mm 是原生工程内框，goal.frame_mm 是按放置尺寸换算后的有效框，effective_pt 是同一缩放下的字号与线宽。fingerprint 用于比较目标工程保存前后的数据与分组。需要写回主图时，沿现有 Origin OLE 单对象替换流程核对唯一目标、图例和所有非目标指纹。不得以输出工程冒充已更新 PPT。

## 只调整已有 PPT 内的一个 Origin 图

若目标本身就在同一份可信 PPT 内，且已明确允许把调整后的原生对象放回新副本，直接提供这一份文件。普通另存 OPJU 的请求仍只生成工程。

    python scripts/scientific_ppt.py --brief --execute --allow-host --source base.pptx --output candidate.pptx --request "参照 base.pptx 中的“1/left”和“1/right”同组单层线图的实际绘图区、字号和线宽调整“1/target”，只将该 Origin 图写回新 PPT 副本。"

使用选择窗格里的准确名称和页号。同页至少两个独立参考对象，目标不能同时作参考。仅接受未变换、未裁剪的单层普通线图，目标要有独立的嵌入文件与 EMF、完整的单表数值列、按序绑定的曲线及可见联动图例。分组曲线需能核对逐组颜色增量表。目标居中放入原框，无法同时满足绘图区和字号线宽容差时拒绝。数据不全、需要扩框、多层放大图或修改正文等情况分开处理。

执行会用私有 Origin、PowerPoint 和系统剪贴板。只操作已保存副本，不从已打开的窗口提取内容。完整报告记录原稿与目标指纹、实际尺寸、工作表和分组检查。另存候选后核实 PowerPoint 中各图位置和预览。嵌入工程重开与在 PowerPoint 内双击激活、编辑后返回是不同检查。后两者未实测时保留 not tested。需同步 Word 时另行审阅候选 PPT 全图与局部。

## 核对新版与旧图

仅支持一页一图，已保存幻灯片的名称须唯一匹配完整图号。Figure 1a 不等于 Figure 1。Word 须有普通 Caption 或支持的 Figure SEQ，Scheme 仅支持普通带编号的 Caption。每条题注旁须有唯一独立内嵌 PNG。多图、重名、图号不清均不推测。

    python scripts/figure_sync.py --doc main.docx --deck figures.pptx --label "Scheme 1" --label "Figure 1" --folder review --allow-host

按 review.json 的 slide 查 old-N.png 和 slides/page-N.png，查看两侧原尺寸全图及对应 roi 文件。可重复传 --roi 左,上,右,下 指定 0 到 1 范围的局部坐标。核对面板顺序、文字、晶面、圈、连线和放大框。必要时查原生对象或工程。只见数字、坐标、缩略图、截断数据、空检测或无可读原件都标未确认。已有标注不补画。预览为嵌入源图，实际 Word 裁剪和分页还须核对。不得打印整段 Base64 或 XML。

已获换图授权且确认对应关系与实际画面后，沿用同一组参数，去掉 --allow-host 和 --roi，加 --approved-review 及前一步返回的 review_sha256。只生成 candidate.docx。对照源稿与候选稿的原生 Word 页面、图框、裁剪、字段和对应导出 PDF。不得用结构检查替代页面复核，不刷新域，不改 SI。原稿和输出已存在时都不覆盖。
