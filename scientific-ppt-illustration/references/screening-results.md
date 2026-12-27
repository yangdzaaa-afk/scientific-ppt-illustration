# 现有模型预测的阈值与预算对照

用 analyze 读取配对表。每行是同一候选的参考值、各模型预测值与数值分组。各列必须来自同一评估集合、使用相同单位和能量参考。不同文件先按唯一 ID 对齐。

```json
{"jobs":[{"id":"screen","mode":"screening_audit","source":"aligned.csv",
 "actual":"DFT","predictions":{"CHGNet":"CHGNet","M3GNet":"M3GNet"},
 "goal":"min","cutoff":0,"group":"WBM","budgets_pct":[1,2,5,10,20,50,100],
 "views":["recovery","yield","mae","precision","recall","f1"],
 "mae_axes":["WBM batch","MAE (meV/atom)"]}]}
```

goal=min 表示小于等于 cutoff 入选，max 表示大于等于。recovery 与 yield 按预测值排序，分别给出筛选预算下的召回率和精确率。按已解析预算的十进制表示计算人数并向上取整，再将边界处同分者一起入选；横坐标为实际筛选比例。例如 625 个候选的 1.12% 恰好是 7 个，无并列时不多取第 8 个。随机基线分别为实际预算与真实正例率。

其余视图按分组比较，支持 mae、rmse、bias、precision、recall、f1。group_names 可将数字编码对应到组名，group_kind 默认 scatter，有自然顺序时可用 line_symbol。以视图名加 _axes 指定轴标题，以 _colors 指定系列颜色，预算图的首个系列是随机基线。

analysis.json 记录全体与各组的误差、混淆矩阵计数及阈值指标。误差方向为预测减参考，阈值指标在 JSON 中取 0–1，图上为百分比。没有入选样本的组无法计算精确率，没有正例的组无法计算召回率。未定义项在摘要中为 null，绘图时从 views 去除相应指标。

若整批参考值均未达到阈值，非空筛选预算的命中率（yield）为 0，召回率（recovery）无定义。去掉 recovery、recall 等未定义视图后仍可输出误差与 yield；报告保留各预算的实际入选数，未定义的召回率为 null，不当作 0。
