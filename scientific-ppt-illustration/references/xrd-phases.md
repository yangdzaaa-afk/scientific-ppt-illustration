# XRD 物相库、参考谱与晶面标注

内置物相库 `assets/xrd/phases.json`（schema `spi-powder-1`，版本 `2026-12-26.1`，2026-12-26 核验，237 个物相，约 0.95 MB）保存开放晶体结构的最小表示：分数坐标、晶胞、空间群、声明化学式、d–I–hkl 线表、COD 编号、来源 URL、CC0-1.0 许可与 CIF 的 SHA-256。线表统一按 Cu Kα₁ 缓存；其他辐射按所选波长用晶胞与位点重新计算。

数据来自 Crystallography Open Database（COD）公开发表的结构。每条记录标明为 `simulation`：衍射线由 pymatgen 依据已发表晶体结构计算，**不是 ICDD PDF 卡片**，不提供也不推断 PDF 编号。来源、文献与许可保留在 `source` 与 `citation` 字段中，完整结构可由同一 COD 编号复核。用户自有的标准卡片、授权 PDF 数据或实验参考谱通过 `import_library` 以 `licensed-card`、`experimental-reference` 或 `calculated-reference` 导入本机快照，必须带引用说明；不得打包分发无再分发权限的数据。

## 覆盖范围

下列清单与 `assets/xrd/phases.json` 逐条对应：反引号内是记录的 `name` 字段（可直接放进 `phases` 检索），族标题括号内是该族物相数，合计 237（由 `tests/test_xrd_phase_coverage.py` 校验清单与数据库一致）。

- **单质与碳（金属、类金属、碳）**（51）：`Ag`、`Al`、`Au`、`Ba`、`Bi`、`C (graphite)`、`Ca`、`Cd`、`Ce`、`Co`、`Cr`、`Cu`、`Fe`、`Ga`、`Gd`、`Ge`、`Hf`、`Hg`、`In`、`Ir`、`K`、`La`、`Li`、`Mg`、`Mn (α)`、`Mo`、`Na`、`Nb`、`Nd`、`Ni`、`Os`、`Pb`、`Pd`、`Pt`、`Re`、`Rh`、`Ru`、`Sb`、`Sc`、`Se`、`Si`、`Sn (β)`、`Sr`、`Ta`、`Te`、`Ti`、`V`、`W`、`Y`、`Zn`、`Zr`
- **氧化物**（53）：`Ag2O`、`AgO`、`Al2O3 (corundum)`、`Bi2O3`、`Bi2WO6 (russellite)`、`BiOBr`、`BiOCl`、`CaO`、`CeO2`、`Co3O4`、`CoO`、`Cr2O3 (eskolaite)`、`Cu2O`、`CuO`、`Er2O3`、`Fe2O3 (hematite)`、`Fe3O4 (magnetite)`、`Ga2O3 (β)`、`Gd2O3`、`HfO2`、`In2O3`、`IrO2`、`La2O3`、`MgO`、`Mn2O3 (bixbyite)`、`Mn3O4 (hausmannite)`、`MnO (manganosite)`、`MnO2 (pyrolusite)`、`MnO2 (ramsdellite)`、`MoO2`、`MoO3`、`Nb2O5 (ζ)`、`Nd2O3`、`NiO`、`PbO (litharge)`、`PbO2 (plattnerite)`、`RuO2`、`SiO2 (α-quartz)`、`Sm2O3`、`SnO (romarchite)`、`SnO2 (cassiterite)`、`Ta2O5 (β)`、`TiO2 (anatase)`、`TiO2 (brookite)`、`TiO2 (rutile)`、`V2O3`、`V2O5`、`WO2`、`WO3 (monoclinic)`、`Y2O3`、`ZnO`、`ZrO2 (baddeleyite)`、`ZrO2 (tetragonal)`
- **氢氧化物与羟基氧化物**（10）：`Al(OH)3 (gibbsite)`、`AlOOH (diaspore)`、`Ca(OH)2 (portlandite)`、`Co(OH)2`、`CoOOH (heterogenite)`、`FeOOH (feroxyhyte)`、`FeOOH (lepidocrocite)`、`LiOH`、`Mg(OH)2 (brucite)`、`Ni(OH)2 (theophrastite)`
- **尖晶石与铁氧体**（6）：`CoFe2O4`、`CuFe2O4 (cuprospinel)`、`MgAl2O4 (spinel)`、`MgFe2O4 (magnesioferrite)`、`MnFe2O4`、`ZnFe2O4 (franklinite)`
- **钙钛矿、铌酸盐与钽酸盐**（15）：`BaTiO3`、`BaZrO3`、`BiFeO3`、`KNbO3`、`KTaO3`、`LaAlO3`、`LaCrO3`、`LaFeO3`、`LaMnO3`、`LaNiO3`、`LiNbO3`、`MgTiO3 (geikielite)`、`NaTaO3`、`SrTiO3`、`SrZrO3`
- **硫化物、硒化物与碲化物**（26）：`Ag2S (acanthite)`、`Ag2Se (naumannite)`、`CdS (greenockite)`、`CdSe (cadmoselite)`、`Co9S8 (cobalt pentlandite)`、`CoS (jaipurite)`、`CoS2 (cattierite)`、`CuFeS2 (chalcopyrite)`、`CuS (covellite)`、`FeS (troilite)`、`FeS2 (marcasite)`、`FeS2 (pyrite)`、`MoS2`、`MoSe2`、`MoTe2`、`NiS (millerite)`、`NiS2 (vaesite)`、`PbS (galena)`、`PbSe (clausthalite)`、`SnS (herzenbergite)`、`SnS2 (berndtite)`、`WS2`、`WSe2`、`ZnS (sphalerite)`、`ZnS (wurtzite)`、`ZnSe (stilleite)`
- **磷化物**（9）：`Co2P`、`CoP`、`Cu3P`、`Fe2P`、`FeP`、`MoP`、`Ni2P`、`Ni5P4`、`WP`
- **氮化物、碳化物与硼化物**（21）：`AlN`、`BN (h-BN)`、`Cr3C2`、`Fe3C (cementite)`、`Fe4N`、`GaN`、`LaB6`、`Mo2C`、`Mo2N`、`MoN (δ)`、`NbC`、`Ni3N`、`Si3N4 (β)`、`SiC (3C)`、`TaC`、`TiB2`、`TiC`、`TiN`、`VC`、`WC`、`ZrB2`
- **盐类、碱金属化合物与磷酸盐**（22）：`BaSO4 (barite)`、`Ca5(PO4)3OH (hydroxyapatite)`、`CaCO3 (calcite)`、`CaF2 (fluorite)`、`CaSO4 (anhydrite)`、`KCl`、`KNO3 (niter)`、`Li2CO3 (zabuyelite)`、`Li2O`、`LiCl`、`LiF`、`LiFePO4`、`MgCO3 (magnesite)`、`Na2CO3 (natrite)`、`Na2O`、`Na2SO4 (thenardite)`、`NaCl`、`NaF (villiaumite)`、`NaHCO3 (nahcolite)`、`NaNO3 (nitratine)`、`SrCO3 (strontianite)`、`ZnCO3 (smithsonite)`
- **合金与金属间化合物**（24）：`Ag3Sn`、`CoPt (L10)`、`Cu3Au (L12)`、`Cu3Pd (L12)`、`Cu3Sn`、`Cu5Zn8 (γ-brass)`、`Cu6Sn5 (monoclinic)`、`CuAu (L10)`、`CuBi`、`CuNi`、`CuPd (B2)`、`CuPd (fcc)`、`FeNi (L10)`、`FeNi3 (L12)`、`FeSi`、`FeSi2 (β)`、`Ni3Ti`、`NiAl`、`NiPt (L10)`、`NiTi (martensite, B19')`、`Ti2Ni`、`Ti3Al (α2)`、`TiAl (γ)`、`ZnCu (β-brass)`

晶型与化学计量比不同分列（如三种 TiO₂、两种 FeS₂（黄铁矿/白铁矿）、闪锌矿与纤锌矿 ZnS、软锰矿与 ramsdellite MnO₂、单斜与四方 ZrO₂）。同质异晶共享化学式别名（检索 `TiO2`、`ZrO2`、`FeS2` 返回该化学式的全部晶型），不同化学式之间不共享别名；族组成相近但 COD 中没有真实结构的物相不会凭空生成。铁氧体 CoFe₂O₄、CuFe₂O₄ 与 Ni₃N、羟基磷灰石的 COD 条目本身给出阳离子/通道位点的部分占据，记录中 `ordered` 为 `false`，其线表是按该占据数计算的平均结构。

## 命令行

```powershell
python scripts/xrd_library.py list --search Ag
python scripts/xrd_library.py lines Ag Ti --radiation CuKa --range 20 80 --min-intensity 5 --max-peaks 6 --output refs.json
python scripts/xrd_library.py lines --cif D:/data/Ag.cif --range 20 80
python scripts/xrd_library.py identify peaks.json --composition AgTiCu --tolerance 0.25 --top 5
```

`radiation` 可用 `CuKa`、`CuKa1`、`CuKa2`、`CoKa`、`MoKa` 或 0.05–5 Å 的波长，`CuKa-doublet` 等后缀输出双线。`peaks.json` 为 `[{"angle": 38.146, "intensity": 100}, ...]`。定位和强度仅供检索；最终判断还必须对照样品组成、全部实验峰、非晶相和实验条件。

## 从实测扫描直接生成带候选晶面标注的可编辑 PPT

`python scripts/scientific_ppt.py --brief --execute --request "从 XRD 数据自动寻峰，标注晶面，做成可编辑 PPT，候选物相为 Fe，使用 Cu Kα 双线。" --source scan.csv --output new_xrd_bundle`

新目录中的 `figure.pptx` 是原生 XY 图表，嵌入原始行序的工作簿；`xrd-report.json` 记录源哈希、辐射、COD 数据来源、全部寻峰结果、候选及未解释的信号。简报列出源行数、重开的工作簿行数、观测峰数与实际添加的原生标签数；`report_file` 是图稿同目录已保存的完整报告，需要逐峰依据时读它，不重复生成图稿。输入需要两列（2θ 度、带名称的强度）；不从图片描点，不忽略附加列。只对受支持且无归属冲突的强峰添加绑定实测点的候选 hkl；显示间距限制不删除数据。命名物相是给出候选范围，不等于确认纯相；不确定时保留曲线并报告原因。这不是 Origin OLE，无需启动 Office。LaB₆ 可用 `LaB6` 或“六硼化镧”，采用 COD 1000055 的公开结构计算参考线，不是认证峰表。双线使用库的 Kα₁/Kα₂ 及 2:1 模型；自定义波长比、指定强度比或不同仪器模型不能静默替代。

**分段采集的原生 PPT。** 已知扫描有角度窗口时，在 CSV/TSV 末列命名 `scan_window`，逐行填写原始采集记录或审阅后的正整数段号（同段连续且至少 5 个点）。不依据峰形或任意阈值自动认定断点；若两侧均规则而中间跳步特别大，会要求确认，而不是跨空白画线。一个重复段号可明确声明整列是一次连续扫描。程序逐段寻峰、在整图上按候选结构筛查；只把每个已采段中距边界至少一个匹配容差的参考峰计入匹配或缺失，不自动拟合平移。每段是原生 XY 系列，工作簿中为相邻 X/Y 列，每点、原始顺序、段号和标签绑定均可核对。间隙未测，不是零强度或缺峰。同一计算 d 值含多个非等价 hkl 族时，报告保留 `hkl_families`，不在图上把一个代表值伪称唯一归属。带第三列不应误送当前仅接受单条双列扫描的 Origin 原生入口；不要为了交付 OPJU 自行丢弃段界或测量权重。

仅按组成自动筛选时，若没有受支持物相，Origin 流程不会以最高分候选冒充已定峰位写入 hkl 标签；可要求只画参考棒或另行指定经过审核的物相。

## 在 Origin 原生工程中标注

`origin_spectra` 的 XRD 编辑可直接给物相名或本地 CIF，自动取参考衍射线并在实验曲线上添加原生晶面标签。`tolerance` 为 2θ 容差（°），`prominence` 用曲线纵轴单位，`max_peaks` 默认 8，`min_intensity` 为相对强度百分比（默认 5）。

~~~json
{
  "technique": "XRD", "graph": "Graph1", "layer": 0, "dataset": "PanelData_B",
  "phases": ["Ag", "Ti"], "tolerance": 0.15, "prominence": 2, "max_peaks": 8
}
~~~

多物相时标签带物相前缀（如 `Ag (111)`、`Ti (10-11)`），单物相只写晶面指数。也可用 `"cifs": ["D:/data/sample.cif"]` 替代 `phases`；两者不能与手写 `references` 同时给出。只有单调扫描中唯一落在容差内的实验峰才添加标签，缺失峰、多候选或超出坐标范围列入 `pending`，结果保留 `review_required` 与自动生成的 `reference_source`。多物相峰位接近时：参考线按 `resolve`（默认 0.05°，可在编辑 spec、`match_peaks` 与 `identify --resolve` 中指定）聚簇，簇内多条线视为不可分辨重叠：不再整次报错，也不按几何最近静默选边，而是按“独立支持相之间的参考强度份额”加权，两相都有独立匹配峰时写一个复合原生标签（如 `Ag (311) + Ti (20-21)`，中性灰，`report["shared"]` 记录权重），只有一方有独立证据时记为该相单标签。峰位只作为参考差不参与权重，所以 77.45° 与 77.46° 结果一致。可分辨（> `resolve`）的两条线抢同一峰时永不共标：`unique` 模式记入 `pending`，仅当峰明显靠近其中一条时才归给它；`nearest` 模式取最近线并把其余列入 `pending`。`co_label: false` 时不写复合标签，只留 `pending`。标签按峰顶高度、标签宽度和相邻水平距离抬高避让；坐标上沿余量不足时整次修改停止。

先用 `phases` 或 `identify` 确认候选，再执行标注；不要仅凭单个峰位确认物相，也不要把未检出峰直接解释为某物种不存在。非晶载体不会给出本库的晶态衍射线。

## 原始扫描自动寻峰与候选物相

只要候选证据、不做 PPT/Origin 图时，可直接用原始两列表，不需要生成绘图规格：

```sh
python scripts/scientific_ppt.py --brief --execute --request "只分析这份 XRD 扫描，候选物相为 Ni，使用 Cu Kα，请列出观测峰与候选晶面的匹配证据，不画图。" --source scan.csv
```

第一列表头须标明 2θ 与度，第二列须标明实测强度或计数；一次只传一份不超过 8 MB、20,000 行数据的文本表。必须明确一组精确候选（多项用“、”分开）与一种辐射；不因缺少条件而默认铜靶、按元素扩大搜索、选工作表或从图中描点。简报按候选列有界的匹配示例、未解决峰数与共用反射数；同一命令可加 `--audit-json 新报告.json` 保存完整证据（不覆盖）。缺峰、共峰或评分都不是物相确证或含量。工程标注、已有项目原生图例和 PPT 图表是不同任务。

`origin_spectra.py identify` 直接读原始 XY 文本（升序或降序），在独立分析副本上寻峰，不改写原始数据：`find_xrd_peaks` 先估计背景（非对称最小二乘）与噪声（MAD），可选 Savitzky–Golay 平滑（`smoothing: "auto"` 自动选窗宽），按信噪比与确认阈值筛选峰，抛物线精修峰顶，给出半高宽、面积，并可检出重叠峰与肩峰（`include_shoulders`），宽峰按 `broad_fwhm` 标记低结晶度。`screen_peaks` / `identify_scan` 用 `xrd_library` 的参考线评估候选物相：`zero_shift` 仪器零点、`shift` 晶格偏移容差、`substrate` 基底峰单列、`top` 候选数，返回匹配/缺失/额外峰统计、覆盖率、择优取向提示与各候选分数；单个峰命中不会直接确证物相，未唯一确认时给出候选及依据。

```powershell
python scripts/origin_spectra.py identify scan.txt --phases Ag Ti --substrate Ti --radiation CuKa --zero-shift 0.05 --top 5 --output result.json
python scripts/origin_spectra.py identify scan.txt --composition "Ni&Fe-TiO2/Ti" --tolerance 0.25 --shift 0.15
```

YAML/JSON 规格可用 `--spec` 传入（`phases`、`cifs`、`composition`、`substrate`、`radiation`、`tolerance`、`shift`、`zero_shift`、`top`、`range`、`smoothing`、`include_shoulders`）。`match_peaks(..., zero_shift=, apex_refine=, resolve=0.05, co_label=True)` 供既有 Origin 标注路径复用零点偏移与峰顶精修；`identify`/`screen_peaks` 结果含 `shared_reflections`（每处多相重叠的观测峰、两线间距、归属类型、权重），候选的 `matched` 条目带 `shared_with`。

## 扩展与核验

- 新增 COD 结构：把 CIF（文件名即 COD 编号）放入本地目录（仓库内构建用 `work/spi-data/`，该目录不入 git），在 `tools/build_xrd_phases.py` 的 `NOTES` 中登记显示名、声明化学式与别名，再运行 `python tools/build_xrd_phases.py work/spi-data`（可加 `--output`、`--version`、`--checked`）重建 `assets/xrd/phases.json`。`from_cif` 会校验空间群与展开后的位点、化学计量比和晶胞大小，失败时跳过；同一 `(formula, space_group)` 只保留按文件名排序的第一个 CIF，输出顺序与内容可复现。缺 H 位点或位点重叠的旧条目（如部分 1930 年代氢氧化物、铁氧体卡片）会在这一步被拒绝，需换用该物相的其它 COD 条目。
- 本机授权数据：`import_library(inputs, output, previous)` 生成新快照，按 SHA-256 去重并拒绝重复 ID；快照可放在 `libraries` 列表或 `cifs` 路径引用。
- 核验：`tests/test_xrd_library.py` 覆盖资源来源、选相、布拉格位置、辐射换算、单/多物相标注参数与物相筛选排序；`tests/test_xrd_phase_coverage.py` 核对各材料族的必需物相、记录的来源/许可/SHA-256/`simulation` 标记、ID 与 `(formula, space_group)` 唯一性、别名约束、文件体积上限，以及本页覆盖清单与数据库一致；`tests/test_spectra_analysis.py` 用已知真值的合成扫描覆盖重叠峰/肩峰/宽峰/噪声、零点与晶格偏移、基底峰单列、多相共存、择优取向、晶面标签避让与参考棒图数组。真实 Origin 验证使用合成 XRD 曲线，在原生 OPJU 上写入 Ag 与 Ag+Ti 晶面标签并重开回读。

## 原始扫描到 Origin 工程（串联执行）

`scripts/xrd_pipeline.py` 把“原始 XY → 自动寻峰 → 候选物相证据 → Origin 原生工程（晶面标签 + 参考棒图）”一次完成。命令行：

```powershell
python scripts/xrd_pipeline.py scan.xy out.opju --composition "Ni&Fe-TiO2/Ti" --substrate Ti --max-peaks 8
```

- 组成/物相可用 `--composition`、`--phases`；自动筛选只取证据为 `supported` 的物相绘图标注，未得到支持物相时仅以最高分候选绘图并在报告里标 `plotted_phase_fallback: true`；`substrate` 物相单独灰色标注并在底部独立一行棒图。
- 未给 `tolerance` 时标签匹配用 `nearest`（平顶峰有两个局部极大），备选写入 `pending`；给 `tolerance` 时用 `unique`。`--resolve` 与 `--no-co-label` 在筛相和标注两步均生效。
- 已接受 `.xy/.csv/.tsv/.txt/.dat/.xlsx` 的 2θ（度）数值表作为原始扫描。Excel 当前标签和第一张表都不是样品身份。多表工作簿的只读候选筛查可用 `origin_spectra.py identify samples.xlsx --sheet "样品A" --phases LaB6 --radiation CuKa-doublet`；统一原始谱建图入口请提供仅含目标表的副本或该表导出的原始 XY，不会猜样品。Q、d-spacing、弧度横轴必须先显式转换。OPJU 是工程而非原始数值表，应使用既有工程编辑入口或先导出 X/Y；报告含 `peaks`、`candidates`、`selected_phases`、`plotted_phases`、`labels_added` 与中间文件路径。
- 统一入口：请求写成“读取原始 XRD 数据，自动识别物相并生成带晶面标注和参考棒图的 Origin 工程”会路由到 `origin_spectra` 并带 `parameters.xrd.steps`；执行时传入 `--source` 一个 JSON 规格（`{"screening": true, "scan": "scan.xy", "composition": "...", "substrate": ["Ti"], "max_peaks": 8}`）与 `--output x.opju --allow-host`，会通过 `xrd_pipeline.run` 串联完成。扫描文件与规格同目录时允许相对路径，其他路径须作为冻结源传入。
- 重叠峰（如 Ag (311) 与 Ti (20-21) 相差 0.028°）的联合归属见 `match_peaks` 的 `assign` 与 `shared` 结果；测试见 `tests/test_xrd_overlap.py`。

原始扫描默认按实际采集的角域（零点校正后）评估缺失强峰；至少三个独立非基底 hkl 才能列为 supported。同一反射附近的多个局部极大或双线不重复计证。自然语言可直接声明波长，如 “λ=1.78896 Å” 或 “波长 0.178896 nm”；有矛盾的声明会被拒绝。

**明确指定候选卡片，不等于限定元素组成。** 例如“从 XRD 原始数据自动寻峰，按内置参考卡片标注候选晶面，候选物相为 CuO，使用 Cu Kα 双线，生成 Origin 工程”（新 `.opju`，需授权 Windows OriginPro），或把末句换成“做成可编辑 PPT”（新目录，原生 XY 与工作簿，不是 Origin OLE）。两者都只查与该名称、化学式、别名或 COD ID 精确对应的已存记录：CuO 不会变成 Cu、Cu₂O 或含铜含氧的全库搜索。同化学式有多个晶型时，列出该化学式的候选记录；只要某一条时请给出 COD ID。未知名称不截短、不按元素补搜，内置计算棒谱也不冒充指定的 ICDD/JCPDS 商业卡。明确候选的 Origin 流程只把获得足够实测支持的候选交给原生标签与参考棒；无支持证据则在画图前停下。这仍不是物相确认或含量分析。新 OPJU 不是已嵌入 PPT 的对象；请勿把可编辑 XY 的验收当作 Origin OLE 双击写回。

**观测通道与计算通道。** 从原始扫描寻峰并交付候选晶面标注时，两个通道使用相同的 counts 单位，并不意味着都能充当实测曲线。例如 Rietveld 导出的 `Ycalc (counts)`、拟合强度或 `Yobs − Ycalc (counts)` 不能用来支持产生该模型的物相；请提供选定的 Yobs 实测扫描。编辑型 PPT 和这条内置参考卡片 Origin 交接均检查所选强度表头；不从曲线形状、文件名或理论卡片猜测观测历史。单独生成/比较理论参考谱的入口不变。

**采集条件先于候选标注。** 命名卡片的可编辑 PPT 与 Origin 交接要求源横轴注明 2θ **及度数单位**（如 `2θ (°)` 或 `two_theta_deg`）。只有 `Angle (deg)`、`X (deg)` 或无单位的 `2θ` 均不足；不要仅改表头来回避确认。若选中列的表头带有明确采集字段（如 `Observed counts [acquisition wavelength=0.154056 nm]` 或 `2θ (°) [incident radiation=Cu Kα1]`），它不得与请求的波长或单双线模型冲突。样品名、文件名和峰形不是辐射声明；没有该字段时仍需作者声明辐射条件。此检查不读取任意仪器文件元数据，不自动更换波长、换轴或确认物相。

**不要把一个宽峰配成一个确定的晶面。** 原始扫描中，若两个不同计算反射族都落在同一观测峰实际测得的半高左右边界内、同时满足位置容差，而且邻线没有独立的匹配极大值，峰表将该峰的 `hkl` 留空并列出 `possible_references`（各自的角度、d 和反射族）。这仅表示可能归属，不说明两者均已衍射，不拟合混合峰；不给这个峰写唯一的 PPT 标签，也不把另一可能反射列为确定缺峰。位置匹配器的原代表值仅作诊断。保留每个独立可分辨的峰；没有实测半高左右边界时不据此推定仪器分辨率。单个裸峰位清单不是这项原始扫描检查。
