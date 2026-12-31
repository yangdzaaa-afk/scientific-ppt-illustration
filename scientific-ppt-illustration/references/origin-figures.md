# Origin 原生图与论文组图

所有调用均遵循 [后台会话保护及原生工程操作](origin-research.md)。多工程组图、原生工程精调、专业分析和投稿导出按需采用对应子命令。

<a id="named-origin"></a>
## 按图名换图、复用布局和样式

命令从本 Skill 根目录运行。下例先核对已有对象；仅已授权私有 Origin、剪贴板与 PowerPoint 后追加 `--execute --allow-host --output revised.pptx`。

```powershell
python scripts/scientific_ppt.py --brief --request "从同一份 OPJU 里取 LSV 和 Nyquist，替换 Figure 3 的 b、c，其他不动，另存一份可编辑的 PPT。" --source original.pptx --source data.opju
```

- 分别绑定唯一图页短名或长名和选择窗格中的 `Figure 3b`、`Figure 3c`。若幻灯片名或独立标题为 `Figure 3`，也可用 `b`、`c`。不按前后顺序、近邻字母或幻灯片序号猜。未授权时只能核对 PPT 侧，工程图名待验。只处理独占且未裁剪变换的原生 OLE 整幅图，单图层常规 XY，宽高比须匹配；保留外部编号和框位，在临时副本匹配实际字号。重新提取内嵌工程，核对图名、原始 XY、误差列及字号；额外图页、未选数值列、无法匹配的文字角色或缩放则停。导出后逐框复核新图及其余对象。私有 PowerPoint 启动前仅预检剪贴板格式；发现不能无损备份的格式即停，只报格式编号。
- 原生组图用同一入口 `--request "按布局方案生成 Origin LayoutPage"`，附布局 JSON 和所列工程，授权后以新 OPJU 输出。由 Agent 根据已确认的板位准备方案，例如 `{"page_mm":[180,90],"panels":[{"source":"data.opju","graph":"LSV","panel_id":"b","label":"b"},{"source":"data.opju","graph":"Nyquist","panel_id":"c","label":"c"}]}`。手调后复用：`{"layout_from":"edited.opju","panels":[{"source":"data.opju","graph":"LSV","panel_id":"b"}]}`，另附已编辑工程及原配的 `edited.opju.layout.json`；只更新所指槽位，读回手调位置和编号。**布局链接只指向选中图，但 OPJU 可携带整个原始工程及旧版本，外发前审查。**
- `--request "帮我看看这个表的标准差配对对不对" --source data.xlsx --execute` 只读返回表名、行列、单位和误差类型。普通 XY 工作簿如 `Time (s) / A mean (V) / A SD (V)` 按样品身份和单位配对，不依赖相邻列。显式面板可用 `auto_yerr:true`，已明确的 `curves[].yerr` 优先；关闭用 `auto_yerr:false`。只认同单位非负对称幅值，CI 须先核实为半宽。多 Y 未给公共轴标题时再核实，百分比和上下界不猜。
- `--request "按这两份参考图提取一下 Origin 样式" --source a.json --source b.json --execute --output author.json` 使用已提取的 origin-style-1；也可传单图工程并在授权后加 `--allow-host`。颜色需 `extract-style --include-colors`。各字段取过半一致值，冲突留空。需要旧预设补缺时用 `python scripts/origin_author_style.py a.json b.json --preset prior.json --output author.json`。构建配置用 `"style_source":"author.json"`，只为新建非模板 XY 图补缺，不让旧图坐标范围覆盖新数据。原生联动图例用 `"legend":"auto"`，可配 `"legend_policy":{"columns":"auto","corner":"top-right"}`，按实际导出图检查曲线、符号和误差棒遮挡。
- 作者样式中的 `profile` 保留原始目标。按本项目已有的源字号 0.5 pt、线宽和轴粗 0.1 pt 刻度，`planned_point_storage` 预告写入值（如 1.75 → 1.8 pt），不是宿主读回。普通 XY 图的 `build` 单工程回执、组图 `index.json` 或批量工程记录中的 `point_storage` 分列目标、写入值与刻度；`line_pt.reopened_pt` 只列重开的实际折线，不用误差棒或纯散点作证。印刷目标另记 `print_target_pt`，不等于图内字号。
- 已登记系列换数继续用 [paper_series 的 origin_data](paper-series.md)。只改已确认的可写实测列；保护、公式、链接、分析派生或共享依赖不明时停止。复核回执里的 protection 和 visibility：before/after/newly_outside 分开列出坐标范围外的点和对称误差端点，行号从 1 起算。intentional_zoom 表示已验证的放大层，不自动改轴或删点。

**CHI LSV 文本导出**：可直接提供单个 UTF-8 TXT/CSV，须有 CHI 型号、Linear Sweep Voltammetry 和一个逗号或制表符分列的带单位表。按导出行序画 Potential–Current，标准表保留可选 Charge/C，不从扫描设置重建坐标、电荷或参比。原始 BIN、同名配对、抽点前的原始序列和未证明的实测/设定属性不在该入口范围；需要核源时用原厂 Convert to Text 并记录源/导出哈希。

## IDF/COR 文本测量 → 单幅原生 OPJU

对有明确 CV 方法、原始列头和单位的 CorrW ASCII `.cor`，可直接执行 `python scripts/scientific_ppt.py --brief --request "用 Origin 绘制 CV 曲线，输出原生 OPJU" --source scan.cor`。收件回执列出原始 SHA-256、各列角色/原单位、实际数据行段、主区点数及绑定的 X/Y 列号（从 0 开始）。确认后显式提供 `--execute --allow-host --output new.opju`；只有配有 Origin 的 Windows 才能交付工程。电压默认以 V 显示，源单位留在回执；不猜参比，也不把电流改成电流密度。

此入口仅识别具有 `version=1`、明确方法和完整计数 `primary_data` 段的文本 IDF，以及明确声明 CV 的 CorrW 文本；不按扩展名判定厂商或通用兼容性。IDF 主区没有表头时，先检查采集协议，再用已有 figures 入口附带以下映射。**示例角色和列序不是 IDF 的通用默认值**；sha256 必须替换为该份文件回执给出的值。设定值绝不默认为实测值，有两种电位时显式选择 X；例如“使用实测电位，不要用设定电位作为横坐标”只在所选列确认为实测时继续。相反的选列或角色不明时会先询问，不会暗换列。`curves` 也接受规范化后的确切列名。当前支持明确的 CV/LSV，以及时间和电流均经审核的计时安培 IT；预处理块不进入主区，负号、往返扫描及重复 X 都按原行保留。

```json
{"figures":[{"panels":[{"id":"scan","source":"scan.idf","technique":"CV",
  "instrument_columns":{"sha256":"<原始文件 SHA-256>","columns":[
    {"role":"applied_potential","unit":"V"},{"role":"current","unit":"A"},{"role":"measured_potential","unit":"V"}]},
  "curves":[{"x":2,"y":1}]}]}]}
```

用同一请求将 `--source` 指向上述 JSON（可再附同目录下被引用的原文件）。一份文件、一个主区和一个 XY 选择；不从电位差推断扫描速率、时间或循环号。该入口只画源表有符号电流，不把“累计和／绝对值／面积归一化”误当成原始电流。要求反转坐标轴显示时会单独提示该入口不写显示方向；这不是电流变号。不支持二进制/压缩包装、未知方法、EIS 和缺单位的 COR；这些情况在请求宿主权限前就会说明原因。需要 Bode/Nyquist 时请使用有显式频率单位及阻抗符号约定的已核验表，不从 `.cor` 的数字分布推断这些量。

## 不启动 Origin 的 XANES 吸收边报告

`python scripts/scientific_ppt.py --brief --execute --request "只分析这份 XANES 的吸收边，给我报告" --source spectrum.csv`。支持两列实测数据（CSV、TSV 或空白分隔文本）：能量轴应有 eV/keV，纵轴应是吸收信号，不是 I0/I1 原始计数。无表头数据需依据采集元数据明确补充“横轴单位为 eV，第二列为吸收信号”，不能从数值量级猜单位。标准输出的 JSON 记录源文件 SHA-256、行数、列身份、单位转换、导数吸收边和供复核的近边窗口；不写工程、不移任何取样圈，也不是化学价态指认。也可明确要求“只分析 XANES 白线宽度”。局部峰两侧无独立半高交点时，FWHM 留空；若局部半显著度宽度可测，只用它确定展示窗口，不用远处 EXAFS 尾部代替半高交点。要作图需单独授权，保留原始数值、数据集引用与系列身份。

## 既有谱图的源对象和放大范围

粘贴时 `workbook_copy` 在私有实例覆盖 `page.savewks` 和 `@SOW`，2026b 起同时开启 `@SOWA`、`@SOWO`，复制后恢复。按[Origin 系统变量说明](https://www.originlab.com/doc/LabTalk/ref/sys-var-list)保存关联源工作簿。交付前检查未绘制列、其他工作表及敏感内容，必要时在副本整理成仅包含授权数据及依赖的工作簿。复用既有 OLE 时保留原对象，不能凭开关推断补回缺失数据。

先以用户最后指定的目录和当前保存稿为准。Word 里的 PNG 只说明 Word 的嵌入方式。查 PPT 的原生形状、组合、图片和 OLE，再比对嵌入工程与独立 OPJU 的图例、坐标和实际预览。不能从独立工程只有一层推断另一份内嵌工程或整张 PPT 中没有可编辑对象。

```powershell
python scripts/scientific_ppt.py --brief --execute --request "下移谱图取样圈，放大窗不动" --source current.pptx
python scripts/edit_native.py inventory current.pptx --slide 2
python scripts/origin_figures.py inspect current.pptx --full
python scripts/origin_figures.py extract-panel current.pptx current.opju --key "2/ChartA" --contents-sha256 HASH
python scripts/origin_figures.py inventory current.opju --objects
python scripts/scientific_ppt.py --brief --execute --request "下移谱图取样圈，放大窗不动" --source current.opju --allow-host
```

对可信工程用 `inventory --objects` 回读 `worksheets`，核对工作簿、工作表、行列数及从 1 开始的公式列号。空列表表示未读到源工作表。清单只证明表结构，交付前还要按曲线绑定逐列核对原值和必要公式，禁止以存在任意一张表代替核对。

统一入口在此只输出清单。按实查结果选后续操作。页码从 1 开始，Origin 图层从 0 开始。用 `inspect --full` 返回的键和 `contents_sha256` 替换示例键与 HASH。提取不启动宿主，不代表内嵌工程含完整原始数据。普通形状名与层内对象名不能互换。项目清单的对象框是 Origin 原生位置，不能直接当成数据坐标。找不到曲线数据时回查匹配的源工程或表格，不从截图描线、拟合或补点。

- **主图取样圈**标明放大的数据。**放大窗**是显示细节的位置。**引线**连接两者。XANES 中的“近边”优先核对吸收边和上升段。用户说“圈低一点”时保留窗口、主图及缩放，不能推断要把窗口移到页面边缘。指代不清时结合截图或并排标示两个候选再确认。只教操作时先确认所在软件、实际图层和对象，不能凭截图猜 Layer 2 或锁定状态。
- **指定能量范围**时按原始 X 值和单位检查每条曲线，包括边界及上升段弯曲位置。已有独立放大层用 `origin_figures.py edit` 的目标层 `x.range` 和必要的 `y.range`，检查链接对主层的影响。缺少放大层时从原数据构建独立可编辑子图。新建单系列矩形放大图可用 `origin_analysis` 的 `inset` 和 `limits=[xmin,xmax,ymin,ymax]`。不能将单系列结果冒充多系列，也不能把旧图像素放大或移圈当作重新取样。核对主图小圈、引线和窗内各系列的一致性。
- **只移动已有 PPT 原生小圆**且放大内容仍正确时，使用下例。先从清单替换示例选择器、页码和偏移，传给 `edit_native.py patch` 的 `--operations` 和原稿 `--expected-sha256`。该操作只移动椭圆并更新已附着的连接线，保留独立放大窗，不重采样。检查未附着的引线、遮挡和真实覆盖区域。仅有合并图时回查源数据或更早的可编辑版本。

```json
[{"slide":2,"move_inset_marker":{"marker":{"name":"sample ring"},"window":{"name":"detail"},"delta_mm":[0,2]}}]
```

XRD 晶面标注先确认参考谱、图层和各峰实际横坐标，再添加指定峰的原生标签，并复查竖线、卡号和相邻层。去曲线下方渐变时区分系列填充、背景分区、分隔线和 PPT 覆盖物。脚本未支持的内部属性须用受控 Origin 会话单独修改和重开验证，明确说明额外步骤。

原稿含 Origin 嵌入图时，用最初的可编辑稿和候选稿核对。只改 PPT 标记用 `python scripts/origin_figures.py compare original.pptx candidate.pptx --preserve`。确需修改指定 Origin 图内部时改用 `--edited "2/ChartA"`，可重复指定。后者要求项目和预览同时改变，并保护对象键、类型、位置和其他嵌入图。该检查适用于同版面局部改图。再检查 PowerPoint 导出页和图内实际变化。丢失 OLE、预览未更新、源稿已变或文件占用时不得覆盖原稿。

若看得到圆和箭头，清单却没有同名图形，检查每层的 `plots` 和 `plot_data`。圆、引线和放大曲线可能都是辅助层 XY 数据系列。即使没有可见工作表，嵌入工程也可能保留隐藏数据集。简单数据集的有效值数和最小、最大值仅用于定位，需结合 X/Y 绑定和预览区分实测与辅助数据，不凭点数定性。辅助层坐标可能经过变换，不能直接填入主轴能量值。此时应教用户改对应的工作表参数或坐标列。若制作可调工程，分别设置取样中心和放大起止值，验证重算、重开后的圆心、引线端点和各系列映射，保留原始谱线。

## Origin 联动放大图

同一张已保存图要同时满足曲线原生分组、拖圈联动和 PPT 内双击回写，不能用三个不同文件分别“通过”代替。原始 CSV 自然入口提取的区域是候选；无宿主回执只缺 allow_host 并不代表窗位、指定 Y 范围、多个区域或逐端标单位都已绑定。Agent 先按完整原话逐项对照数据与单位：有未绑定约束，改用下面已有的显式 region/window 规格分别规划，不让用户写 JSON。不能拿若干单窗输出代替用户要的同页双窗。只在目标、源和许可均落实后启动宿主，交付时分别检查同一嵌入工程的两层数据绑定、组级增量色表、联动和更新保存。

默认使用两个原生椭圆。拖动或缩放小圈 `SampleRing` 只改变第二层的 X/Y 范围。拖大圈 `DetailRing` 的边线移动整个放大图层，保留尺寸和取样范围。两层共享工作表，事件随图保存。支持白底、线性或 log10 坐标、可选 X/Y 断轴、首列共用 X、1 至 8 条完整有限值折线的 CSV，第一行含列名。已有复杂工程先比对数据、样式及映射，不能用新建通用图直接覆盖。数据缺口和矩阵图需单独处理。

`python scripts/scientific_ppt.py --execute --allow-host --request "制作对数轴联动放大图" --source zoom.json --output zoom.opju`

`zoom.json` 示例为 `{"source":"curves.csv","region":[1,2,1.05,1.25],"window":[68,17,17],"axes":{"x":{"scale":"log10"},"y":{"breaks":[[1.4,1.6]]}}}`。对数轴数值须为正，断轴按递增、不重叠的区间给出。采样端点须落在可见区间内部。小圈跨越断轴时，放大窗连续显示两端之间的原数据。保存后重开检查轴型、断轴和双圈事件。

## XRD 晶面和谱图局部修改

`python scripts/scientific_ppt.py --execute --allow-host --request "XRD 自动标注晶面" --source original.opju --source edit.json --output revised.opju`

`edit.json` 示例为 `{"technique":"XRD","layer":0,"dataset":"Book1_B","references":[{"label":"Test (111)","angle":38.1}],"tolerance":0.2,"prominence":3,"reference_source":"synthetic example"}`。已有内置 COD 物相库和本地 CIF 时不必手写参考峰，可改用 `"phases":["Ag","Ti"]` 或 `"cifs":["D:/data/sample.cif"]` 自动生成参考线、物相前缀标签与 `reference_source`，见 [XRD 物相库](xrd-phases.md)；`identify` 可先用实验峰筛选候选物相。按实际来源替换示例峰表、辐射条件和 2θ 容差，显著度用曲线纵轴单位。仅对单调扫描中唯一匹配的峰添加原生文字。无匹配或多候选列入 pending，完全没有可执行修改时停止。检查标签重叠及归属，不由图形推断物相。

同一命令可用请求“修改 XPS 局部样式”和 `{"technique":"XPS","dataset":"Book1_B","plot":{"line_pt":2,"color":"#336699"},"fill":{"enabled":false}}`。也支持 XANES、EXAFS。`graph` 指定图页名，`layer` 从 0 起算，`style`、`x`、`y` 沿用 Origin 工程编辑参数。填充指数据曲线下方区域。改后重开核对数据、标签和指定属性，回写 PPT 另验 OLE 和预览。

旧版 Skill 联动图若只能拖动大圈外框，先在副本提取 OPJU，再运行 `python scripts/origin_lens.py old.opju upgraded.opju --upgrade`。限单图页、双层且含原小圈事件的工程。已有位置分离时以原图层为准对齐边框。重开验证两种拖动互不干扰后再嵌入新 PPT。普通静态圈和手写事件需单独确认。

```powershell
python scripts/origin_lens.py curves.csv zoom.opju --region 1.23 2.03 2.33 2.60 --window 68 17 17
```

区域顺序为 xmin、xmax、ymin、ymax，单位为数据坐标。窗口位置用图页百分比给出左、上和直径（相对于页宽）。也可用统一入口的 `--execute --allow-host`，传入 `{"source":"curves.csv","region":[1.23,2.03,2.33,2.60],"window":[68,17,17]}` 及新 OPJU 输出。自行按数据和留白替换示例范围。为保证图面无损，大圈连同外接正方形要避开所有曲线、文字及图框，圆外四角使用白色原生遮罩。核对图例、曲线单位、双层线色和最终预览。用下文组图方法嵌入，保留图页和源表。

在 Windows 桌面 PowerPoint 普通编辑视图双击图进入 Origin，选中第 1 层，用指针拖动小圈的边线，松手后查看大圈。拖动控制点调整放大范围。更新嵌入对象并返回 PPT，保存 PPT，再打开验证。若图内事件被本机策略限制，报告实际情况。仅验证嵌入内容回读和事件调用时，不宣称已完成鼠标双击与回写测试。

## Origin 分类饼图

表格和旧图总数不一致时先确认数据版本。只展开明确合并的分类单元格，按记录标识检查重复、缺失和合计。由助手按已确认的顺序整理下列 JSON，不从旧图反推计数。示例为合成数据。

```json
{"categories":["Alpha","Beta","Gamma","Delta"],"counts":[20,12,12,6],"colors":["#182F4A","#E89E19","#337FB4","#C4E2F7"],"dimension":"3d"}
```

```powershell
python scripts/scientific_ppt.py --brief --execute --request "用 Origin 绘制立体饼图" --source pie.json --output pie.opju --allow-host
python scripts/origin_figures.py build panels.json bundle
```

第一步支持 2 至 26 个正整数计数和 `2d` 或 `3d`，重开核对工作表及格式。图中以字母和百分比区分扇区。按返回的 `key` 逐项对应全名、计数和百分比，在图旁配原生表格或图注。检查 `review_color_pairs` 的低辨识度组合与实际标签，必要时换色重绘。用户限制红绿时单独核对选色。第二步仅在需要 PPT 时执行。按下文组图格式将面板的 `source` 指向 pie.opju，`graph` 用返回的图页名。保留工程作为 Origin OLE，核对扇区和表格顺序、相同比例类别、宿主预览及指纹。已有 PPT 仅替换获准对象，不能用新建单页覆盖原有多页稿。

## 接手时先判断

先读用户当前要求、同一工作的定稿意见和实际文件。用户只要讨论时只交付规划。区分新建、整理现有组图、局部替换和数据追溯，明确正文或 SI、页码、子图及不可改部分。不要要求用户填写 JSON。由助手收集信息、推断可推断的参数并生成任务配置。

**逐字段决策**。本次用户明确指定的值最高，锁定其要求的内容、软件、顺序、尺寸、配色与交付方式。只说“换颜色”就继承其他参数，只说“两列”就保留两列并求剩余尺寸。明示单独一幅的要求在该幅生效。用户指定期刊时核对该期刊、稿型和图种的当前官方要求，记录网址、查阅日期、单位和单双栏，区分上限与建议值。用户偏好与期刊冲突时说明影响，按用户指示制作并标出不合规处，不冒称符合期刊。用户要求严格满足两个矛盾约束时才需要澄清。

**交付边界**。用户说“只输出修改后的 OPJU”时，PPT 仅用于只读地识别目标图页，修改并验证指定 OPJU 副本；不制作或替换 PPT，不生成额外交付附件。可以在任务临时目录生成复核预览，但不把它们描述成用户要求的交付物。只有用户明确要求 PPT 也更新时，才进入 OLE 替换流程。出现复制粘贴或嵌入异常后停止该分支，不连续尝试不同宿主或剪贴板方法，除非仍属于用户授权的输出范围。

**图页映射**。图号、幻灯片序号、Origin 图页名和 PPT 对象名是四种不同标识，不能直接互相替代。跨 PPT、OPJU 和 Word 匹配图页时，先建立 manifest，记录来源文件、页码、对象名、图注关键词、轴标题、系列标签、尺寸和内容指纹，再用导出预览或可读对象内容确认映射。若仅凭名称或序号无法唯一确定，停止修改并列出候选。

**跨文档一致性**。正文 PPT、SI PPT、正文 Word、SI Word 和独立 OPJU 必须分别登记版本。图号、样品名、缩写、图注和图内标签的修改使用同一份术语表和图页 manifest。完成声明逐文件列出实际修改项，不能因为一个文件已更新就推断其他文件同步完成。

**原生术语和下标**。Origin 标签使用已验证的富文本或下标属性写入，不能把控制码、HTML、Markdown 或 Unicode 小字当作原生下标。保存后重新打开 OPJU，并从目标软件或导出图检查 `Cu`、`Ag`、`TiO₂` 等代表性标签的实际基线与字号。PPT 和 Word 的原生下标分别按宿主格式写入，不能复用 Origin 控制字符串。

**OLE 核对**。同一次 Origin 复制分别粘贴到正式图页和临时参考页，逐对象比对 OLE 内容指纹，并检查剪贴板序号。这样可以避开重复复制时 Origin 自身重新序列化带来的差异。剪贴板序号只能确认剪贴板更新。图源身份依赖受控的图页选择与工作表回读，仍需检查最终图面中的图例、轴标题和曲线。

**视觉闭环与收尾**。先导出整页接触表定位实际图页，再查看目标页和最终文档中的局部预览。修复旧标签、标记带、图例或裁切问题后重新导出，不能以脚本执行成功替代视觉复核。临时 PNG、锁文件和探针工程由创建者在最后一次读取后逐项清理。清理失败、文件被 Origin 占用或仍有未关闭的自动化实例时，交付说明必须列出路径和状态。

未明确的字段依次参考目标期刊、用户选用的个人或课题组配置、现有项目和源图实测。没有目标期刊时不强加期刊规范。推断时分析原 PPT 页面比例、已确认的相邻同类图、Origin 图层与边距、文字在最终缩印下的大小、图数和上下文。若只有原始数据且缺参考，按变量与量纲选择合理图型和有依据的工作尺寸。记录选择，可修改。不能猜测单位、元素、坐标、标尺、归一化过程和实验含义。

## 跨文件检查和统一源字号

已有组会图转论文时，优先复用 OPJU 或查看下文的 recover 与 replace。只改 PPT 中的尺寸、位置和分页即可满足要求时，保留 Origin 图页内容。新图默认在 Origin 内使用 24 pt 的刻度、24 pt 的色标刻度和 28 pt 的轴标题。可在 request 里指定 tick_pt、title_pt、colorbar_pt。未指定 colorbar_pt 的新等高线图跟随 tick_pt。单图或常规 build 不需要额外扫描整套 PPT。

跨文件检查用 `python scripts/origin_figures.py review decks.json audit.json`。只在明确授权更改源图样式时用 `python scripts/origin_figures.py restyle decks.json audit.json new_folder`。示例配置如下。

```json
{
  "decks": {"main": "paper.pptx", "si": "support.pptx"},
  "targets": ["main/2/ChartA", "si/4/ChartB"],
  "locked": ["main/1/ChartC"],
  "pending": ["si/3/ChartD"],
  "roles": {"main/2/ChartA": {"0/Text1": "title", "0/Text2": "tick"}},
  "style": {"tick_pt": 24, "title_pt": 28, "colorbar_pt": 24}
}
```

- 先用 inspect 确定别名后的页码（从 1 起）和 PPT 对象名。仅 decks 即可只读检查。targets 只选已获授权的对象，全选用 "all"。locked 和 pending 始终优先排除。改过文件或配置后重新检查。
- 只统一字号就按示例指定 style。显式 style 只改所列字段，也支持 font、tick_bold、title_bold、colorbar_bold。省略整个 style 时对照 Arial 常规体和默认源字号。保留图例、峰名及其他手工注释。先从 layers 中的 custom 对照预览，确认后用 roles 标出手工刻度、轴题和色标，键为从 0 起的图层号和原生对象名。遇到内联字号、括号疑点或特殊缩放先复核。
- layers.fields 的 pt 是 Origin 源设置。preview.estimated_fonts 按 EMF 文字和 PPT 尺寸估计显示字号，包含上下标与标注，不能直接用于反设源字号。检查每张预览中的轴题、色标裁切、图例、叠字和留白。
- 适用于可信、单图页、可提取 Contents 和 EMF 的 Origin OLE。仅在替换时短暂使用剪贴板。仅输出有改动的副本、受影响页预览及 verified.json。校验图层比例、坐标、可读取的工作表或矩阵及隐藏 XY 数据、EMF 线条与文字、其他包部件。色标字号改变时，允许连续竖向色带右缘在三个 EMF 逻辑单位内微调并记录。特殊绘制、多个色标、栅格化笔画或复杂图层需人工复核，无法验证时不直接交付。禁止为统一源字号重置 layer.factor，以免改变标准峰、标尺、虚线或刻度线。

### 局部修订和版本状态

用同一组 review / restyle 命令，在任务目录沿用上次配置。以已有 PPT 为权威数据源时，先用 inspect 获取对象名称和 contents_sha256。若只为组会或正文复用旧图，在 build 的 panels 中指定 `{"id":"a","source":"original.pptx","embedded_panel":"2/ChartA"}`，可用 pin 锁定原指纹。保留完整的 OLE 与 EMF 及其比例，若版面冲突，调整图框布局。不要再从早期表格重画已校正曲线。

```json
{
  "decks":{"main":"paper.pptx","si":"support.pptx"},
  "mode":"revision",
  "states":{"main/2/ChartA":"approved","si/3/ChartD":"pending"},
  "edits":{"si/4/ChartB":{"layer":0,"plots":[{"index":0,"dataset":"Book1_B","color":"#326381"}]}}
}
```

- mode 为 plan 时只读，draft 仅保留讨论预览和核验记录，revision 输出修订副本，final 在 delivery 目录汇集各稿，检查结果放在外层。states 内的 approved、pending、plan、final 对象受保护，draft 仅供讨论。待定、规划中或讨论稿未解决时不生成正式版。跨轮次保留配置和状态，由用户确认后变更。
- 用 `pins` 按完整对象键锁定 contents_sha256。给 previous 提供上一份可信 review 报告路径，只复用相同数据、预览、尺寸和样式条件的检查。修改后需确认新指纹再更新 pins。复核每个对象的 structure 以继承图层、联动轴、分组与曲线顺序。
- edits 只调整指定对象，沿用 edit 的 layer、linked、plots、x、y、legend 写法，索引从 0 起。plots 可选 color、line_pt、line_style（1 至 5）、symbol_size，组内曲线另列完整 group。与 style、roles 分开执行。改动范围或图例位置时尤其要检查受影响页预览。若软件对线宽取整导致回读不同，报告实际值。
- 若只改字，按需使用 tick、title、colorbar、legend、spectrum、formula、panel 加 _font、_pt 或 _bold。图例仅在显式配置时纳入，手工谱名、分子式和编号需通过 roles 标明。此处仅涉及内嵌 Origin 文字，PPT 编号仍按版面控制。

## 只给数据时的默认绘图与画布选择

直接用[通用参数](../assets/origin-layout.json)。无需说明模板或提供示范图。先确认用户已给的约束，只补缺失项。默认参数优先级低于已有原稿、个人设置、期刊和本次要求。图号只作标识，不能决定排列、配色、标题或跨列关系。

1. **仅有数据**。无原图、专用模板或用途时，默认采用单幅 XY 轴框 44.25 × 35.65 mm、Arial、多图编号 11 pt 粗体。编号中心相对轴框左上角偏移 (−5.28, −3.68) mm。单图默认无子图字母。多图优先每行最多三幅，列间距参考 11.5 mm，相邻上框线间距参考 47.6 mm，可见内容净距至少 1.75 mm。根据轴标、图例、右轴、色标和跨列关系调整留白，画布随内容变化。打印级源字号和线型优先参考用户预设。
2. **论文正文和 SI**。分别用 purpose 取值 paper 和 si。先采用期刊实际要求和已有版式。仅有栏宽时按宽度与内容估算行数和高度，无需设定纸张。优先减少列数再缩小绘图区，核对最终文字。明确要求 A4 或模板为 A4 时才用 A4。双幅通过 span 声明，非对称距离用 column_gaps，行距下限用 row_pitch，索引记录实际 gaps 和 row_pitches。
3. **组会、答辩、投影讲稿**。从用户话语识别用途，写入 purpose 为 presentation。新建默认宽屏 16∶9（约 338.67 × 190.5 mm），按可用区域放大绘图区，沿用图框比例，优先投影可读性。按主旨选图，过密时分页。已有演示文稿先读取真实尺寸写入 project.page；用户指定比例或尺寸时用 request.page。保留标题与结论区时给定可用宽高或在已有底稿排版。禁止直接把印刷小图放到大画布中央。
4. **颜色**。已有图保留源色，按用户要求覆盖。新图根据系列含义、对照、投影背景和邻图确定配色。按本机绘图预设选择 series_colors，跨图复用 series 身份；需要不同符号、线型、轴范围与图例时见[专业曲线](origin-curves.md)。可以逐 panel 写 colors 或矩阵 palette。无明确色值时普通多系列曲线会按表头生成配色。不得仅为变化而随机换色。
5. **原工程和混排**。已有 OPJU、指定绘图模板、显微图与示意图混排时以实测为准，不强行改成默认图框。按真实数据与原稿组织，不给输出添加任何案例项目名。

## 从文章组织到图页

1. 列出各 Figure 要回答的问题、直接证据、对照与前后衔接。尊重已定的合图关系，避免为凑网格拆散双轴或成组数据。补充重复、完整谱图、额外控制和方法佐证可放 SI，关键论据的移动遵循用户要求。正文与 SI 维护稳定 ID、旧新编号、图注引用、待补数据和来源映射。正文及 SI 分开构建，跨文件共用物质配色和术语。
2. 先清点 PPT 内嵌对象与独立工程。PPT 内嵌对象和 OPJU 是独立版本，修改一方不自动更新另一方。优先采用用户指定的最新版。发现独立工程与内嵌版本分叉时，检查修改内容，保留两边，不默认用旧源覆盖新编辑。未知附件仅静态检查。未经信任不激活 OLE、不执行工程内脚本。
3. 已有图优先在工程副本中保留工作表、图层关联、原有字体与字重、刻度、轴线、图例和数据对应。只有用户要求或确实需要适配时才改。重新绘制优先套相近的 Origin 模板。按本机约定先读绘图预设 usage，按真实变量查 axisLabels。小心区分原始电位与 RHE、电流与面积归一化电流、百分比与分数。共用颜色应按物质身份映射，系列顺序不等于身份。双轴按对应系列分色，事件时间点与持续时间段分开。图例、轴、单位、标题和色标保留在 Origin 内。科学文字使用各软件原生上下标。
4. 分开处理科研插图、显微图、化学结构与数值图。保留 PPT 原生 Scheme、ChemDraw OLE 和照片本身。显微图从原图与真实标定算标尺，记录裁剪、方向和共同视野，按最终尺寸审视标尺与名称。只有原图时不能声称还原实验数据。用户要求其它绘图库或纯 PPT 时照办并声明能力差异。
5. 将选定图页通过 Origin Copy Page 复制为 OLE，PowerPoint 选择性粘贴为嵌入对象。图本身可双击，EMF 是其绑定的矢量预览。禁止静态图覆盖、隐藏对象、外部文件链接冒充嵌入。自动流程占用系统剪贴板，提前提示用户避免并行复制。仅尽力恢复常见文本、富文本和位图，不能保证其他程序的专用剪贴板格式。

## 命令与输入

按交付物选择最短路径。仅需单张原生数据图时，build 的目标可直接写新的 .opju 文件，跳过 PowerPoint、组图求解和中间报告。只需普通两列 XY 图时无需建立配置。多工作表、不同长度曲线、误差列、对数坐标、样式提取、图例避障或专业谱图按需查阅 [专业数据图](origin-curves.md)。

包根目录下调用，复用已有 Python 环境。原生构建需 Windows 外部 Python、已授权 OriginPro 和 requirements-origin.txt。组图嵌入另需已注册的 Origin OLE 和桌面 PowerPoint。不要 attach 到用户正在使用的实例。只读取必要的脚本，优先用现有入口。命令示例中的工作目录只放本次材料，输出路径都用新名字。

```powershell
python scripts/origin_figures.py build measurements.csv work/graph.opju
python scripts/origin_figures.py build measurements.csv work/data-figure
python scripts/origin_figures.py build measurements.csv work/meeting --purpose presentation
python scripts/origin_figures.py inspect paper.pptx
python scripts/origin_figures.py inventory data.opju
python examples/origin_figures_demo.py work/sample
python scripts/origin_figures.py build work/sample/example.json work/run1
python scripts/origin_figures.py recover work/run1 work/check1
python scripts/audit_pptx.py work/run1/figures.pptx --strict
```

前两条命令可直接接收带轴名和单位的两列 XY 数据（CSV、TSV、制表符 TXT、单表 XLSX），无需 JSON。多列、矩阵和多图时由助手准备配置。命令行 --purpose 优先于配置中的 purpose。示例数据为合成样本，示例数值仅用于展示优先级。inspect 不激活对象，报告页码/对象名、内嵌关系、EMF、相对所在容器的位置和哈希。仅接受带 EMF 的 Origin 嵌入对象，遇到外链或缺失预览报告异常。inventory 在副本中分析图页短名、图层、数据引用和字体。工程包含多页时按数据含义匹配图页，无法唯一选择时列出候选。源工程若还依赖外部数据或绝对路径，先核对链接和可移植性。

最小任务可只写实际来源。下例表示已确认论文顺序，尺寸由脚本分析。

```json
{
  "figures": [
    {"name":"Figure 2", "panels":[
      {"id":"F2a","source":"spectra.opju","graph":"Graph1"},
      {"id":"F2b","source":"kinetics.csv","kind":"line_symbol"},
      {"id":"F2c","source":"comparison.opju","span":2,"break_before":true}
    ]}
  ]
}
```

- 数据路径相对配置文件。每个 figure 一页，panels 给出阅读顺序。每个 id 在整份文件中唯一。每个 panel 的 label 可换编号，span 为跨列数，break_before 指定换行。layer 为从零起算的基准图层。显微原图用 image 代替 source，等比放入格子。组合复杂的 Scheme、ChemDraw、文字、标尺或不规则版式时先构造原生底稿，用现有 PowerPoint 脚本接口保留其语义分组，另行安放或替换 Origin 子图，不把整页拍平。
- 配置顶层和单页均可写 project、profile、journal、request 四个对象。同级单页覆盖顶层，字段从低到高依次覆盖，用户明示的值写 request。缺省留空，0 与 false 是实际值。允许附加顶层 provenance 记录依据和用户取舍，保存在 request.json。冲突时回查低优先级约束，不静默压小指定图幅。
- page 是 PPT 宽高数组，width、height 是组图可用上限，margin 是页面内边距。frame_width、frame_height 指单幅 XY 轴框的实际尺寸，aspect 为框宽高比。columns、gap、row_gap、clearance 分别为列数、水平框距、行间内容净距、最小内容间距。距离单位 mm。labels、label_pt 控制编号。font、tick_pt、title_pt、axis_pt、line_pt 和 colors 控制字体、原工程刻度/轴题/轴线/线宽及系列色。字号与线宽用 pt，颜色为十六进制数组。样式是 Origin 源尺寸，min_tick_pt 限制成图预计刻度字号，复核以最终显示为准。按单独子图修改颜色时先在工程副本处理，避免全页覆盖。
- 支持 OPJ/OPJU。数据重绘接受首行标题的 CSV、TSV、制表符 TXT 或 XLSX，首列 X，其余列 Y，纯数值矩形。多表 Excel 指定 sheet。kind 可为 line、scatter、line_symbol、column。双 Y 轴用 [dual_y](origin-research.md)，要求三列共用 X。多 Y 显式给 axes 两个标题，或按下方技术类型指定轴含义。template 指本机可信 Origin 模板。缺省从本机 ElectroDesk 预设读取新图部分样式，显式 preset 可指向同结构 JSON。已有工程不强制套用。缺少科学信息、缺值、分组误差、复杂多轴、拟合或堆积系列时先审查数据，核对已有入口支持范围，必要时使用同类 OPJU 或另写并验证专用建图脚本，不能用简单 XY 默认替代。
- contour 使用无表头矩阵，行对应 Y，列对应 X。提供 xymap 四个值（X 最小、最大、Y 最小、最大）及 axes。可设置 levels 递增边界、palette 和 fill_only。确认原始坐标是等距的。不可自动翻转、转置、插值、平滑或二次归一化。核对原生色标的范围、位置、单位与填色级数。指定位置或特殊色表需要在工程中实测。

## 数据图型与跨图样式

助手按表头、单位和实验说明填写 panel 的 `technique`。保留输入采集顺序和全部原始数值，不做参比换算、面积归一化、翻转信号、扣基线、平滑或拟合。显式 `axes` 优先。表头不足以判定实验含义时沿用通用 XY，注明不确定项。使用本机预设时先读 usage，轴名按匹配的 axisLabels 取值。以下适用于原始 XY 数据。

| technique | x_unit | y_unit | 核对内容 |
| --- | --- | --- | --- |
| LSV、CV | rhe、rawReference 或 voltage | geometricArea 或 ecsa | 电压默认 V：已确认 mV 的 X 真正乘 0.001，µV 乘 10⁻⁶；显式 mV/µV 轴或指令优先。只换单位，不换参比、电流或 Y 误差；CV 保留原始扫描顺序。X 误差目前不支持。两列原表可直接说“用 Origin 绘制 CV”，多列用配置指明选列。表头不明须补实测 potential_unit/已知 potential_reference，不按数量级猜 |
| GITT | 原始数值时间；seconds 或 hours 可指定显示单位 | voltage；默认 V，显式 mV/µV 优先 | 真实换算时间、Y 电压及其对称电压误差，保留脉冲、弛豫、原行序和已知参比；分步时钟不冒充全程时间，端电压不标成单电极电位。两列原表可直接画，多通道用 curves 配置。这里不自动分段、扣 IR 或计算扩散系数。 |
| i–t | seconds 或 hours | geometricArea 或 ecsa | 原始电流用显式轴名，不能标作电流密度 |
| EIS | ohm 或 areaNormalized | 与横轴相同 | Nyquist 原始表只绘制可确认的 Re(Z) 与 Im(Z)/−Im(Z)，默认纵轴 −Im(Z)（实测 Im 数值真正变号），显式 Im(Z) 的纵轴使用带符号虚部。旧 `imaginary: negative_imaginary` 仍表示**源列已经取负**，不能与列名矛盾。未说明符号时不看数据正负猜。Ω 前缀或实测 Ω·面积可换同量纲单位，不按未知面积归一。多列 Gamry 表用 curves 选择 Zreal/Zimag，不把 Zmod 当实部；明示两列 Nyquist 原表亦可直接绘制。本入口不做拟合。 |
| XPS | 默认结合能 eV | 默认强度 a.u. | 默认 `reverse_x: true` 仅反转显示，核查纵轴和图例位置 |
| XRD | 默认 2 Theta (°) | 默认强度 a.u. | 计数、时间归一化或其他横轴改用显式 axes |
| insitu | raman 或 ftir | intensity 或 absorbance | 多 Y 按输入顺序叠绘。列标题保留实测时间或电位。热图走独立 contour 及坐标核验流程 |

例如两幅图交换 Y 列顺序时，给出稳定的物质 ID。颜色仅为这个示例的局部选择，不写入通用模板。

```json
{
  "purpose": "paper",
  "consistent_style": true,
  "profile": {"font":"Arial","tick_pt":18,"title_pt":22,"line_pt":3,"axis_pt":1.5},
  "series_colors": {"A":"#137B80","B":"#B95739"},
  "figures": [
    {"panels":[{"id":"f1","source":"a.csv","technique":"CV","x_unit":"rhe","y_unit":"geometricArea","potential_unit":"V","potential_reference":"RHE","series":["A","B"]}]},
    {"panels":[{"id":"f2","source":"b.csv","technique":"XRD","series":["B","A"]}]}
  ]
}
```

整篇正文和 SI 在可共用画布时一次构建。若尺寸不同，分别构建并复用同一 profile 和 series_colors，对照各 index。series 顺序对应每个 Y 列，可从单图显式 colors 汇集映射，缺色或冲突会报错。没有指定颜色时先按本次材料和可辨性选择，勿把列序当成物质身份。原工程保留来源风格，独立核对。由助手在同风格稿件中启用 consistent_style，自动统一未锁定图框高度，比较主图层两轴字体编号、字号、轴线、标题、线宽及最终缩放（相对偏差上限 1%）。用户明确要求差异时分别设置并关闭严格比较。图例、色标、次轴仍需目检。

组会默认使用 16∶9、18 pt 的 PPT 子图编号。论文、SI 和组会共用同一 Origin 源图，按实测主图层两轴较小字号、图层缩放和最终排版尺寸估算，缺省以 14 pt 为投影刻度下限，指定源刻度时按需要另设 request.min_tick_pt。根据投影距离和用户要求调整。图像内文字无法自动估算。自动按顺序分到多页，编号连续。顶层或每幅 figure 可设 `max_panels`、`paginate`，显式锁页用 false。论文默认保留 Figure 边界，分页前先确认允许拆页。无法满足单图或重新调整后仍不达标时报告冲突。

## 对齐与验收

局部换图用 `replace` 的同一对象键重复执行。供图与旧图的留白或绘图区比例不同，可在替换映射中为单个面板提供实测绘图区：

~~~json
{
  "2/current-panel": {
    "donor": "1/new-panel",
    "donor_plot": [0.16, 0.10, 0.75, 0.78],
    "target_plot_mm": [60, 25, 51, 36]
  }
}
~~~

`donor_plot` 为供图绘图区相对整个 OLE 外框的左、上、宽、高比例。`target_plot_mm` 为目标页可用绘图区的左、上、宽、高。等比缩放使新绘图区达到指定高度并在该列内居中。先依据相邻绘图区或正文版式填写目标矩形。外框越页或绘图区超宽时会指出冲突。同样用于一页供图和另一尺寸的正文画布。

Windows PowerPoint 可用 `python scripts/origin_figures.py preview revised.pptx previews --slide 2` 只导出改动页。多页时重复 `--slide`，输出页码沿用原文档。同步 Word Figure 时可在同一次文件级操作中更新插图、图注与明确给出的正文引用，参见[文件级文字与插图更新](office-provenance.md#文件级文字与插图更新)。

参见 [Windows 原生对象复核记录](windows-ole-checks.md)，独立区分原生激活、编辑器内直接回写和提取后替换。

逐图读取真实 Layer 与 Page 比例，测量可见文字、图例及色标。用绘图区框线定尺寸，用相邻内容的实际边界留间距，不把空白页边当图幅。跨列图等高，宽度包含跨过的各列和间隙。自动比较可行列数，以容纳可见内容的最大框高为目标。若需改变纵横比，仅在副本调整单层画布和绘图区并重新测量，禁止横向拉伸 PPT 对象。复杂多层、联动轴、固定位置标注、外置色标需单独检查。多层工程比例不兼容时先处理模板。不同图页可共用指定框高以保证跨页协调。原生图页透明白边可能超出可见边界，必须检查裁切、覆盖和实际点击范围。

输出 figures.pptx、每图独立工程及测量图、page-N.png、request.json 和 index.json。索引记录源哈希、数据引用、模板选择依据、实际尺寸、目标框线、对象及预览哈希。未产生完整索引的构建不能算通过。索引含本机路径，仅在交付前按需要脱敏。对外发布前检查 OPJU 或 OLE 是否携带无关数据、脚本和作者信息。

完成状态按证据逐项报告。重新打开工程只证明工程能够读取，不证明配色、字号、填充、图例或布局正确。只有实际打开对应预览或在目标软件中查看后，才报告视觉复核通过；没有查看的项目明确写为未复核。PPT 替换还需核对每个目标对象与来源图页的对应关系及最终宿主显示，不能仅凭剪贴板粘贴、OLE 数量或包结构声称成功。

构建后可直接运行 `python scripts/origin_delivery.py output_folder`。脚本读取 `index.json` 和最终 `figures.pptx`，自动核对普通图页的源图页内容指纹、粘贴 OLE 内容指纹、保存后重开前后指纹、图页映射、OLE/EMF 资源共享、比例、来源文件和临时文件。脚本失败时先修复报告中的确定性错误，再进行必要的视觉复核。

1. 检查源文件未变、目标图数与标识、内嵌 OLE 和 EMF 配对。禁止仅按 XML 标签数统计，兼容分支可能重复。检查运行后是否存在意外重复图、错图或空白图。
2. 打开 PowerPoint 实际导出的每页预览，按目标印刷尺寸检查字号、四条框线、跨列、遮挡、净距和色标。edges_ltrb 为四条边的像素探测，缺边需复核，开轴图不能按闭框图直接判错。脚本不会判断科学叙事、文字正确性或期刊合规。
3. recover 仅用于本工具生成、可信且未修改的原始构建目录。在独立实例读回内嵌 Contents，核对本工具导入的数值与原始输入。旧工程仅提取流，需另查工作表、拟合、矩阵映射与数据依赖。嵌入图可能只有绘图数据集，没有完整工作簿。不要把处理后曲线称为原始实验数据。
4. 在不保存的测试副本里，对各代表图用 PowerPoint 的 OLEFormat.DoVerb(1) 激活实际编辑器。授权的测试副本内修改可识别的样式或数值，返回、另存、关闭再开，再次激活并回查。compare 可检查哪些对象的 Contents、EMF、容器或坐标改变。哈希改变不能单独证明化学或数值变化。分开报告结构、显示、激活、回写、重开、数据回读，没测过的写明未验证。
5. 用户只要求替换时用已核实的原稿及新图稿，映射 JSON 如 `{"2/F1f":"1/newPanel"}`。执行 `python scripts/origin_figures.py replace base.pptx donor.pptx pairs.json new.pptx`。默认维持框位并拒绝宽高比不符。新旧图页白边不同且已按同画布对齐 XY 框时显式加 `--donor-box` 使用供图坐标。只支持独立部件，共用 OLE 或预览时先隔离。用 `python scripts/origin_figures.py compare base.pptx new.pptx` 对照，复查页码、标注和原有备注。同步记录更新后的工程、映射与哈希，旧索引不能继续充当新数据来源。
6. 交付可编辑 PPT、独立工程及可追溯索引。按需求附投稿格式、预览和复现配置。保留脚本与版本，项目数据和文章草稿不写入技能仓库。

## 自适应分行与快速借用已有 Origin 图

多张图的长宽比差异明显时，在 request 里加入 `"flow":"balanced"`。例如以下示例在 180 mm × 130 mm 页面内混排已有 Origin 原生对象、结构图片和 PPT 原生图。程序按自然比例选择每排的子图数量和大小，保留输入顺序。交换面板时移动整个条目。重排原文件副本用 [已有 PPT 重排](local-editing.md)。

```json
{
  "request":{"page":[180,130],"flow":"balanced","margin":3,"gap":2,"row_gap":3,"columns":3,"label_pt":9},
  "figures":[{"panels":[
    {"id":"spectrum","source":"old.pptx","embedded_panel":"1/XANES","span":2},
    {"id":"sample","image":"sample.png"},
    {"id":"cell","native":"cell.pptx","slide":1,"break_before":true},
    {"id":"current","source":"old.pptx","embedded_panel":"2/current"}
  ]}]
}
```

columns 是每行最多容纳的列数，省略时自动选择。span 影响每行占位与最小面积权重。每排保留统一标签区，按原始整图比例放置，剩余空间两侧均分。index.json 的 row_counts 与 label_boxes_mm 记录实际分行和题标位置。固定坐标、固定绘图区、固定列间距数组和标签偏移请使用原网格或 box_mm。

所有图都来自已有 embedded_panel、图片或原生图稿时，可直接把 Origin 嵌入对象和 EMF 矢量预览复制到新 PPT，逐项核对指纹，无需打开 Origin 或使用剪贴板。需要 PowerPoint 实机预览时另开 render。未指定 flow 时保留原有默认布局。

### 复用原生图时按印刷字号分行

已有 Origin 图用 `"flow":"balanced"` 时，可在 request 中给出 `"min_tick_pt":7` 这样的最终刻度字号下限。单位为当前幻灯片原尺寸的 pt。按最终栏宽设置 page。若 Word 还要缩放，按缩放比例反推。需要多页时在顶层或 figure 中加 `"paginate":true`，也能用 max_panels 限制每页张数。按顺序先试放，尽量均衡相邻页的数量。没有设置下限时只记录字号。

- 以 Origin 的 EMF 预览里重复出现的数字文字作为刻度估计。仅统计独立数字或百分数，同一字体、字重和字号至少出现三次。印刷尺寸换算依据 [Microsoft 的 ENHMETAHEADER 说明](https://learn.microsoft.com/en-us/windows/win32/api/wingdi/ns-wingdi-enhmetaheader)，设备坐标范围包括底边。版面允许时对最低高度留 0.2% 的导出余量。
- index.json 中的 preview_tick 给出估算依据，estimated_tick_pt 为当前版面的估值。估不出时记录 null，复杂多轴、叠加标注或曲线中重复数字可能影响结果。需要核对时查看最终 PDF 的实际字号。该估计不会改写 OLE 工程、刻度值或数据源。

## 多张曲线分别交付 OPJU 或出版文件

用户需要多份独立工程，或正文和 SI 各自导出图件时，复用 build 对应的 JSON。其中每个面板给出唯一的 id 和原始表格 source。用 projects 共享一个独立 Origin 会话。默认只生成原生工程与索引。无需启动 PowerPoint 或使用剪贴板。只要一份 OPJU 时仍可用 build 直接给定文件名。

```powershell
python scripts/origin_figures.py projects curves.json round1
python scripts/origin_figures.py projects curves.json round2 --formats pdf,png --width-mm 88 --dpi 300
python scripts/origin_figures.py projects revised.json print --formats pdf,png,tif --width-mm 88 --dpi 600 --reuse round2
```

- 支持 CSV、TSV、TXT、XLSX。每个面板单独绘图。系列颜色、坐标范围、图例策略和科学符号走原有绘图逻辑。全局 series_styles 在折线、散点和带符号线之间只继承适用的属性，误差棒不继承 marker_every。面板的 curve_styles 仍以明确指定的样式为准。
- --formats 支持 pdf、svg、emf、png、tif、xlsx。指定导出时给出整页宽度 --width-mm，位图选 300 或 600 dpi。若同时使用 publication_pt，按导出页宽实测绘图区高度换算物理字号，frame_width 与 frame_height 用于绘图区比例。XLSX 包含工作表中非空数据列，按需选择。
- 查看 projects 下的独立 OPJU、exports 下逐图命名的目录和 index.json。每轮输出到新目录。--reuse 仅传入可信的上轮目录，按输入文件、绘制配置、工程和导出文件指纹复用。只变更位图 DPI 时复用工程与不受影响的矢量图。已有模板或外部调色板不复用工程。更换 Origin、系统模板或字体后省略 --reuse。若从 OPJU 学习样式，仍须打开样式来源。
- 需要修改作者已有 OPJU 请用 edit。需要把图以 OLE 交付到 PPT 请用 build 或局部替换流程。旧工程里的手工修改不会由 projects 自动合并进新工程。

### Origin 导出 PDF 的刻度与轴标题

新导出 PDF 会在 report.json 的 text_mapping 中记录补全的字体及字符数。Origin 有时把负号和数字写成独立的 Type 3 字形。仅当整套编码都有明确的十进制字符名和字形时，补入 [ToUnicode 映射](https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/pdfreference1.3.pdf#page=359)。不覆盖已有映射。

仅在文字逐字独立定位的图页，才按 [Type 3 字形自身的横向步长](https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/pdfreference1.3.pdf#page=319)校正字宽。若本机已有 fontTools 和完全匹配的 Arial、Calibri 或 Times New Roman 字体，还可补全 WinAnsi 标题缺失的字宽。只取度量，不嵌入字体文件。原图矢量路径和文字位置不变。其他编码、文字轮廓、未知字体以及不同阅读器的断词方式仍可能影响搜索。旧批次首次复用时会重导对应 PDF。

### XANES、EXAFS 与谱图核对

以下分析函数都在私有数组副本上计算，不改写工作表或已绘制的 XY 数据；用于在 Origin 原生编辑前定位区域、核对标签。

- `origin_spectra.py xanes scan.txt --question white_line --reference foil.txt --output xanes.json`（`analyze_xanes`、`xanes_zoom`）：用平滑一阶导数定位吸收边候选，划分边前/近边/边后区，找白线与特征峰；多样品或提供参考箔时给出差异区域。`question` 取 `edge_shift`、`white_line`、`feature`、`difference`、`overall`，不同科学问题选择不同的放大窗口（边位移看边位置附近、白线看主峰、差异看样品间差谱等），不会退回坐标轴几何中心或固定比例；未指定问题时按已检出特征推断并在结果中标注。
- 多样品（共享能量 X + 多个样品列）用 `analyze_xanes_multi(names, spectra, spec=None, reference=None)` 与 `xanes_zoom_multi`（`xanes_zoom` 传入 `{名称: (x, y)}` 或 `[(x, y), ...]` 且第二参数为 `None` 时自动转交）。不同能量网格只在私有副本上线性插值到公共重叠网格（`grid.resampled`，超限或不足 20 点报错）；每个样品给出吸收边（导数极大）、白线能量/高度/半高宽、特征峰；`edges.shift_vs_reference`（`shift_reference` 取 `first`/`mean`/`lowest`）给出边位移，`white_lines.ordering_by_height` 给出白线强度排序，`features.groups` 按 `feature_tolerance`（默认 8 eV）跨样品归并特征峰。`difference.region` 是近边带内归一化样品曲线 max–min 包络超过 `max(difference_floor, difference_fraction × 峰值, difference_noise_sigmas × 噪声 σ)` 的最强连通段（按包络面积排序，默认保留前 3 段，边前段权重降到 0.5），不是坐标轴中心；`foils` 只做样品–参考箔对比，不参与样品间差异区。常量见 `XANES_MULTI_DEFAULTS`（`difference_pad` 默认 0.15、`y_pad` 默认 0.10、`envelope_smoothing` 等），都可通过 `spec` 覆盖；`origin_spectra.py xanes samples.csv --question difference [--columns 0 1 2 3]` 直接输出多样品结果（`--columns` 第一个是 X 列，其后为一个或多个 Y 列，缺省用全部列；多列仅支持 CSV/TSV/TXT）。
- 放大窗口与取样圈联动由 `origin_lens.window_for_region(region, xlim=..., ylim=...)` 把主图选区换算成不压住选区的细节窗口；在 Origin 原生编辑中使用现有 `origin_lens` 请求。
- EXAFS：`exafs_axis_titles(kind, kweight)` 生成规范轴标题，`check_exafs_label(kind, kweight, x_text=, y_text=, strict=)` 核对曲线标题里的 k 权重与单位（χ(k)、kχ(k)、k²χ(k)、k³χ(k)、FT 实部/虚部/模值、拟合曲线）。`exafs_notes(..., phase_corrected=)` 与 `exafs_wt_notes(job)` 给出相位校正状态与 WT-EXAFS 色标/归一化提示：未经相位校正的 FT 峰位不是真实键长，报告为表观距离并附约 0.3–0.5 Å 的相位偏移提醒。
- 谱图样式修改遵循"样式改，数据不动"：`verify_unchanged(before, after, added_sheets=, added_plots=, target=)` 核对原始工作表、曲线绑定与拟合参数保持不变（XPS 的原始点、背景、包络、分峰填充/透明度/颜色、峰位标签、自旋轨道双峰标记、结合能轴反向排版均属样式层）。

### XANES 分析到联动放大的一步链

用户说“把 Ag K-edge XANES 近边区域放大，保留 Origin 原生联动”时不需要先手工指定区域：

```powershell
python scripts/origin_lens.py cu.csv cu-lens.opju --xanes --question white_line
```

`origin_lens.magnify_from_data` 先对共享 X 曲线做 XANES 吸收边/白线/特征峰分析，按 `question`（`edge_shift` / `white_line` / `feature` / `difference` / `overall`，缺省按已检出特征推断并标 `inferred_question`）给出取样区域，再用 `window_for_region` 选不压选区的细节窗，最后 `build` 生成可拖动的原生双圈工程；返回 `mapping`（问题、区域、依据、边能量/白线能量）便于复核。多列 CSV 可加 `--reference foil.csv` 做差异区分析。统一入口接受 JSON 规格 `{"source":"cu.csv","technique":"XANES","question":"white_line"}` 并用 `--allow-host` 执行，与显式 `region`/`window` 的旧规格兼容。

自然语言直读：统一入口把「用 xanes-data.csv 的 XANES 数据画图，以 Ag foil 为参考突出差异」这类请求路由到 `origin_lens`（`reference_spectrum_comparison` 触发），`raw_spectra_plan` 从 CSV 表头找出「Ag foil」对应列作为 `reference_column`、问题定为 `difference`；自动推荐区域若把窗口内数据加 `y_pad` 后略超出全数据 y 范围，`origin_lens.install` 会把主图坐标轴扩到包含该区域（`layer.axis(...).set_limits`），不再报 `Supply a region within the main axes`。需 `--allow-host` 启动 Origin。

多样品共享 X 的 CSV（1 个 X 列 + 2–8 个样品列）走同一入口：`columns` 缺省为 `None` 表示全部列（`--columns 0 1 2` 可指定 X 列与样品列子集），选中两列以上时调用 `xanes_zoom_multi`，取样区域来自全部样品的边位移跨度（`edge_shift`）、最外侧白线 ±2 个半宽（`white_line`）、样品间变化最大的次近边特征（`feature`）、多样品差异区加 `difference_pad`（`difference`）或公共近边区（`overall`），`y_range` 覆盖窗口内所有样品（含参考箔）并留 `y_pad`（默认 10%），`mapping` 增加 `multi_sample`、`sample_names`、`edges`、`edge_shift_vs_reference`、`white_lines`、`difference_region`、`driving_pair`。只选两列（如 `columns=(0, 1)`）仍按单谱加参考箔的旧路径处理；显式给出 `region` 时不做分析、按所选列直接出图。`build(..., columns=[...])` 只把选中的 X/Y 列写入工作表并绘制 1–8 条曲线，主图与细节层克隆同样的曲线和颜色，图例条目数与曲线数一致；超过 1 个 X + 8 个 Y 列在建图前即报错。

XANES 输入支持标明 eV 或 keV 的能量轴；分析和放大窗统一使用 eV，原始文件不改写。命名同表参考列（如“以 Ag foil 为参考”）须与列名唯一匹配：曲线仍可显示，但从样品差异包络排除；参考谱位移明确标注基准。EXAFS 实空间 R 的距离单位是 Å，不是 Å⁻¹。谱图 CLI 输出须使用新文件名。

替换所选面板时会核对实际引用此 OLE/EMF 的对象。普通图片（含组合内图片）若与面板共用预览关系，不能直接替换，否则未选图片也会变。即使框位相同，两个实际显示的同名 Origin 框也应先各自命名；Office 对同一个框的 Choice/Fallback 并非两张图。

若已有两个含真实 Origin 图的 PPTX，可直接说：“用‘供稿’文件中的图整体替换原稿”，并**明确两个文件名、各自页码和实际图框名**，例如：用“donor.pptx”第1页的 Origin 对象“updated”替换“base.pptx”第1页的 Origin 对象“xanes”，保留原位置、大小和其他对象。两份附件的先后顺序不决定哪份是原稿。此操作不启动 Windows、Origin 或 PowerPoint，不重新导出 OPJU；仅将供稿中已经导出的、可验证的整幅嵌入对象及原生 EMF 预览一起移交。需要只修改某个图层、数据列、曲线或图例时，应先在受支持的 Origin 宿主中完成并验收该编辑，再选择其已导出的面板。不能把宿主未测包装为双击编辑已通过。若两个对象同内容/预览或宽高比不匹配，不会写出似是而非的新图。

例如“只读检查这份 Origin 工程的图层、数据列和图例，不要改”，附实际 OPJU。简报只绑定文件并说明仍需 Windows Origin；仅在授权并可用的宿主上，才会打开临时副本查看所有图页、图层、曲线及表格信息。此命令不是修改单层图例，也不能用 PPT 中的预览替代工程。图内标注、组成员和工作表链接以真实宿主读取值为准。

### 移动后保存并重新打开

对本工具创建且可信的双层放大图，运行
`python scripts/origin_lens.py lens.opju moved.opju --check-move`。
程序在私有 Origin 实例中打开副本，先移动放大窗，再平移取样圈，保存新 OPJU 后重新打开。报告包含前后取样范围、放大窗位置、数据集名、联动图例及文件摘要。使用 LabTalk 触发原生图形事件，`mouse_drag` 为 `not_tested`，鼠标命中与拖动手感需要另测。原始工程不写入。仅使用可信的自有工程，勿载入陌生的可执行脚本或工程。

**整幅替换与兼容预览。** PowerPoint 可以在同一位置给不同版本保存不同的表示。固定框位替换时，若所选 Origin 对象还带一个同 ID、同名的静态 EMF 备用图，只有当它在同一兼容槽内、EMF 原字节与 OLE 对应的导出预览相同、图片几何及外观一致且无其他对象共用待写媒体时，才会把该备用图一并同步。共享同一预览关系但只有这一逻辑槽使用它时，无需额外复制数据；为备用图改变过裁剪/内容、选中了另一工程、无法确认来源、或普通图形也引用该预览时，保留原件并停下。不会新增作者未提供的兼容版本，也不把不同条件下显示的两个对象擅自合并。独立静态兼容图不与框位重排组合执行；输出后需在目标 PowerPoint/Origin 版本确认实际显示与激活。[Open XML 的兼容性分支](https://learn.microsoft.com/en-us/office/open-xml/general/introduction-to-markup-compatibility)

### 可选图注事实交接（不要求安装其他技能）

仅在要交接图注核对时，给 `python scripts/origin_figures.py build plan.json new_folder` 的计划顶层加入
`"caption_facts":{"a":{"figure_id":"3","sample":"Cu1","unit":"mA cm⁻²","error_type":"SD","error_source":"replicates","n":3,"version":"v2"}}`。
键为实际面板 id，值只能用已获准公开且有依据的简短标签；不填私有代号、路径或个人信息。字段均可省略。仅在原稿图号明确时按面板声明 figure_id（如 3 或 "S3"，面板字母由 id 单独提供），不从幻灯片页码推断。未声明则不输出此字段，空映射也可。不得把点数、技术重复、曲线或列数填入 n。误差统计量限 SD、SEM、SE、CI、ERR（泛指，不能证明统计类型）。参比作为单位的一部分保留，不能擅换为 RHE。

只在多面板或单面板 PPT 目录构建时启用。新文件 `panel-facts.json` 使用 `panel-facts/1`，以最终页号和 id 定位，deck_sha256 绑定本次 PPT；未提供的事实为 null。declared 标明人工声明字段。已配对的误差列仅交接从零开始的 y、yerr 列号、统计类型与单位，不复制表头、工作表名、源路径或数据。配对信息一致时可填入统计类型和单位；不同系列须逐条复核，不可把某条曲线的统计类型当成整图结论。project_reopened 为 true 表示发布时成功重开 Origin 项目；无证据留空。分享前复核字段及对应版本，只交付所需文件，不把 request/index 当成精简事实。此步骤不写图注，不审定科学事实。
