# 弯曲扫掠的有限内部颜色场覆盖

最终主仓库的六页 A/B 已完成实际 PowerPoint 渲染、逐页查看、保存及独立重开；根组与内部覆盖叶的移动、改色探针也已通过，见 [R12 实机记录](../assets/validation/round12-curved.json)和[公开原生图册](figure-gallery.md)。亮缝明显减少，但仍保留小暗痕；这不是任意弯曲表面的无缝或像素误差保证。以下窄探针和开发时的待验描述保留其历史范围，最终资格以该记录列出的文件与页面为准。

`curved_color_field.py` 在已接受的 R11 `SweepPlan` 上增加显式可选的颜色底层与内部覆盖。源 cubic、完整参数导数 C1 校验、半径、相机、世界光、连续侧面轮廓、端盘和原渐变分区均由原 prepare 保留。旧 `prepare_curved_sweep/emit_curved_sweep` 默认行为不切换；本模块不扩大扫掠的几何/可见性合同。

```python
from curved_color_field import (CurvedFieldOptions, prepare_curved_color_field,
                               emit_curved_color_field)
plan = prepare_curved_color_field(source, camera, appearance=appearance,
    options=CurvedFieldOptions(mode='interior-cover', width_px=.55))
group = emit_curved_color_field(canvas, 'Bend with field undercoat', plan)
```

## 真实细缝的分离证据

R11 的实际 PowerPoint crop 在底部暗区出现细小放射亮线。先前保存 OOXML 的共同圆环全部整数控制点一致；这排除了那些已测边界由独立 frame 量化成不同点的情况，但不证明抗锯齿像素完全填满。原渐变相邻字段仍有最高约10/255的有限 RGB 差，且底层采用未着色基色，远亮于暗侧。

R12 的两页窄 probe 保持 transport-1、fiber-2 的 cubic/半径/世界视向/光/基色/背景/对象尺度与画幅，只上下平移三行：A 原版、B 仅将底层改为同源环境光下限、C 再加内部字段覆盖。主会话实际 PowerPoint PNG 中，B 把亮线变为更明显的暗线，C 则显著压低多数细线。这支持边缘部分覆盖显露底层的解释。一般 source-over 公式可说明两个各覆盖50%的独立路径可能保留25%的底色贡献，但这里没有反解 PowerPoint 的精确采样/混合算法，也没有把“控制点相同”升格成 AA 无缝保证。

对实际 probe PNG 在同源圆环点及沿切向 ±.85 逻辑 px 的有限 bilinear 样点测量，transport-1 的中心 RGB-Linf 相对两侧均值的 p90 从原版7.08降到C的1.28/255；fiber-2 从2.93降到1.34。该测量中 fiber 的最大值仍从10.12变为11.99，因此不声称每一个像素或所有统计量都改善。B底层单独改暗时 p90分别7.21、8.66，保留为失败对照。测量脚本与完整样本在任务 `work/`，不是通用颜色误差界；实际证据限这两页当时的 renderer/尺寸。

同一组源接口与圆周点的 nearest-rank P95（170/205样点）进一步分项如下。正负亮度是对 encoded RGB 差应用 `.2126/.7152/.0722` 权重，不是物理或线性光亮度；相反符号的样本按0计入该项 P95。C 的负项仍大于正项，与可见细暗残差一致。

| 实际PNG / 统计 | A原版 | B仅环境光底层 | C内部字段覆盖 |
|---|---:|---:|---:|
| transport-1 RGB-Linf P95 | 8.88 | 11.11 | 1.76 |
| transport-1 正亮度 P95 | 7.61 | .83 | .51 |
| transport-1 负亮度幅度 P95 | .40 | 9.10 | 1.38 |
| fiber-2 RGB-Linf P95 | 4.25 | 9.73 | 1.77 |
| fiber-2 正亮度 P95 | 2.82 | .74 | .53 |
| fiber-2 负亮度幅度 P95 | 2.00 | 8.96 | 1.61 |

窄 probe 的初版覆盖保留较多裁剪点。最终代码仅对覆盖多边形使用有声明容差的拓扑保留简化，去掉亚格点冗余，再量化并重新检查；预先内缩同时预留该简化与量化的余量。所有原始侧面/端盘/渐变路径保持不变。主会话随后独立渲染了最终六页及出版尺寸，未用初版两个 PNG 替代最终显示资格。

## 两个显式模式与共同字段

`ambient-underlay` 仅将原连续底层颜色改为 `base_rgb * ambient`，成本和所有路径不变。它用于单变量诊断，实际 probe 已显示它单独使用会显露暗缝，不推荐据此标为视觉修复。

`interior-cover` 使用同一环境光底层，并为每个相邻纵向分区的共同圆环准备一条窄的内部 undercoat，放在所有原渐变路径下方。每条覆盖取左侧 owner 原有 `field/ramp`，用既有 `compile_field` 对覆盖的新 native fill frame 重新编码；不是针对多边形另拟一条 ramp。保存后独立解码的覆盖颜色与 owner 原字段逐点比较。相邻原字段自己的有限 RGB jump 不会被抹除或谎称严格连续；本模块修复的是底色显露和覆盖协调，而非完成二维精确 Lambert 着色。

覆盖步骤是：

1. 将原侧面与相邻两个原渐变路径的控制点量到共同页面10-EMU格点，再用已有 `flatten_path` 的 `.003px` 几何容差转为独立闭合 polygon。
2. 对原共同环做有限线缓冲（默认总宽 `.55px`），与相邻两片区的 union、原连续侧面的内缩域相交。所有权只限相邻两个片区，不在其它对象/远处分区之间铺盖。
3. 原生 guard 默认 `.025px`，在裁剪前另加 `2*flatten_px+.002px` 余量；覆盖边界可作 `flatten_px` 的拓扑保留简化，再去除格点上的连续重复点。没有 make_valid、碎片丢弃、自动填洞或无条件扩大区域。
4. 按实际整数 polygon 再核验有效性、原轮廓 containment、与相邻域的所有权和最小净空。空、碎、多孔、非唯一或量化后越界的覆盖均拒绝。

覆盖是位于原侧面域内的原生填充路径，不是描边、额外表面条带、投影阴影或材质光斑。外侧连续 cubic、两端原生端盘与所有原着色路径逐点保持；新覆盖从不成为外轮廓。这里区分“源解析剪影”“已存在的原生 cubic 剪影”和“填充覆盖”的误差：源→R11 cubic仍是原合同的有限测量；本模块另保证其输出不增加原生外边界。不能凭有限测量把任意源曲线/自遮挡情形宣布为全域真值；不受支持的几何必须先通过原 R11 prepare 拒绝。

## 冻结、成本、依赖与保护

`CurvedFieldPlan` 冻结 baseline、options、layers、cost、evidence；record返回深拷贝，SHA绑定全部字段。emit 在任何 Canvas 调用前完整重准备并精确比较，伪造成本/字段/路径/选项不能直接发射。原发射器只抽出一个共享的局部事务函数，两个公开入口各自先验证自己的计划；其原节点/叶句柄/XML/层序成功与异常保护继续使用。默认入口不应用可选覆盖，Scene省略 `color_field` 仍得到旧行为。

原 patch 数保持；interior-cover 每个相邻接口最多新增1个可编辑 undercoat shape，形状/命令/gs/work逐项计费。`CurvedFieldOptions` 默认限 `max_covers=64,max_shapes=140,max_commands=16000,max_stops=4400,max_work=500000`，包含原计划成本，拒绝超额而非临时提高限额。每条覆盖另外保留 owner interval、field/ramp、面积、净空、简化容差与具体命令/stop计数。

clip 使用已验证 geometry 环境的可选 Shapely/GEOS；没有该依赖时 `interior-cover` 在准备阶段明确拒绝，不产生部分Canvas或文件。`ambient-underlay`和全部旧入口不需要Shapely。plan保存实际Shapely/GEOS版本以供重放核验；没有安装或升级共享环境。

```python
# 仍需显式注册；不改共享 compiler/default registry/schema。
registry = register_curved_sweep_scene(default_registry(), PreparedGeometry)
# geometry 增加可选字段：
color_field = {'mode': 'interior-cover', 'width_px': 'cover_width'}
```

Scene可解析现有数值表达的 `width_px/guard_px/flatten_px`，mode为明确字符串。Scene不能通过此字段重写 `max_*` 上限；实际累计的shape/path仍服从共享Scene限额。页面uniform缩放继续通过camera origin/scale；覆盖宽度是最终页面逻辑px，需调用者显式选择，不能默认把像素值当作世界长度。

## 生成与独立检查

```bash
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B examples/build_curved_field_benchmark.py --probes-only --out-dir /absolute/new/curved-probes
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B examples/build_curved_field_benchmark.py --out-dir /absolute/new/curved-six
```

六页为三类源×两配置，A原R11、B显式内部字段覆盖。第一变体使用完整画幅与白底，第二变体整页/对象/文字同比缩为.5并保留彩底；每对共享源/视向/光和实际出版尺寸，不换光或删暗侧。完整概念图包含输入/输出、选择的方向箭头与参数文字，主体位于全部文字/箭头之外。worker不会在页面中嵌诊断PNG或把它当实机图。

独立保存检查从实际PPTX ZIP解码每条native path、角度与stop；比较所有原始路径和gradient field，核验外轮廓完全相同、每个新增整数覆盖都在原轮廓之内、实际命令/stop成本等于冻结计划。几何测试覆盖三类/两尺寸、反例与预算/量化拒绝；文件失败只保留本任务原件，新输出目录用staging+新路径发布，已有目标拒绝。完整本机1000+组合回归由主会话执行，本任务只跑聚焦与相关模块。

## 来源与保留边界

2026-12-04通过Firecrawl读取：

- [W3C Compositing and Blending Level 1 — Simple alpha compositing](https://www.w3.org/TR/compositing-1/#simplealphacompositing)：source-over和backdrop贡献的一般代数。它是解释候选机制的来源，不是PowerPoint抗锯齿实现规范。
- [Shapely buffer](https://shapely.readthedocs.io/en/stable/reference/shapely.buffer.html)：有限圆缓冲、负缓冲、cap/join与polygon结果。实际运行版本单独记录，文档当前版本不冒充本机版本。
- [R11曲面合同](curved-sweep.md)与[共同颜色场](shared-color-fields.md)：复用旧几何/颜色编码和不透明内部覆盖思路，不修改其模块。

本轮不扩展空间parallel-transport源、一般自遮挡、透明、非平面曲线或物理shader。像素改善资格仅由主会话实际输出限定，保留R11失败图、仅底层变暗失败图与最终A/B。若最终特定尺寸仍有亮/暗线，应记录相同参数的残余，不通过加patch或厚描边掩盖。
