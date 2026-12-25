# XRD 物相库、参考谱与晶面标注

内置物相库 `assets/xrd/phases.json`（schema `spi-powder-1`，2026-12-25 版，86 个物相，约 0.27 MB）保存开放晶体结构的最小表示：分数坐标、晶胞、空间群、声明化学式、d–I–hkl 线表、COD 编号、来源 URL、CC0-1.0 许可与 CIF 的 SHA-256。线表统一按 Cu Kα₁ 缓存；其他辐射按所选波长用晶胞与位点重新计算。

数据来自 Crystallography Open Database（COD）公开发表的结构。每条记录标明为 `simulation`：衍射线由 pymatgen 依据已发表晶体结构计算，**不是 ICDD PDF 卡片**，不提供也不推断 PDF 编号。来源、文献与许可保留在 `source` 与 `citation` 字段中，完整结构可由同一 COD 编号复核。用户自有的标准卡片、授权 PDF 数据或实验参考谱通过 `import_library` 以 `licensed-card`、`experimental-reference` 或 `calculated-reference` 导入本机快照，必须带引用说明；不得打包分发无再分发权限的数据。

## 覆盖范围

- 单质金属与碳：Ag、Al、Au、Bi、Co、Cr、Cu、Fe、Ir、Mg、Mn、Mo、Nb、Ni、Os、Pb、Pd、Pt、Rh、Ru、Si、Sn、Ta、Ti、V、W、Zn、C（石墨）
- 氧化物与氢氧化物：CuO、Cu₂O、Ag₂O、AgO、NiO、CoO、Co₃O₄、Fe₂O₃（赤铁矿）、Fe₃O₄（磁铁矿）、MnO₂（软锰矿）、ZnO、SnO₂、CeO₂、RuO₂、IrO₂、TiO₂（金红石/锐钛矿/板钛矿）、Bi₂O₃、MoO₃、WO₃、Al₂O₃、Er₂O₃、SiO₂（α-石英）、MgO、Mg(OH)₂、Ni(OH)₂、FeOOH（feroxyhyte、lepidocrocite）、MgAl₂O₄ 尖晶石、BaTiO₃、SrTiO₃、LiFePO₄、CaCO₃、CaF₂
- 合金与金属间化合物：Cu₃Sn、Cu₆Sn₅（单斜/六方）、CuBi、CuNi、CuPd（fcc/B2）、CuAu（L1₀）、Cu₃Au/Cu₃Pd（L1₂）、ZnCu、FeNi、FeNi₃、NiPt、CoPt
- 其他：TiN、TiC、SiC（3C）、Ni₂P、MoS₂、MoSe₂、ZnS（闪锌矿）、KCl、NaCl

晶型与化学计量比不同分列（如三种 TiO₂、两种 Cu₆Sn₅、B2 与 fcc 的 CuPd）。族组成相近但数据库无真实结构的物相不会凭空生成。

## 命令行

```powershell
python scripts/xrd_library.py list --search Ag
python scripts/xrd_library.py lines Ag Ti --radiation CuKa --range 20 80 --min-intensity 5 --max-peaks 6 --output refs.json
python scripts/xrd_library.py lines --cif D:/data/Ag.cif --range 20 80
python scripts/xrd_library.py identify peaks.json --composition AgTiCu --tolerance 0.25 --top 5
```

`radiation` 可用 `CuKa`、`CuKa1`、`CuKa2`、`CoKa`、`MoKa` 或 0.05–5 Å 的波长，`CuKa-doublet` 等后缀输出双线。`peaks.json` 为 `[{"angle": 38.146, "intensity": 100}, ...]`。定位和强度仅供检索；最终判断还必须对照样品组成、全部实验峰、非晶相和实验条件。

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

`origin_spectra.py identify` 直接读原始 XY 文本（升序或降序），在独立分析副本上寻峰，不改写原始数据：`find_xrd_peaks` 先估计背景（非对称最小二乘）与噪声（MAD），可选 Savitzky–Golay 平滑（`smoothing: "auto"` 自动选窗宽），按信噪比与确认阈值筛选峰，抛物线精修峰顶，给出半高宽、面积，并可检出重叠峰与肩峰（`include_shoulders`），宽峰按 `broad_fwhm` 标记低结晶度。`screen_peaks` / `identify_scan` 用 `xrd_library` 的参考线评估候选物相：`zero_shift` 仪器零点、`shift` 晶格偏移容差、`substrate` 基底峰单列、`top` 候选数，返回匹配/缺失/额外峰统计、覆盖率、择优取向提示与各候选分数；单个峰命中不会直接确证物相，未唯一确认时给出候选及依据。

```powershell
python scripts/origin_spectra.py identify scan.txt --phases Ag Ti --substrate Ti --radiation CuKa --zero-shift 0.05 --top 5 --output result.json
python scripts/origin_spectra.py identify scan.txt --composition "Cu&Ag-TiO2/Ti" --tolerance 0.25 --shift 0.15
```

YAML/JSON 规格可用 `--spec` 传入（`phases`、`cifs`、`composition`、`substrate`、`radiation`、`tolerance`、`shift`、`zero_shift`、`top`、`range`、`smoothing`、`include_shoulders`）。`match_peaks(..., zero_shift=, apex_refine=, resolve=0.05, co_label=True)` 供既有 Origin 标注路径复用零点偏移与峰顶精修；`identify`/`screen_peaks` 结果含 `shared_reflections`（每处多相重叠的观测峰、两线间距、归属类型、权重），候选的 `matched` 条目带 `shared_with`。

## 扩展与核验

- 新增 COD 结构：把 CIF 放入本地目录，更新 `tools/build_xrd_phases.py` 中的显示名与别名后重建 `assets/xrd/phases.json`。`from_cif` 会校验空间群与展开后的位点、化学计量比和晶胞大小，失败时跳过。
- 本机授权数据：`import_library(inputs, output, previous)` 生成新快照，按 SHA-256 去重并拒绝重复 ID；快照可放在 `libraries` 列表或 `cifs` 路径引用。
- 核验：`tests/test_xrd_library.py` 覆盖资源来源、选相、布拉格位置、辐射换算、单/多物相标注参数与物相筛选排序；`tests/test_spectra_analysis.py` 用已知真值的合成扫描覆盖重叠峰/肩峰/宽峰/噪声、零点与晶格偏移、基底峰单列、多相共存、择优取向、晶面标签避让与参考棒图数组。真实 Origin 验证使用合成 XRD 曲线，在原生 OPJU 上写入 Ag 与 Ag+Ti 晶面标签并重开回读。

## 原始扫描到 Origin 工程（串联执行）

`scripts/xrd_pipeline.py` 把“原始 XY → 自动寻峰 → 候选物相证据 → Origin 原生工程（晶面标签 + 参考棒图）”一次完成。命令行：

```powershell
python scripts/xrd_pipeline.py scan.xy out.opju --composition "Cu&Ag-TiO2/Ti" --substrate Ti --max-peaks 8
```

- 组成/物相可用 `--composition`、`--phases`；自动筛选只取证据为 `supported` 的物相绘图标注，未得到支持物相时仅以最高分候选绘图并在报告里标 `plotted_phase_fallback: true`；`substrate` 物相单独灰色标注并在底部独立一行棒图。
- 未给 `tolerance` 时标签匹配用 `nearest`（平顶峰有两个局部极大），备选写入 `pending`；给 `tolerance` 时用 `unique`。`--resolve` 与 `--no-co-label` 控制重叠峰的归属与复合标签。`--resolve` 与 `--no-co-label` 控制重叠峰的归属与复合标签。
- 已接受 `.xy/.csv/.tsv/.txt/.dat/.xlsx/.opju` 作为原始扫描；报告含 `peaks`、`candidates`、`selected_phases`、`plotted_phases`、`labels_added` 与中间文件路径。
- 统一入口：请求写成“读取原始 XRD 数据，自动识别物相并生成带晶面标注和参考棒图的 Origin 工程”会路由到 `origin_spectra` 并带 `parameters.xrd.steps`；执行时传入 `--source` 一个 JSON 规格（`{"screening": true, "scan": "scan.xy", "composition": "...", "substrate": ["Ti"], "max_peaks": 8}`）与 `--output x.opju --allow-host`，会通过 `xrd_pipeline.run` 串联完成。扫描文件与规格同目录时允许相对路径，其他路径须作为冻结源传入。
- 重叠峰（如 Ag (311) 与 Ti (20-21) 相差 0.028°）的联合归属见 `match_peaks` 的 `assign` 与 `shared` 结果；测试见 `tests/test_xrd_overlap.py`。
