# Origin 后台会话、原生工程与科研分析

## 计时电流：原时间序列 → 有符号电荷和原生 I–t 图

例如：`用这份计时电流表，保留原时间采样、单位和电流符号，按表中选定窗口分别计算观测区间的有符号电荷积分，并生成原生可编辑 I–t PPT。` 统一入口附一份 CSV，`--brief --execute --output new-charge`。前两列必须是含单位的时间/总电流（如 `Time (s),Current (µA)`）；第三列 `Selected window` 是展示选择，`Acquisition segment` 是采集分段，逐行标识；确系单段的两列表请明说“确认单段连续采集”。列有明确来源，切勿把电流密度当电流。使用真实相邻时差，不跨窗、不排序或降采样，每次最多 20,000 个选定观测；不会由点间距猜缺测、积分绝对值、计算 FE 或校正电位。输出原生 PPT、分窗 charge.csv / charge.json（C）。电荷为生成时快照，改数据后须从新源重新运行；只改颜色无需重算。

**原始 XLSX 可直接附给入口，不用复制 CSV 或查行号。** 例：`用这份计时电流表，工作表“Sheet1”，第2行是单位，A列为时间(s)，B列为电流(µA)，选取时间窗0–120 s和240–360 s作为展示窗口，计算观测区间的有符号电荷积分，并生成原生可编辑 I–t PPT。` 明确选 Excel 物理行也可写“选取原表第3–1203行和第2403–3603行作为展示窗口”。时间窗在单位行之后的整条时间列上核严格单调，起止都须有实测点；不自动补极限点。列角色由用户指定并与同表明示单位行核对，不从第一张图、活动页或缓存公式推断。隐藏或合并的所选单元格、可改变数值显示的条件/样式、时间回退或单位不一致需另行核实。输出的 `selected-readings.csv` 可复用（保留源XML数值文字），`source-selection.csv` 给出每个观测的原工作表行及两个单元格地址；来源哈希和原表窗也留在图内对象元数据和报告中。只分析选窗，不以此声称全程总电荷或仪器缺测。

## 已提取 EXAFS 的有约定复数傅里叶变换

在分析 jobs JSON 中使用 `mode: exafs_ft`（`id,source,k,chi,k_unit,input_weight,kweight,k_range,delta_k,window,convention,nfft`）。直接选择 UTF-8 CSV/TSV 的物理列，如 `k (Å⁻¹)`、`k^3*chi(k)`；也接受明示未加权的 `χ(k)`。给出实测k步长与两个有采样点的范围端点。示例自然调用：“只执行这份 EXAFS 傅里叶变换配置，k 为 2–12 Å⁻¹，原权重3、目标权重3，Δk=0.05 Å⁻¹，使用全区间 Hann 窗，FFT 2048点，采用exp(−2ikR)和Δk/√π，输出派生表和报告，不启动 Origin。” `window=full_symmetric_hann`，`convention=negative_2ikR_dk_over_sqrt_pi`。此窗不是带任意边缘宽度的 Athena Hanning 预设。权重只补差，不默乘或除掉k权重；保留未窗化/窗化的 k 表及复数变换的 R、幅值、实部和虚部。零填充只细化输出网格；不从 μ(E) 估计背景、E₀或任何相位校正，不把 R 峰赋为键长或物种。提取参数未知时保留原作者说明，不能由曲线倒推。

## One condition, one mean (no figure)

Use the unified brief with an original UTF-8 CSV and literal column/value names, e.g. `--request '只取“condition”列等于“wet”的行，计算“potential (V)”列的算术平均值；只给一个 CSV 汇总表，不画图。' --source readings.csv --brief`. Add `--execute --output new-summary.csv` for exactly one editable table, or request `只报告数值，不画图` and omit `--output`. For XLSX start with `只取工作表“测试二”中…`. Selection is case-sensitive; the mean uses stored numeric measurements in the named column’s units, never Excel formulas, imputation or unit conversion. No jobs JSON or plotting host is needed. General analysis jobs do **not** implement a `where` key; for XLSX row intervals bind the source columns as well.

For a two-condition editable comparison, use the same CLI with `--execute --output comparison.pptx`. Example: `按“Condition”列分别统计“rapid”和“slow”两组“Voltage (V)”的均值和样本标准差；仅输出一页可编辑 PPT，用柱状图对比均值，在图下表格列出各组 n、均值和样本标准差，不画误差棒。` Each group needs at least two measured rows; the exact order and sample SD (n−1) are preserved. The single PPTX contains a native mean-column chart with its embedded data workbook and a separate editable summary table. The columns have a zero baseline and uniform fill for both signs; this avoids a negative-bar mirroring observed in a LibreOffice PDF export. To include native error bars for **± sample SD**, replace “不画误差棒” with “添加样本标准差误差棒”; both directions reference the editable SD column of the embedded workbook, and the title and axis range identify and include the real endpoints. SD is not SEM or a confidence interval. The editable summary table is a separate snapshot, not live-linked to workbook edits. No external workbook, raster or unrequested report is produced.

## 会话和源文件

使用 Windows 外部 Python。日常绘图仍走 [原有入口](origin-figures.md)。所有 Origin 调用在 `with origin_session() as op` 内完成。已有实例保持原样。禁止调用 attach、ApplicationSI、按标题猜测窗口、按名称或启动时间终止进程。独立自动化实例默认隐藏，在进程内读取 PID，与打开前的快照比对并持有 Windows 进程句柄。任务结束或发生异常时再核对 PID、隐藏状态及进程存活，通过同一自动化连接请求退出，等待该句柄最多 10 秒。无法确认、窗口已变为可见或退出超时时报告，禁止强杀。只使用可信工程及模板，在副本上操作，不改用户原件。启动失败、授权对话框或用户接管导致的未验证项单独报告。

所有子命令都来自 `scripts/origin_figures.py`。下文命令在 skill 根目录执行，使用全新输出路径。复杂分析与导出依赖见 [requirements-origin-research.txt](../requirements-origin-research.txt)。分峰或 EIS 拟合才导入 SciPy，PDF 输出才导入 pypdf。一般绘图不用依次运行以下流程。

## 纯数据图的原生组版

PDF 论文可直接作为新图的字体与字级来源，生成页仍需视觉预览。`learn_pages` 使用 PDF 的 1 起页码，单个请求显式覆盖提取值：

```json
{"learn_from":"paper.pdf","learn_pages":[4,5],"profile":{"tick_pt":24},
 "figures":[{"panels":[{"id":"spectrum","source":"spectrum.csv",
 "technique":"raman","x_unit":"cm-1","y_unit":"intensity"}]}]}
```

只抽取 PDF 中仍保留为文字的字体与字级。扫描图或矢量转曲线的图内文字无法提取，遇到这种情况应使用明确给定的 profile。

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
- 数值矩阵保存重开后比对矩阵形状、数据类型、数值哈希与坐标映射。多页联动、分组和矩阵分级使用[多图页修订](origin-changes.md)。单个等高图可给 `{"levels":[0,0.1,0.2,0.3]}` 修改主分级，次分级归零。仅核查已支持的数值与图层属性，复杂公式和脚本须另验。

### 复用样式与撤销

```powershell
python scripts/origin_figures.py extract-style reference.opju style.json
python scripts/origin_figures.py inventory before.opju
python scripts/origin_figures.py edit before.opju patch.json after.opju
python scripts/origin_figures.py undo after.opju before.opju restored.opju
```

patch.json 示例，先用 inventory 核实曲线名及索引。style_source 相对于补丁文件，style_from.index 指样板图层的曲线序号。

```json
{"style_source":"style.json","style_fields":["tick_pt","title_pt","axis_pt"],
 "style":{"title_pt":24},
 "plots":[{"index":0,"dataset":"PanelData_B","style_from":{"index":1,"fields":["line_pt"]}}]}
```

只迁移列出的属性，直接给定的值优先。style_fields 还可选 font，限样板中一致且可识别的指标，用于独立层。每条曲线可选 line_pt、symbol_size，显式要求颜色时先加 --include-colors 提取，再选 color。检查样板中对应曲线的数值是否有效。样式不携带源数据或轴范围。新建图仍用 build 的顶层 style_source。保存精度不符会拒绝交付，按读回结果选择可表示的值。

edit 在新工程旁写 after.opju.undo.json。undo 同时核对原件和改后文件的 SHA-256，按原件字节恢复到新路径，不启动 Origin。保留每一步的两个版本及对应记录，撤销时按版本倒序操作。任一文件被替换或另存后校验失败，不覆盖人工修改；未记录的历史操作不能追溯。原件是 OPJ 时恢复文件也用 OPJ。

## 专业数据图

[生成合成数据和配置](../examples/origin_special_demo.py) 用 `python examples/origin_special_demo.py work/special`。其中 dual.json 直接交给 build。三列依次为 X、左 Y、右 Y，`kind="dual_y"`，axes 写 X 和左 Y，right_title 写右 Y，均含单位。两个原生图层共享线性 X，左右 Y 独立，两条线分别与对应轴文字同色。可指定两种不同 colors，未给定时由列名生成。不混用自定义模板、误差棒或反向 X。

jobs.json 交给 analyze，派生 CSV、矩阵和 request.json 可交给 build。colors 和 residual_colors 分别控制主图与残差图。示例颜色仅用于演示。嵌入对象保存建图数据，另存原始文件、参数与 analysis.json 才能复算变换。

## 仅按明确要求做分析

DRT、SHAP、联动约束分峰和置信区间参见[专业分析](origin-advanced.md)。

```powershell
python examples/origin_research_demo.py work/synthetic
python scripts/origin_figures.py analyze work/synthetic/jobs.json work/derived
python scripts/origin_figures.py build work/derived/request.json work/figures --purpose presentation
```

**先分析、后建图（无需桌面宿主）**。已有分析配置时，可只做数值部分，不必为检查结果而打开 Origin。把任务引用的数据表放在配置所在目录或其普通子目录，保留配置里的相对路径、列名以及单位。仅传配置即可，入口会冻结这些本地表；不搜索别处的数据或推测模型。

```sh
python scripts/scientific_ppt.py --request "按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin" --source work/jobs.json --execute --output work/derived
```

只要错位叠谱数据时，可说“按配置把 XRD 各条曲线按给定顺序做错位叠谱，只给偏移数据，不建 Origin 工程”，提供一份单任务 `xrd_waterfall` 配置（`x`、有序 `series` 和正 `offset`）及其本地表。沿用上面的入口；新目录只交付一个 CSV，终端回报各列的显示偏移和源文件指纹。首条不偏移，不排序、不归一化；这些显示值不能直接当作绝对实测强度。

PCA 专项可说“只执行提供的 PCA 分析配置，保留派生的得分、载荷和方差解释率，不建 Origin 工程”。配置中必须只有 PCA 任务；报告的 `components` 是按原特征顺序给出的未旋转主轴系数，不是变量与主成分的相关载荷；`variance_ratio` 是比例。

先看 `derived/analysis.json` 的结果、参数和源指纹，并按需要核对各面板 CSV。 `derived/handoff.json` 记录来源和全部派生文件指纹；`derived/request.json` 使用相对路径，整目录移动后仍可供既有 `origin_figures.py build` 接续。该阶段**不会**生成 OPJU、PPTX、正文或 SI，不代表已复核机制与图稿。含外部样式资源、越出工程目录的文件，或除配置外另提了未绑定的计算/绘图要求时，须明确后再做；既有建图与宿主路径不变。

要直接组图可合并后两步为 `python scripts/origin_figures.py analyze jobs.json derived --build deck --purpose presentation`。fit 和参考曲线都要在原始采样点上比较。拟合结果不能替代用户确认的化学模型。

[合成示例](../examples/origin_research_demo.py) 给出 jobs 配置和各模式的数据组织。每个任务独立指定 id、mode、source。输入为带列名的有限数值表，工作表、表头和编码按需指定。报告 analysis.json 保留原始配置、源哈希、结果和诊断，另存派生表与可选建图请求。分析不启动 Origin。拟合、统计及变换前核对实验背景、单位和用户选择，不将合成样例用于真实结论。

| 模式 | 计算约定和限制 |
| --- | --- |
| peaks | 严格单调 X，支持升序和降序。任务或逐峰指定 model，可混用 gaussian、lorentzian、pseudo_voigt 和 voigt。各峰需 name、area、center、fwhm。仅 pseudo_voigt 需 eta。voigt 的 fwhm 为高斯分量半高宽，另给 lorentz_fwhm 表示洛伦兹分量半高宽。基线为 zero、endpoints 两端连线、column 已给列、polynomial 指定 degree 0–3 与互不重叠的背景 windows，或 [shirley](https://lmfitxps.readthedocs.io/en/latest/backgrounds.html) 以两端为背景迭代积分。先确认端点在背景区，基线在拟合前确定，不参与联合优化。标量表示固定，三元数组为下限、初始值、上限。eta 是洛伦兹组分比例。对多个峰同时做有界最小二乘。绘图分量带基线，总拟合只计一次基线。残差为观测减拟合。面积为模型全域积分。检查剩余结构、触界、秩及物理约束，不自动确定峰数、归属或拟合可靠性 |
| xrd_waterfall | 按声明的 series 顺序逐条加正 offset 的整数倍，x 为递增角度，记录每条偏移。二维错位叠谱，不扣背景或归一化，不用于直接读取绝对强度 |
| bet | 选择吸附支的 relative_pressure、uptake_mmol_g 和显式 range。线性拟合输出 C、单层容量、R² 和区间诊断。另给 cross_section_nm2，且区间内吸附量乘以一减相对压力的乘积递增、模型单层压力位于区间内才报告面积。只覆盖正斜率与正截距，仍须按 [IUPAC 技术报告](https://doi.org/10.1515/pac-2014-1117) 复核适用性和区间 |
| wt_exafs | 输入等步长 k 与 χ(k)，明确 kweight、order 和 r_grid 最小值、最大值、行数。输出正频率 [Cauchy 小波](https://xraypy.github.io/xraylarch/xafs_wavelets.html) 模值矩阵，滤波器在角频率 2R 处增益为 1，补零，未校正相移。复核边界效应，不能直接读作键长或与其他归一化的绝对强度比较 |
| gitt_diffusion | 一行对应一个已分段脉冲，显式指定 duration_s、delta_steady_v、delta_transient_v、active_mass_g、molar_mass_g_mol、molar_volume_cm3_mol 和 area_cm2。按 Weppner–Huggins 半无限扩散式计算 D（cm²/s），默认按脉冲序号输出 D 的对数坐标图。可另给 x 列及 axes，按原采集顺序展示 D 随电压或组成的变化。ΔEt 必须排除瞬时 IR 跌落。需确认有效扩散几何、活性物质质量和电位取值方法，结果是模型近似，不代替原始 GITT 分段或误差分析 |
| spectral_metrics | Raman/FTIR 指定 x、y、axes、互不重叠的 bands.name/range，以及 baseline 为 endpoints、zero 或 column。每窗至少五个实测点。窗口边界线性插值，按分段线性信号计算面积和质心。吸收谷指定该 band 的 polarity 为 negative。area、maximum_intensity 及 ratios 使用指定极性方向的正值，signed_area 保留符号。并列峰、无对比度或边界峰的峰位和半高宽留空。若分段线性谱与半高线在连续区间上重合，不把最近端点冒充唯一半高宽：half_height_contacts 保留两侧在窗内的接触坐标；两侧外缘均有低于半高的实测或窗边内插值包夹时给 fwhm_range，否则只报未包夹，不外推。这是几何可取范围，不是置信区间。提供 sigma 或 sigma_column 时按独立强度误差传播 area_se，外部基线视作固定。图默认沿采集方向，可指定 reverse_x。基线和峰区由用户定义。峰过度重叠、基线端点不合适或半高宽越出窗口会使结果不可靠或为空，重叠峰请用 peaks 显式拟合 |
| eis_fit | 显式给正且单调的线性频率、实部及虚部，imaginary 为 Im 或 -Im。按下文阻抗单位约定换算为 Hz / Ω 后拟合。circuit 从 `Rs+(Rct\|\|C)`、`Rs+(Rct\|\|CPE)` 选择，initial 给全部初值。按 [元件定义](https://impedancepy.readthedocs.io/en/latest/circuit-elements.html) 使用 Ω、F 或 Q 与指数 α。实虚部等权复数最小二乘。原始 Zreal、Zimag、−Im(Z) 与 |Z| 是不同物理量，按真正选中的列核对，不能用相同 Ω 单位代替角色或凭点的正负猜；输入 imaginary 必须与可辨识的原始虚部符号一致。Nyquist 纵轴默认 −Im(Z)，作者明确标 Im(Z) 时实测点和拟合线均实际使用带符号的 Im(Z)；复数残差始终按观测减模型计算。输出 Nyquist、残差、参数单位、条件数与触界信息。全程没有容性响应时请检查符号和电路。混合响应保留正虚部数据，inductive_rows 从零开始。需另验线性、稳定性及模型可辨识性 |
| free_energy | 数值步骤递增，显式 half_width 控制台阶宽度。每条路径取自输入列。斜线仅连接步骤，不能解读为势垒或过渡态 |
| dos、pdos、bands | 读取已计算的能量、态密度或连续路径坐标与能带列。DOS/PDOS 的 `fermi` 仅从源能量减一次（默认与源同单位）；已为 E−E_F 者不再扣非零值。原表头不含能量零点时，可在单个任务以 `dos_reference: "fermi_relative"` 或 `"unshifted"` 明确声明，不能覆盖相矛盾的原表头。需要由 Ry 转 eV 时显式给 `dos_conversion: {"energy_from":"Ry","energy_to":"eV","density_from":"states/Ry","density_to":"states/eV"}`，输出轴须一致；能量乘以 13.605693122990、每能量态密度反向缩放，保留自旋和轨道各列。该对象可另给 `fermi_unit` 明确已知 Fermi 数值单位。不能将积分态数当作态密度，或按未知体积/原子数重新归一。断开的 k 路径须分开处理。图型不执行电子结构计算 |
| mott | `x` 为实测偏压；`capacitance` 指原始电容，或改以 `inverse_capacitance_squared` 指已经过 1/C² 处理的列，不能同时给两者或二次取倒数。默认偏压用 V，明示 mV 轴可保留；不换参比。原始 µF 等先按目标电容单位换算，再作平方倒数；已处理数据只按平方单位缩放。总电容与面电容严格区分，不能用未知面积换算。按面积的显示轴例：`1/C² (cm⁴/F²)`。表头不足可按实测记录提供 `potential_unit`、`potential_reference`、`capacitance_unit` 或 `inverse_capacitance_unit`。拟合已选观测行，一组内不能混合已识别的测量频率；未给频率不猜。不自动挑耗尽区间，也不把交点当作平带电位或载流子密度。 |
| parity | 已有实际值和预测值，输出一致性线、预测减实际的残差、MAE 和 RMSE。记录测试集来源，不据此推断泛化能力 |
| pca | 显式选择特征、是否按样本标准差缩放，中心化后用 SVD 求前两轴。记录均值、尺度、主轴系数和方差占比，拒绝秩不足的输入 |

**GITT 分段表与原始曲线不同。**`gitt_diffusion` 的 `duration_s` 取每次通电的时长（秒），不是实验累计时间或静置时长。`delta_steady_v` 取脉冲前后的稳态电位变化；`delta_transient_v` 取排除瞬时欧姆跳变的脉冲电位变化（两者均为 V），不选纯 iR 降或仍含它的总变化。CSV 别名或 Excel 列号不会覆盖已选来源表头；按 Excel 列号选择时给出 `sheet`、`header_row` 和数据 `rows`。报告的 `pulse_inputs` 保留实际绑定。旧的无单位命名列仍按任务键声明的 s/V 读取，不等于程序已验证实验处理。遇到明确冲突不生成派生图；程序不从原始电位–时间曲线自动分段、扣 iR 或换算这些列的单位。

GITT 与 Raman/FTIR 的配置结构示例：

```json
{"jobs":[
 {"id":"gitt","mode":"gitt_diffusion","source":"gitt-pulses.csv",
  "duration_s":"duration_s","delta_steady_v":"delta_Es_V",
  "delta_transient_v":"delta_Et_no_IR_V","active_mass_g":0.01,
  "molar_mass_g_mol":100.0,"molar_volume_cm3_mol":20.0,"area_cm2":1.5,
  "axes":["Pulse number","D (cm² s⁻¹)"]},
 {"id":"raman","mode":"spectral_metrics","source":"raman.csv",
  "x":"shift","y":"intensity","baseline":"endpoints",
  "bands":[{"name":"band_A","range":[250,310]},
           {"name":"band_B","range":[480,540]}],
  "ratios":[{"numerator":"band_A","denominator":"band_B"}],
  "axes":["Raman shift (cm⁻¹)","Intensity (a.u.)"]}
]}
```

### 实测文件与参考结果

以下为 jobs 数组中的单个任务。普通未加权 χ(k) 表默认 input_weight 为 0。Demeter 单谱导出 .chik2 或 .chik3 读取 k、energy、chi 三列，其中 chi 已加权，须核对文件头和后缀，显式给已有权重。程序只补乘目标 kweight 与已有权重的差，禁止降权。默认 Cauchy 使用 order 且 R 起点大于零；历史复 Morlet 幅值用 width，令 u = R(k−k′)，对输入作零填充线性卷积，核为 exp(2iu−u²/(2 width²))，取模乘 Δk√R/(width√(2π))。output_columns 仅截取输出左侧列，保留完整输入参与变换。

```json
{"id":"scan","mode":"wt_exafs","source":"spectrum.chik2","k":"k","chi":"chi",
 "input_weight":2,"kweight":2,"kernel":"morlet","width":5,
 "r_grid":[0,4.95,100],"output_columns":240,
 "reference_matrix":{"source":"reference.csv","kernel":"morlet","width":5,"kweight":2,
 "xymap":[0,11.95,0,4.95],"rows":[1,100],"edge_commas":true}}
```

reference_matrix 可省。核对历史文件的算法、加窗、输入范围和归一化约定后再填。坐标由调用方依据独立轴记录声明，顺序为 k 起止、R 起止，行对应 R、列对应 k，数值矩阵无表头。rows 从 1 起且含两端，省略时用全表。仅明确存在外围分隔符时启用 edge_commas。analysis.json 记录参与行、点数、最大绝对误差和 RMSE。此比较不重采样、不归一化，compare 子命令仅比较 PPTX。

XPS 工作簿含多行表头、空列或已导出包络时，从用户指定工作表按 1 起算的 columns 和 rows 读取。以下字段合入 peaks 任务，峰参数仍需显式指定。

```json
{"source":"spectrum.xlsx","sheet":"Sample","rows":[18,216],
 "columns":{"E":1,"Y":3,"bg":7,"env":8},"x":"E","y":"Y",
 "baseline":"column","baseline_column":"bg","reference_column":"env"}
```

核对背景区间、端点占位值和单位。reference_column 仅叠加已有包络并从观测值重算两组残差，保留相同区间和单位，不影响拟合。比较残差结构、触界和参数稳定性，勿据此自动归属物种。若给颜色，此时主图顺序为观测、拟合、背景、参考、各峰，残差图为新拟合、参考、零线。

## 出版输出

单图使用 export 加可选 --graph，原生组版用 --layout。明确目标宽度，勿将示例尺寸当成默认期刊要求。PNG、RGB LZW TIFF 支持 300 或 600 DPI。PDF、SVG 和 EMF 保留原生导出内容并设置页面或显示宽度。查看 report.json 的实际宽度与哈希，逐项复核字体、裁切、矢量路径和期刊规范。源图中的位图不能因此变成矢量。XLSX 按工作表导出全项目非空工作表，前三行分别记录来源、长名称和列公式文本，随后为数值。它可能包含未画的数据，投稿前需筛查，不能替代原始仪器文件。

## 本机验证范围

Windows、OriginPro 2027。两轮并存会话测试分别保留一个有未保存数值的隐藏实例。正常路径覆盖 inventory、edit、extract-style、layout、export、recover 及单图 build，异常路径用错误数据集和缺失轴名。测试期间保留实例的 PID 与数值不变，每项任务后未多出 Origin 进程。合成双峰、DFT 和机器学习共九张原生图经过 PowerPoint 嵌入并回读 2,784 个有效数值。四图 LayoutPage 保存重开核对链接和位置；测试 178 mm / 600 DPI 及单图 85 mm / 300 DPI 导出。仅为这些样例的验证结果。

新增合成示例覆盖双 Y 轴、XRD、BET、WT-EXAFS、EIS、混合峰和两幅残差图，8 个 Origin OLE 回读比对 35,118 个数值。前四图按 178 × 141 mm 组版，重开后最大轴框边缘偏差 0.012 mm 以内。局部编辑覆盖右 Y 标题和范围、三曲线组第二条线宽与单矩阵等高分级。

### 带编号、化学式或不同长度 XY 列的文本原表

CSV、TSV 或分隔 TXT 可以只读这个任务**明确命名的数值列**。例如，`"columns":["E0059_V","I0059_mA"]` 直接沿用原列名；`"columns":{"E_ref":"formation_DFT","E_pred":"formation_CHGNet"}` 将这两列绑定到任务使用的字段。名称必须唯一（仅忽略首尾空白）；别名不改变单位。表中的样本编号、分子式、备注和其他测量列可以保留在原位，不会被转成数。

默认使用表头之后的**所有**记录，选中数据缺值、非数值或非有限即拒绝，不会删除不齐的点、补零、平滑或按 X 排序。仅当作者已经确定要使用的连续区间时才给 `"rows":[2,769]`：按 CSV 记录从 1 开始计数，两端含在内，默认表头是第 1 条；`header_row` 可另指定。被选区间内各记录的字段数必须与表头一致；未选列可以有明确的空单元格，但缺少分隔符导致字段错位时不猜测。原始文件完整摘要、绑定字段、数据记录区间和行数记录于 `analysis.json`；这是**输入矩阵**的行映射，不保证拟合、统计或变换产生的派生行与原来一一对应。未指定列时，既有数值整表读取仍要求全表数值完整。XLSX 仍使用原有工作表及一基列号映射，不将两种选择器混用。

**WT-EXAFS 的输入区间不是输出裁图。** 在同一个 `wt_exafs` job 内，例如 `"k_range":[3,11],"k_unit":"Å^-1","delta_k":0.05`：在已给的均匀 k 网格中取落在闭区间内的原采样点，之后才补权重、做小波变换。没有恰好落在端点的点就报告实际首末 k（不插值、不外推）；至少 16 点。 `delta_k` 是对源采样步长的核对，不是重采样指令。不设选区时仍使用全谱；`output_columns` 只裁选中输入变换后的前几列矩阵，不替代 k_range。默认 k 单位为 Å⁻¹、R 为 Å；不接受把 nm⁻¹ 数值直接贴上 Å⁻¹ 标签。请自行明确转换原坐标及已有 k 权重的幅值。k 和 χ 须为不同来源列；像 `chik2` 这样已表明加权的列应声明 `input_weight:2`，不会再默默乘一次。返回的是未作相位校正的 WT 幅值，不是实空间键长或元素指认。统一入口仍支持“按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin”；来源绑定的简报与实际数值核验分开。

也可明确说“只执行这份 WT-EXAFS 小波分析配置，保留派生矩阵和报告，不启动 Origin”。只接受匹配的 WT 任务，不会顺带计算其他分析。这里的 `delta_k` 只断言原始采样步长；它不是 Athena 的 `dk` 窗边宽度。不会自动使用导出文件中的窗函数列。

**WT 历史矩阵比较及共同色标。** 相同的显示轴与矩阵行列数并不代表用了相同的输入 k 区间；`output_columns` 只是截取输出。若有参考矩阵独立记录的变换条件，可在原 `reference_matrix` 内加 `conditions`，例如：

```json
{"used_k_range":[2,6],"delta_k":0.25,"input_samples":17,"input_weight":0,
 "resampled":false,"phase_corrected":false,"window":"none","normalization":"none"}
```

区间是实际纳入变换的首末 k（Å⁻¹），不是轴标签或请求的边界。这里的 `window` 指选区内额外加的窗，`normalization` 指矩阵幅值的额外归一化；皆不是指波形核本身的归一化，也不能倒推出实验信号如何预处理。当前计算的这组值在各 job 的 `results.transform_conditions` 下，描述原始派生矩阵，不代表 `.relative.csv`。历史未记录的项可不填，不要把本次 job 条件抄作独立参考证据。旧版仅有显示轴、核参数和目标权重的声明仍计算逐格 max error/RMSE，不补造条件。对可对齐的矩阵，`comparison.condition_check` 单列 matched（限已声明条件）、conflict（列出冲突字段）或 unverified（缺少/未核实）；误差为零也不能证明算法条件或实验过程一致。不匹配的显示网格、核类型/参数和目标权重仍按原规则拒绝，不重采样凑数。

在 `scale_groups` 中，不同纳入区间、采样或输入权重等执行条件的 WT 面板不得直接共享未归一化幅值色标；相同实测选区不要求请求文字的上下限完全相同。显式选独立色标、或在原有同方法约束内选择 `normalization:"panel_max"`，仍保留原矩阵和每张图的除数，可以比较相对图样；不把归一化图的颜色解释成相等绝对幅值。各面板 `results.scale.condition_check` 和统一入口简报保留这项区别。

### EIS 等效电路拟合与 DRT 的源单位

同一原始频谱交给 `eis_fit` 或 `drt` 时，频率、实部、虚部三个量分别转换为 Hz、Ω、Ω。新配置可显式声明 `frequency_unit` 与 `impedance_unit`，或用 `real_unit`、`imag_unit` 分别声明两路阻抗；应写在对应 job 内。已绑定的原始表头也可给终止单位，例如 `Frequency (kHz)`、`Re(Z) [mΩ]`；CSV 别名不是单位证据。支持 mHz/Hz/kHz/MHz 和 µΩ/mΩ/Ω/kΩ/MΩ（区分毫与兆）；单位冲突、角频率 rad/s、面积归一化阻抗等拒绝，不按数值量级猜。位置绑定 XLSX 需在 `rows` 前给实际 `header_row` 核读表头，或显式声明单位。没有单位注释的旧式**命名**输入仅沿用文档约定的 SI，报告明确标为约定、而非已核实的仪器单位。

`analysis.json` 的 `results.source_units` 保留原字段、可读的原表头、换算因子及依据；源文件不改。初始电路参数、幅值阈值与拟合结果始终按原 SI 定义，Nyquist 表与残差表已经分别是 Ω 和 Hz/Ω，不能再由轴标题暗中换算。DRT 时间轴始终为秒。

在分析任务导出 Origin 建图请求时，所有**实际生成**的面板 ID 与派生 CSV 文件名必须在整个包中不区分大小写地唯一。例如任务 `Scan` 若生成 `Scan_map.csv`，另一任务不能再生成 `Scan_Map.csv`；两者可能分别是热图矩阵和误差棒表，不能靠系统挑选其中之一。冲突会列出两份原始任务 ID 及实际文件名，整个新包不发布。请自行选择有科学含义的不同任务 ID，不会自动改名或重排来源。未运行/未生成的面板不预留后缀；合法名称按原样保留。

**已有 OPJU 的 SPI 联动放大图：只改取样横轴，不等于升级拖动事件。** 例：“把已保存的 Origin 工程的取样圈范围改为 8978 至 8987 eV，保持放大窗联动，保留原始数据和图例。”提供唯一可信的原工程和新的 `.opju` 目标；keV 也可明确指定。一处递增区间写进冻结计划，同时改色、范围不确定、附件角色不明等情况不部分执行。不授权宿主时不会产生改好的 OPJU。

实际写入限一个已识别的双层 SPI 放大图（完整已知事件、标准联动图例、每层相同的 1–8 条普通线、线性无断轴的 X）。私有 Origin 先查每条曲线真实 X/Y 工作表范围和 X 列单位；不能把图名、轴标题、坐标量级或“E”字样当作 eV。需要全部相关绑定有一致的 eV/keV 证据、区间落在现有主轴与每条曲线的实测域内、至少两个不同采样位置。只通过原 SampleRing 事件设置 X；不缩放主图，不动取样 Y 或放大窗。源项目先冻结/复制，在新副本中核对、另存、重新打开，再比较取样圈与细节轴、窗口、图例、两个事件、图层关系和数据/公式指纹。未通过不交付候选。项目、宿主探针和真实驱动是否匹配仍须运行私有 Windows Origin 验收，程序事件读回不等于鼠标操作测试。参考 OriginLab [绘图对象实际数据范围](https://docs.originlab.com/originc/ref/dataplot-getdatarange/) 与 [源列单位](https://docs.originlab.com/originc/ref/column-getunits/)。

### 原始 VAMAS XPS
附一份 `.vms`，可先用统一入口说“列出 VAMAS XPS 谱块和通道”，不传输出。说“将 VAMAS 第2个谱块的第1个通道绘制为原生可编辑 PPT”并指定新的输出目录，可得到原生 XY 图、所选数据表及源行映射。仅支持无字段继承的 NORM/REGULAR XPS，保留原能量角色、单位和通道，动能不是结合能，`d` 不等于 cps。

### Athena 项目：先清点，再按组 ID 取出实际保存的数组

同样的显示名称不代表同一次测量。对一份 .prj 运行统一入口：**列出这份 Athena PRJ 的谱组和通道**（只读、无输出路径）；再如 **从 Athena PRJ 导出组 abcde 的 x 和 i0 为 CSV**，以清单中的实际组 ID 替代例子，并指定新的输出目录。返回的 selected.csv 与 source.json 保留项目字节哈希、组、通道、点序、数组定位和已保存的处理参数。仅导出指定的 y、i0、signal 或 stddev，不暗选同名组，也不按 X 排序。另需作图时，先明确物理轴、单位和文字，再将这份 CSV 交给[现有原生 XY 入口](tabular-native-slide.md)；不需安装 Larch 或启动宿主。

支持单个有界 gzip 成员或明文的 [Demeter JSON 与旧式记录](https://bruceravel.github.io/demeter/documents/Athena/output/project.html)。旧式只读可辨识的字面数据记录，不执行 Perl，不恢复拟合工具或脚本。未识别的记录请从 Athena 另存 JSON，或按明确组、能量/波数和所需处理状态导出列文件。上游 [Demeter 储存定义](https://github.com/bruceravel/demeter/blob/master/lib/Demeter/Data/Athena.pm) 与 [Larch 读取实现](https://github.com/xraypy/xraylarch/blob/master/larch/io/athena_project.py) 可供核对；Larch 常规读取会整理横轴，不宜作为源点顺序的凭证。参数 fft_kw 不是当前数组已乘的 k 权重；is_kev 描述导入列，不直接证明已存 x 的单位；bkg_eshift 不是再次加到 x 的指示。不从 Y 重建 ln(I₀/I)、归一化、能量校准、背景扣除或拟合结果。需要这些分析，请另核源单位及处理状态，复用本指南对应的数值入口。

清单里的 points 是本组 x 的记录数；channel_lengths 按通道报告实际长度。可选通道和 x 不等长时仍列在清单中，只有选定的两列等长才导出，不截尾、填充或猜测配对。简报最多列16组；按同一句清点请求加 --execute 获得完整只读清单。旧式项目的顶层 source 元数据若只是带盘符的双引号路径，读取器舍弃其内容，不打开文件，也不把路径加入回执；其他转义/插值不因此获准。
