# 已有 PowerPoint Figure 导出投稿文件

当用户希望从已排好的 PPTX 导出正文图、SI 图或独立投稿文件时，用 print。每页对应一张成品图。在新目录写入 page-页码.pdf 等文件和 print.json。保留原始 PPTX 作为可编辑母稿。PDF 中的文字或曲线能否保持矢量由 PowerPoint 的实际导出决定，OLE 的原生编辑仍在 PPTX 里。

```powershell
python scripts/origin_figures.py print Figures.pptx round1 --slide 3 --slide 6 --width-mm 180 --formats pdf,png,tif --dpi 600
python scripts/origin_figures.py print Figures-revised.pptx round2 --slide 3 --slide 6 --width-mm 180 --reuse round1 --quick
python scripts/origin_figures.py print SI_Figures.pptx si-pages --formats pdf
```

- 不给 --slide 时仅导出可见页。指定页码从 1 开始，包括明确指定的隐藏页。--width-mm 默认取整页原宽。指定后按比例缩放整页，字号和线宽也会改变。过小时回到组图步骤重排，配合 `flow=balanced` 和 `min_tick_pt`。位图支持 300 或 600 dpi。若要复用这一轮，保留 pdf 格式。
- 新导出使用 Windows 桌面版 PowerPoint，在独立会话中对任务副本按指定[打印范围](https://learn.microsoft.com/en-us/office/vba/api/powerpoint.printranges.add)逐页[导出 PDF](https://learn.microsoft.com/en-us/office/vba/api/powerpoint.presentation.exportasfixedformat)。只在运行时加载已有的 PyMuPDF、pypdf、Pillow 和本机 Office 依赖。输出 PNG 与无损压缩 TIFF 来自同一张最终 PDF。避免另用屏幕截图作为投稿文件。
- PowerPoint 可能把高分辨率 PNG 压缩成低分辨率 JPEG。程序按页定位独立矩形图片，要求原图为不透明 RGB PNG、位置与内容唯一匹配、原图两边像素均更高。对比几何、局部颜色和整图像素差后，仅恢复满足条件的图片。回读时检查替换像素、其他图片、文字、路径和所有图片位置。裁切、旋转、特效、透明、嵌套组、色彩配置或共享资源等无法可靠确认的情况沿用宿主输出。用 --keep-host-images 可完全关闭恢复。
- print.json 的 pictures 记录顶层图片的处理结果，images 记录实际像素和印刷 ppi，text_sizes 记录可读文字的字号、段数及其中纯数字的段数，vector_paths、stroke_pt 给出可提取路径数量和线宽。纯数字也可能是注释。不能把图中所有小字都当成坐标刻度。导出 600 dpi 位图不会给已有低清照片增加细节。
- --reuse 只传入可信的上轮目录。按页核对源页、母版、主题、关联媒体、嵌入对象、作者、图片恢复选项及上次 PDF 指纹。仅换印刷宽度可在原 PDF 上统一缩放。只换位图分辨率或格式也可复用 PDF。遇到外部关系、显式日期域等不可靠来源会重新导出。主机字体或 Office 改变时省略 --reuse。
- --quick 在输出就绪时返回。后续启动 Office 或交付前按[预览清理规则](quality-gates.md)确认 cleanup.json 的 cleanup 为 complete。普通同步调用会等私有实例退出。重建时始终使用新目录。

**先制图、再导出时中途失败。** 若首步已生成 PPTX，统一入口会报告其路径及 SHA-256；若印刷失败，在首件旁以独占方式保存小型 `*.print-input.json`。在同一可信工作目录用相同制图请求、选项与原输入重试，只把核对过的 PPTX 交给原印刷阶段（仍需本次 `--allow-host`）。也可单独纠正下游页码/尺寸；这不会重新制作首件。源文件、产物、必需的 Scene 旁件或凭据不符时会拒绝，不覆盖旧内容。印刷输出目录已存在时不会自动使用或删除其中内容。移动至另一台 Windows 电脑或确需另存时，先对照已报告的 PPTX 摘要，再按 `print_continuation.manual_print` 指定页/宽度/格式/dpi 单独打印到新目录。该本地凭据是可恢复性检查，不是来源认证；不要使用不受信任的文件和凭据来续印。该功能只处理明确的两步制图→打印，不恢复任意外部工作流。

**已附成品 PPTX，但原话只说“科研图”。** 例如 `scientific_ppt.py --brief --request "把科研图导出为 90 mm 宽 300 dpi 的 PDF 和 PNG。" --source figure.pptx` 在不打开 Office 的情况下给出已绑定的规格。正式执行同一请求，增加 `--execute --output 新目录 --allow-host`；只读源稿，逐页印刷，不需另写模板规则或 JSON。这一单文件、单步简写需要明确印刷宽度和目标格式；PNG/TIFF 还要给 300 或 600 dpi。只出 PDF 不因未写位图 DPI 而阻塞。不同规格备选项或未支持的附加操作要先澄清，不能默认套 90 mm/300 dpi。默认仅导出可见页，明确页号可单独选页。需要在 Origin 内改变曲线、另行排版、先生成图稿或打印一个选区，并非本简写执行的整页导出。Linux 不会替换为其他渲染器冒充 Windows PowerPoint。
