# SVG 颜色与原生渐变近似

`scripts/svg_paint.py` 解析受限 SVG 颜色与 paint server；`import_svg` 默认 `gradient_mode="strict"`。纯色、透明色、几何和组件引用保留原默认行为。默认严格模式拒绝实际使用的任何 SVG 渐变，因为 PowerPoint 的渲染插值已在黑白线性与径向 probe 中被证实不同于 SVG sRGB 插值。

## 显式选择原生近似

只有主动接受显示差异时，使用 `import_svg(source, gradient_mode="native-approximation")`，或 CLI 的 `--gradient-mode native-approximation`。该模式仍生成可编辑的 PowerPoint 原生形状/渐变，不插入 SVG/位图，但颜色/透明度及径向参数在真实显示中的误差未认证、未给出误差上界。没有启用自动色标校正，也不把少量黑白 probe 拟合外推到任意颜色/alpha。

```bash
"$SKILL_PYTHON" -B scripts/compile_svg.py --svg source.svg --output new.pptx --gradient-mode native-approximation
"$SKILL_PYTHON" -B examples/build_svg_gradient_benchmark.py --out-dir <新目录> --gradient-mode native-approximation
```

单个 SVG 也可经统一入口：`按参考图重建可编辑PPT，源渐变可用原生渐变近似`，或 `Convert the SVG to editable PowerPoint; approximate source gradients with native gradients`。仅在明确接受近似时使用；`--brief` 仍给出来源渐变对象数、未校准及无误差上界提示。纯色对象不增添渐变或高光。默认原样请求依然严格，不能把光栅、其他源类型、复合编辑或精确匹配要求当作近似授权。需要第二版时在新文件上**另行**请求修改一个已核对的原生渐变色标；导入会将 SVG 的轴向范围映射到原生形状填充框，原生位置/序号不一定等于源 offset。要按原始 stop 重新计算整场，请改原 SVG 后重新导入。

Scene metadata 的 `gradient_policy` 及各渐变叶节点的 `paint_gradient` 都记录此模式、源插值、PowerPoint 插值未校准、显示等价性未建立、`rendered_error_bound=null`。CLI 会打印相同状态。渐变的默认拒绝在 PPTX 和 scene sidecar 落盘前发生；无效的模式值也会拒绝。

## 颜色与 paint server 子集

- 颜色保留原有 `#RGB`、`#RRGGBB`、基本颜色名、`none`、`currentColor` 和 `inherit`；`transparent` 为透明黑。增加逗号形式 `rgb(r,g,b)` / `rgba(r,g,b,a)`：RGB 通道全为 0–255 数值或全为 0–100%，alpha 为 0–1 或 0–100%。范围外、非有限值、混合单位、CSS4 空格/slash、HSL、颜色配置文件和未知名称拒绝。
- RGBA、`stop-opacity` 与 `fill-opacity` 在源 paint IR 中相乘。源参考模型在非预乘 sRGB 中独立插值颜色与 alpha；这是源模型，不是 PowerPoint 实际插值公式。
- 根级 `defs` 接受 `linearGradient` / `radialGradient` 及直接 `stop` 子级，2–30 个 source stops，offset 在 [0,1] 且非递减；同类型本地 `href` / `xlink:href` 可继承属性与缺省 stop 列表。循环、悬空、外部、异类和重复 ID 拒绝，所有定义先验证。只接受 `pad` 与 `sRGB` 源插值；渐变 stroke、paint fallback、pattern、CSS、filter/mask、非 unit 组 opacity 不扩展。

## 参数编码范围

近似模式以 `t(P)=dot(P-S,E-S)/|E-S|²` 构造线性源参数场，组合 gradientUnits、gradientTransform、对象/use/viewBox 矩阵，再用原生路径填充框四角参数范围重映射色标位置和方向。SVG 曲线真 bbox 与 Canvas 路径控制点 hull 分别处理。编码 stop 位置量化到 1/100000。仅当相邻源站点最终编码的 RGB 和 alpha 都相同，才合并落在同一格点的冗余站点（如端点与极短的 pad）；不同编码颜色或透明度碰撞时仍拒绝。这些检查证明场和 XML 参数的构造关系，不证明 PowerPoint 像素颜色等于 SVG。

径向近似保留已有限制：`r>0`、`fr=0`、焦点和中心重合；完整度量 `Q=A⁻ᵀA⁻¹/r²` 必须有限、正定且圆形（`Qxx≈Qyy`、`Qxy≈0`）；中心与原生填充框中心一致，源半径与该框半对角外接圆相符。它只约束编码坐标，不能保证实际径向插值。默认 objectBoundingBox 50% 圆半径与原生外接圆不等价，明确拒绝；非方形 bbox 与非均匀变换也不能只检查 x 半径。合法反射/补偿变换圆场仍可在显式近似模式输出。

## 实机证据与检查含义

主会话于 2026-12-03 提供的 PowerPoint probe，Canvas 400×300、rect(50,50,300,200)、black0→white100、无 stroke：水平线性中心 x=200 的实际灰度为 187，SVG sRGB 参考为 128；径向距中心 50 px 的横/竖实际灰度均为 118，按外接圆半径的 SVG sRGB 参考约为 71。两者不等价。smoothstep 后 linear-light→sRGB 与部分黑白样点接近，但这只是候选解释，不作为支持任意颜色/alpha 的校准结果。数值与来源见 [svg-gradient-calibration.md](svg-gradient-calibration.md)。

综合案例包含浓度带、金属薄膜、透明微结构及各两个变换实例，明确标记概念示意与近似显示。构建器的 `encoded_parameter_checks` 仅检查坐标和 XML stop 在假设 SVG 插值下的数值关系；native audit 仅检查原生结构。两者都不能作为实际颜色一致性证据。PowerPoint 显示、编辑、保存重开继续单独记录。

## 后续接口

clipPath 几何 API 需要同一最终坐标系的预算受限矢量相交、保序片段、孔洞/拓扑及误差字段；原 paint field 与原对象 bbox 不能被裁剪片段 bbox 替换。裁剪接入不改变当前渐变默认拒绝策略。要扩大可信渐变显示范围，需要跨颜色、alpha、形状与变换的实际渲染对照，找到可验证的原生控制或单独认证有界近似。

依据：[SVG 2 paint servers](https://www.w3.org/TR/SVG2/pservers.html)、[DrawingML GradientFill 的属性与子元素](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.gradientfill?view=openxml-3.0.1)。后者列出的 `flip`、`rotWithShape`、`gsLst`、`lin`、`path`、`tileRect` 未提供直接指定 SVG sRGB 插值的字段。
