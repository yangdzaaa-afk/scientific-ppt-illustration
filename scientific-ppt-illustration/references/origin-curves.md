# 专业数据图与原生样式

在同一个 `scripts/origin_figures.py` 入口按任务使用。助手根据实际表头、单位、实验记录和用户要求生成请求，避免把配置工作交给用户。没有依据时不自动选列、选择模型或猜测参比。只绘图时不做拟合、求平均、平滑、变号、取对数、插值、归一化或扣基线。

## 最短路径

- 只需一张原生图，执行 `python scripts/origin_figures.py build input.csv result.opju`。默认首行列名、第一列 X。多 Y 需明确公共轴名，可使用单 panel 请求代替 CSV。直接输出新 OPJU，内部重开核实数值。无需启动 PowerPoint，不生成组图目录。原生图框使用目标宽高比，出版物理尺寸以成图为准。
- 要放进 PPT 或混合排版，继续使用 `build request.json 输出目录`。按原流程嵌入可编辑 Origin OLE。只有需要核查内嵌数据时才执行 recover。使用剪贴板前先提示，避免并行复制。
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
| Tafel | 仅接收已经换算的数据，x_unit 为 log10CurrentDensity，默认纵轴为过电位 mV。只画散点，不自动选区回归 |
| XANES | 默认光子能量和强度，已归一化的谱用实际纵轴名。能量刻度过密时限制主刻度数 |
| EXAFS R、EXAFS k | 仅展示给定的 R 空间或 k 空间数据，y_unit 选 k2 或 k3。核对权重、单位和傅里叶变换分量，其他情况显式给 axes |
| Raman、FTIR | 原始多谱线叠绘。FTIR 的 y_unit 选 intensity 或 absorbance。reverse_x 控制显示顺序 |

对数轴要求数据及误差下界为正。显式 x_scale、y_scale 取 linear 或 log10。tick_direction 取 in、out、both 或 none，minor_ticks 控制次刻度。max_ticks 控制线性坐标候选主刻度间隔，验收时检查实际显示。

## 图例与样式

新建专业图和独立 XY 曲线默认用原生图例，在重排图框后重新定位。临时隐藏图例，按实际渲染的曲线、符号、误差棒和图例尺寸搜索低遮挡区域。仅用于普通浅底图，索引 legend_check 为 review 或 oversize 时需检查，clear 仅代表候选框内未测到深色墨迹。单系列占位名 Y 默认隐藏。legend 可设 preserve、auto 或 hide。现有模板默认保留图例。文字裁切、浅色曲线、复杂底纹仍需核对。

使用 `python scripts/origin_figures.py extract-style reference.opju style.json --graph Graph1 --layer 0` 读取可信工程副本。多图时选定目标页，图层编号从 0 开始。请求顶层 `"style_source": "style.json"` 只复用 profile 内的图框比例、可识别的共同字体、字号、线宽和轴宽。显式 profile、journal 和 request 优先。异构样式、未识别字体编号、边距、坐标范围、图例位置、符号大小等单列于 observed。仅按要求使用 --include-colors 记录颜色，绝不自动套入其他稿件。

可运行 [独立采样网格与误差棒示例](../examples/origin_curves_demo.py) 生成合成工作簿和请求。表列匹配及原生刻度部分沿用[上游 MIT 许可算法](origin-algorithms-license.md)，这些函数在本地执行。
