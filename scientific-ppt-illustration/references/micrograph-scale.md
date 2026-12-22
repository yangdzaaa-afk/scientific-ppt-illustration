# 显微图、放大框与原生比例尺

对已有 PPTX 的 TEM、SEM 或 EDS 图层，先核实仪器记录或作者给出的**嵌入图像每像素物理长度**。若图像已经重采样，先按来源记录换算像素间距。打印 DPI 和屏幕尺寸都不能提供显微标定。若图片包含原有标尺、图例或留白，先确认实际成像区域和有效标定。

~~~powershell
python scripts/micrograph_scale.py inspect source.pptx
python scripts/micrograph_scale.py apply source.pptx bars.json marked.pptx
python scripts/micrograph_scale.py review marked.pptx bars.json
~~~

`inspect` 列出可用图片的页码、原生 ID、名称、嵌入数据 SHA-256、原始像素尺寸、可见区域 `roi_px` 及拉伸提示。用指纹把标定绑定到核实过的图像。若需新建放大图，可先按[局部编辑](local-editing.md)的 `inset` 操作建立同源裁切副本。

以下 `bars.json` 仅示范参数。第二项用 `overview` 选定同一页的总图，在总图上标出当前放大图对应区域。已有裁切量和嵌套组的缩放均纳入计算。

~~~json
[
  {"slide":1,"image":{"name":"TEM"},"id":"a","sha256":"<嵌入图指纹>","step":0.5,"unit":"nm","bar":100,"corner":"bl"},
  {"slide":1,"image":{"name":"detail"},"overview":{"name":"TEM"},"id":"b","sha256":"<同一指纹>","step":0.5,"unit":"nm","bar":50,"corner":"br","font_pt":8,"color":"FFFFFF","frame_color":"FFC349"}
]
~~~

- `step` 为原图像素间距，`bar` 为显示长度，二者使用同一 `unit`。支持 pm、Å、nm、µm、μm 和 mm。仅适用各向同性像素。按图片可见宽度乘以 `bar / (step × 可见像素数)` 得到页面标尺宽度。相同嵌入图的标定须一致。
- 选择器可用 `name`、`shape_id`、`semantic_id`，组内重名可加 `within`。标尺放在图片内角，左上、右上、左下、右下分别为 `tl`、`tr`、`bl`、`br`。检查宿主显示，确保对比度足够且未遮挡关键信息。
- `apply` 只在新文件中加入可编辑的矩形、文字和可选放大框。对象名前缀用 `id` 指定，例如 `b.bar`、`b.label`、`b.frame`。原始图片和未修改的包部件保留。不会覆盖同名标尺。后续移图时将标尺与对应图片一同移动，并重新核对。
- `review` 不写回原件。检查图像指纹、裁切、标定、长度、标注和总图框。若检查旧版 `visual_micro` 生成的矩形标尺，可加 `"existing":{"bar":{"name":"Calibrated bar","within":"TEM"},"label":{"name":"Calibration","within":"TEM"}}`，配有 `overview` 时同时提供 `frame` 选择器。旧标尺应与图片同级，按长度和标签核对，不要求原有位置或语义记录。
- 支持单帧、正向、矩形的内嵌 PNG、JPEG、TIFF 或 BMP。旋转、镜像、拉伸超过 0.1%、异源放大框、图像替换或语义记录丢失时，先人工核实。核查结果不能证明原始标定无误，也不能证明不同 EDS 通道之间已完成空间配准。
