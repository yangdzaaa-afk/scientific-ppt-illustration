# DRT、SHAP、联动分峰和点置信区间

仅在用户要求相应分析时运行。先核实单位、模型、约束和参考数据。若只要求展示已有结果，直接读现有曲线。以下为[合成测试样例](../examples/origin_advanced_demo.py)，各路径需为新目录。

```sh
python examples/origin_advanced_demo.py raw
python scripts/origin_figures.py analyze raw/jobs.json derived
python scripts/origin_figures.py build derived/request.json figures
```

分析会单独保留参数、源文件摘要、结果和各图数据表。主图用 colors，各附图可分别给出 nyquist_colors、residual_colors 或 dependence_colors。其他模式见[分析与导出](origin-research.md)。

## drt

输入 frequency、real 与 imag 按[阻抗原始单位约定](origin-research.md#eis-等效电路拟合与-drt-的源单位)分别换算为 Hz、Ω、Ω；imaginary 明确选 Im 或 -Im。频率严格单调，需 12 至 20000 个正频点，有电容响应。只适用于非负弛豫分布，可选 series_inductance 拟合串联电感。明显感性回路、漂移或非线性响应需另选模型，先核对 EIS 质量。

在自然对数时间网格上按[阻抗积分](https://pmc.ncbi.nlm.nih.gov/articles/PMC12976329/)离散 1/(1+jωτ)，梯形求积，联合拟合实部和虚部。非负最小二乘目标为复残差模平方求和加 alpha 乘 γ 对 ln τ 的二阶导数平方积分。alpha 必须明确给出，不能跨采样密度直接照搬。points 默认 81，可在 12 至 256 间选择。tau_seconds 为以秒计的上下界，默认从 1/ω最大 到 1/ω最小。可选 huber_ohm 为复残差迭代降权阈值，保留所有点并报告受影响的行。

输出对数时间轴 DRT、Nyquist 回代、原符号的实虚部残差。γ 的单位为 Ω，沿 ln τ 的积分为 Rp。检查边界占比、残差结构以及不同 alpha 和时间窗下的稳定性。主峰时间只指网格密度最大点，不能自动归属过程或据此确定反应步骤。

## shap

以 features 给出特征列，prediction 为同一标度的单输出预测列。按样本核对基值与各特征贡献之和，无法加和时拒绝绘图。可加性只能核对一致性，仍需确认模型、背景数据和特征变换。

- linear 用 coefficients、background_mean 两个以特征名为键的表及 intercept，计算[线性模型干预式贡献](https://shap.readthedocs.io/en/latest/generated/shap.LinearExplainer.html)。不做相关特征条件分配。
- provided 用 contributions 将每个特征名映射到外部 SHAP 列，base_column 指向基值列。用于已导出的树模型或其他模型结果。分类模型请明确类别和输出标度，避免混用概率与对数几率。
- 对可信的小型非线性模型可从 origin_advanced 调用 exact_shap(predict, samples, background)，返回贡献矩阵、基值向量和预测向量，可随原表写入 provided 模式。函数按[精确枚举](https://shap.readthedocs.io/en/latest/generated/shap.ExactExplainer.html)逐个特征集合用同一背景行补齐其余特征后取均值，最多 12 个特征及 200 万行模型求值。仅接受确定性的标量预测函数，不加载模型附件或任意表达式。

横轴为有符号贡献，纵轴是按平均绝对贡献排序的分类层级，最重要的特征在上方。点只沿分类方向错开。图例标识特征。top 控制显示 2 至 12 个特征，完整排序写在 analysis.json。指定 dependence 特征名和 feature_axis 单位后另绘依赖图。

## peaks

兼容已有模型。split_gaussian 为连续非对称高斯，fwhm、right_fwhm 对应低 X 和高 X 两侧各自延拓为对称峰的全宽，实际半高全宽是两者的平均值，area 为两侧面积之和。降序 X 仍按数值高低指定两侧。

每个峰参数可引用前面峰的同名参数。例如第二峰给出 `"center":{"tie":"A","offset":0.8},"area":{"tie":"A","scale":0.5},"fwhm":{"tie":"A"}` 约束间距、面积比及共享宽度。每个约束遵循原值乘正比例再加偏移，在整个允许范围内检查边界。示例比例无物种含义，实际任务需独立证据。

baseline 选 joint_polynomial 可将 degree 0 至 3 的切比雪夫背景与所有峰共同拟合，X 线性映射到 [-1,1]。已有 polynomial 仍只拟合指定背景窗口。可给正标准差列 sigma_column，目标使用标准化残差，图示残差保持原单位。loss 默认 linear，可明确选 huber 或 soft_l1 并提供正 loss_scale，尺度与优化残差同单位。检查自由参数顺序 free_order、触界情况、雅可比秩及背景敏感性。给定独立标准差、线性损失且满秩时报告约化卡方。

`area_identifiability` 是另一项核验：在实际采样横坐标和当前峰形上，为每个**独立自由面积**计算单位面积响应；沿明确的面积绑定链传播斜率，固定面积和绑定偏移不作为新自由度。联合拟合的多项式背景也占据响应空间。固定峰形在优化前检查；可变峰形在优化后检查，避免误拒只有初值相同的可分峰。若测量响应不足以独立确定这些面积，则不输出任意分摊的分峰报告、派生表和建图请求，即使总包络残差很小。程序不自动合峰、不加分峰比例或另选窗口。若实际分析有独立依据，可由作者明确固定参数、给出面积比例/卫星峰绑定，或单独声明总包络模型。满列秩仍不等于实验可分辨性、置信度或化学态鉴定；窄的区分方向需结合仪器分辨率、噪声、约束和残差复核。

便携交付 `handoff.json` 的 `peak_fit_summary` 按原任务 ID 保留采样面积秩、独立自由面积数、优化器秩/自由参数数及已产生的警告。`practical_separation: not_assessed` 适用于这里的每个分峰任务；彩色分量曲线和数值满秩不等于两个峰在实验噪声下确实可区分。任务较多时，`--brief` 优先显示实际有警告的任务，最多列四项，并说明其余任务数和未展开警告数。所有任务的完整状态见 `handoff.json`；条件指标、逐峰参数和残差诊断仍在 `analysis.json`，不改变原始采样、组分、模型或建图请求。

## replicate_ci

以 x 指定严格单调自变量，replicates 对应至少两列同尺度独立重复，confidence 指定 0 到 1 之间的置信水平。输出均值曲线与双侧 Student t 点置信区间半宽的原生 Y 误差棒。适用于独立同分布且近似正态的重复测量，不能解读为预测区间或全曲线同时置信带。

例如只给原配置和它引用的原始表，可说：“只执行这份重复测量分析配置，计算均值和 95% 逐点置信区间，用误差棒表示半宽，不启动 Origin。”这里的 95% 仅为示例。每个任务都须为 `replicate_ci`，且各自的 `confidence` 均须匹配所说水平。已计算的重复数、自由度和置信水平在 `analysis.json`，绘图请求把 `HalfCI` 关联到 `Mean` 的 Y 误差棒。此步只交付数据和建图请求，不启动原生桌面、也不能由列名核实各次实验的独立性。

工作簿数值区中的 Excel 逻辑值 TRUE/FALSE（包括已保存的布尔公式缓存）不是实测 1/0。整张数值表、显式列/行区间或原生分组折线的来源含这类采样格时，先报告工作表和绝对单元格地址，不发布人为的均值、误差棒或数值指纹。不删除该行，也不补值。若旁侧有 QC 通过/失败列，使用现有 `columns` / `rows` 选择真实测量区；未选的 QC 不影响计算。明确数值型的 0/1 仍保留，公式只读已保存的缓存，不重算或证明其新鲜度。

### BET：区分拟合单层和实测单层

`mode:"bet"` 使用显式选择的分数相对压力 p/p₀、物质的量吸附量 mmol/g（mol/kg 数值相同）和用户给定的拟合窗。绝对压力、百分数点及 ml(STP)/g 不能直接改列名送入；不猜 p₀ 或标准气体状态。原生 Excel 的 12% 若存作数值 0.12，可在明确绑定为分数压力时使用；吸附量的单位不能是百分比。

`analysis.json` 的 `monolayer_pressure` 是由 C 算的模型值；另看 `observed_monolayer` 是否在**同一窗内**的实测吸附量上找到唯一采样点或相邻两点（给原行号和线性插值压力）。越界或多解时保留原拟合、派生表和建图请求，不把面积标成有效；未要求截面积则不计算面积。不自动改拟合窗、不外推或替代研究者的孔结构判断。
