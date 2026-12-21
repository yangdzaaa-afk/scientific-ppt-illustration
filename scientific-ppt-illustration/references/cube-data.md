# 有来源记录的单标量 Cube 数据

`scripts/cube_data.py` 是纯标准库的有限 Gaussian Cube 文本读取器，不运行 Gaussian，也不独立确认输入场的科学结论。适用于已有标量场的切片或后续几何可视化。它不推断电荷密度、势能、轨道或标量单位；文件注释只作为来源内容保存。

```python
from cube_data import read_cube

cube = read_cube('user-field.cube', scalar_unit='user-supplied unit')
sample = cube.interpolate_world((1.2, 2.3, 3.4))  # world length: angstrom
section = cube.axis_slice('z', 5)
u, v, values = section.rectilinear_data()          # only if local axes are orthogonal
```

## 支持范围与单位选择

支持两行注释、原子行、三个非零网格计数和每个网格点一个标量。NVAL 可省略或显式为 1。负 NATOMS 的轨道格式仅在紧随原子行的 dataset header 明确声明一个非负轨道编号时接受，编号保存在 `CubeData.dataset_ids` 与 metadata 中；多个轨道、数据集计数与编号数量不一致、额外数据、截断数据、混合网格计数正负号与非有限值均明确拒绝。无原子的 NATOMS=0 是本读取器允许的有限扩展，不保证其他软件支持。

单位存在格式方言差异，不能单凭负网格计数无条件判定 Å：

- [Gaussian 官方 cubegen 文档](https://gaussian.com/cubegen/) 说明常规输出使用原子单位，并明确 N1 为最慢变化、N3 为最快变化；文档中负 N1 的单位开关位于生成器输入约定，不能直接等同于输出文件单位。
- [Paul Bourke 的 Cube 格式说明](https://paulbourke.net/dataformats/cube/) 描述常见的“正计数为 Bohr、负计数为 Å”约定。
- [h5cube 格式说明](https://h5cube-spec.readthedocs.io/en/latest/cubeformat.html) 明确其不是 Gaussian 官方规范，采用输出始终为 Bohr 的规则，说明负号不应自动作为输出单位标志。

因此，`read_cube()` / `parse_cube()` 的 `length_unit=None` 对全正计数默认 Bohr；全负计数要求显式传 `length_unit='angstrom'` 或 `'bohr'`。全正计数也允许根据生产者的明确记录覆盖单位；覆盖选择和来源单位进入 metadata。三个计数必须同号，读取后 `.counts` 取绝对值。原点、步进向量和原子坐标统一转换到 Å，转换常数固定为 `BOHR_ANGSTROM=0.529177210903`。

**标量数值保持原样。** 坐标长度转换不等于把密度从 Bohr⁻³ 转为 Å⁻³；需要转换数值时由调用方根据明确的量纲处理。`scalar_unit` 只是用户给定的标签，不是读取器验证出的单位。

## 仿射网格与取值

`.origin` 和 `.grid_vectors` 使用真实三维世界坐标，不把网格强行正交化。整数索引 `(i,j,k)` 对应：

```text
world = origin + i*grid_vectors[0] + j*grid_vectors[1] + k*grid_vectors[2]
flat  = (i*Ny + j)*Nz + k
```

数据以 x 外层、y 中层、z 内层保存。`.value(i,j,k)` 只接受有效整数索引；`.index_to_world()` 和 `.world_to_index()` 支持分数索引和完整仿射逆变换。零长度、线性相关或数值近相关的三向量拒绝。`.interpolate_world(point)` 在索引网格中做三线性插值，不周期包裹、不外推，也不把插值当成新的计算结果；仅允许边界反变换造成的微小舍入误差。样点范围到每轴 `count-1`，不是到 `count`。

所有角点及其沿各非单例轴向内的相邻样点，还必须在浮点世界坐标中保持可区分，并在逆变换后达到 `1e-6` 网格步长内的误差。巨大原点或其他轴的偏移让小步长塌缩时，读取器拒绝该几何，不静默移动原点或改变输入数据。

`.axis_slice(axis,index)` 返回 `Slice2D`，`values[v_index][u_index]` 与另外两根网格轴一一对应。`u`、`v` 是从切片原点起算的沿轴物理距离；`basis_u`、`basis_v` 是单位世界向量，`.world(u_distance,v_distance)` 保留完整帧。即便二维局部轴正交，它们也不能直接改名为世界 X/Y。非正交切片的 `.rectilinear_data()` 明确报错；应带 origin/basis 绘制斜网格，或按明确重采样策略生成另一个二维矩形场，不能忽略剪切。

## 来源与预算

`.metadata` 保存原始字节 SHA-256、原始 header 文本、注释、原子序数/核电荷/原始和转换后坐标、来源原点/向量、单位选择、采样顺序和标量标签。核电荷不等于形式电荷或氧化态；不会仅由距离补化学键。源文件始终只读，UTF-8 BOM 与换行仍计入原始哈希。

默认预算为 `max_voxels=2000000`、`max_atoms=100000`、`max_bytes=64000000`；声明的数据总数在读标量前检查，数值必须恰好匹配，第一枚额外 token 即拒绝。文件读取最多 `max_bytes+1` 字节。纯文本解析也遵守字节预算；三维位置接口只读取预期坐标数量加一项，以免无界物化输入。

不支持无头任意点列表、二进制 Cube、生产者特有额外尾注释、多个轨道和重排数据顺序。读取成功与解析测试仅证明有限格式、坐标及来源处理，不证明该数据来自合格的实验或计算，也不替代最终 PowerPoint/科学图形检查。
