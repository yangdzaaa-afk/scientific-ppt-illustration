# 原位光谱系列与分析结果

在 `origin_figures.py analyze jobs.json prepared` 中选择 `operando`，随后用 `build prepared/request.json figures` 构造 Origin 图。适用于共用光谱横轴的原位 Raman、红外、XAS 或其他时序信号。每行是一个实测光谱坐标，series 按采集顺序给出各强度列。conditions 同序给出真实时间、电位或其他条件。使用说明性列名作为原谱图例。

```json
{
  "jobs": [{
    "id": "Raman",
    "source": "series.csv",
    "mode": "operando",
    "x": "shift",
    "series": ["t0", "t10", "t20"],
    "conditions": [0, 10, 20],
    "axes": ["Raman shift (cm⁻¹)", "Intensity (a.u.)"],
    "condition_axis": "Time (s)",
    "area_axis": "Integrated intensity (a.u. cm⁻¹)",
    "baseline": "endpoints",
    "bands": [{"name": "Band A", "range": [1300, 1400]}]
  }]
}
```

## 多份独立 CSV

每条谱一个文件时用 sources，按序对应 series 和 conditions。下例的条件只是文件序号。header 默认为 true，首行是列名，x、y 可按唯一列名或从 0 开始的整数索引选列。无表头时必须写 `"header":false` 并使用整数索引。各文件采用相同选列规则，可指定 encoding 和 delimiter。

```json
{
  "jobs": [{
    "id": "Spectra",
    "mode": "operando",
    "sources": ["first.csv", "second.csv"],
    "series": ["First", "Second"],
    "header": false, "x": 0, "y": 1,
    "conditions": [1, 2],
    "axes": ["Wavenumber (cm⁻¹)", "Signal (a.u.)"],
    "condition_axis": "File index",
    "baseline": "endpoints",
    "bands": [{"name": "Window", "range": [1300, 1400]}],
    "map_grid": [1200, 1600, 201]
  }]
}
```

- 独立文件允许点数不同、X 递增或递减、有相邻重复值。原谱保留各自的 XY 和点序，报告逐文件记录 SHA-256、行数、不同 X 数量和首末坐标。默认不对齐，删除 map_grid 即只输出原谱和指定的窗口分析。
- 窗口必须在每条谱内并至少含三个不同的实测 X。独立谱支持 zero、endpoints 基线和可选标量 sigma。积分按原序或原序反向逐段求和，重复 X 的零宽段贡献为零。窗口边界若有重复点，取靠近窗口内部的那个值。采样区间用前后最近的不同坐标计算。若重复来自导出精度不足，优先重新导出足够精度的数据。
- map_grid 为起点、终点和含两端的点数，仅对热图使用线性插值。坐标必须递增且完全在各谱共同覆盖范围内，条件须严格单调等距，禁止外推。重复 X 默认拒绝插值。明确给 `"map_duplicates":"mean"` 才会在热图计算中先对相同 X 的强度取算术平均。原谱、峰位和积分始终使用各自实测数据。

## 共用横轴时只画原谱或热图

去掉 bands 和 baseline 即可保留未经处理的多条原谱和可用的热图。原谱保留采集顺序，X 严格递增或递减。显示方向可用 reverse_x 设置。默认在 X 与条件均单调等距时输出原生矩阵，按升序坐标同步翻转对应数据，不重采样。条件不等距、重复、折返或 X 不等距时只保留实测数据和指定的定量结果，analysis.json 记录跳过热图的原因。允许重复条件，但至少提供两种不同条件。可用 heatmap 为 false 关闭热图。共用非等距 X 且条件单调等距时，可显式给 map_grid 仅对热图作线性插值，范围不能超出实测坐标。原谱和积分沿用原始采样。

## 指定积分与峰位

- bands 每项给独立名称和从低到高的范围，至少含三个实测点。baseline 必填，zero 用于已扣基线的强度，endpoints 连接窗口两端，column 另给共用参考列名 baseline_column。面积仅在窗口边缘按相邻两点线性取值，沿坐标升序按梯形法积分。signed_area 保留负值，重叠区间分别统计，不直接相加。
- 默认查找正峰。吸收谷可对该 band 设 polarity 为 negative，积分和峰高仍按原符号给出。峰位采用一个唯一的内点极值。无对比度、并列极值和边界峰分别记录 no_contrast、tied_extrema 和 window_boundary，峰位置空。峰位图只画可定位的点。无有效点时省略该图。sampling_interval 为相邻实测点中点限定的采样区间。它不表示统计置信区间。
- 仅有独立强度标准不确定度时给 sigma 标量，或按 series 顺序给 sigma_columns 列名数组。area_se 用原始采样点的线性权重合成，计入同一点重复用于窗口插值和端点基线的影响。峰面积图将 area_se 作为原生 Y 误差棒导出，误差棒代表一个标准不确定度。默认 X、条件及外部参考基线无误差。没有给强度误差时仅报告采样区间，不能从仪器分辨率推测强度误差。无自动平滑、分峰、归一化或物种归属。

## 其他定量模式

- OLS 图保留各观测的采集顺序及重复值，拟合线用单独的升序 Reference 列。
- calibration 以 x 为标准浓度等已知量、y 为响应值。可附 `"responses":{"SampleA":0.52}` 反算。反算值超出实测标定区间时标记 outside_calibration 并置空。slope_ci_includes_zero 为真时检查校准有效性。这里只执行每条标准记录等权、自由截距的普通最小二乘（OLS）。要求按 SD 或 1/x² 加权、固定截距/过原点、逆预测区间或外推时不会改作 OLS。斜率的双侧 t 区间默认 95%；可在本 job 写 `"confidence": 0.99` 请求 99% 区间（不是反算浓度误差带），报告和建图交接均列明水平、自由度和界限，只有 95% 才写兼容字段 `slope_ci95`。例如：“只执行这份线性外标校准配置，报告99%斜率置信区间，输出报告和派生表，不启动 Origin。” 配置与指令须一致。OLS 同时给出截距标准误和残差标准差，假定独立同方差正态残差与固定自变量。斜率区间不等同于反算样品浓度的不确定度。
- cdl 同时报 F cm⁻² 和 mF cm⁻²。kl 只对所选的同一电流极性计算 1/|I| 或 1/|j|；所选测量含正负反转或零电流时不拟合，不自动删行、换符号或扣背景。请按实验条件显式选择同一电位和反应支的记录。已取绝对值的数据无法恢复原始极性。斜率、截距为正时才报告动力学电流绝对值，单位与输入一致。mott 输出拟合直线的横截距，平带电位需另外考虑温度和模型。rrde 要求盘、环的**总电流**，不接受分别归一化的电流密度或已除以收集效率的环电流。两个通道单位可由原始被选列标题明确标注（如 `Disk (mA)`、`Ring [µA]`），或指定 `disk_unit`、`ring_unit`（A/mA/µA/nA）。同单位可在单个 job 或 jobs.json 顶层用 `current_unit` 声明；如果确知同单位但不知道具体单位，单个 job 可设 `same_current_unit: true`，此时公共尺度抵消，不会标记为 A。声明与源标题必须一致，位置映射的 XLSX 列别名不是原表单位证据。默认盘负环正；仅对已确认反号的仪器设 `current_sign: "disk_positive_ring_negative"`，对两个非负总电流幅值设 `"magnitudes"`。零环电流合法；不得忽略相反极性、自动扣背景或由数值大小猜单位。收集效率 collection 取 (0,1]。rrde 记录超出二电子与四电子模型范围的行，partial_current 记录总 FE 超过 100% 的行。两种行号从零开始，保留实测结果。
- xanes_lcf 用首条参考谱作差并缩放数值目标，降低微弱信号的数值误差。condition_number 描述参考差谱矩阵的条件数。可用 job 的 `window: [lo, hi]` 在原始能量列坐标中闭区间选择实测行，权重相同；拟合、残差、RMSE、条件数和两个派生表均用同一选区，不裁剪越界请求。省略即用全体选中行。单位可在原始能量列标题或 `energy_unit` 指明 eV/keV；不换算，图轴单位不得矛盾。按 XLSX 列号选择时应给出原工作表、真实表头行及数据行范围（如 `sheet: "XANES", header_row: 2, rows: [3, 7]`）；以选中原列而非别名核对能量单位，并在 `fit_scope.worksheet_bindings` 保留样品及各参考谱的原列名/列号。有明确 E−E₀ 原点时图轴也须保留，动能或结合能不作为入射光子能量。无单位也能按原坐标做数值拟合，但不因此证明单位。可说：“只执行这份 XANES 线性组合拟合配置，保留原始 keV，输出报告和派生表，不启动 Origin。”混入其他方法或声明与源表不符就停止。输入应事先统一能量标定和强度归一化；LCF 不执行或验证这两步。结果 `fractions` 是指定参考谱的约束拟合系数，不是已测定的组成/价态比例；即使 RMSE 很低，也不能证明能量已经对齐。xanes_edge 与 peak_track 可使用降序 X，遇到并列或边界最大值需重选窗口。NMR 内标定量需给不重叠积分区域，色谱积分与独立标定配合使用。

### RRDE 电位横坐标不是参比换算

电子转移数和 H₂O₂ 比例两张图共用同一列实测横坐标。在已绑定的原始列标题或单个 job 的 `potential_unit`、`potential_reference` 明确来源时，仅在同一已声明的参照下换算 V/mV/µV，保留原始采集顺序（包括重复/回扫电位）、电流数据和作者的轴标题。原始 CSV 列名不是分析别名；位置绑定 XLSX 只有显式 `header_row` 才作为实际表头。此时盘/环电流也用读取到的原表头核对既有电流约定。

例如，原表为 `Potential (mV vs Ag/AgCl)` 而横轴要 `Potential (V vs Ag/AgCl)` 时，180 变为 0.180。换成 `V vs RHE` 不能只改轴名；本流程不猜温度、pH、填充液条件及偏移，不执行跨参比校准。不同/缺少的参比限定、与原列冲突的单位和不支持的物理量会拒绝。若原始列完全无单位/参比证据且未作独立声明，旧任务仍按既有约定把已准备的坐标原样交付；`results.potential_contract` 会标记“未由源核实”，不会把显示标题当作仪器证据。使用与源相符的轴或先提供已独立校准的表，勿从现有图倒推变换。
