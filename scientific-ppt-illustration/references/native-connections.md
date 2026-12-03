# 原生附着连接符

`native_connections.connect_shapes(canvas,name,source,target,source_site=3,target_site=1,kind='straight',color=...,width=1.2,tail='triangle')` 创建真正的 `p:cxnSp`，保存 `a:stCxn` / `a:endCxn` 对象引用。线宽为 pt，坐标来自形状的实际连接点；不是两端恰好碰到对象的独立路径。

目标必须是当前页顶层原生形状。矩形/圆角矩形的原生零基连接点为 0 顶、1 左、2 底、3 右；椭圆有八个连接点：0 顶、1 左上、2 左、3 左下、4 底、5 右下、6 右、7 右上。椭圆斜向点按归一化圆周的 45° 分量计算，再映射到实际长短轴。本次在 PowerPoint 16.115.2 原生移动/保存探针中逐项核对八个编号，修正了此前错误地把椭圆视为四点形状的问题。默认 `target_site=1` 对椭圆是左上，若需左侧中点须显式传 `target_site=2`；`source_site=3` 对椭圆是左下，右侧中点须传 6。编号是原生几何约定，不是统一罗盘标签。

自定义几何严格按其 `cxnLst` 次序读取，目前只计算 `l/t/r/b/w/h/hc/vc` 与数字坐标；例如可调框为 0 右、1 底、2 左、3 顶。未知 guide 不猜测，组内坐标、其他预设和跨页连接明确拒绝。支持目标自身旋转与镜像；这些不是组级投影。

用 Python 移动物体后，调用 `refresh_connections(canvas)` 重新计算端点再保存。它先检查本页所有连接关系再修改，保留描边和原有折线路由调整。PowerPoint 中动态跟随另行实测；附着关系不代表能自动避开文字、仪器或其他箭头。当前只有直线和原生肘形连接符，不提供全局科学图形路由求解。

当前只处理二维目标；含原生 `scene3d/sp3d` 的形状需要另外的投影计算，明确拒绝。刷新也拒绝连接符自身旋转、曲线或未知几何和三维属性，避免把轴对齐端点误当作实际显示端点。目标的二维旋转与连接符自身旋转是不同的操作。

局部编辑工具仍拒绝移动带附着连接的对象；不能把更新端点理解为已协调标签、其他约束和外部场景参数。需要联合变更时使用场景源生成或专门的原生接口验证。

官方与实现依据：[python-pptx Connector](https://python-pptx.readthedocs.io/en/latest/_modules/pptx/shapes/connector.html)、[PowerPoint ConnectorFormat](https://learn.microsoft.com/en-us/office/vba/api/powerpoint.connectorformat)。库的连接位置实现主要覆盖矩形，当前模块自行计算限定目标的旋转/连接点，不将其推广为所有形状均支持。
