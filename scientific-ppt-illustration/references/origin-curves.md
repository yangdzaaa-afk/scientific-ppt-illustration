# 专业数据图与原生样式

在同一个 `scripts/origin_figures.py` 入口按任务使用。助手根据实际表头、单位、实验记录和用户要求生成请求，避免把配置工作交给用户。没有依据时不自动选列、选择模型或猜测参比。只绘图时不做拟合、求平均、平滑、变号、取对数、插值、归一化或扣基线。

## 最短路径

- 只需一张原生图，执行 `python scripts/origin_figures.py build input.csv result.opju`。默认首行列名、第一列 X。多 Y 需明确公共轴名，可使用单 panel 请求代替 CSV。直接输出新 OPJU，内部重开核实数值。无需启动 PowerPoint，不生成组图目录。原生图框使用目标宽高比，出版物理尺寸以成图为准。
- 要放进 PPT 或混合排版，继续使用 `build request.json 输出目录`。按原流程嵌入可编辑 Origin OLE。只有需要核查内嵌数据时才执行 recover。使用剪贴板前先提示，避免并行复制。
- 多条 CV/LSV 实测曲线要在 Origin 里一起换色：对一个 figures panel 请求“用 Origin 绘制 CV 曲线，建成一个原生曲线组，输出 OPJU”。若只给原始表，请明确“第一列为 X，其余列为 Y”。预检列出实际图例和工作表成员，保留原始行序与参比；创建原生组和重开验证须到 Windows Origin。误差列、单曲线和成员不清时不会伪装成组。
- 数据源是已有 OPJU 时，先选目标图页。仅需改图时保留其原生绑定和模板，不走重新导入数据流程。

## 复杂表格

以下为单个 panel。频率原值与负相位均来自表格。名称和索引仅示范，不能当作未知数据的约定。

```json
{
  "id": "phase", "source": "measurements.xlsx", "header_row": 2,
  "technique": "Bode phase", "x_unit": "frequencyValues",
  "y_unit": "degrees", "phase": "negative_phase",
  "curves": [
    {"sheet": "A", "x": "Hz", "y": "Negative phase", "yerr": "SD", "name": "A"},
    {"sheet": "B", "x": 0, "y": 2, "name": "B"}
  ]
}
```

- 一幅图使用一个工作簿或文本文件。每条曲线可独立选择工作表、X、Y、对称 Y 误差列、显示名称和表头行。行号从 1 开始，整数列号和表索引从 0 开始。优先使用完整名称，重复表头请指定整数列号。CSV、TSV 或 TXT 可指定 encoding 和 delimiter，默认 UTF-8，仪器前导行用 header_row 跳过。Excel 读取缓存值，核对公式是否已重算并保存。
- 每条曲线独立写入原生 X、Y 和可选 Y Error 数据列。保持原点序、不同采样网格和实际长度。去除该组所选列全空的尾行，内部空白默认报错。仅明确允许断线时用 `missing: "gap"`，要求 X 存在且该行 Y 和误差同时留空。没有指定图型时对有断点的普通曲线优先点线图。数值型字符串 NaN、无穷、负误差、缺失 X 和不完整误差会被拒绝。误差列必须是已有的非负幅值，不能将重复测量列直接标为误差。
- 索引 column_map 记录来源列、行数、缺失数和 Origin 目标列。恢复到矩形 CSV 时 NaN 代表断点或短列补位，依据 rows 和原表区分。系列颜色按每条曲线分配，误差棒跟随所属系列。源数据有多个分组时逐一核对系列身份。

## 图型和坐标

| technique | 输入及默认显示 |
| --- | --- |
| Bode magnitude | x_unit 选 frequencyValues 表示 Hz 原值，原生对数横轴。log10Values 表示已取对数，使用线性横轴。y_unit 选 ohm 或 areaNormalized。模值需对数显示时显式给 y_scale 为 log10 |
| Bode phase | 频率同上。默认负角度标签要求 phase 为 negative_phase，y_unit 为 degrees。原始有符号相位显式提供 axes。两幅 Bode 图分别构造 panel 并核对频率范围 |
| Tafel | 仅接收已经换算的数据，x_unit 为 log10CurrentDensity，纵轴须已是过电位（不是相对于参比的电极电位）。默认 V；可指定 mV；绘图副本同步换算数值和绝对误差，原数据不变。横坐标保留原对数与电流密度基准，不自动选区回归 |
| XANES | 默认光子能量和强度，已归一化的谱用实际纵轴名。能量刻度过密时限制主刻度数 |
| EXAFS R、EXAFS k | 仅展示给定的 R 空间或 k 空间数据，y_unit 选 k2 或 k3。核对权重、单位和傅里叶变换分量，其他情况显式给 axes |
| Raman、FTIR | 原始多谱线叠绘。FTIR 的 y_unit 选 intensity 或 absorbance。reverse_x 控制显示顺序 |

对数轴要求数据及误差下界为正。显式 x_scale、y_scale 取 linear 或 log10。tick_direction 取 in、out、both 或 none，minor_ticks 控制次刻度。max_ticks 控制线性坐标候选主刻度间隔，验收时检查实际显示。

**已备好 Bode 幅值表并只要一个 OPJU**：可说“用 Origin 绘制 Bode 幅值图，输出原生 OPJU”，只附单面板 figures JSON。沿用 `technique: Bode magnitude`、`x_unit: frequencyValues`、`y_unit: ohm`；在 `curves` 中按名选择同目录 CSV/TSV 的实际 Hz 与总阻抗模值 Ω 列，并给出相符的两个轴标题，例如 `Frequency (Hz)`、`|Z| (Ω)`。预检显示列、点数、源哈希和真正轴型；有 Windows Origin 授权后才写新 OPJU。此短路径不从有符号的虚部算模、不将对数列再次取对数，也不兼做相位、拟合、PPT 或 OLE。

## 图例与样式

新建专业图和独立 XY 曲线默认用原生图例，在重排图框后重新定位。临时隐藏图例，按实际渲染的曲线、符号、误差棒和图例尺寸搜索低遮挡区域。仅用于普通浅底图，索引 legend_check 为 review 或 oversize 时需检查，clear 仅代表候选框内未测到深色墨迹。单系列占位名 Y 默认隐藏。legend 可设 preserve、auto 或 hide。现有模板默认保留图例。文字裁切、浅色曲线、复杂底纹仍需核对。

使用 `python scripts/origin_figures.py extract-style reference.opju style.json --graph Graph1 --layer 0` 读取可信工程副本。多图时选定目标页，图层编号从 0 开始。请求顶层 `"style_source": "style.json"` 只复用 profile 内的图框比例、可识别的共同字体、字号、线宽和轴宽。显式 profile、journal 和 request 优先。异构样式、未识别字体编号、边距、坐标范围、图例位置、符号大小等单列于 observed。仅按要求使用 --include-colors 记录颜色，绝不自动套入其他稿件。

可运行 [独立采样网格与误差棒示例](../examples/origin_curves_demo.py) 生成合成工作簿和请求。表列匹配及原生刻度部分沿用[上游 MIT 许可算法](origin-algorithms-license.md)，这些函数在本地执行。

## 组图中的轴范围、符号与图例

用[合成多系列示例](../examples/origin_publication_series.py)生成可重跑请求。每组 151 个数值点，点线图仅每 10 点显示一个符号。采样顺序和连线使用全列值。

```powershell
python examples/origin_publication_series.py work/series
python scripts/origin_figures.py build work/series/request.json work/series/series.opju
```

- 新建普通 XY 图时，顶层 `series_styles` 与 `series_colors` 共用 panel 的 `series` 名称。调换工作表顺序仍按名称选色、符号和线型。单幅覆盖用 panel 的 `curve_styles` 数组，每条 Y 一个对象，空对象继承，误差列不另占位置。支持 `marker`（square、circle、triangle、triangle_down）、`fill`（solid、open、hollow）、`line_style`（Origin 1 至 5）和 `marker_every`（仅无误差棒的 line_symbol，正整数）。原生显示间隔只在要求疏排符号时启用，不擅自省略散点或误差棒。
- 在 panel 写 `"axis_options":{"x":{"range":[-0.85,0.15],"step":0.2,"minor_count":1}}`。x、y 分别控制显示范围、线性主刻度步长和每段次刻度数。对数轴只给正值范围。倒序显示用 `reverse_x`，范围仍由小到大。手动缩小显示范围会隐藏区间外的点，原始工作表保留。
- 在已有的 `publication_pt` 下可指定 `legend_pt` 和 `symbol_pt`，按最终图框换算图例字号及标记直径。直接写在 panel 上的同名属性设置 Origin 源字号并优先。单 OPJU 要先定 `request.frame_height`（轴框高，mm），导出整页时另计页边距。
- 普通多 Y 曲线自动避让图例。可在 `legend_policy` 加 `columns`（auto 或列数）和 `order`（series、reverse，或全部唯一系列名的列表）。按行排列，保留 Origin 原生样线与列名绑定。设置列数、顺序只适用于标准原生 XY 图例；模板和自定义文字保持原样。检查实际渲染，浅色线、背景色变化和过长图例仍可能需要指定预留区域或在版面另行安排共享图例。

### 同轴多条线：在 Origin 里整组换色

明确要求原生分组时，同层、同图型的新建普通多 Y 折线（例如三种样品的 XANES 叠图）会建立一个 **Origin 原生曲线组**。系列绑定的 RGB 按数据顺序写入组的颜色递增表，而不是逐条写死颜色。双击可编辑的 Origin 对象，在 Plot Details 的 **Group** 页改列表即可统一调整；不会重采样、换列或改排序。独立 OPJU 会在重开时验证组首、组员、递增及整组颜色；PPT 建图在复制前再检查，运行 recover 时对提取出的内嵌 OPJU 再核对。读取嵌入项目不等同于已验证本机 PowerPoint 的双击和写回。

助手可在 panel 设置 `"group_curves":"require"` 强制以上条件（不满足则报错），或 `"off"` 保留独立曲线。未指定时默认 `"off"`，沿用原有普通绘图。主动选 `"auto"` 时也不把不同轴、不同图型、误差棒、模板、逐条指定线型或含独立绘图装饰的对象硬凑一组；不会重排既有 OPJU 或更改可拖动放大圈逻辑。来源：[OriginLab 原生组控制](https://docs.originlab.com/python/examples/graphing/)及[组的递增样式与配色](https://docs.originlab.com/originc/examples/accessing-group-plots-format/)。

自然语言入口：给出一个共享 X 的表，直接说“用 Origin 在同一图框绘制原生分组折线，第一列为 X，其余列为 Y，纵轴为‘归一化吸收’，组内批量换色”。助手将列角色、原横轴表头和指定纵轴写入执行计划，使用 `group_curves=require`，纵轴名不明确或输入只有一条曲线时会说明缺项。传入新 `.opju` 路径得到独立可编辑图，传新目录走已有 PPT 嵌入图构建流程。此宿主选项须用 Windows Origin 验收；未明确要求分组时不改变既有输出。

多工作表 XLSX 可在同一请求中写明 `只用工作表“条件Ⅰ”`，再指定第一列 X、其余列 Y；按工作簿**原表名**精确绑定，不从活动表、近似名称或图例猜测。仍使用选中表第一行作表头、其余行作数值，不自动选择部分列、合并其他工作表或转换电位单位。该绑定同样用于新 OPJU 和明确请求的可编辑 Origin→PPT 交接；后者区分源 Excel 工作表与嵌入工程的 `[PanelData]1`。


共同纵轴名按引号内的显示文字保留。例如 `¹³CO₂ / ¹²CO₂` 与 `13CO2 / 12CO2` 是不同的标题。前者在 Origin 使用原生上下标标记，后者不推测同位素；全角命令标点不应改写引号内的科学符号。坐标值和系列顺序仍来自原表。

原样分组不会把工作表里的分数乘以 100。比如 Excel 以 `0.00%` 把存储值 0.125 显示为 12.50%，但纵轴写“产率 (%)”，入口会指出单元格并停在建图前。若同组所有原值确实是分数，可写“产率 (fraction)”保留原值；若要百分数轴，请在数据副本中提供数值 12.5 等百分数点，而不是只改格式。原值 0.125 配普通数字格式或字面量百分号也可能就是 0.125 个百分点；不按数值大小猜测。此检查用于共享 X 的原始 XLSX 原生分组，并不验证 Windows 的鼠标编辑。


明确要**新建可编辑的 Origin 嵌入 PPT**时，可在上述指令后写“并作为可编辑 Origin 对象嵌入新建 PPT，保留原始数据和图例”。给一个带真实列名的表；无表头仪器导出请根据采集记录在**副本**新增表头，保留第一条测量和全部系列，不把首行能量或信号当图例。横轴单位应写在第一列列名中，纵轴名要有依据。有明确 X 表头时，温度等数值系列名可原样保留。只读简报列出行数、表头、原始系列顺序与指纹。真正执行须在已注册的 Windows OriginPro + PowerPoint 上，明确 `--allow-host` 并指定**新目录**，该路径将含 `figures.pptx`、`index.json` 和源项目，而不是往已有 PPT 插页或把图贴成图片。桌面执行要使用剪贴板。

此明确嵌入模式在公布新目录前，从实际保存的 PPTX 提取原生 OLE 内容并以私有 Origin 会话重开，检查原始 `PanelData` 表的列名、每个数值、组序和原生颜色递增表，以及可见图例的系列链接。如果只有独立线条、缺工作表/组或图例断开，就不公布。结果索引的 `embedded_group_check` 是这个重开检查；**不是** PowerPoint 双击、修改并回写的实机证明。已有 PPT 的编辑另用已绑定的面板修订入口；独立 OPJU 的整组换色见[工程修订](origin-changes.md)。未明确嵌入的原有 OPJU 构建、普通多线、放大圈和外部工程恢复路径不变。

仅对这条明确的原生分组 PPT 请求，复制页时在私有 Origin 会话里临时启用完整工作表（[OriginLab FAQ‑843，@SOW](https://docs.originlab.com/quick-help/how-to-save-column-label-with-graph/)），再恢复原值；不更改用户偏好。手动验收时请在装有注册 Origin 的 Windows PowerPoint 中双击图，或选择“Origin Graph 对象 → 打开/编辑”，在 Origin 中修改组调色板、更新文档并重新打开 PPT。Office 原位编辑可隐藏工作表窗口，不能替代完整 Origin 打开（[OriginLab OLE 编辑说明](https://docs.originlab.com/origin-help/paste-embed-ole/)）。

## XPS 实测与来源包络

已核对谱区、能量基准和来源列定义时，可通过 scientific_ppt.py 的 --request 使用以下表述，--source 指向单张三列表，--output 指向新 .opju。执行需 --execute --allow-host 和独立的 Windows OriginPro。

> 核查 XPS C 1s，第一列为结合能（eV），MS 为实测计数，SC 为来源拟合包络，来源基准 285.0 eV，报告实测最高点，用 Origin 原生分组叠绘，不重新分峰。

用实际谱区、列名和来源基准替换示例值。第一列表头须明确标出 Binding Energy、BE 或结合能及 eV，严格单调。第二、三列依次为实测计数与同单位的来源包络。只反向显示横轴，不调整数值。完整报告列出所有并列最高点，标记端点命中。不能用峰顶替代分峰中心。未核实的原始动能、校准或分量问题须单独处理。


**分析结果交回 Origin 时也要保留分组意图。** 在分析 jobs JSON 的相应 job 上写 `"group_curves":"require"`，只指定该任务的主图；`"residual_group_curves":"require"` 只指定实际生成的 `_residual` 图层请求。后缀名来自该任务实际输出，不能把指令放在整个配置上或指定不存在的面板。例：原位谱主图可把同一层的多条普通谱线留作一个 Origin 原生组，热图、面积和峰位面板保持原样；EIS 也可仅请求将实部/虚部残差成组，不把 Nyquist 的点和拟合线绑起来。显式有序颜色沿用主图 `colors` 或对应的 `residual_colors`，不重排曲线。

`require` 对不满足条件的图（单条线、误差棒、矩阵、独立装饰或尚未绑定的逐线样式等）整包停下，不假装已分组；`auto` 可回退为独立图线，`off` 或不指定不自动组合。`handoff.json` 的对应 job 记录请求的面板和状态；`request.json` 交由现有原生绘图/重开检查流程消费。仅做云端数值分析时，不会启动 Origin，也不表示 OPJU 中已生成或验证了 GroupPlot。

独立原位光谱文件也可在同一个 `operando` job 写 `"group_curves":"require"`：按 `sources`、`series`、`conditions` 的原有配对，为普通实测线请求一个原生组。各谱使用自己的 X/Y 工作表列，不为成组改采样、补点或合并横轴。该声明只及主图，面积图的 `yerr`、峰位及其他面板仍按原配置；没有请求则保持独立曲线。便携执行的 `requested_not_created` 不是 Origin 已经建组的实机证据。

### 对比同一结合能轴上的实测 XPS 峰位（便携分析）

单谱“实测＋来源包络”仍走上面的原生叠绘路线，不自动校准。两条及以上实测谱可复用 `peak_track`：提供一份 jobs JSON 和源表，告诉统一入口“请只执行这份 XPS 实测峰位对比配置，输出报告和派生表，不启动 Origin”。要严格保持来源数值也可加“不平移结合能”；这会拒绝配置中的任何非零偏移。

~~~json
{"jobs":[{"id":"Compare","mode":"peak_track","technique":"XPS","source":"run.csv",
  "x":"Binding energy (eV)","series":["Before","After"],"conditions":[0,1],
  "axes":["Sample index","Reported binding energy (eV)"],"window":[284,288],
  "xps_energy":{"source_reference_eV":284.8,"compare_to":"Before",
    "include_spectra":true,"intensity_axis":"Intensity (counts)"}}]}
~~~

默认按输入的实测结合能比较；`source_reference_eV` 只是来源声明，不会把峰吸到该数值。若研究者明确提供加性修正，在该 job 的 `xps_energy` 内加入例如 `"offsets_eV":{"Before":0,"After":-0.4},"window_basis":"source"`。所有谱同一偏移可改用 `offset_eV`，不可混用。公式为 **报告坐标 = 源坐标 + 有符号偏移**。source 按原始窗口筛选；reported 按各谱平移后的窗口筛选，二者可能选中不同峰。按选中谱全名绑定各偏移；不通过 C 1s、包络、最大点或默认基准猜测荷电修正。不明能量原列需明确其实际物理量；generic Energy(eV) 仅可在查证后声明 `"source_quantity":"binding_energy_eV"`，不能覆盖动能或 keV 冲突。XLSX 位置映射另给实际 header_row。

源行、原始值、报告值、相对指定比较谱的有符号差值都在 analysis.json。并列最高、窗口边缘最高、覆盖不全不替选。主图横轴是条件（不反转），不是能量；可选光谱图的 `reverse_display` 只控制显示，原行顺序和强度不变。各偏移若不同，每条谱绑定自己的报告 X，不能共用错误的 X 列；需要时可用已有的 `spectra_group_curves:"require"` 传递原生组请求。取到的是采样最高点，不是拟合中心、化学态鉴定或桌面校准认证。

**单谱“实测＋来源包络”的强度单位。** 实测列和随附拟合包络可以同为 counts，也可以同为 counts/s（CPS）。后一种明确写“实测计数率”；带空格的原列名用引号，例：“核查 XPS Ni 2p，第一列为结合能（eV），“Measured (cps)” 为实测计数率，“Fit (counts/s)” 为来源拟合包络，来源基准 852.6 eV，报告实测最高点，用 Origin 原生分组叠绘，不重新分峰。”实际配置应使用该来源真实的谱区、列名和基准。单位不匹配或归一化尺度不明时不调用原生建图，不猜驻留时间、扫描累计次数或增益，也不另算包络。若仪器已导出匹配的计数与计数率通道，选择与包络同单位的实测通道。未标单位的旧 MS/SC 组合按请求声明的共同单位记录，而非称已独立验证单位。

**独立 `mode:"peaks"` 拟合。** 模型中心、宽度、窗口和面积在选定源列原有的数值坐标中计算；显示可反转，未做 KE→BE、eV→keV 或参考位移。动能原列不能仅把轴标题改为结合能；仪器如同时给出 `K.E.` 与 `B.E.`，选择实际需要的列。相同物理量、相同能量单位的合法动能/结合能拟合保留既有模型、组分、诊断和残差。旧的未写轴物理量的 `energy`/`eV` 列同显式坐标标题使用时，报告会注明依据来自任务声明，不能把这个声明当作独立来源校准。位置式 XLSX 绑定另给真实 header_row。结果的 `xps_fit_axis` 记录实际原列表头、物理量、单位证据和显示方向。

**XPS 已校正源列和误差列。** 对有明确来源的校正后结合能，可在上述命令追加“保留已校正的结合能，不重复校正”。例如原表头 `Charge-corrected binding energy (eV)`，或在 `xps_energy` 明确声明 `"source_state":"already_corrected"`；它与任何非零二次偏移冲突。普通 `Reported binding energy (eV)` 并不证明已经校正。显式标记 `Raw binding energy (eV)` 的列仍可使用已授权的有符号偏移。可用明确后缀 `; ref C 1s = 284.8 eV`（此处数值只是示例）记录来源引用；不按它移动坐标。若声明了 `source_reference_label` 或 `source_reference_eV`，不得与所选原表头冲突，不用相同的数字替代不同参比。若每个样品列写有同样格式的参比后缀，也逐一核对标记和数值；不同参比不会因峰接近而合并比较。复用实验表格模板时，可加 `xps_energy.expected_series_headers`（完整的“系列别名→实测原表头”映射），防止列顺序改变后样品对调。强度选择不能指向 SD、标准误、不确定度或另一能量列；报告保留原列名及位置映射 XLSX 上峰值的能量/强度单元格。以上是来源声明，不是参比校准的实验验证。

### Excel 数字条件名与原始组色序

工况可能存在于**列表头的显示格式**里：数值 0.25 配 `0%" RH"` 是 “25% RH”，不是名为 “0.25” 的样品。新建共享 X 原生折线组时，简单、可无损表示的固定小数、百分号、前导零和引号内单位会保留为系列名；原始测量数值和工作簿不变。格式会舍入、条件/继承格式未核实、不可解析或不同列显示同名时，先在副本写明经核对的文字条件，不用裸数或列序猜标签。常规无格式数值表头仍沿用原有规则。此方式不等于复刻完整 Excel 显示引擎或重算公式。

源表拼写不同也未必能区分图例：例如 `Stage₁` 和 `Stage_{1}` 会写成同一个 Origin 工作表长名称。显式共享 X 原生组在绑定阶段报告两列并停止，不靠颜色或数值替作者改名；`Stage1` 与 `Stage₁` 仍是不同系列。此检查比较实际写入的文本编码，不替代字体/版式验收。

例如「用 Origin 在同一图层绘制原生分组折线，只用工作表“吸湿”，第一列为 X，其余列为 Y，纵轴为“Mass (mg)”，组内批量换色，按源列顺序使用 #296386、#B3492F。」色数须与这张表实际 Y 列数相等，不循环；另一张表列序相反就要相应交换。含多种工况的原始工作簿不改写：逐张确认实际表名、列角色、横纵轴和色序，可分别建立独立新工程。预检只绑定源表、数据摘要和色序；真正的工作表、原生组色表及重新打开后仍可编辑要在获准的私有 Windows OriginPro 中核实。

例如“用 Origin 把两条曲线放在同一坐标轴上，做成一个可编辑的组，第一列为 X，其余列为 Y，纵轴为‘Signal (mV)’，建好后可以整组换色”。明确条数必须等于实际 Y 列数；不会从三列里猜两列。这里的“可以”只是要求保留后续整组换色能力，不表示现已执行第二次改色。

**XANES 吸收边的定义与放大范围。** 最强平滑一阶导数是可复算的特征，不自动代表主吸收阶跃、化学价态或同步标定。早期尖峰显著回落、同一近边范围另有被两个连续采样区验证的宽上升时，报告保留 `derivative_feature_eV`、原导数窄窗及后续候选，主边未定；单谱/多谱边位放大兼顾前后两段。两谱对应特征尚不明确时，只报导数特征位移，不把它叫主边移/白线移。局域变化跨过显著且两侧采样密的未测间隙，或所选后区的实际中位数未呈现可信正净步高时，不插值定位或编造正步高；只读报告仍可给观测区间/统计和原始数据边界。全域多谱比较可要求明确连续的分析区。不同 E₀ 定义见 [Athena: Setting E0](https://bruceravel.github.io/demeter/aug/params/e0.html)。该审阅守卫不等于元素专用主边/白线鉴定。

**Single-scan raw XDI (read-only XANES).** For a `# XDI/1.x` energy scan whose `Column.N` declarations specify unique channels and eV/keV, say “只核对这份 XDI 的 XANES 吸收边，使用透射 ln(i0/itrans)，给我分析报告。” Or specify “直接读取 mutrans 列” / “直接读取 mufluor 列” for an **already recorded** absorption column. Missing selection, inconsistent axes/units, irregular row lengths, and nonpositive transmission monitors are not repaired. Bytes, sign, units and channel order are preserved in the frozen source; the report binds its hash, original column indices, optional detector units and the selected transform. If neither monitor unit is recorded, only an explicitly requested mathematical ratio of the archived arrays is returned; the receipt flags both units as unreported. Even matching units do not establish a common detector gain or absolute absorption. No inferred fluorescence correction, post-edge normalization, multi-scan merge, or simultaneous reference alignment. This is a supported subset of the [XDI standard](https://github.com/XraySpectroscopy/XAS-Data-Interchange/blob/master/specification/spec.md), not a general XDI validator.
