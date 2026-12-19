# 显微组图、频域与定量测量

运行 `python scripts/origin_figures.py micro job.json new_folder`。只做拼图选 image。定量分析与派生图像需要用户明确指定。沿用已有环境的 Pillow、NumPy、SciPy 与 python-pptx。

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

- afm 用原始高度矩阵，给 height_unit。输出相对全图均值的 Sa、Sq，不做平整。可选 profile 如 [[0,10],[100,10]]，沿线双线性采样到 Profile.csv。可选 tile 为同时整除宽高的方块边长，Sq.csv 按块记录相对于各自均值的均方根粗糙度。非恒定、至少两行两列时生成等值图请求。坐标为相对左上块中心的偏移，Y 沿图像向下递增。
- particles 给原始显微图 source 和配准的二值 mask，或给灰度图及 threshold。默认取大于阈值的前景，dark 为真时取小于等于阈值。四连通，默认 exclude_border 为真，可用 min_pixels 排除小颗粒。先排除标尺、文字并检查 mask.png，黏连颗粒需预分割。输出 labels.npy、particles.csv。质心为像素坐标，面积为单位平方，等效圆直径为长度，长宽比用像素二阶矩，圆度用四方向 Crofton 周长估计，小颗粒可有离散偏差。整数 bins 至少为 2，生成等宽计数柱图。仅显式要求 fit 为 lognormal 时拟合固定零位置的对数正态分布，以每个区间的累计概率差乘样本量计算期望计数。
- repeats 汇总独立的 particles.csv，先确认标定单位一致。按共同分箱分别除以各组样本数转为百分比，仅生成 Origin 请求和统计结果。

```json
{"mode":"repeats","diameter_unit":"nm","bins":12,"replicates":[{"name":"R1","source":"run1/particles.csv"},{"name":"R2","source":"run2/particles.csv"}]}
```
