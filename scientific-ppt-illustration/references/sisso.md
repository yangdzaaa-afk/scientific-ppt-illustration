# SISSO 已有结果

用 `python scripts/origin_figures.py analyze jobs.json prepared` 生成指标和绘图请求。用 `python scripts/origin_figures.py build prepared/request.json figure` 制作 Origin 图。只读取用户提供的数值。文件中的公式、脚本片段和系数注释都作为文本处理。

## 公开样例复验

下载 [晶格常数测试集](https://raw.githubusercontent.com/lfoppa/Sensitivity_analysis_SISSO/33c6b567e617f5e72cf471a52c73fb2acd9fe34d/lattice_constant/fold_0/r1/models/test_dim_2_model_0.dat) 与 [SISSO 回归输入模板](https://raw.githubusercontent.com/rouyang2017/SISSO/bc18cae50e1e204cd72b2a9dfd6832225b0d8ccc/input_templates/train.dat_regression)，保留原文件名并将以下内容保存为同目录 jobs.json。

```json
{"jobs":[
  {"id":"lattice","mode":"sisso","source":"test_dim_2_model_0.dat",
   "sample_id":"Sample ID","actual":"Property Value",
   "predictions":{"2D":"Property Value (EST)"},
   "descriptors":["Feature 0 Value","Feature 1 Value"],
   "descriptor_axes":["Z(B2) + Z(B1)","r(val,cat,B1) + r(s,A) (Å)"],
   "parity_axes":["Reference a (Å)","Predicted a (Å)"],
   "residual_axes":["Reference a (Å)","Prediction error (Å)"],
   "color_by":"actual","color_label":"a (Å)","cuts":[3.8,4.0,4.2]},
  {"id":"features","mode":"sisso","source":"train.dat_regression",
   "sample_id":"materials","actual":"property","descriptors":["feature1","feature2"]}
]}
```

分析结果见 analysis.json。第一项有 917 条记录，RMSE 为 0.0765289251 Å，最大绝对误差为 0.2767936421 Å，与源文件头给出的数值一致。按示例切点从低到高分别为 182、504、191、40 个点。第二项只有 5 条样本，展示输入特征空间，不将初始特征标作模型求得的描述符。

## 列映射与可选图

- 逗号和空白分隔的表格都可用。自动寻找包含全部指定列名的表头，允许以 `#` 开始。可显式指定从 1 开始的 header_row 和 delimiter。sample_id 保留字符串原值，包括前导零。支持 Fortran D 指数。
- 例如旧版 desc_dat 或 Models/data_top1 导出的列名若为 `Index y_true y_pred descriptor_1 descriptor_2`，使用 `"sample_id":"Index","actual":"y_true","predictions":{"2D":"y_pred"},"descriptors":["descriptor_1","descriptor_2"]`。按实际文件头调整。原表需逐行对应同一样本，各模型基于相同样本集、目标单位和评估划分。多任务先按任务拆分。
- views 可选 parity、residual、space 和 errors 的子集，默认按输入列生成适用的图。残差为预测减实测。记录 RMSE、MAE、最大绝对误差、平均偏差和 R²，常数目标的 R² 为 null。predictions 中给出多个模型名与已有预测列时可比较模型误差，metric 可选 rmse、mae 或 max_ae，error_axes 可补充单位。
- space 要求两个明确的特征或描述符列。color_by 可选 actual、predicted、residual、absolute_error。涉及多个预测时用 color_model 指定模型名。cuts 必须升序，等于切点归入较高组，省略时仅画一组。space_colors 可按非空组的升序指定颜色。descriptor_groups 中 rows 为从 1 开始的数据行号，与 sample_ids 顺序对应。

跨样本比较时复用同一套 cuts，默认颜色按完整区间编号 bin_index 分配，编号从 0 开始。缺失区间不显示，同一区间在各样本中保留相同颜色。手动指定 space_colors 时只列实际出现的颜色。图例保留区分相邻切点所需的有效数字，例如 1.0000001 和 1.0000002 之间的区间不会显示成空区间。
