# Origin 后台会话、原生工程与科研分析

## 会话和源文件

使用 Windows 外部 Python。日常绘图仍走 [原有入口](origin-figures.md)。所有 Origin 调用在 `with origin_session() as op` 内完成。已有实例保持原样。禁止调用 attach、ApplicationSI、按标题猜测窗口、按名称或启动时间终止进程。独立自动化实例默认隐藏，在进程内读取 PID，与打开前的快照比对并持有 Windows 进程句柄。任务结束或发生异常时再核对 PID、隐藏状态及进程存活，通过同一自动化连接请求退出，等待该句柄最多 10 秒。无法确认、窗口已变为可见或退出超时时报告，禁止强杀。只使用可信工程及模板，在副本上操作，不改用户原件。启动失败、授权对话框或用户接管导致的未验证项单独报告。

所有子命令都来自 `scripts/origin_figures.py`。下文命令在 skill 根目录执行，使用全新输出路径。复杂分析与导出依赖见 [requirements-origin-research.txt](../requirements-origin-research.txt)。分峰或 EIS 拟合才导入 SciPy，PDF 输出才导入 pypdf。一般绘图不用依次运行以下流程。

## 纯数据图的原生组版

```powershell
python scripts/origin_figures.py layout panels.json figure.opju
python scripts/origin_figures.py export figure.opju publication --layout --width-mm 178 --dpi 600 --formats pdf,tif,png,svg,emf,xlsx
```

```json
{"columns":2,"page_mm":[178,76],"gap_mm":2,"margin_mm":3,"label_pt":10,
 "panels":[{"source":"left.opju","label":"a"},{"source":"right.opju","label":"b"}]}
```

每个输入工程限一个原生 Graph 图页。默认 `align="axes"` 按首层 XY 框计算四边留白，整组共用轴框宽高和网格偏移。默认沿用第一幅轴框宽高比，也可显式给 `aspect`。需要改变比例时，仅对单层和可识别的右轴联动双层在副本内重排。保存重开后从 LayoutPage 对象读回位置、尺寸和源图首层比例，任一边与目标偏差大于 0.05 mm 即拒绝输出。此误差针对工程坐标，导出后复核文字、编号和色标。嵌套多层、独立插图或需要保留整页比例时显式选 `align="page"` 按整页居中。

导入完整工程，Origin 自动处理同名图页。通过原生 InsertGraph 生成 FigurePage。保存重开后检查图页关联对象类型、链接目标、位置和尺寸。编号可选，限 1–3 个英文字母或数字。混合显微图、分子和机理的场景可使用 PowerPoint OLE。对外分享前检查整个工程是否带有无关数据。

## 局部改图

```powershell
python scripts/origin_figures.py inventory original.opju
python scripts/origin_figures.py edit original.opju patch.json edited.opju
python scripts/origin_figures.py compare before.pptx after.pptx
```

```json
{"graph":"Graph1","layer":0,
 "plots":[{"index":0,"dataset":"PanelData_B","color":"#136C51","line_pt":3,"symbol_size":10}],
 "x":{"range":[-1.2,1.2],"title":"log current density"},"legend":[1280,790]}
```

先按 inventory 核对零基图层、曲线索引及准确数据集名，误差棒是单独对象。只列要改的字段。x、y 支持标题和递增范围，legend 是页面原生逻辑单位的左上角位置。保存为新文件并重新读取指定属性，对比工作表列值、列公式和图页绘图对象名称序列。此核查不覆盖所有绑定表达式、脚本或联动效果。保留原件以便回退。修改独立 OPJU 不自动更新已嵌入的 PPT 对象。

- 联动层按 inventory 的 parent_layer、x_link、y_link 核对。右轴示例 `{"layer":1,"linked":true,"y":{"range":[72,90]}}`。共享范围在父层改，先检查会受影响的所有子层。脚本不改联动公式。
- 分组成员必须给 index、dataset 及完整有序组名，如 `{"plots":[{"index":1,"dataset":"Book1_C","group":["Book1_B","Book1_C"],"line_pt":2}]}`。保持分组，复读未请求的成员颜色、线宽、符号大小。自动递增、调色表和脚本效果还应渲染检查。
- 数值矩阵保存重开后比对矩阵形状、数据类型、数值哈希与坐标映射。单个等高图可给 `{"levels":[0,0.1,0.2,0.3]}` 修改主分级，次分级归零。仅核查已支持的数值与图层属性，复杂公式和脚本须另验。

## 专业数据图

[生成合成数据和配置](../examples/origin_special_demo.py) 用 `python examples/origin_special_demo.py work/special`。其中 dual.json 直接交给 build。三列依次为 X、左 Y、右 Y，`kind="dual_y"`，axes 写 X 和左 Y，right_title 写右 Y，均含单位。两个原生图层共享线性 X，左右 Y 独立，两条线分别与对应轴文字同色。可指定两种不同 colors，未给定时由列名生成。不混用自定义模板、误差棒或反向 X。

jobs.json 交给 analyze，派生 CSV、矩阵和 request.json 可交给 build。colors 和 residual_colors 分别控制主图与残差图。示例颜色仅用于演示。嵌入对象保存建图数据，另存原始文件、参数与 analysis.json 才能复算变换。

## 仅按明确要求做分析

```powershell
python examples/origin_research_demo.py work/synthetic
python scripts/origin_figures.py analyze work/synthetic/jobs.json work/derived
python scripts/origin_figures.py build work/derived/request.json work/figures --purpose presentation
```

[合成示例](../examples/origin_research_demo.py) 给出 jobs 配置和各模式的数据组织。每个任务独立指定 id、mode、source。输入为带列名的有限数值表，工作表、表头和编码按需指定。报告 analysis.json 保留原始配置、源哈希、结果和诊断，另存派生表与可选建图请求。分析不启动 Origin。拟合、统计及变换前核对实验背景、单位和用户选择，不将合成样例用于真实结论。

| 模式 | 计算约定和限制 |
| --- | --- |
| peaks | 严格单调 X，支持升序和降序。任务或逐峰指定 model，可混用 gaussian、lorentzian、pseudo_voigt 和 voigt。各峰需 name、area、center、fwhm。仅 pseudo_voigt 需 eta。voigt 的 fwhm 为高斯分量半高宽，另给 lorentz_fwhm 表示洛伦兹分量半高宽。基线为 zero、endpoints 两端连线、column 已给列、polynomial 指定 degree 0–3 与互不重叠的背景 windows，或 [shirley](https://lmfitxps.readthedocs.io/en/latest/backgrounds.html) 以两端为背景迭代积分。先确认端点在背景区，基线在拟合前确定，不参与联合优化。标量表示固定，三元数组为下限、初始值、上限。eta 是洛伦兹组分比例。对多个峰同时做有界最小二乘。绘图分量带基线，总拟合只计一次基线。残差为观测减拟合。面积为模型全域积分。检查剩余结构、触界、秩及物理约束，不自动确定峰数、归属或拟合可靠性 |
| xrd_waterfall | 按声明的 series 顺序逐条加正 offset 的整数倍，x 为递增角度，记录每条偏移。二维错位叠谱，不扣背景或归一化，不用于直接读取绝对强度 |
| bet | 选择吸附支的 relative_pressure、uptake_mmol_g 和显式 range。线性拟合输出 C、单层容量、R² 和区间诊断。另给 cross_section_nm2，且区间内吸附量乘以一减相对压力的乘积递增、模型单层压力位于区间内才报告面积。只覆盖正斜率与正截距，仍须按 [IUPAC 技术报告](https://doi.org/10.1515/pac-2014-1117) 复核适用性和区间 |
| wt_exafs | 输入等步长 k 与 χ(k)，明确 kweight、order 和 r_grid 最小值、最大值、行数。输出正频率 [Cauchy 小波](https://xraypy.github.io/xraylarch/xafs_wavelets.html) 模值矩阵，滤波器在角频率 2R 处增益为 1，补零，未校正相移。复核边界效应，不能直接读作键长或与其他归一化的绝对强度比较 |
| eis_fit | 显式给正且单调的频率 Hz、实部及虚部 Ω，imaginary 为 Im 或 -Im。circuit 从 `Rs+(Rct\|\|C)`、`Rs+(Rct\|\|CPE)` 选择，initial 给全部初值。按 [元件定义](https://impedancepy.readthedocs.io/en/latest/circuit-elements.html) 使用 Ω、F 或 Q 与指数 α。实虚部等权复数最小二乘，输出 Nyquist、残差、条件数与触界信息。需另验线性、稳定性及模型可辨识性 |
| free_energy | 数值步骤递增，显式 half_width 控制台阶宽度。每条路径取自输入列。斜线仅连接步骤，不能解读为势垒或过渡态 |
| dos、pdos、bands | 读取已计算的能量、态密度或连续路径坐标与能带列。只有明确指定 fermi 才扣除参考能。断开的 k 路径须分开处理。图型不执行电子结构计算 |
| parity | 已有实际值和预测值，输出一致性线、预测减实际的残差、MAE 和 RMSE。记录测试集来源，不据此推断泛化能力 |
| pca | 显式选择特征、是否按样本标准差缩放，中心化后用 SVD 求前两轴。记录均值、尺度、主轴系数和方差占比，拒绝秩不足的输入 |

## 出版输出

单图使用 export 加可选 --graph，原生组版用 --layout。明确目标宽度，勿将示例尺寸当成默认期刊要求。PNG、RGB LZW TIFF 支持 300 或 600 DPI。PDF、SVG 和 EMF 保留原生导出内容并设置页面或显示宽度。查看 report.json 的实际宽度与哈希，逐项复核字体、裁切、矢量路径和期刊规范。源图中的位图不能因此变成矢量。XLSX 按工作表导出全项目非空工作表，前三行分别记录来源、长名称和列公式文本，随后为数值。它可能包含未画的数据，投稿前需筛查，不能替代原始仪器文件。

## 本机验证范围

Windows、OriginPro 2027。两轮并存会话测试分别保留一个有未保存数值的隐藏实例。正常路径覆盖 inventory、edit、extract-style、layout、export、recover 及单图 build，异常路径用错误数据集和缺失轴名。测试期间保留实例的 PID 与数值不变，每项任务后未多出 Origin 进程。合成双峰、DFT 和机器学习共九张原生图经过 PowerPoint 嵌入并回读 2,784 个有效数值。四图 LayoutPage 保存重开核对链接和位置；测试 178 mm / 600 DPI 及单图 85 mm / 300 DPI 导出。仅为这些样例的验证结果。

新增合成示例覆盖双 Y 轴、XRD、BET、WT-EXAFS、EIS、混合峰和两幅残差图，8 个 Origin OLE 回读比对 35,118 个数值。前四图按 178 × 141 mm 组版，重开后最大轴框边缘偏差 0.012 mm 以内。局部编辑覆盖右 Y 标题和范围、三曲线组第二条线宽与单矩阵等高分级。
