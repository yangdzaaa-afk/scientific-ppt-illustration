# SVG 路径数据到原生图形

需要接入外部矢量几何的 path d 数据，或绘制相对路径、平滑曲线和椭圆弧时，使用 scripts/svg_paths.py 与 Scene IR 的 svg_path 适配器。输出为真正的 DrawingML 自定义路径，不插入 SVG 图片。此入口只解析路径数据；受支持的 XML 文档、viewBox、分组和样式通过独立的 [SVG 文档导入器](svg-documents.md) 处理，CSS样式表、defs/use、裁剪、文字、图片及特效仍未接入。

```python
from svg_paths import parse_svg_path
commands = parse_svg_path('M100 0 A100 60 0 0 1 -100 0 A100 60 0 0 1 100 0 Z')
shape = canvas.path('Elliptical contour', list(commands), 'A9BBC8')
```

支持 M/L/H/V/C/S/Q/T/A/Z 及全部小写形式、隐式重复参数、moveto 后的隐式 lineto、指数记数、相邻符号/小数以及紧凑弧线标志。输出为不可变的绝对 M/L/C/Q/Z 命令。S 只继承 C/S 控制点，T 只继承 Q/T 控制点；其他命令重置反射状态，Z 将当前位置恢复为子路径起点。与浏览器的错误后部分绘制不同，畸形输入全部拒绝，不交付截断轮廓。

## 椭圆弧与数值范围

A/a 的端点式椭圆弧按照 W3C 算法转成三次贝塞尔段：负半径取绝对值、零半径转直线、相同起终点省略、过小半径按比例修正。每段默认最多 45°；arc_max_degrees 接受 1–90。转换保留精确输入终点，内部点为浮点几何近似。减小角度通常能提高精度，同时增加命令数；这是角度上限，不是经过证明的屏幕空间或物理误差界。

路径字符串最多 1,000,000 UTF-8 字节；max_commands 接受 1–20,000，同时限制输入参数组和输出命令，省略的退化弧也占输入预算。数字、累计相对坐标及输出控制点须有限，并在 DrawingML 逻辑坐标范围内。超出浮点可表示范围、数值下溢或无法稳定求值的弧线明确报错，不静默清零。独立函数允许空路径返回空元组；场景对象则要求有可表示的几何。

## 统一场景调用

```json
{
  "id": "contour", "type": "svg_path",
  "geometry": {
    "d": "M0 0h100v60H0Z",
    "matrix": ["stretch",0,0,1,0,0],
    "arc_max_degrees": 45
  },
  "transform": {"translate": [200,150], "scale": 1.5},
  "style": {"fill": "A9BBC8", "stroke": "456371", "line_width": 1}
}
```

把对象加入 [Scene IR](scene-compiler.md) 场景并声明 stretch 参数即可编译。d 为完整路径字符串，不在其中插值或执行表达式。matrix 的六项和 arc_max_degrees 可以使用现有有限参数表达式；未知字段拒绝。

matrix 采用 [a,b,c,d,e,f]，映射 x'=a*x+c*y+e、y'=b*x+d*y+f，要求有限且可逆；默认单位矩阵。几何先按 matrix 变换，再应用场景累计平移和正均匀缩放。矩阵支持几何旋转、非均匀缩放、剪切和镜像，但仅改变几何坐标；描边宽度和渐变仍遵从现有场景样式规则，不表示完整 SVG transform 的样式语义。

适配器复用现有路径 prepare/emit：继承样式、嵌套组、身份映射、根锚点及依赖重新求值都可使用；展开后的弧线命令与普通路径、region 一起计入 max_path_commands。连接符目标范围保持已验证的根级二维 rect/ellipse。仅移动/关闭或所有绘制段均为零长的路径拒绝；非零宽/高小于 0.1 逻辑 px 也拒绝，避免 Canvas 视口钳制造成拉伸。精确水平/垂直线仍可输出。

填充采用原生非零绕数语义，孔洞须使用与外环相反的方向。没有自动 evenodd 转换、路径布尔或自交修复；需要有效多边形区域时使用 [region 适配器](scene-regions.md)。布局边界沿用 Canvas 的控制点包围框，并非曲线极值或描边可见范围；最终仍需实际渲染检查。

## 集成验收入口

`examples/build_svg_path_benchmark.py --out-dir <新目录>` 读取 examples/scenes/svg-path-geometry.json，生成基准版与参数改变版，包含环形电极真实孔洞、相对平滑曲线膜及矩阵变换液滴。板宽变化通过锚点传播至其他组件，局部颜色和路径保持可独立编辑。它们是开发者构造的概念案例，不代表应变、润湿计算或陌生对象盲测。

原生渲染、移动及保存重开范围见 assets/validation/svg-path-scene-macos-20261203.json。完整 SVG 文档导入、CSS 继承、裁剪与文字需要独立实现和验证，不能从 path d 支持推断其已完成。

算法和语法依据：[W3C SVG 路径规范](https://www.w3.org/TR/SVG2/paths.html)、[W3C 椭圆弧实现说明](https://www.w3.org/TR/SVG/implnote.html#ArcImplementationNotes)。
