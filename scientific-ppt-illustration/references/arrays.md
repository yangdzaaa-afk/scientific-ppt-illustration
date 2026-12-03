# 程序化阵列与颗粒分布

只在重复单元、沿路径排列或概念颗粒分布需要可复现参数时读取。本模块生成二维位置、朝向和尺度，再由调用方选择对应的原生几何。它不是晶体学结构生成器，不以随机颗粒位置替代实测分布、原子坐标、负载量或计算结果。

## 先生成位置，再绘制

`scripts/instance_arrays.py` 只依赖标准库，返回不可变 `Pose(x,y,rotation,scale)`；坐标采用共同模型单位，与 Canvas 联用时为 90 逻辑 px/in，正角沿屏幕顺时针。各函数都在返回前检查数量预算和有限参数：

- `rectangular_array(rows,columns,pitch=(dx,dy),origin=(x,y),rotation=0,scale=1,max_instances=2000)` 按行返回规则矩形点阵。单元旋转不旋转整个点阵。
- `hex_lattice(rows,columns,pitch=40,origin=(0,0),...)` 返回交错的三角点阵，每行固定数量，奇数行右移半个横向节距，行距为 `sqrt(3)/2*pitch`。这里只规定中心间距，不推断元素、键级或晶格参数。
- `radial_array(count,radius,center=(0,0),start_deg=0,orientation='radial',rotation_offset=0,scale=1,...)` 在完整圆周均布。`orientation` 可选 `radial`、`tangential` 或 `fixed`；固定方向只用 `rotation_offset`。
- `path_array(points,count,include_end=True,scale=1,rotation_offset=0,max_points=10000,...)` 沿开放二维折线的累计弧长均布，旋转沿局部切线。在内部折点使用前进线段方向；终点使用末段方向，不自动平滑折角。`include_end=False` 不放置最后端点，间距为总长除以数量。`max_points` 至少为 2；输入最多读取预算加 1 个点，超出即拒绝，坐标对也最多读取 3 项来检查长度。需要平滑曲线时先按最终尺寸合理采样，不能把折线插值称为精确贝塞尔弧长。

## 有限预算的概念颗粒分布

`pack_disks(count,bounds=(left,top,width,height),radius_range=(min,max),min_gap=0,seed=0,max_attempts=10000,max_instances=2000)` 返回 `DiskPose(x,y,radius)` 元组。圆盘必须完整位于矩形内部，任意两圆的圆周最短间隙至少为 `min_gap`。所有候选半径都应能装进该矩形。

使用局部随机发生器，不修改全局随机状态；同一输入和种子可重现。达到 `count` 才成功返回，耗尽 `max_attempts` 时抛出 `PackingError`，其中包含 `requested`、`placed`、`attempts`，不返回不完整结果冒充成功。预算失败不证明数学上一定无解；可调整数量、半径、间隙、范围或尝试预算。拒绝采样得到的是概念排布，其接受的尺寸分布可能因拥挤程度而偏置，不是粒径分布的统计模型或最优堆积求解器。

## 生成可编辑原生实例

`instantiate(canvas,name,poses,factory,max_instances=2000,estimated_shapes_per_instance=1,max_shapes=20000)` 先物化和检查全部姿态与实例预算，再调用 `factory(canvas,name,x,y,rotation,scale)`。factory 每次必须在开始时的当前页新建并返回唯一顶层 shape 或 group，不能修改既有对象、其他幻灯片或 `canvas.slide`，不能改变幻灯片列表。多部件单元先在 factory 内分组，再返回该组。

```python
from instance_arrays import pack_disks, instantiate

disks = pack_disks(24, bounds=(80,150,420,240), radius_range=(5,12),
                   min_gap=4, seed=224, max_attempts=6000)

def particle(canvas, name, x, y, rotation, scale):
    # 此 factory 的基础圆半径是 1，scale 即最终半径。
    return canvas.ellipse(name, x-scale, y-scale, 2*scale, 2*scale, 'AEBBC5')

group = instantiate(canvas, 'Conceptual metal particles',
                    [disk.pose(base_radius=1) for disk in disks], particle)
```

生成的组按语义命名，子对象名称为 `name / instance 0001` 等，可进入组合后编辑单元。`max_shapes` 同时统计组合和组内对象；调用前按声明估算检查，生成后逐个检查实际数量。实例化前记录所有既有幻灯片形状树的原节点、属性、文本和父子关系；每次 factory 返回后检查既有节点是否被修改、删除、移动或重新分组，以及其他页是否新增了对象，发现变化即拒绝。factory 报错、返回不合约或超预算时，用同一批原节点恢复所有既有页的形状树并移除本次新建对象，保留既有 shape 和子节点的 Python 引用。`canvas.slide` 始终恢复为开始时的对象。

幻灯片列表变化同样被拒绝：恢复原有列表与原 slide 关系，仅移除本次新建的 slide 关系，使这些新页不再写入输出文件。此机制不进行跨文件组件移植。事务覆盖既有页的形状树与 slide 列表；factory 必须只创建本次实例，不能修改背景、主题、媒体、其他资源关系或外部状态，这些副作用不由此工具回滚。

纯数据姿态、间距和预算测试不代表 PowerPoint 视觉验收。复杂材质或三维单元实例化后，还需按任务检查实际投影、遮挡、可编辑性和最终出版尺寸；盘点完整颗粒数量并不自动证明科学负载量准确。
