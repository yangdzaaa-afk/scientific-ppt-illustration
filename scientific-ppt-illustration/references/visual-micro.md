# 显微组图、频域与定量测量

运行 `python scripts/origin_figures.py micro job.json new_folder`。只做拼图选 image。定量分析与派生图像需要用户明确指定。沿用已有环境的 Pillow、NumPy、SciPy 与 python-pptx。

## 直接从原始 SEM/TEM 文件生成图版

允许保留真实微图作图片（Hybrid）时，可直接传入 `.tif/.tiff/.png/.jpg`，不用先把像素写成 JSON：

```bash
python scripts/scientific_ppt.py --brief --execute --request "保留显微原图为图片，添加500 nm比例尺和 ROI [180,150,280,220] 区域框及局部放大图，生成PPT" --source micrograph.tif --output figure_bundle
python scripts/scientific_ppt.py --brief --execute --request "把显微图总览的比例尺改为 0.25 µm" --source figure_bundle/microscopy.pptx --output edited.pptx
```

- 输出 `microscopy.pptx`、`measurements.json`、`source-display.png`。保留原始源文件字节与 SHA-256；PPT 只嵌入同尺寸、解码像素相同的显示 PNG，区域放大为同一张真实图片的原生裁剪；标尺、标签、ROI 框和可选署名是独立原生对象。原有烧录文字或标尺不删除、不挪作新物理校准；新标尺放图外。照片内部不是矢量，也不自动分割、计数、拟合粒径或据像素推断物种。
- 现可直接识别单帧、正向、8 位透明度不变的 L/不透明调色板/RGB 微图。16 位原始强度、多帧堆栈、ICC 颜色变换、异方像素、台倾修正和非线性空间畸变需要审阅过的显示/标定方案，不静默转 8 位或推回真实三维表面长度。
- Zeiss TIFF 的 CZ_SEM tag 34118 必须给出已标定的 `AP_PIXEL_SIZE`、`DP_PIXEL_SIZE` 状态和正确 `DP_IMAGE_STORE`，同时与两个轴上的真实视场宽高核对（记录舍入容差 0.5%）。这是仪器声明的图像平面标定，不是实验室外部溯源认证。**300 DPI、标称放大倍数或图像宽度本身不是物理像素间距。**
- 其他仪器若已知可靠标定，可以明确给出“1 px = 2 nm”/“2 nm/px”，或传入第二个源校准 JSON，例如 `{"source_sha256":"<原图的实际SHA256>","pixel_size":2,"unit":"nm","calibration_source":"已复核的标样记录"}`。外部图片可另加单行 `attribution` 署名/许可/来源链接，它会保留在页脚。输入校准与元数据冲突、缺物理标定或要求凭图猜尺度时，不产出物理标尺。只做像素 ROI 时可明确说“不要比例尺”。
- ROI 的 `[左,上,宽,高]` 是原始像素，左上为零。审核前不要让系统挑“看起来像颗粒”的区域。放大裁剪采用 PowerPoint 可表示的边界，记录实际与目标像素范围；用真实嵌入图的 SHA、图框宽和可见像素宽核验标尺/标签。总览和局部的标尺可以有不同的合适长度。
- 对本入口的已绑定面板，以上“总览/原图/放大图”的定向长度修改同时更新标尺宽和文字，并验证其他面板、图像、裁剪和原件不变。已有不一致的手动缩放/文字、丢失标定或长度放不下时拒绝写出。更换 ROI 时从原图用新的像素框重建一份，不要单独挪框后声称原来的放大视图仍联动。已有第三方 PPT 的图片请用[已存在图框的标尺核对流程](micrograph-scale.md)。

## 原图与局部放大

```json
{"mode":"image","source":"tem.png","label":"HRTEM","step":0.025,"unit":"nm","roi":[12,20,96,96],"lattice":[[24,40],[64,40],5]}
```

文件路径相对 JSON。用无旋转单帧 PNG、JPEG 或 TIFF。图上点按零起始像素中心给 [x,y]，原点在左上。roi 是整像素 [左,上,宽,高]。原图和放大图嵌入同一文件，局部视图使用 PowerPoint 原生裁剪。导出 microscopy.pptx，各面板保留图片和可编辑标尺、区域框、测量线、文字。成组等比缩放时标尺同步。随后人工重新裁剪或单独缩放照片时需重新标定。

step 为每像素长度，unit 为单位。沿用可靠的等距标定，可指定 bar 为标尺长度。没有标定时保留像素单位并省略物理标尺。主动指定 lattice 时，选取垂直于条纹的两点及之间的完整间隔数，例中测得 0.2 nm。normal_deg 从向右方向逆时针量到条纹法线，模 180°。不据此单独指认晶面。

## FFT 与衍射

- fft 读取单通道原图。可用 roi 限定区域。去均值后二维 FFT 并中心化，输出 log(1 + |F|) 的 spectrum.npy 和预览。peak 为所选频谱像素，例如 [58,48]。相对整数中心 [宽//2,高//2] 分别按两轴频率步长换算，输出间距和方向。先核对选峰及谐波。可显式指定 annulus 为内外半径，例如 [3.5,4.5]，单位是每长度的周期数。硬环形掩膜可能振铃，bandpass.npy 是逆变换实部，勿用于替代原始强度。
- saed 使用 center、radii 和/或 spots。给定 reciprocal_step 为每像素倒长度，使用 1/d 约定，length_unit 为实空间单位。环与斑点按给定位置圈出。measurements.json 同序记录间距，不执行物相匹配。

```json
{"mode":"saed","source":"saed.png","center":[256,256],"radii":[60,98],"spots":[[316,256]],"reciprocal_step":0.05,"length_unit":"nm"}
```

## Mapping 与断层

标量输入可用无表头 CSV、实数 NPY 或灰度单帧图。所有派生 PNG 仅用于显示。measurements.json 保留输入 SHA256、参数、测量值和显示范围。各模式只读源文件。

```json
{"mode":"eds","step":2,"unit":"nm","channels":[{"source":"A.npy","name":"A","color":"#00BEDF","range":[0,90]},{"source":"B.npy","name":"B","color":"#FF8238","range":[0,130]}]}
```

- eds 和 eels 使用已经配准的元素通道或谱窗积分矩阵，逐通道按指定范围裁切并线性着色，RGB 相加后截断。clipped_pixels 记录叠加饱和像素数。相同矩阵尺寸无法保证已配准，不能用任意独立色阶直接比较浓度。
- ebsd 的 source 为已着色取向图，grains 为同尺寸整数晶粒编号矩阵，0 为背景。按相邻编号变化显示边界，grains.csv 给出正编号面积。取向解算及晶粒分割留在源软件。
- tomography 的 source 为等距 [z,y,x] 实数 NPY。指定 slices 如 [["z",8],["y",20],["x",15]] 和统一 range 如 [0,4095]。按所选轴抽取截面，剩余两轴保持原矩阵顺序。

## 接续 Origin

输出出现 request.json 时可直接运行 `python scripts/origin_figures.py build new_folder/request.json graph_folder`。

- afm 用原始高度矩阵，给 height_unit。输出相对全图均值的 Sa、Sq，不做平整。可选 profile 如 [[0,10],[100,10]]，沿线双线性采样到 Profile.csv。可选 tile 为同时整除宽高的方块边长，Sq.csv 按块记录相对于各自均值的均方根粗糙度。非恒定、至少两行两列时生成等值图请求。坐标为相对左上块中心的偏移，Y 沿图像向下递增。无需 Origin 的原生 PPT 方格与 Y 刻度也遵循这个图像坐标约定；色标仍由低到高，普通笛卡尔标量图不反转。
- particles 给原始显微图 source 和配准的二值 mask，或给灰度图及 threshold。默认取大于阈值的前景，dark 为真时取小于等于阈值。四连通，默认 exclude_border 为真，可用 min_pixels 排除小颗粒。先排除标尺、文字并检查 mask.png，显式选择 watershed 时再拆分黏连颗粒。输出 labels.npy、particles.csv。质心为像素坐标，面积为单位平方，等效圆直径为长度，长宽比用像素二阶矩，圆度用四方向 Crofton 周长估计，小颗粒可有离散偏差。整数 bins 至少为 2，生成等宽计数柱图。仅显式要求 fit 为 lognormal 时拟合固定零位置的对数正态分布，以每个区间的累计概率差乘样本量计算期望计数。
- repeats 按共同分箱**逐次**统计：每列分母是该次测量保留的颗粒数，不按总颗粒数合并，也不计算均值曲线、误差棒或置信区间。例：“比较多次独立重复的粒径分布，按相同分箱分别输出各组频率，不合并样本。”给统一入口一份已有 repeats JSON 和新的输出目录，原始粒径表保持不变。`measurements.json` 记录每列对应的来源、单位依据、表的 SHA-256、颗粒数及共同边界；`Repeats.csv` 与可迁移的 `request.json` 供后续原生 Origin 制图，本步不生成 OPJU/PPTX。
- 新的 particles 输出会把 particles.csv 的整文件 SHA-256 写入同目录的测量报告。改名后只要报告与字节仍匹配，校验仍有效。与报告或可选逐表 `unit` 冲突不会自动换算；μ/µ 仅等价于同一微前缀拼写。旧版无表摘要的报告只按标准文件名和相邻约定核对并标明 legacy；不能用它验证改名的旧表。没有测量报告的独立 CSV 可沿用显式 `diameter_unit` 声明，但报告会标出它不是已核验的标定。不能用同一表或同一张已记录的原图冒充两个独立重复；不同文件、不同摘要本身也不能证明实验设计的独立性。若表字节恰好相同，须有可匹配且记载不同原图指纹的测量报告。

```json
{"mode":"repeats","diameter_unit":"nm","bins":12,"replicates":[{"name":"R1","source":"run1/particles.csv"},{"name":"R2","source":"run2/particles.csv"}]}
```

## 黏连颗粒分割与修订

可选依赖见 [requirements-micro.txt](../requirements-micro.txt)，仅在指定 watershed 时加载 scikit-image。颗粒统计默认逐个测量四连通区域。需要分开黏连颗粒时可使用预先配准的 mask 或单通道 source 加阈值。mask 的背景为零，前景统一为 1、255 或 65535 中一种，也支持布尔矩阵。掩膜与原图必须在同一坐标系，先根据实验依据剔除标尺、文字与无效区域。

```json
{"mode":"particles","source":"sem.tif","mask":"foreground.png","step":0.25,"unit":"nm","watershed":{"prominence":0.5},"min_area":1.5,"bins":12}
```

1. 由前景到背景的欧氏距离确定峰，在负距离图上执行有标记的四连通分水岭。prominence 为 h-maxima 的高度阈值，单位随 step 和 unit，未标定时为像素。每个连通区域保留局部最高峰。较高阈值可抑制浅峰，等高峰仍可能分别保留。此参数不指定最小粒径。
2. 查看 segmentation.png 中叠加的轮廓和种子。黄色为种子，青色为保留的轮廓，橙色为过滤掉的轮廓。原照片独立保留。预览中的高位深灰度会线性拉伸到 8 位。mask.png 展示保留的二值前景，两个相邻标签在其中可能连成一块。
3. 如果种子位置不合适，编辑导出的 markers.json 副本，改用 `"watershed":{"markers":"revised.json"}` 并指定新输出目录。也能内联 `"watershed":{"markers":[[26,30],[51,30]]}`。每个种子为原图整数 [x,y]，落在前景内，互不重复。每个连通区域至少提供一个种子，包括随后可能过滤的区域。
4. partition.npy 保留完整分割，无前景像素损失。按分割后标签分别排除触边区域和过小区域。min_area 采用标定长度的平方单位，与 min_pixels 二选一。labels.npy 与 particles.csv 保留原种子序号，编号从 1 开始。measurements.json 记录连通区域数、分割数、保留数、筛选前后面积以及保留颗粒的平均和中位等效直径。等直径样本的整数分箱范围取该直径的 95% 至 105%。

分水岭推测二维边界，不能恢复被遮蔽部分的真实粒径。长条、空心、多孔或深度重叠的颗粒容易过分割或漏分割。先用代表性区域和人工计数比较，跨样本对比时保持统一标定和分割依据。

## 原图、局部视图和定量剖面

选择 `mode: "profile"` 可将一个原始视野和一个局部选区中的 1–4 条剖面一起制图。只需放大照片时仍用 image。代码不推断尺度或分割阈值。

```json
{
  "mode": "profile",
  "source": "frame.tif",
  "roi": [32, 40, 180, 180],
  "step": 0.2,
  "unit": "nm",
  "centered": true,
  "paths": [
    {"name": "Horizontal", "start": [42, 130], "end": [202, 130]},
    {"name": "Vertical", "start": [122, 50], "end": [122, 210]}
  ]
}
```

- 所有端点与 seed 都是原图的 [x,y] 像素中心坐标，位于 roi 内，左上角从 [0,0] 计。每条线按起点至终点排列，具备空间时用圆点标出起点。水平和竖直的整数端点逐像素直接读取，其他方向按不大于一个像素的间距双线性采样。原图和局部视图共享未修改的图片，轮廓、采样线、图例和标尺为原生对象。无标定时距离和标尺均用 px。
- centered 默认为 false，横轴从起点计。为 true 时每条线独立以几何中点为零。只比较采样几何上有意义的方向和位置。可以用 signal_axis 指定信号轴名，使用 xlim 和 ylim 的 [最小值,最大值,步长] 明确显示范围。不得截掉实测值。每条路径可给 color，同步到剖面图及原生图例。
- 需要分割时额外给 seed 和二值 mask 或 threshold。mask 与全图同尺寸。threshold 可给固定数值或显式指定 otsu 在选区内计算。亮目标取高于阈值的像素，dark 为真时取低于或等于阈值的像素。只量取 seed 所在的四连通区域，保留孔洞，遇到选区边缘时扩大 roi 后再测。原生轮廓只作显示，原始二值分区保存为 roi_mask.npy。面积等于像素数量乘每像素长度的平方，等效圆直径为 2√(面积/π)。不可仅据此推断三维形态。
- 运行 `micro job.json prepared` 后用 `build prepared/request.json profiles.opju` 独立出图。用 `build prepared/compose.json figure_folder` 将 microscopy.pptx 第一页与 Origin 剖面组合，默认 16∶9，可通过 layout 覆盖排版参数。profiles.csv 保存每条剖面的独立距离和信号列，measurements.json 记录采样方式及结果。手动移动剖面线不改变数据，调整路径需重新生成。

灰度 TIFF 可用原位深分析。某些显微镜输出的 RGB 图在所选区域内三通道完全相同，透明度为全不透明时可直接读取同一灰度值。实际彩色图、透明区域或解码后位深下降的定量输入需改用仪器导出的无损单通道文件。

公开验收例：[Temple 等（2018），University of Leeds，FeRh 图形化岛数据集](https://doi.org/10.5518/453)，两个 SEM TIFF 的[逐文件 CC BY 4.0 许可与下载页](https://archive.researchdata.leeds.ac.uk/430/)。`4_20071703.tif` 与 `4_200717_3_0_45_se205.tif` 的仪器标定分别是 8.488 与 1.946 nm/px；不要跨视场复用。原图烧录的 1 µm/100 nm 刻度中心跨度分别约 118/51 源像素，可独立交叉核对；这些数值仅针对这两个具体数据文件，不是通用仪器系数。仓库测试用合成标样，不把任何生成纹理当实验结果。
