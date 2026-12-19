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

## 只画原谱或热图

去掉 bands 和 baseline 即可保留未经处理的多条原谱和可用的热图。原谱保留采集顺序，X 严格递增或递减。显示方向可用 reverse_x 设置。X 与条件均单调等距才输出原生矩阵，按升序坐标同步翻转对应数据，不重采样。条件不等距、重复、折返或 X 不等距时只保留实测数据和指定的定量结果，analysis.json 记录跳过热图的原因。允许重复条件，但至少提供两种不同条件。可用 heatmap 为 false 关闭热图。

## 指定积分与峰位

- bands 每项给独立名称和从低到高的范围，至少含三个实测点。baseline 必填，zero 用于已扣基线的强度，endpoints 连接窗口两端，column 另给共用参考列名 baseline_column。面积仅在窗口边缘按相邻两点线性取值，沿坐标升序按梯形法积分。signed_area 保留负值，重叠区间分别统计，不直接相加。
- 默认查找正峰。吸收谷可对该 band 设 polarity 为 negative，积分和峰高仍按原符号给出。峰位采用一个唯一的内点极值。无对比度、并列极值和边界峰分别记录 no_contrast、tied_extrema 和 window_boundary，峰位置空。峰位图只画可定位的点。无有效点时省略该图。sampling_interval 为相邻实测点中点限定的采样区间。它不表示统计置信区间。
- 仅有独立强度标准不确定度时给 sigma 标量，或按 series 顺序给 sigma_columns 列名数组。area_se 用原始采样点的线性权重合成，计入同一点重复用于窗口插值和端点基线的影响。默认 X、条件及外部参考基线无误差。没有给强度误差时仅报告采样区间，不能从仪器分辨率推测强度误差。无自动平滑、分峰、归一化或物种归属。

## 其他定量模式

- calibration 以 x 为标准浓度等已知量、y 为响应值。可附 `"responses":{"SampleA":0.52}` 反算。反算值超出实测标定区间时标记 outside_calibration 并置空。slope_ci_includes_zero 为真时检查校准有效性。OLS 输出斜率的双侧 95% t 区间、截距标准误和残差标准差，假定独立同方差正态残差与固定自变量。斜率区间不等同于反算样品浓度的不确定度。
- cdl 同时报 F cm⁻² 和 mF cm⁻²。kl 在斜率、截距为正时报告动力学电流绝对值，单位与输入一致。mott 输出拟合直线的横截距，平带电位需另外考虑温度和模型。rrde 记录超出二电子与四电子模型范围的行，partial_current 记录总 FE 超过 100% 的行。两种行号从零开始，保留实测结果。
- xanes_lcf 用首条参考谱作差并缩放数值目标，降低微弱信号的数值误差。condition_number 描述参考差谱矩阵的条件数。xanes_edge 与 peak_track 可使用降序 X，遇到并列或边界最大值需重选窗口。NMR 内标定量需给不重叠积分区域，色谱积分与独立标定配合使用。
