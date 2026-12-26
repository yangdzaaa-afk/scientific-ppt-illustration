# 按同组原图定规格，再同步已确认的组图

“1a 是占位，参照 1c、1f 的实际绘图区调整新图。用我指定的已保存主图 PPT 更新 Word 中 Scheme 1 和 Figure 1，正文、图注和 SI 别动。”

分清只核查、仅改子图、同步整幅图三种权限。先确认唯一的保存版本和对应面板。不能依据时间戳猜哪份是最新稿，不能取未保存的窗口内容。文件冲突、源图不全或任务中还包含未绑定的改写要求时先停下。只在授权的可信副本上调用私有宿主。

## 同类曲线图

已有独立目标工程时用以下方式。明确指定至少两个同类单层线图，不选目标、占位、插图、拼图、不同物理类型或其他图组。工具不能从同一坐标类型推断实验相同。

    python scripts/origin_peer_style.py --allow-host --target new-a.opju --peer c.opju --peer f.opju --output matched-a.opju

记录输出 JSON。独立工程按原生尺寸计。若要按已保存 PPT 的实际排版测量，可将两个 peer 换为 --deck main.pptx --peer 1/c --peer 1/f，斜线前是页号，后是唯一的 Origin 对象名称。该读取路径仍待真实双对象验证，不创建 OLE。须核对对象未裁剪、无旋转、无组合变换。功能以真实图层毫米数和页面边距计算有效框，按页面缩放及 layer.factor 折算字号与线宽。同组差异超过 2% 时暂停。脚本只生成新 OPJU，保存重开比对表格、分组和样式，按 place_full_page_mm 放置整页。需要写回主图时，沿现有 Origin OLE 单对象替换流程核对唯一目标、图例和所有非目标指纹。不得以输出工程冒充已更新 PPT。

## 核对新版与旧图

仅支持一页一图，已保存幻灯片的名称须唯一匹配完整图号。Figure 1a 不等于 Figure 1。Word 须有普通 Caption 或支持的 Figure SEQ，Scheme 仅支持普通带编号的 Caption。每条题注旁须有唯一独立内嵌 PNG。多图、重名、图号不清均不推测。

    python scripts/figure_sync.py --doc main.docx --deck figures.pptx --label "Scheme 1" --label "Figure 1" --folder review --allow-host

按 review.json 的 slide 查 old-N.png 和 slides/page-N.png，查看两侧原尺寸全图及对应 roi 文件。可重复传 --roi 左,上,右,下 指定 0 到 1 范围的局部坐标。核对面板顺序、文字、晶面、圈、连线和放大框。必要时查原生对象或工程。只见数字、坐标、缩略图、截断数据、空检测或无可读原件都标未确认。已有标注不补画。预览为嵌入源图，实际 Word 裁剪和分页还须核对。不得打印整段 Base64 或 XML。

已获换图授权且确认对应关系与实际画面后，沿用同一组参数，去掉 --allow-host 和 --roi，加 --approved-review 及前一步返回的 review_sha256。只生成 candidate.docx。对照源稿与候选稿的原生 Word 页面、图框、裁剪、字段和对应导出 PDF。不得用结构检查替代页面复核，不刷新域，不改 SI。原稿和输出已存在时都不覆盖。
