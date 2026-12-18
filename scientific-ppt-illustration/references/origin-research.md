# Origin 后台会话、原生工程与科研分析

## 会话和源文件

使用 Windows 外部 Python。日常绘图仍走 [原有入口](origin-figures.md)。所有 Origin 调用在 `with origin_session() as op` 内完成。已有实例保持原样。禁止调用 attach、ApplicationSI、按标题猜测窗口、按名称或启动时间终止进程。独立自动化实例默认隐藏，在进程内读取 PID，与打开前的快照比对并持有 Windows 进程句柄。任务结束或发生异常时再核对 PID、隐藏状态及进程存活，通过同一自动化连接请求退出，等待该句柄最多 10 秒。无法确认、窗口已变为可见或退出超时时报告，禁止强杀。只使用可信工程及模板，在副本上操作，不改用户原件。启动失败、授权对话框或用户接管导致的未验证项单独报告。

所有子命令都来自 `scripts/origin_figures.py`。下文命令在 skill 根目录执行，使用全新输出路径。复杂分析与导出依赖见 [requirements-origin-research.txt](../requirements-origin-research.txt)。分峰才导入 SciPy，PDF 输出才导入 pypdf。一般绘图不用依次运行以下流程。

## 纯数据图的原生组版

```powershell
python scripts/origin_figures.py layout panels.json figure.opju
python scripts/origin_figures.py export figure.opju publication --layout --width-mm 178 --dpi 600 --formats pdf,tif,png,svg,emf,xlsx
```

```json
{"columns":2,"page_mm":[178,76],"gap_mm":2,"margin_mm":3,"label_pt":10,
 "panels":[{"source":"left.opju","label":"a"},{"source":"right.opju","label":"b"}]}
```

每个输入工程限一个原生 Graph 图页，按源图页比例在网格内居中。导入完整工程，Origin 自动处理同名图页。通过原生 InsertGraph 生成 FigurePage。保存重开后检查图页关联对象类型、链接目标、位置和尺寸。编号可选，限 1–3 个英文字母或数字。不要把整页居中当作轴框对齐。混合显微图、分子、机理或须严格轴框对齐的场景继续使用 PowerPoint OLE。对外分享前检查整个工程是否带有无关数据。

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

先按 inventory 核对零基图层、曲线索引及准确数据集名，误差棒是单独对象。只列要改的字段。x、y 支持标题和递增范围，legend 是页面原生逻辑单位的左上角位置。保存为新文件并重新读取指定属性，对比工作表列值、列公式和图页绘图对象名称序列。此核查不覆盖所有绑定表达式、脚本或联动效果。仅支持普通工作表工程，不处理矩阵或受链接图层。分组曲线、共享轴和非目标对象需另行核查，原件保留以便回退。修改独立 OPJU 不自动更新已嵌入的 PPT 对象。

## 仅按明确要求做分析

```powershell
python examples/origin_research_demo.py work/synthetic
python scripts/origin_figures.py analyze work/synthetic/jobs.json work/derived
python scripts/origin_figures.py build work/derived/request.json work/figures --purpose presentation
```

[合成示例](../examples/origin_research_demo.py) 给出 jobs 配置和各模式的数据组织。每个任务独立指定 id、mode、source。输入为带列名的有限数值表，工作表、表头和编码按需指定。报告 analysis.json 保留原始配置、源哈希、结果和诊断，另存派生表与可选建图请求。分析不启动 Origin。拟合、统计及变换前核对实验背景、单位和用户选择，不将合成样例用于真实结论。

| 模式 | 计算约定和限制 |
| --- | --- |
| peaks | 严格单调 X，支持升序和降序。显式指定 pseudo_voigt，基线为 zero、endpoints 两端连线或 column 已给列。各峰 name、area、center、fwhm、eta 均需给定。标量表示固定，三元数组为下限、初始值、上限。eta 是洛伦兹组分比例。对多个峰同时做有界最小二乘。绘图分量带基线，总拟合只计一次基线。残差为观测减拟合。面积为模型全域积分。检查剩余结构、触界、秩及物理约束，不自动确定峰数、归属或拟合可靠性 |
| free_energy | 数值步骤递增，显式 half_width 控制台阶宽度。每条路径取自输入列。斜线仅连接步骤，不能解读为势垒或过渡态 |
| dos、pdos、bands | 读取已计算的能量、态密度或连续路径坐标与能带列。只有明确指定 fermi 才扣除参考能。断开的 k 路径须分开处理。图型不执行电子结构计算 |
| parity | 已有实际值和预测值，输出一致性线、预测减实际的残差、MAE 和 RMSE。记录测试集来源，不据此推断泛化能力 |
| pca | 显式选择特征、是否按样本标准差缩放，中心化后用 SVD 求前两轴。记录均值、尺度、主轴系数和方差占比，拒绝秩不足的输入 |

## 出版输出

单图使用 export 加可选 --graph，原生组版用 --layout。明确目标宽度，勿将示例尺寸当成默认期刊要求。PNG、RGB LZW TIFF 支持 300 或 600 DPI。PDF、SVG 和 EMF 保留原生导出内容并设置页面或显示宽度。查看 report.json 的实际宽度与哈希，逐项复核字体、裁切、矢量路径和期刊规范。源图中的位图不能因此变成矢量。XLSX 按工作表导出全项目非空工作表，前三行分别记录来源、长名称和列公式文本，随后为数值。它可能包含未画的数据，投稿前需筛查，不能替代原始仪器文件。

## 本机验证范围

Windows、OriginPro 2027。两轮并存会话测试分别保留一个有未保存数值的隐藏实例。正常路径覆盖 inventory、edit、extract-style、layout、export、recover 及单图 build，异常路径用错误数据集和缺失轴名。测试期间保留实例的 PID 与数值不变，每项任务后未多出 Origin 进程。合成双峰、DFT 和机器学习共九张原生图经过 PowerPoint 嵌入并回读 2,784 个有效数值。四图 LayoutPage 保存重开核对链接和位置；测试 178 mm / 600 DPI 及单图 85 mm / 300 DPI 导出。仅为这些样例的验证结果。
