# Fe₃₁ 空位迁移路径与局域磁矩

五个图像来自同一条固定晶胞的 Fe₃₁ NEB 路径。上排展示初态、能量最高的采样点和末态，下排比较相对能量、迁移原子与四个最近邻的平均距离、该原子的 VASP 局域投影磁矩。橙色标出同一 Fe 原子，蓝灰色深浅表示视图深度。细线标出距离测量对象，不表示化学键。

以初态第 8 个原子为例，末态的 OUTCAR 将它排在第 1 行。逐对应用周期最小镜像和同种元素最近邻匹配后，该原子的净位移为 2.451 Å。横轴为全体系相邻构型的笛卡尔距离累加，终点为 2.999 Å。两种距离含义不同。最高采样点编号为 02，相对能量为 0.3252 eV，四近邻平均距离从 2.511 Å 缩短到 2.392 Å，投影磁矩从 2.603 增至 2.761 μB。这是同一组构型上的伴随变化，不能推出因果关系。数值取自已完成计算，不额外拟合鞍点。

## 复现

从仓库根目录运行，第一步使用具备 ASE、PyVista 和 VTK 的环境，第二步使用可调用 OriginPro 与 PowerPoint 的 Windows 环境。输出目录需要是新路径。

```sh
python docs/gallery/df-study/prepare.py work/fe-neb
python scientific-ppt-illustration/scripts/origin_figures.py build work/fe-neb/request.json work/fe-neb-figure
```

[配置](path.json)指向[精简后的五帧数据](fe31.json)。输出包含 3 个可单独读取的局部构型 VTP 点集、PNG 及 3 个数值图数据表。Fe_sites.csv 逐帧保留原编号、匹配编号、展开坐标和磁矩。VTP 中 initial_site_1based 是初态编号，tracked_site 标识迁移原子。各视图采用同一组近邻、相同尺度和视角。球半径仅用于显示，网格坐标单位为 Å。

## 来源与许可

[Materials Project / pymatgen 的 neb1/neb](https://github.com/materialsproject/pymatgen/tree/349ab92fdd819c52a5f55a5226ab8dd958fe07af/test-files/io/vasp/fixtures/neb_analysis/neb1/neb) 提供 [00](https://raw.githubusercontent.com/materialsproject/pymatgen/349ab92fdd819c52a5f55a5226ab8dd958fe07af/test-files/io/vasp/fixtures/neb_analysis/neb1/neb/00/OUTCAR)、[01](https://raw.githubusercontent.com/materialsproject/pymatgen/349ab92fdd819c52a5f55a5226ab8dd958fe07af/test-files/io/vasp/fixtures/neb_analysis/neb1/neb/01/OUTCAR)、[02](https://raw.githubusercontent.com/materialsproject/pymatgen/349ab92fdd819c52a5f55a5226ab8dd958fe07af/test-files/io/vasp/fixtures/neb_analysis/neb1/neb/02/OUTCAR)、[03](https://raw.githubusercontent.com/materialsproject/pymatgen/349ab92fdd819c52a5f55a5226ab8dd958fe07af/test-files/io/vasp/fixtures/neb_analysis/neb1/neb/03/OUTCAR)、[04](https://raw.githubusercontent.com/materialsproject/pymatgen/349ab92fdd819c52a5f55a5226ab8dd958fe07af/test-files/io/vasp/fixtures/neb_analysis/neb1/neb/04/OUTCAR) 号 OUTCAR 数据。元素依据同一目录下的 POSCAR 和 CONTCAR。按项目 [MIT 许可](../pymatgen-LICENSE.txt) 保留版权声明。此处只重排原文件末次离子步的晶格、位置、energy(sigma->0) 和 magnetization (x) 表内的逐原子 tot，保留源文件打印精度。后者为投影量，不能代替全晶胞磁矩。

可选核对时，将原文件按 00/OUTCAR 至 04/OUTCAR 放在同一目录，准备命令追加 `--verify-raw 原文件目录`。脚本核对每份文件最后 32768 字节的 SHA-256 和提取值。
