# 从论文原稿核对最终 PDF

先从 Word 导出论文 PDF，在 PDF 阅读器核对原页。脚本只需按任务加载现有 PyMuPDF，Word 对照复用论文对象解析器。确认目标期刊的印刷要求后按需给出阈值。下面的 6 pt 和 300 ppi 仅为示例。

给最终 PDF 可以直接说 `检查这份最终 Figure PDF，列出低于 6 pt 的可提取文字，不修改文件`（阈值由作者选，不默认 6 pt）。`--brief` 只确认 PDF 指纹、页数和阈值，`--brief --execute` 才在标准输出列出报告，不必给 `--output`。实际页宽高以本 PDF 为准；随后在 Word 或印刷时再次缩放，需重新检查最终稿。所有页中**严格小于**指定值的可提取片段才计入，阈值比较使用 PDF 解析器的点数值而非一位小数的版式统计。返回字体名是这个 PDF 中解析出的字体，不证明源 PPT 字体已安装或未被替代；截图、转曲文字、遮挡和科学上下标是否适合，仍需看实际版面。

~~~powershell
python scripts/paper_pdf_review.py main.pdf --word main.docx --min-pt 6 --min-ppi 300 --output main-review.json
python scripts/paper_pdf_review.py main.pdf --extract parts --page 2 --page 5 --output parts-review.json
~~~

- 报告覆盖所有页。记录字体资源和可提取文字字号、路径数量与线宽、图像位置和像素数。依据实际放置变换的两个轴计算有效 ppi，适用于旋转图片。低清晰度、过小字符、缺失或私用区字符、字体嵌入不明等均为辅助提示。上下标可小于正文字号，图内已栅格化的文字需查看原稿。
- `--word` 对照主文档中可见的普通段落和表格文字，规范化 Unicode 与空白后按出现次数提示缺失，附段落序号。包括 OMML 在内的部分科学符号另按字符计数。原生上下标与 PDF 同行较小字号文字的基线偏移相互核对。复杂公式分行、字体转曲、换页和分栏可能导致误报。重复文句或数字也可能掩盖局部错误。不会还原所有数学语义，也不处理页眉脚注。结合 `paper_pdf_regions.py compare` 对照 Word 导出稿与排版稿的局部渲染。
- `--extract` 写入一个新目录，`--page` 只限制提取页，页码从 1 开始。每页提供文字片段、矢量绘制指令和图像位置 JSON，坐标为未旋转页的 pt。对可读取的正数 xref 提取嵌入图像。内联图像、透明蒙版和裁切效果可能不能单独还原。原图资源可能包含裁切隐藏的区域，分享前核对。需要保留可见裁片时用 `paper_pdf_regions.py export`。期刊版式与字体配色统计沿用 `paper_pdf_style.py`。

## 按 Word 书签核对论文中的每一张图

用已有 Word 书签包围一张嵌入图片。在已确认的 PDF 上取得页码和图框，记录到 `figures.json`，在后续修订中复用这份位置基准。下例只核对一张图，可同时添加多项。

~~~json
{
  "rde_plot": {"page": 1, "box_pt": [90, 165.31, 521.95, 377.16], "tolerance_pt": 1}
}
~~~

~~~powershell
python scripts/paper_pdf_review.py main.pdf --word main.docx --figures figures.json --min-ppi 300 --output checked.json
~~~

- 页码从 1 开始，坐标为未旋转页面的左、上、右、下边界，单位 pt。四条边的位置容差默认 1 pt。Word 图框的宽高另与 PDF 的实际放置尺寸对照，差异超过 1 pt 时提醒。Word 内联图无法直接给出最终页码和绝对位置。若仅给 `page`，只约束所在页。若配置为 `{}`，仅核对内容和尺寸。
- 同一位置优先核对现有图片，即使目标图已被移动到别处，也会对原位置的错图提示 `content_mismatch` 并列出相似位置。配置位置无法唯一定位时尝试查找相似图像，多个候选时提示人工选择。仅有相似图并不代表科学数据正确。
- `figures` 记录 Word 媒体部件、SHA-256、源像素、PDF 图像过滤器、实测图框、有效 ppi 和内容差异。仅同尺寸且解码 RGB 完全相同时为 `identical_rgb`。以 PDF 像素尺寸重采样后，三个颜色通道中最大的均方根差不超过 12（8 位通道）为 `similar`，提示复核压缩或局部改图。更大差异为 `different`。单独提醒降采样、低于指定 ppi、旋转、翻转及遮罩等情况。源图的字节指纹可用于后续恢复。
- 这些检查针对可解码的独立栅格图，不能证明最终可见区域完全一致。矢量化、蒙版、复杂裁切、叠加遮挡、透明混合和色彩管理效果仍需查看渲染。

## 分行积分上下限

`word.integral_limits` 按原生 OMML 积分顺序，对照同页同类积分字符附近较小字号的上、下标。支持 Word 导出时将上下限分为独立文本行。报告保留段落序号、PDF 页码、期望和实测字符。上下颠倒、字符错误、缺失或仅在别处找到同名字符时，继续提示 `script_deficits`。多栏改变阅读顺序、复杂嵌套公式、拆成多段的上下限和转曲符号仍需目视确认。

## 从书签恢复 Word 原图

遇到导出降采样，先检查源图的可用像素和期刊要求。确认 PDF 版本、页面、选定图框和原图身份。PDF 指纹和图像 xref 来自上面的报告，图片指纹取自该 Word 书签内 PNG 的原始字节。插图若来自 `figure_revision.py`，核对已经嵌入的 `figure.png` 指纹。

~~~powershell
python scripts/paper_pdf_restore.py main.pdf main.docx main-print.pdf --xref 26 --bookmark rde_plot --pdf-sha256 <PDF_SHA256> --image-sha256 <PNG_SHA256>
~~~

只接受单次放置的独立图像和更高分辨率的同内容不透明 RGB PNG。页面尺寸、图框及变换、提取文字、矢量路径和邻图摘要需保持一致，回读目标像素必须等于原图。检查长宽比和下采样后各颜色通道的均方根差能筛出明显错图，仍需人工确认数据版本。拒绝加密、表单和签名等情况。只生成新文件。修改可能影响 PDF/A 或印前合规属性，需按投稿渠道复核。图像 xref 可能随保存变化，再次修订前重新盘点。最后渲染新旧页并核对图例、标号、覆盖关系及科学符号。
