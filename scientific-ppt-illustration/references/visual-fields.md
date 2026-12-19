# 已有计算结果与多物理场

用 `python scripts/origin_figures.py fields jobs.json prepared`，再用具备 Origin 的环境执行 `python scripts/origin_figures.py build prepared/request.json figure`。输入路径相对 JSON。只读取完成的结果，不运行求解器。CSV 需首行唯一列名、所有数据为有限实数。三维视图按需使用已有 PyVista 0.48.4、VTK、Pillow 环境，VASP 使用 pymatgen，NEB 结构使用 ASE。Origin 数据图保留可编辑数据，三维视图在 PPT 内为 PNG，派生网格 VTP 可用 ParaView 打开。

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

- average 沿晶格方向 0、1、2 对另外两轴取面平均。横坐标为相对首个采样面法向距离，单位 Å。slice 用从零开始的采样序号。斜切面请用 section。CHGCAR 除以晶胞体积，channel 默认为 total，自旋差取 diff。subtract 使用同格式、同通道和相同物理网格，按主场减去所有参考场。需确认组分位置、参考电势和单位匹配。Cube 用 format=cube，quantity 明确物理量与单位，长度单位沿用 cube_data 选项。
- 功函数由指定真空窗均值减去同参考费米能，fields.json 记录窗内极差，先确认平台平坦。ACF.dat 默认绘制电子数，指定逐原子 valence 数组才计算净电荷 ZVAL 减电子数。
- neb 能量相对首点，仅报告采样点势垒。structures 可省，给出时须逐点同序，构型采用相同视角和尺度。默认显示首、最高、末态，可用 show 指定索引。descriptor 要求完整等距网格，不插值。二维矩阵的量名和单位须在图注中注明。
- free_energy、bands、dos、pdos 沿用 [专业分析](origin-research.md) 配置。多电位或多路径用已计算好的各列作为 paths，不推定电子数或参考电位。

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
| profile | line 为两端点坐标，segments 默认 200，axes 为距离和标量或有向切向分量标题。按采样距离梯形积分，结果单位为纵轴单位乘长度单位 |

section 和 surface 也可读上述体数据。默认平行投影，view 可选 xy、xz、yz、iso，size 为像素宽高，cmap 为色表。多时刻按 frames 顺序供图，固定世界 bounds 和色限 clim。加 duration_ms 才输出 GIF 预览，长序列优先逐帧 PNG。图稿需标明时刻、方向和单位。
