# 从原始表出一页原生图表，不借用参考图

单个 CSV + “用可编辑 PPT 图表呈现这批数值”不是参考图重建。先核对第一列是不是共享的定量 X、哪些列是 Y 以及它们的共同单位。不要凭标识符猜轴单位、把不等 X 间隔变成等宽类别、把重复测量当误差，或补写未审定的结论。

需真正生成时，提供原 CSV（UTF-8，2–10,000 个有限数值观测行、一列 X 和 1–4 个命名 Y）以及**另外附上的**小型 JSON。示例为示意配置；SHA 替换为附件实际字节的 SHA-256。列全名及顺序须完全一致：

```json
{"native_xy_slide":{"source_sha256":"<CSV SHA-256>","x":"time_min","series":["Run A","Run B"],"axes":["Time (min)","Current (mA)"],"title":"Measured current","text":"Approved, copy-ready Results or caption."}}
```

请求：**按审定的原生 XY 单页配置和 CSV 原样生成可编辑 PPT。** 英文也可使用 “Use the reviewed native XY slide plan and its CSV as-is.”。原指令含科学约束时，先完成该方案的审阅，不把裸 CSV 当作认可助手编写的科学文案。单要图时 text 设为空字符串。将 `--output` 指向新的 .pptx；不需 Office、Origin、参考图片、bundle 或宿主授权。原生 XY 散点图、逐系列标记和图例由公共图表写入器创建，所有系列引用内嵌表中的同一 X 列。执行会核对单页图、缓存数值、公式与内嵌表，以及可复制文字；不等同于已在 PowerPoint 完成目视验收。

`from,to,meaning` 是有向关系，不是三个数值数据列。含反馈环时不能用无环流程自动布局或将其解释成待临摹图像。先核对节点、边及标签并审定 Scene IR 的布局、连接点、箭头端与原文图注，再用现有“按这份场景方案原样生成可编辑的 PPT，保留前后遮挡关系。”入口编译该 JSON。源 CSV 本身不会被自动转换为成品场景。

单个 CSV 的普通“做成可编辑 PPT 图表”不等于指定 XY。若不知道列身份、单位、分类或数值坐标、哪些响应可共用纵轴及比较目的，先列出附件的真实表头并请作者澄清，不从数值外观猜图种或生成结论。带有向关系的边表则审查源节点、终节点、边的含义及审定的场景方案。单独声明“没有参考图”不构成参考图重建请求；实际要求临摹的请求仍按原流程处理。

标题、图注与两条轴标题按各自的对象核对。例如，审定的 `TiO₂` 或 `mm²/s` 可用可编辑原生上下标保存；基线上的 `TiO2`、`mm2/s` 并非相同文案。此入口不把一般兼容字符、LaTeX/混合标记或别处文本当作作者字面的替代。图表列名及数据仍按冻结的 CSV 核对。

数值跨度大时，可在同一 `native_xy_slide` 内给 `"log_axes":{"x":[0.001,10000]}`，或分别给 `x`、`y` 的完整正值范围。图采用原生十进制对数轴，内嵌 Excel 保留完整原始数值和单位，不先取对数。不明确需要对数时保持线性；不要为了出图丢弃非正值。


上述普通共享 X 散点图与下面的双 CSV 阶梯图都用 openpyxl 复核内嵌工作簿；在基础依赖外需 openpyxl（>=3.1、<4），不必为这两项安装整个科学计算环境。

## 状态阶梯与独立观测点

只给两张原始的两列数值 CSV 就能在同一张原生 XY 图上绘制，不需要参考图、JSON 或 Office 宿主。例如：「把两份 CSV 画在同一张原生可编辑的 XY 图中。第一份后阶梯线，新值从该时刻起保持；第二份只画圆点不连线，各用各的 X。纵轴为“Pressure (kPa)”，保留原生图例。」按原话和附件顺序执行 `scientific_ppt.py --brief --execute --request … --source setpoint.csv --source observations.csv --output candidate.pptx`。前阶梯请明确“新值保持至该时刻”；不猜哪一侧保持。两份 X 表头相同，原始 X 位置彼此独立。X/Y 表头在括号或方括号内写单位（无量纲用 [1]），两个 Y 与所指定纵轴单位相同。标记可用圆、方或三角点；要求“两组同色”时仍用线/点区分。

内嵌工作簿的 **Source** 保留原始记录；**StepVertices** 只存关联到原表的固定行绘图公式，不能作为额外测量。后阶梯在相邻时间之间保持前一行值，前阶梯保持后一行值；同一 X 的多次状态变更按源序显示，不声称其中间态有持续时间，也不在首末记录外延长。乱序状态、冲突单位或非有限/缺失记录需先澄清。只改已有原表单元格有公式依赖；增加行数需重新绑定，桌面 PowerPoint 对内嵌工作簿/图表缓存的刷新仍需实机验证。


### One OMNIC SPA primary spectrum (no desktop)

Attach one SPA and ask “把这份 SPA 的主谱画成原生可编辑的 PPT。” This reads a counted record
directory, one general header and its unique primary signal; it does not infer the payload from
a plausible curve or a neighboring export. Supported here: a descending linear wavenumber axis
in cm⁻¹ with 2–10,000 finite observations, and a declared absorbance, single-beam or percent
transmittance signal. No intensity calibration, smoothing, background correction or peak assignment.
Wavelength, Raman shift, unknown units, associated interferograms without a supported primary,
and multiple or conflicting primaries require another reviewed input. A separate sample or
background interferogram is not a spectrum. The original hash, primary record extent and
sample-index mapping stay with the editable chart. Re-run from the source to regenerate; data
edits in PowerPoint do not write back into the instrument file.

Format facts (not copied implementation):
[SpectroChemPy — OMNIC common layout](https://github.com/spectrochempy/spectrochempy/blob/5b1259746b83254ad0d146fe23b992a38881a698/docs/sources/devguide/file_formats/omnic/common.rst)
and [SPA primary vs associated data](https://github.com/spectrochempy/spectrochempy/blob/5b1259746b83254ad0d146fe23b992a38881a698/docs/sources/devguide/file_formats/omnic/spa.rst).
