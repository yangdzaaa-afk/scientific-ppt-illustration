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

### 直接使用材料显微 OME-TIFF 的文件标定

同一个原图像素矩形也可写作“ROI 左上角 (40,33) px，宽 92 px、高 68 px”。这是左上原点的零基原图坐标，不是幻灯片坐标或物理长度；数字不全、单位不明或越界时不猜。

把原始 OME-TIFF 交给统一入口，例如：`保留显微原图为图片，添加 50 nm 可编辑比例尺和 ROI [40,33,92,68] 区域框与局部放大图，生成 PPT`。ROI 是**原始像素**的左、上、宽、高；比例尺是物理长度。产物是 Hybrid：显微像素仍是原图，两个比例尺、文字和总览区域框为原生形状。可以继续说 `把显微图总览的比例尺改为 25 nm` 单改总览，局部标尺不动。

支持第一 IFD 的 ImageDescription (270) 内有界的 **OME 2016-06**：一幅 Image、一份 Pixels、一个确实指向本文件 IFD 0 的 TiffData、一个 Z 和 T、与实际原图相同的宽高和 8 位标量／单个 RGB 样本通道。两轴 PhysicalSizeX/Y 必须都存在且换算为相同的正物理长度；缺省单位按此版 OME 规范是 µm，不是 nm。回执保留原值、两轴单位及其来源、图像/像素标识、描述摘要和原 TIFF 摘要。文件声明不是对仪器的独立测量。两轴冲突、与已声明的 ZEISS/用户校准冲突、多个平面/外部 IFD、另一个文件、分辨率金字塔等，不生成猜测比例尺。每轴标定都没给时，仍可提供另行核对且绑定原 TIFF 的标定；显示 DPI、物镜倍率、载物台坐标和 PhysicalSizeZ 不替代 XY。若仅请求没有标尺的 ROI，可保留原始像素并明示未核定的标定，不因此假造物理长度。

规范：[OME-TIFF 像素与 IFD 对应](https://ome-model.readthedocs.io/en/stable/ome-tiff/specification.html)；[OME 2016-06 Pixels 物理尺寸和单位](https://www.openmicroscopy.org/Schemas/Documentation/Generated/OME-2016-06/ome_xsd.html)。此入口不做显微粒子分割、立体结构反演或多通道配准。

另存已出具的显微图时，可以给出修改前后的明确物理长度，例如“已保存的显微图 PPT 只改总览的比例尺：把 80 nm 改为 0.04 μm。局部图的比例尺不要动，另存一份。”两端独立换算；原长度必须符合所选已保存面板，不会据此重新标定像素。

### 原始 Velox EMD 图像 → 可编辑比例尺

在运行本技能的 Python 安装可选依赖 `h5py`；给统一入口一份原始 `.emd` 和一个新的输出目录。例如：“把这份 EMD 显微图放进 PPT，加 20 nm 可编辑比例尺。”多组时按提示写出完整的 `/Data/Image/<id>/Data`，多帧时指定“第 2 帧”（从 1 起）。含能谱的混合文件必须指定图像路径，即使只有一个图像组；不会把 EDS、FFT 或未知探测器当成显微照片。只接受原始相机/明暗场采集来源、与图像匹配的尺寸和本帧明确的双轴物理标定。

PPT 内嵌真实栅格，独立原生横向标尺按 X 标定计算，图片外形保留 X/Y 实际比例。无符号 8/16 位样本原值不变；有符号 int16 无损加 32768 写入 PNG16，默认不拉伸对比度。如果需要看清很窄的强度范围，明确给出“显示窗 [-120, 450]”，只对显示图生成 8 位映射。原始 EMD 不变；`measurements.json` 留下数据集、帧号、元数据列、标定、来源与像素指纹、显示窗和截断数量。标尺与文字可分别在 PowerPoint 编辑；手动改动标尺长度后要重新核对物理意义。

版式依据（独立实现，未复制读器代码）：[RosettaSciIO FEI Velox](https://github.com/hyperspy/rosettasciio/blob/ca69d3588af72aaefbac4373204925fbc4239466/rsciio/emd/_emd_velox.py) 与 [openNCEM Velox](https://github.com/ercius/openNCEM/blob/8f4827adb4c3f7965171ac4bb9f1c3881767cb38/ncempy/io/emdVelox.py)，均为 GPLv3 项目。

若 `ImageSize` 大于存储矩阵，不能仅凭像素合并比例或中心偏移推算像距。此时请**明确附上同次采集、同一帧的原厂标定 TIFF 和原始 EMD（两个 `--source`，顺序不限）**。不按文件名自动搜图。仅接受已核实版本的 Ceta 单帧、完整未裁剪的有符号 16 位图像：探测器名和索引、读区、binning、矩阵宽高和方向必须一致；另核对 TIFF 探测器名/索引、带时区的绝对采集时刻及完整未旋转像素，不能用颜色拉伸图或截图。最终两轴标定须与独立的 [FEI Scan.PixelWidth/PixelHeight（米）](https://github.com/hyperspy/rosettasciio/blob/ca69d3588af72aaefbac4373204925fbc4239466/rsciio/tiff/_api.py) 分别吻合，不采用普通显示 DPI、不乘除 binning。收据包含两个输入的哈希、数据集和帧、标定与整图比较依据；这是同采集原厂输出的一致性核对，不是独立计量认证。没有可信的同帧 TIFF 时不生成物理比例尺。
