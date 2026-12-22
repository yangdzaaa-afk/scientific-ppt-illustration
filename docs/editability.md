# 编辑与兼容性 · Editing and compatibility

[中文首页](../README.md) · [English home](../README.en.md) · [完整能力 · Full capabilities](capabilities.md)

| 类型 · Mode | 可修改的内容 · Editing boundary | 适用宿主 · Host |
| --- | --- | --- |
| Native PPTX | 形状、路径、文字、箭头与支持的动画 · Shapes, paths, text, arrows and supported animation | Python 生成或局部修改，桌面 PowerPoint 查看 · Python authoring and edits, desktop PowerPoint review |
| Rendered | 替换或裁切图片；构型和视角从源工程更新 · Replace or crop the image; update geometry and view in its source project | VESTA, VTK or other configured backend |
| Hybrid | 渲染主体独立替换，外围标签保留为原生对象 · Replace rendered subjects independently and keep native labels | Python or PowerPoint for layout; renderer for images |
| Origin OLE | 在兼容 Origin 中编辑数据、坐标轴与系列 · Edit data, axes and series in compatible Origin | Windows OriginPro and desktop PowerPoint |
| ChemDraw OLE | 编辑对应 CDX 的结构；从 PPT 修改外围标注 · Edit the CDX structure in ChemDraw and external annotations in PowerPoint | Compatible Windows ChemDraw and desktop PowerPoint |
| SVG / EMF | 受支持的路径和文字可转换为原生对象 · Supported paths and text can become native shapes | Python import; check original and exported display |
| DOCX / XLSX | 支持的 OOXML 对象可定向编辑，字段和公式最终显示由桌面宿主确认 · Target selected OOXML objects and confirm final fields and formulas in the desktop host | Python; Word/Excel desktop for host operations |
| PDF / PNG | PDF 提取可访问资源，PNG 支持像素和版式检查 · Extract accessible PDF assets and inspect raster pixels and layout | PyMuPDF / Pillow |

Windows 上的宿主验证以案例里记录的版本为准。macOS 可运行兼容的 Python 流程，并有部分 PowerPoint 渲染记录。Linux 可运行基础 Python 和环境匹配的可选渲染后端。网页版、WPS 和 LibreOffice 的保真度依案例判断。

Windows host verification applies to the versions recorded for each case. macOS runs compatible Python workflows and has selected PowerPoint rendering evidence. Linux supports base Python and compatible optional renderers. Check fidelity for the web viewer, WPS and LibreOffice per case.

[运行环境与依赖 · Runtime and dependencies](../scientific-ppt-illustration/references/runtime.md) · [验证记录 · Validation](benchmarks/README.md)
