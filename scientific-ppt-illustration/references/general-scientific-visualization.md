# 通用科研可视化

沿用统一 CLI，只加载本次任务所需模块。纯绘图用 build，显式要求分析才用 analyze。数据图交付原生 OPJU，需要混合组图时再 build 为 PPTX。无需注册 MCP，也不增加日常制图的审计步骤。

| 输入与目标 | CLI 子命令 | 详细参数 |
| --- | --- | --- |
| 数值表及 Origin 工程，统计、谱学、模型诊断 | analyze 后 build，或直接 build | 下文与[列选择](origin-curves.md) |
| 材料、界面、装置及流程概念图 | scenes | [原生场景](visual-scenes.md) |
| 显微照片、FFT、Mapping、AFM、颗粒与切片 | micro | [显微图像](visual-micro.md) |
| CHGCAR、ELF、LOCPOT、ACF、NEB 与 VTK 场 | fields 后 build | [计算结果与场](visual-fields.md) |
| 分子结构及化学反应 | 现有 ChemDraw 工作流 | [ChemDraw](chem-scheme.md) |

命令形式为 python scripts/origin_figures.py analyze jobs.json prepared，再执行 python scripts/origin_figures.py build prepared/request.json figure。scenes、micro、fields 也接受配置文件和新输出目录两个参数。输出目录需尚不存在。已有文件编辑和撤销继续使用[工程修订](origin-changes.md)。

首轮成熟化的优先级、验收标准和真实数据证据见[成熟化验收](maturity-acceptance.md)。

按功能选依赖，统计和谱学使用 requirements-origin-research.txt，模型评价使用 requirements-screening.txt，其中 umap-learn 用于降维，pymatgen-core 用于周期表，体数据与三维场使用 requirements-fields.txt，PDF 样式使用 requirements-pdf-style.txt。先复用本机兼容环境，基础数据绘图无需安装全部扩展。analyze 会保留顶层 learn_from、learn_pages、purpose 及 project、profile、journal、request 等样式配置，并重定位外部样式路径，生成的请求可直接交给 build。

PDF 样式学习会把最终出版字号保存在 publication_pt，再按实际 Origin 图层和组图图框换算源字号。显式 project/profile/journal/request 设置优先。

## 新图默认样式

[origin-layout.json](../assets/origin-layout.json) 中 origin 是源图参数，figure 和 presentation 是组排参数。默认 Arial 常规体，刻度与色标 24 pt，轴标题 28 pt，轴线与数据曲线 3 pt。论文和组会共用源图，按期刊与实际内容定稿幅，组会默认 16∶9。等宽四联数据图默认排为两行两列，可用 columns 指定其他列数。不固定项目配色，命名系列可沿用已有[论文配色](origin-design.md)。

new_graph 为新建且未指定模板的图提供外向主次刻度、约 5 个主刻度、8 pt 主刻度长、9 pt 符号及 24 pt 图例。双轴保留左右轴职责，上下镜像刻度不会替代独立右轴。刻度粗细沿用 Origin 的 axis.thickness，不虚设独立刻度线宽接口。等值线不应用数据曲线线宽。高密度散点可单独缩小符号，专用图型仍需按用途调整。

project、profile、journal、request 中显式设置的字体、字号、axis_pt 和 line_pt 覆盖默认值。单个 panel 或分析 job 可用 tick_direction、minor_ticks、max_ticks、symbol_pt、tick_length_pt、text_bold、legend_pt 调整新图细节。已指定模板或读取既有 OPJU 时保留原样式，批量统一修改必须明确调用修订功能。默认设置不改变数据、单位、坐标变换、科学模型和实验归一化。

## 分析请求

~~~json
{"jobs":[
  {"id":"distribution","source":"replicates.csv","mode":"raincloud",
   "series":["Control","Sample"],"axes":["Group","Response (a.u.)"]},
  {"id":"uncertainty","source":"prediction.csv","mode":"interval",
   "x":"Time","y":"Estimate","lower":"Low","upper":"High",
   "axes":["Time (s)","Response (a.u.)"]},
  {"id":"kinetics","source":"rates.csv","mode":"arrhenius",
   "temperature_K":"T","rate":"k",
   "axes":["1/T (K⁻¹)","ln[k/(s⁻¹)]"]}
]}
~~~

CSV/TSV 或选定 XLSX 表/列，数值需有限。每个 job 给唯一 id、source、mode 及两个 axes 标题，按实际变量与单位命名。列参数使用原表列名。图型使用的数据列必须等长，原生 build 的 curves 入口另支持独立 X、不同长度及缺口。analysis.json 保存来源指纹、参数与结果，request.json 和派生 CSV 可复用。原始数据不写回。

calibration 可给与标准 y 同单位的 `responses`；超出拟合线在实测标准 X 区间所对应范围的未知响应只标记，不夹到端点。遇绝对时钟/大仪器偏置，复用 analysis.json 的 `calibration_model`（局部坐标）或可编辑的 OLS 列，避免大截距相减。不推断检出限或未知样本预测区间。

## 高级统计和多变量图

箱线、小提琴、雨云和三元图默认使用 [Origin 专用模板](../scripts/origin_specialty.py) Box、ViolinBox、HalfViolin 和 Ternary。工作表保留样本列。使用自定义模板时以模板的统计设置为准。需要预计算几何时可明确指定 `backend: "xy"`，更改样本后应重新生成派生坐标。

| mode | 必要参数与定义 |
| --- | --- |
| box | series 指定样本列。原生图按 Origin 模板绘制，XY 模式用 Q1、中位数、Q3 和 1.5 IQR 内最远观测，单独显示离群值 |
| violin、raincloud | 每个样本列须有变异。显式指定 bandwidth 会切换到 XY 模式，与 backend=native 互斥。仅 XY 模式默认用 Scott 带宽和确定性散点偏移 |
| asymmetric | x、y、lower、upper 为估计及区间端点，保留不对称上下界 |
| interval | 同上，X 严格单调，阴影只展示给定区间，不自行估计置信度 |
| bubble、fat_band | x、y、size，面积与非负 size 成正比，最大直径 diameter_pt 默认 32 |
| inset | x、y、limits 为放大窗 [xmin,xmax,ymin,ymax]，从四个候选角选择少遮挡位置 |
| broken_axis | x、y、limits 为 Y 轴省略区间 [low,high]，区间内有观测时拒绝省略。使用两独立原生层 |
| marginal | x、y、bins，顶部与右侧为直方分布，未自动拟合分布 |
| ternary | series 为左、右、顶点三组分列，total 为显式总量，非负且每行和应匹配 |
| radar、parallel | features 与逐特征 ranges，按给定上下限显示归一化坐标，不更改源数据 |
| polar | degrees、radius 为角度和非负半径，转换为原生 XY 坐标 |
| sankey | from、to 为数字节点 ID，weight 为正流量，nodes 可用字符串 ID 映射显示名称。目前支持两阶段流向 |

普通图用连续坐标，断轴须明确标出，雷达、极坐标和明确选择 XY 模式的三元图由派生坐标构图，按实际图框比例扩展坐标范围，保持横纵单位等长，出版时按预览核对标注及几何比例。长类别名称、密集能级及大量平行坐标曲线需要按内容调整版式。

## 实验与谱学

[原位光谱](operando.md)的 `operando` 模式支持共用横轴的多列数据和逐文件读入的光谱，可按指定峰区计算面积与峰位随采集条件的变化。

| mode | 参数与运算边界 |
| --- | --- |
| cdl | rate_mv_s、ja_ma_cm2、jc_ma_cm2，OLS 拟合 \|ja−jc\|/2，斜率为 F cm⁻²。给 cs_F_cm2 和 area_cm2 才算 ECSA。单位取已选原列标题或本作业 `cdl_units:{rate,ja,jc}`；无单位的旧具名输入仍按 mV/s、mA/cm²，XLSX 位置别名不作证据。可声明共同 area_basis；不拿总电流/质量活性当面电流密度。图轴可有独立单位，图上斜率经明确换算才是 F/cm²。 |
| kl | rpm、current，横轴 ω⁻¹ᐟ²，纵轴 1/\|I\|，电流或电流密度单位由 axes 说明 |
| rrde | x、disk、ring、collection，电流同单位，collection 为 0–1 收集效率，输出 n 和 H₂O₂ 百分比 |
| mott | x、capacitance，拟合 1/C²，不自动推导掺杂浓度 |
| arrhenius | 从同一批行选择一个绝对温度列 temperature_K 或摄氏列 temperature_C 和独立的原始正速率 rate；摄氏显式加 273.15 转 K。默认 ln(rate) 对 1/T；轴可明确指定 1000/T (K⁻¹)、log10(rate)。slope、截距、区间对应图上坐标；表观 Ea 和其区间统一为 kJ mol⁻¹；不推断机理、换算速率单位或拟合窗。位置式 XLSX 另给真实 header_row，冲突单位或已取对数/倒数的输入不要当作原始值。 |
| reaction_order、calibration | 前者选取同一批行中各自独立的原始正浓度和速率列，再作 ln–ln OLS；不要选已写明 ln、log10 等的派生列，不能从别名或数值大小推断是否已取对数。按列号选择 XLSX 时提供实际 header_row 和 sheet。后者 x、y 作 OLS。均需至少三个有变异的观测 |
| partial_current | x、current、series，series 为百分数 FE，输出各自分电流 |
| balance | x、feed、series，进料及所有产物须预先转为同一元素的摩尔流，报告回收率和未计入比例，不自行判断化学计量 |
| stability、tga | x、series、titles 映射各纵轴名，各指标独立成图。tga 指定 mass（剩余质量列）和 dtg_axis 才计算导数。默认对显示 x 求带符号 dm/dx。若横轴为温度而需失重速率，用 `"dtg":{"coordinate":"Elapsed time (s)","quantity":"mass_loss"}` 与 `"dtg_axis":"−dm/dt (%/min)"`；指定实测列，不能从升温速率猜时间。quantity 可为 mass_loss 或 mass_change；无单位表头可显式给 dtg.mass_unit、dtg.coordinate_unit。保留负的失重速率（增重）、平台温度和原始顺序；不推断归一化质量或平滑。位置式 XLSX 给真实 header_row |
| map、selectivity | x、y、z，完整等距二维网格，不插值补缺 |
| pourbaix、phase_map | 同上，加 phases 列表及从 0 开始的物种编码。只展示已有稳定相数据，不求解热力学 |
| volcano、benchmark | x、series，保留给定描述符与性能，不自动拟合火山形 |
| sticks | x、y 为已知反射位置与强度 |
| xanes_lcf | 同一表中 x 是共用能量，y 是样品，series 是参考谱；在全谱或指定 window 内求非负、和为 1 的拟合系数、残差、RMSE。不对齐/归一化，不将系数当化学比例 |
| xanes_edge、peak_track | x、series、window、conditions，指定窗口内最大一阶导数或最大强度的位置随条件变化，不自动判定价态或归属峰 |
| exafs_fit、rietveld | x、y、fit，可选 series 为已有路径/物相分量，绘制实验、给定拟合和残差。未执行 EXAFS 物理拟合或 Rietveld 精修 |
| correlation_2d | x、series 为有序光谱列，均值中心化后计算同步矩阵。asynchronous=true 时 perturbation 须给均匀递增条件。异步矩阵行=纵轴、列=横轴；可用轴标题 ν₁/ν₂ 或本 job 的 `correlation_axis_order:["nu1","nu2"]` 明确横/纵参数（也可反向）。均未声明则保持旧约定：横 ν₂、纵 ν₁，并在交接报告标明，不自动推断响应先后 |
| nmr、chromatogram | x、y。NMR 默认反转 ppm 轴。labels 可标注，regions 指定原始 X 单位的积分窗。默认把输入作为已扣基线；也可明确 baseline=zero、endpoints（各窗端点连线）或 column 并提供同单位 baseline_column。只校正积分，不改原始谱线、不自动寻峰或校相 |
| tauc | wavelength_nm、alpha、exponent，按指定指数变换为 (αhν)ᵖ，不自动选窗口或报告带隙 |

nmr 内标定量额外给 standard、standard_mmol、nuclei，其中 standard 是 regions 的参考区域名，nuclei 按区域给等效核数。结果单位 mmol。一般色谱可积分已校正峰区，摩尔定量仍需独立校准。峰窗内不足两个实测点时，报告单列插值曲线的数值面积与原始支撑行，不冒充实测积分；若影响任何内标或待测区，不出 mmol 柱图。两个实测点只保证有一段可积分数据，不等于已证明谱峰分辨率。GITT、BET、Raman/FTIR 峰区及多峰拟合继续用[现有专业分析](origin-research.md)和[高级分析](origin-advanced.md)，不要用展示接口冒充物理求解。

## 电子结构结果

| mode | 参数 |
| --- | --- |
| cohp、coop、icohp | energy_eV、reference_eV、series、negate，默认能量在 Y 轴，可设 energy_on_y=false。icohp 读已积分结果，不重复积分。轴名明确正负号及单位 |
| levels | energy_eV、reference_eV、group 数字 ID，names 映射名称。show_values 默认 true，每条能级为原生线段，不推断占据和轨道 |
| phonon | distance、series，可选 boundaries 为 [距离,标签] 列表。保留负频率与重复路径端点，不修改虚频 |
| fat_band | 见气泡接口，输入已完成的投影权重。多轨道可各自成图，不读取求解器波函数 |

DOS/PDOS、能带、多路径和多电位自由能继续沿用[专业分析](origin-research.md)。体电荷、自旋密度、ELF、静电势、功函数、Bader 和 NEB 构型使用 fields。输入结果的参考能、单位、电子数及自旋约定由用户数据确定，不接管计算。

## 模型与高通量筛选

| mode | 参数与边界 |
| --- | --- |
| roc、pr、reliability | actual 为 0/1，score 为正类分数，校准图要求概率。报告 AUC、AP 或 Brier。PR 保留阈值点及约定终点，默认使用 Origin 原生先水平后垂直连接，与非插值 AP 一致；仅在 pr 作业内显式设 `pr_connection:"straight"` 才按直线连接，并分别报告 AP 和折线面积。 |
| confusion | actual、predicted，显示原始计数（行=实际，列=预测），矩阵类标保留完整整数编码；analysis.json 保留有序类别与计数。数值输入只支持绝对值小于 2⁵³ 的整数编码，不把可能已合并的长 ID 当作不同类，也不保留字符串前导零 |
| correlation | features、method 为 pearson 或 spearman，不接受常数列。Pearson 按原始行配对并保留重复观测；计算时先在各列内缩放并减去参考读数，避免大基值掩盖已记录的小变化，不改原表或估算仪器未记录的精度 |
| mutual_information | features、bins，离散直方估计的互信息，单位 nats，未做偏差校正 |
| cluster | features，两向 linkage 和重排矩阵，输出 linkage、叶序、单元数值及可编辑 Origin 行列树状图图层，保留样本标签 |
| pareto | x、y、goals 如 ["min","max"]，可加 constraints 映射列名到区间，返回前沿和可行样本行号 |
| umap | features、n_neighbors、standardize 显式指定，可给 min_dist、metric、seed 和数值 group。按原行顺序保存二维坐标，按组绘图 |
| tsne | features、perplexity，可加 seed，报告 KL divergence |
| pca_biplot | features、standardize 显式布尔值，SVD 对称缩放的样本/载荷双标图 |
| embedding、coverage | x、y，可选 group 为数字分组，显示已计算的 PCA/t-SNE/UMAP 等二维坐标，不重新训练 |
| learning、active | x、series 为已给训练量/迭代指标，不自行重训模型 |
| effect | x、series 是预先算好的 ICE 曲线，逐点均值为 PDP |
| ale | x 是递增箱中心，series 依次为箱内平均局部差和样本数，累计后按计数中心化 |
| shap_waterfall、shap_decision | features 是已计算贡献列，base 明确同一输出尺度，waterfall 加从 0 开始的 row |
| shap_interaction | x、contribution、partner、threshold，按给定交互特征阈值分组 |
| periodic_table | atomic_number 为不重复原子序数，value 非负，符号面积编码数值 |

不加载未知 pickle 模型，不把相关性当因果，不在绘图阶段计算 SHAP 或假造不确定度。[SISSO](sisso.md) 的 `sisso` 模式按列映射读取已有结果，展示描述符空间、预测对照、残差和模型误差。只需展示已有坐标时可用 embedding。

## 输出与限制

build 输出的原生数据图、scenes 的形状与 micro 的标注可编辑。原始显微图和 fields 的三维渲染保持图片，三维派生网格可供 ParaView 等工具继续编辑。颜色、数据精度、实验校正和字体按现有规范处理。九个方向采用同一入口组合，细分格式解析和复杂专用图型仍逐步补齐，不以接口数量代表全部领域均已验证。

**NMR / 色谱基线来源。** 选择实测空白列或按窗端点校正时，同时检查本次选中的物理信号表头，而不是只看显示轴或任务别名。若表头已明确标示 `baseline-corrected`、`blank-subtracted` 或“已扣除基线”，工具无法凭表头判断再次扣减是重复处理还是另一项独立校正，因此暂停，不输出可能重复扣减的积分或内标定量。请选定确实要校正的原始信号列，或用已经处理好的信号直接积分；不自动换到相邻列。不从数值形状判定处理历史，未标记不等于经证实为原始信号，也不推断峰归属。

Tauc 的 `wavelength_nm` 要求所选原列确为 nm，导出横轴是 eV。不得用分析别名遮盖原表的 µm、Å、波数或光子能量，也不能将 eV 数据标为 keV。位置选列的 XLSX 请声明确切工作表及真实 `header_row`。若原数据不以 nm 表示，先按来源明确换算，保留原表，不按数值大小猜单位。对正波长的重复读数分别保留原采集顺序；此变换不拟合带隙。

分析和原生图交付是两步。原始文件与任务配置已附时可说：“请按这份任务配置对两片薄膜做 Tauc 变换，按采集顺序保留重复波长，输出报告和派生表，不拟合带隙，不启动 Origin。”此步不出 PPTX，不替作者选指数或拟合区间；之后才核对配置与派生表并生成图。
