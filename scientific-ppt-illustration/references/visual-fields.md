# 已有计算结果与多物理场

用 `python scripts/origin_figures.py fields jobs.json prepared`，再用具备 Origin 的环境执行 `python scripts/origin_figures.py build prepared/request.json figure`。输入路径相对 JSON。只读取完成的结果，不运行求解器。CSV 需首行唯一列名、所有数据为有限实数。三维视图按需使用已有 PyVista 0.48.4、VTK、Pillow 环境，VASP 使用 pymatgen，NEB 结构使用 ASE。Origin 数据图保留可编辑数据，三维视图在 PPT 内为 PNG，派生网格 VTP 可用 ParaView 打开。

**从一个已有 VTK profile 直接出图，不开 Origin。** 例如“按多物理场配置，沿指定线段采样并计算积分，输出可编辑的 PPT 曲线，不启动 Origin。”统一入口 `scientific_ppt.py --brief --execute --request … --source jobs.json --output 新目录` 可直接写出原生 XY 图、嵌入工作簿及现有数值报告；也可保留 `--assemble`。配置应只含指定的一个 profile，网格位于其目录内；不用另写组图清单。禁止桌面的请求不接受 `--allow-host` 或额外修改、导出。普通 Origin 工程编辑和显式宿主请求仍走各自入口。

```json
{"jobs":[
  {"id":"charge","mode":"average","format":"chgcar","source":"CHGCAR","subtract":["A/CHGCAR","B/CHGCAR"],"axis":2},
  {"id":"potential","mode":"average","format":"locpot","source":"LOCPOT","axis":2,"vacuum_A":[16,19],"fermi_eV":-3.25},
  {"id":"elf","mode":"slice","format":"elfcar","source":"ELFCAR","axis":2,"index":8},
  {"id":"sites","mode":"sites","format":"bader","source":"ACF.dat","radius":0.5},
  {"id":"path","mode":"neb","source":"path.csv","coordinate":"Distance (Å)","energy_eV":"Energy","structures":["00/POSCAR","01/CONTCAR","02/POSCAR"]},
  {"id":"alloys","mode":"descriptor","source":"map.csv","x":"E1","y":"E2","z":"Eads","axes":["E1 (eV)","E2 (eV)"]}
]}
```

- average 沿晶格方向 0、1、2 对另外两轴取面平均。横坐标为相对首个采样面的法向距离，单位 Å。slice 用从零开始的采样序号。正交面导出 Origin 矩阵，斜晶面按原始笛卡尔位置生成 VTP 和正视 PNG，保留实际夹角。任意空间切面请用 section。
- CHGCAR 除以晶胞体积。average 和 slice 在字段 integral_e 记录全晶胞网格积分。channel 默认为 total，共线自旋差取 diff，非共线选择 diff_x、diff_y 或 diff_z。双自旋 LOCPOT 和 ELFCAR 明确选 spin_up 或 spin_down，功函数仅用于单一总势。subtract 使用同格式、同通道和相同物理网格，按主场减去所有参考场。需确认组分位置、参考电势和单位匹配。Cube 用 format=cube，quantity 明确物理量与单位，长度单位沿用 cube_data 选项。
- 功函数由指定真空窗均值减去同参考费米能，fields.json 记录窗内极差，先确认平台平坦。ACF.dat 默认绘制电子数，指定逐原子 valence 数组才计算净电荷 ZVAL 减电子数。
- neb 能量相对首点，仅报告采样点势垒。structures 可省，给出时须逐点同序，构型采用相同视角和尺度。默认显示首、最高、末态，可用 show 指定索引。descriptor 要求完整等距网格，不插值。二维矩阵的量名和单位须在图注中注明。
- free_energy、bands、dos、pdos 沿用 [专业分析](origin-research.md) 配置。多电位或多路径用已计算好的各列作为 paths，不推定电子数或参考电位。

## 多路径 NEB

```json
{"jobs":[{"id":"competition","mode":"neb","reference_eV":-108.5,
  "axes":["Distance (Å)","Relative energy (eV)"],
  "paths":[
    {"name":"Bridge","source":"bridge.csv","coordinate":"Distance","energy_eV":"Energy"},
    {"name":"Hollow","source":"hollow.csv","coordinate":"Distance","energy_eV":"Energy"}
  ]}]}
```

每条曲线使用自己的原始横坐标和采样点数，可分别给出 structures 和 show。多路径必须给出同一参考能 reference_eV。先核对原子组成、能量基准与距离单位。VTST 格式用 format=vtst 读取 neb.dat 前三列的连续图像编号、距离和能量。常见 neb.dat 已各自减去起点能量，只有确认零点相同时才可直接用 reference_eV=0 比较。

fields.json 的 sampled_forward_eV、sampled_reverse_eV 分别以最高采样点减首、末态。sampled_peaks 逐个记录内部峰及其相邻局部谷底或端点的正反势垒，等高峰顶保留整个区间。单调曲线没有内部峰。图中仅连接采样点，不拟合过渡态，需另行核对收敛性。

## 已完成 NEB 的逐原子追踪

对固定晶胞且共线自旋的 VASP 路径，fields 的任务可直接给出按图像顺序排列的 outcars 列表及逐原子的 species 列表。每份文件末尾 4 MiB 需包含完整的末次晶格、位置、energy(sigma->0)、磁矩投影和作业完成记录。也可用 source 指向提取后的 JSON，每帧含 cell_A、species、positions_A、energy_eV、moment_muB。

```json
{"mode":"neb_projection","id":"hop","source":"fe31.json","site":8,
 "match":"nearest","max_jump_A":1.0,"neighbors":4,"show":[0,2,4],
 "shell":18,"guides":4,"eye":[1,0.25,0.24],"up":[0,1,-1]}
```

site 从 1 开始，show 从 0 开始。默认 match=order 保留输入顺序。同种元素重排且相邻构型位移足够小时可用 nearest，在周期边界下逐帧做最近邻匹配，拒绝重复指派、等距歧义和超过 max_jump_A 的跳跃。检查 fields.json 中的索引及展开坐标，不适用于需要猜测原子交换的路径。路径长度为相邻构型全部原子的位移向量合并后取欧氏范数再累加，不做质量加权。

除能量图外，还输出目标原子的局域磁矩与最近 neighbors 个不同原子的平均距离。每个原子仅计一个最小镜像，小晶胞的多重等价配位不适用。show 省略时只输出数值；启用时，shell 固定最高采样点附近的原子子集。guides 与 neighbors 设为同一值可显示计入平均距离的线段。每个构型另存 VTP 点集。作业完成不等于力收敛，使用前核对计算设置。

## VTK 视图

```json
{"jobs":[
  {"id":"flow","mode":"streamlines","source":"flow.vtu","field":"U","seeds":[[0,0,0],[0,1,0]],"length":5,"radius":0.02,"quantity":"Speed (m/s)"},
  {"id":"heat","mode":"section","frames":["a.vti","b.vti"],"field":"T","quantity":"T (K)","normal":[0,0,1],"origin":[0,0,2],"clim":[290,340],"bounds":[0,5,0,5,0,5],"view":"xy","duration_ms":500}
]}
```

使用求解器导出的单网格 VTK、VTU、VTP、VTI、VTS、VTR。field 选点数据，cell_to_point 为 true 才将单元数据转到点。标量可为温度、电势、浓度、等效应力等，矢量可为速度、电场、通量、位移等，着色用模长。quantity 标明单位。坐标、半径、长度均沿用输入单位。

| mode | 参数与用途 |
| --- | --- |
| section | normal 和 origin 定义世界坐标切面 |
| boundary | 外表面着色 |
| surface | isovalues 数组抽取等值面，color_by 可用另一点标量着色。可用于电荷等值面上的静电势或已导出的费米等能面 |
| arrows | factor 设矢量长度比例，stride 设点采样步长 |
| streamlines | seeds、length、radius 控制种子、最大长度和管半径 |
| sites | radius 设点位球半径 |
| profile | line 按起点、终点顺序给两个 XYZ 坐标，segments 默认为 200，axes 标明距离及物理量单位。按直线弧长作梯形积分，结果单位为纵轴单位乘网格坐标单位 |

section 和 surface 也可读上述体数据。默认平行投影，view 可选 xy、xz、yz、iso，size 为像素宽高，cmap 为色表。矢量切片和流线先插值各分量再取模，箭头保留量值比例，零矢量不绘制。多时刻按 frames 顺序供图，frame_labels 可逐帧标明时刻。未给世界 bounds 或色限 clim 时预读序列统一范围，均给定时直接渲染。clipped_points 记录几何顶点中超出色限的数量。加 duration_ms 才输出 GIF 预览，长序列优先逐帧 PNG。图稿需标明时刻、方向和单位。

### 路径积分的方向与单位

profile 将坐标与连续物理量转换为双精度后采样。标量采用沿线数值，矢量投影到起点指向终点的单位向量。反转端点时标量积分保持不变，有向矢量积分变号。fields.json 的 length 沿用原网格长度单位，component 标明 scalar 或 tangential。修改坐标轴标题不会换算物理量。若坐标用毫米、电场用 V/m，积分单位为 V·mm/m，需乘 0.001 才是伏特。

仅适用于连续量。整数编码的相、晶粒或材料标签不应插值。数据文件自身量化掉的空间精度无法通过双精度采样恢复。复杂场应增加 segments 检查数值收敛。

可用 test_visual_fields.py 的 test_profile_large_offset_integer_field_and_direction 复验。对从 10⁸ m 到 10⁸ + 1 m 的路径，线性标量从 0 V 增至 1 V，四段积分为 0.5 V·m。常矢量 (2, 3, 0) m/s 沿正、负 x 方向积分分别为 2 和 −2 m²/s。

## 公开计算结果复验

1. 下载 pymatgen-core 的 [CHGCAR.nospin.gz](https://raw.githubusercontent.com/materialsproject/pymatgen-core/c5f34ca05754951368102937ff3ca3282d848895/test-files/io/vasp/outputs/CHGCAR.nospin.gz) 和 [CHGCAR.spin.gz](https://raw.githubusercontent.com/materialsproject/pymatgen-core/c5f34ca05754951368102937ff3ca3282d848895/test-files/io/vasp/outputs/CHGCAR.spin.gz)。在 fields 的 jobs 数组分别使用 `{"id":"charge","mode":"average","source":"CHGCAR.spin.gz","format":"chgcar","axis":2}`，按样本更改 id 和 source。对自旋样本另做一项 `"channel":"diff"`。
2. 两个文件的总密度全晶胞积分均约为 1 e。解压各文件，使用 ASE 的 `VaspChargeDensity(path).chg[-1].mean(axis=(0,1))` 对比输出 CSV 第二列，自旋差改用 chgdiff。三组数据在本机与 ASE 对照时最大绝对差约 2.8×10⁻¹⁷ e/Å³。
3. 依次读取 [pymatgen 的 neb1](https://github.com/materialsproject/pymatgen/tree/349ab92fdd819c52a5f55a5226ab8dd958fe07af/test-files/io/vasp/fixtures/neb_analysis/neb1/neb) 中 00 至 04 子目录各 OUTCAR 的末次 energy(sigma->0)。将图像编号和该能量写入两列 Image,Energy 的 neb.csv。用 `{"id":"sample","mode":"neb","source":"neb.csv","coordinate":"Image","energy_eV":"Energy"}` 生成采样曲线。最高点编号为 2，正向势垒为 0.32520181 eV，反向为 0.32625277 eV。这里使用离散图像序号作为横坐标，不能将其标成距离。

**NEB 列与单位：** 每条路径只读取明确选择的坐标列与能量列用于计算；不会把相邻的力、残差或不确定度当作路径能量。若 CSV 表头明确标明 eV 或 meV，先将各自能量换算为 eV，再减共同的 `reference_eV`；`sampled_*_eV` 始终用 eV。图上显示单位与计算分开，明确的 eV/meV 纵轴、Å/nm 距离横轴按所标单位写入图表。不同横坐标标签请在 `axes` 明确共同尺度；图像序号不是长度。原有无单位的 `energy_eV: "E"` 仍表示调用方声明该列是 eV，不据数值大小猜测单位。显式冲突、未知的单位标签或每原子/每摩尔量，不混用。每个 `fields.json → results.path_source_bindings` 项记录输入文件 SHA-256、两列名称、显示单位及换算因子，便于和原始列核对。

**单元场的线剖面。** `mode: "profile"` 显式使用 `cell_to_point: true` 时，选定的整型标量或矢量单元数据先在内存中转为双精度，再执行原有 VTK 单元到点的平均和路径采样。相邻单元为 0 V 与 1 V 时，中间节点不应因文件以整数保存而被舍入成 1 V。积分和 PPT 工作簿使用同一组剖面样本；不改原网格、其他通道、采样方向或单位。无法以双精度精确表示的原始整数需另行确认，不静默损失原值。
