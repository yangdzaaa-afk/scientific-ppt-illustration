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


### 单个 XDI 透射谱 → 原生可编辑 PPT

附上一份原始 XDI/1.x，明确说“把这份 XDI 的样品透射谱 ln(i0/itrans) 画成原生可编辑的 PPT”，或“把这份 XDI 的已记录的 mutrans 列画成原生可编辑的 PPT”。分别取按名称绑定的两个档案通道做自然对数，或不再取对数、照录该列；保留原能量单位和每个已存能量点。只支持有限单调能量的一条谱和新的 `.pptx`，不是仪器控制、峰位置评估或拟合。没有共同增益证据时不把比值当绝对吸收。缺失完整尾行若没有独立预期点数或来源摘要，不能仅凭表格结构发现。更多通道或对比先核实再组图；只要吸收边报告时仍用原只读请求。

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


### Bruker XRD: one native RAW range, no sidecar required

Attach one file and ask “把这份 Bruker RAW 的 XRD 原始扫描画成原生可编辑 PPT。” This reads
binary records, not an adjacent XY or BRML export. The chart uses the file's two-theta grid
in degrees in acquisition order and the original intensity values. The intensity unit is not
established by these records; no counts-to-cps, normalization, background fit or peak labels.
The linked Excel table and alternative text preserve coordinate, range and data identities.

- **RAW1.01**: one completed standard 304-byte-header range, fixed four-byte intensity and
  declared coupled or detector scan. No per-point varying parameters; a recognized PSD
  supplement is length-checked, not read as signal.
- **RAW4.00**: one locked or unlocked coupled range with agreeing named 2Theta drive(s).
  Scalar float32 intensity at the beginning of a 4- or 8-byte point record. Any extra
  bytes per point are recorded as *uninterpreted*, never treated as intensity or uncertainty.
  A recognized range-local `PSD_DISCRIM` decimal pair is a detector acquisition setting;
  do not apply it to measured intensity, infer threshold units or deduce an energy axis.
  Other range text (including `OPTICS_V5`) is not presumed ignorable.
  Missing/contradictory axes, ambiguous/multiple ranges, unknown records, and inconsistent
  sizes require another reviewed input. A matching filename is not proof of the same scan.

Format sources:
[reductus RAW1.01 descriptors (Unlicense)](https://github.com/reductus/reductus/blob/2566a02f8e5bdbfc0976a7a30e095ea421bc2380/reductus/reflred/bruker.py),
[FAIRmat RAW4 measurements (Apache-2.0)](https://github.com/FAIRmat-NFDI/readers-xrd/blob/a534bbc9309e4ab4a639da2f81286bc64724a3c5/src/fairmat_readers_xrd/bruker_raw_parser.py),
[xylib format notes (LGPL-2.1)](https://github.com/wojdyr/xylib/blob/199a1eda5a16c0f4f89772e21ebe14f72499de0f/xylib/bruker_raw.h).
[Geddes' real converter fixture and reference manifest](https://github.com/jcwang587/geddes/tree/52b99df59bbd93d857e2204624e4b26d9c88d1e2/tests/data) distinguish range-local discriminator and optics fields; the fixture containing both is not supported as a whole.
This reader implements the bounded format contract independently; none of these packages is a runtime dependency.

### Bruker TopSpin：直接绘制已处理的一维 NMR 实数谱

给 `--source` 两次：选原实验的 `<实验号>/pdata/<处理号>/1r` 和**同一原生目录**中 `procs`，两者顺序不限；示例：“把这组 Bruker 已处理的一维核磁谱画成原生可编辑 PPT”。不要把散落的同名文件拼成一组。原生一维 XY 图保留所有点、已存参考和高 ppm 在左的方向；附在图表上的来源说明记录实验/处理号、双文件 SHA256、原始符号极值和每个点的字节位置。目录和极值可以发现许多误配，但无头的 `1r` 不含可认证实验 ID。对来源有疑问时请回到完整原生处理目录。

当前仅接受标准 ppm、明确 ¹H/¹³C 的完整一维实数谱，`FT_mod=6`、`PPARMOD=0`、整数 `DTYPP=0`、`BYTORDP=0/1`、无裁剪/反转，且总字节数恰为 `4×SI`。对这种完整一维谱，`XDIM=0` 表示本入口不做子矩阵重排，保留该字段原值，不用它推断大小；正 `XDIM` 仍须整除 `SI`。这不适用于二维、多维或填充数据。依据：[Bruker 参数手册 §2.5，XDIM](https://nmr.chem.ucsb.edu/docs/Bruker_NMR_Manuals/processing-reference_v007.pdf#page=38)。零基第 i 点为 `OFFSET − i×SW_p/(SF×SI)`；原有处理强度为磁盘有符号整数乘 `2^NC_proc`，不代表摩尔浓度。长度、原始极值、状态参数或原生配套关系不符则停止；不削掉“多余”样本，不擅自 FFT、调整相位/基线/参考、积分或归属峰。`fid/ser + acqus` 是时域数据；原始采集字段 `TD/BYTORDA/DTYPA` 不能替代处理字段或证明 ppm 校准。已有审定 XY/积分工作流仍独立。

字段依据：[Bruker TopSpin 处理手册](https://nmr.chem.ucsb.edu/docs/Bruker_NMR_Manuals/processing-reference_v007.pdf)；独立对照 [nmrglue 读器](https://github.com/jjhelmus/nmrglue/blob/47ff10934569211d7eec57766489a93bf627d6bb/nmrglue/fileio/bruker.py)（BSD-3-Clause，只作 QA，不复制或作为依赖）。公开实例：[BMRB BMSE000089 甘氨酸](https://bmrb.io/metabolomics/mol_summary/show_data.php?id=bmse000089)，Jofre、Anderson、Markley / Madison Metabolomics Consortium。

### 两种独立仪器记录，同页并排而不启动 Origin

已确认每幅图的量和方向后，Agent 可在一句请求内复用以上单谱入口，不需作者写 JSON。例如：
「把下面两幅图并排做成一页原生可编辑 PPT，不启动 Origin。左图：把这份 SPA 的主谱画成原生可编辑的 PPT；右图：把这份 XDI 的样品透射谱 ln(i0/itrans) 画成原生可编辑的 PPT。」
英文首句为 “Place the two panels side by side in one editable native PowerPoint slide without starting Origin.”，然后写 “Left panel: …; Right panel: …”。附件可乱序；程序核同一条已有单源指令与唯一原件的绑定。当前只支持 Bruker 单扫描 RAW、OMNIC 单主谱 SPA、XDI 明示透射通道中**两种不同格式各一份**；二者分别保留原坐标、工作表、单位及源哈希，不能共用量纲或据此推定同一样品。用一次 `--brief --execute` 写到新的 `.pptx` 即可。未明确左右图/科学通道、还有额外输出或操作时，保留完整用户意图，先澄清或分别安排，不替用户猜选，也不要求启动桌面。拼版生成的是新的可编辑定量草图；正式发表前仍检查标题和刻度等排版。
