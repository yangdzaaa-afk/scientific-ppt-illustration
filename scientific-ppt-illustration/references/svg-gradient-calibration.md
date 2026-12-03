# PowerPoint 渐变插值反例记录

2026-12-03，主会话在 macOS PowerPoint 串行渲染两个原生黑白 probe，本开发会话只读取既有 PPTX/PNG 并重复数值采样，没有操作 PowerPoint。两个 probe 均为 Canvas 400×300、矩形 `(50,50,300,200)`、无 stroke、`srgbClr` 黑 0→白 100；线性 `ang=0 scaled=0`；径向 `path=circle`、focus `(.5,.5)`。PNG 为 712×534，采样用页面坐标按 1.78 比例定位。

原产物由主会话保留在 `outputs/round2-acceptance-20261203/gradient-calibration/`：`native-linear.pptx` 与 `linear-powerpoint/slide-1.png`；`native-radial.pptx` 与 `powerpoint/slide-1.png`。本记录不复制或修改这些产物。

读取时 SHA-256：

- `native-linear.pptx`: `5df50ce3944b11620607b3fc828240dffe48652dbc725e4f4730a9a36f11fba0`
- `linear-powerpoint/slide-1.png`: `ce4ba0316c9c3d2e913acffb924ca7d4176d066af09f2d38d87871659c8e5ee2`
- `native-radial.pptx`: `fb7de5bcca51b7a1c9bad4dff27bdbbe85823296a07ad18ef458098352671479`
- `powerpoint/slide-1.png`: `6cb13b644761766e3913f8ca9cf5f8af7090d29daa8ac1692e4bac3d477bc161`

线性 y=150：

| 页面 x | 实际灰度 | SVG 非预乘 sRGB 参考 | 候选 smoothstep→linear-light/sRGB |
| --- | --- | --- | --- |
| 80 | 42 | 26 | 47 |
| 125 | 106 | 64 | 110 |
| 150 | 137 | 85 | 139 |
| 200 | 187 | 128 | 188 |
| 250 | 223/224/223 | 170 | 223 |
| 275 | 237 | 191 | 237 |
| 320 | 252 | 230 | 252 |

径向中心 `(200,150)`，参考外接圆半径 `hypot(150,100)=180.27756377319946`：

| 页面点 | 实际灰度 | SVG 非预乘 sRGB 参考 | 候选 smoothstep→linear-light/sRGB |
| --- | --- | --- | --- |
| 200,150 | 0 | 0 | 0 |
| 250,150 | 118 | 71 | 120 |
| 200,200 | 118 | 71 | 120 |
| 300,150 | 201 | 141 | 201 |
| 300,225 | 228 | 177 | 228 |

候选列用 `s=3t²−2t³`，再将线性强度 `s` 经标准 sRGB 编码后量化；它只解释部分现象，未证明 PowerPoint 的完整算法，也未校准彩色/透明 stop。PNG 渲染与采样也有离散误差，但远小于表中的主要差异。不能把按 XML 色标套用 SVG 插值公式的程序结果当作实际显示证据。

结论是默认严格拒绝 SVG 渐变；显式 `native-approximation` 输出允许编辑原生渐变，但显示误差未认证。当前不提供声称 SVG 显示等价的模式，也不基于这两个 probe 自动生成校正色标。

文档核对：[SVG 2 stop 插值](https://www.w3.org/TR/SVG2/pservers.html)、[DrawingML GradientFill](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.gradientfill?view=openxml-3.0.1)。已查 `GradientFill` schema 的属性/子元素没有直接选择 SVG sRGB 插值的字段；其他 WinUI/GDI+ API 的颜色插值选项不能当作 DrawingML 同等能力。
