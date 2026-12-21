# 从论文原稿核对最终 PDF

先从 Word 导出论文 PDF，在 PDF 阅读器核对原页。脚本只需按任务加载现有 PyMuPDF，Word 对照复用论文对象解析器。确认目标期刊的印刷要求后按需给出阈值。下面的 6 pt 和 300 ppi 仅为示例。

~~~powershell
python scripts/paper_pdf_review.py main.pdf --word main.docx --min-pt 6 --min-ppi 300 --output main-review.json
python scripts/paper_pdf_review.py main.pdf --extract parts --page 2 --page 5 --output parts-review.json
~~~

- 报告覆盖所有页。记录字体资源和可提取文字字号、路径数量与线宽、图像位置和像素数。依据实际放置变换的两个轴计算有效 ppi，适用于旋转图片。低清晰度、过小字符、缺失或私用区字符、字体嵌入不明等均为辅助提示。上下标可小于正文字号，图内已栅格化的文字需查看原稿。
- `--word` 对照主文档中可见的普通段落和表格文字，规范化 Unicode 与空白后按出现次数提示缺失，附段落序号。包括 OMML 在内的部分科学符号另按字符计数。原生上下标与 PDF 同行较小字号文字的基线偏移相互核对。公式分行、积分上下限、字体转曲、换页和分栏可能导致误报。重复文句或数字也可能掩盖局部错误。不会还原所有数学语义，也不处理页眉脚注。结合 `paper_pdf_regions.py compare` 对照 Word 导出稿与排版稿的局部渲染。
- `--extract` 写入一个新目录，`--page` 只限制提取页，页码从 1 开始。每页提供文字片段、矢量绘制指令和图像位置 JSON，坐标为未旋转页的 pt。对可读取的正数 xref 提取嵌入图像。内联图像、透明蒙版和裁切效果可能不能单独还原。原图资源可能包含裁切隐藏的区域，分享前核对。需要保留可见裁片时用 `paper_pdf_regions.py export`。期刊版式与字体配色统计沿用 `paper_pdf_style.py`。

## 从书签恢复 Word 原图

遇到导出降采样，先检查源图的可用像素和期刊要求。确认 PDF 版本、页面、选定图框和原图身份。PDF 指纹和图像 xref 来自上面的报告，图片指纹取自该 Word 书签内 PNG 的原始字节。插图若来自 `figure_revision.py`，核对已经嵌入的 `figure.png` 指纹。

~~~powershell
python scripts/paper_pdf_restore.py main.pdf main.docx main-print.pdf --xref 26 --bookmark rde_plot --pdf-sha256 <PDF_SHA256> --image-sha256 <PNG_SHA256>
~~~

只接受单次放置的独立图像和更高分辨率的同内容不透明 RGB PNG。页面尺寸、图框及变换、提取文字、矢量路径和邻图摘要需保持一致，回读目标像素必须等于原图。检查长宽比和下采样后各颜色通道的均方根差能筛出明显错图，仍需人工确认数据版本。拒绝加密、表单和签名等情况。只生成新文件。修改可能影响 PDF/A 或印前合规属性，需按投稿渠道复核。图像 xref 可能随保存变化，再次修订前重新盘点。最后渲染新旧页并核对图例、标号、覆盖关系及科学符号。
