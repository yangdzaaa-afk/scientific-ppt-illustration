# 原生附着连接符

`native_connections.connect_shapes(canvas,name,source,target,source_site=3,target_site=1,kind='straight',color=...,width=1.2,tail='triangle',head='none')` 创建真正的 `p:cxnSp`，保存 `a:stCxn` / `a:endCxn` 对象引用。线宽为 pt，坐标来自形状的实际连接点；不是两端恰好碰到对象的独立路径。

目标必须是当前页顶层原生形状。矩形/圆角矩形的原生零基连接点为 0 顶、1 左、2 底、3 右；椭圆有八个连接点：0 顶、1 左上、2 左、3 左下、4 底、5 右下、6 右、7 右上。椭圆斜向点按归一化圆周的 45° 分量计算，再映射到实际长短轴。本次在 PowerPoint 16.115.2 原生移动/保存探针中逐项核对八个编号，修正了此前错误地把椭圆视为四点形状的问题。默认 `target_site=1` 对椭圆是左上，若需左侧中点须显式传 `target_site=2`；`source_site=3` 对椭圆是左下，右侧中点须传 6。编号是原生几何约定，不是统一罗盘标签。

自定义几何严格按其 `cxnLst` 次序读取，支持 `l/t/r/b/w/h/hc/vc`、数字坐标，以及形状宽高的一半/四分之一 `wd2/wd4/hd2/hd4`。这些内建分数取自形状的 xfrm 大小，不是某条轮廓路径的坐标网格。若同名分数另有本地调节值或 guide 声明，本范围不计算该表达式；例如可调框为 0 右、1 底、2 左、3 顶。未知 guide 不猜测，组内坐标、其他预设和跨页连接明确拒绝。支持目标自身旋转与镜像；这些不是组级投影。

用 Python 移动物体后，调用 `refresh_connections(canvas)` 重新计算端点再保存。它先检查本页所有连接关系再修改，保留描边和原有折线路由调整。PowerPoint 中动态跟随另行实测；附着关系不代表能自动避开文字、仪器或其他箭头。当前只有直线和原生肘形连接符，不提供全局科学图形路由求解。

当前只处理二维目标；含原生 `scene3d/sp3d` 的形状需要另外的投影计算，明确拒绝。刷新也拒绝连接符自身旋转、曲线或未知几何和三维属性，避免把轴对齐端点误当作实际显示端点。目标的二维旋转与连接符自身旋转是不同的操作。

## 移动已有图稿中的连接对象

在 `edit_native.py patch` 的操作数组中，用 `move_connected` 一次提交同页组件的位移。将[示例](../examples/connected_move.json)中的选择器改为清单中对应的形状，再执行。

```powershell
python scripts/edit_native.py patch source.pptx edited.pptx --operations moves.json
```

位移沿幻灯片坐标，向右和向下为正。支持顶层和已有二维组中的原生形状，按各级组的缩放、旋转和镜像换算位移。受影响连接符和它的所有已附着端点须同属一个直接父容器。末端未附着时保留原坐标。

每条操作以全部组件移动后的坐标更新受影响的直线或三段肘形连接符。保留端点引用、连接点编号、线宽、箭头、路由调整值和组变换。输出记录组件移动前后的局部坐标和受影响的端点。独立标签需另行指定，复杂布线仍需查看渲染效果。

跨容器连接、三维、连接符自身旋转、曲线、未知连接点及受影响对象的运动路径需单独处理。遇到这些情况，操作不发布副本。

官方与实现依据：[python-pptx Connector](https://python-pptx.readthedocs.io/en/latest/_modules/pptx/shapes/connector.html)、[PowerPoint ConnectorFormat](https://learn.microsoft.com/en-us/office/vba/api/powerpoint.connectorformat)。库的连接位置实现主要覆盖矩形，当前模块自行计算限定目标的旋转/连接点，不将其推广为所有形状均支持。

### 参考图中一段引线被前景挡住

观察原图，区分原生附着线（端点属于哪些对象）与层序（哪些面遮住这条线）。当关系明确时，可以在参考图的已审阅 scene_ir.connections 中注明 paint_before。例如，下面是一根不带箭头、从矩形标记右侧连到椭圆左侧的标注线：

~~~json
{"id":"pointer","source":"label_plate","source_site":3,"target":"observed_site","target_site":2,"kind":"straight","color":"FFFFFF","width_pt":1.2,"tail":"none","paint_before":"foreground_cover"}
~~~

foreground_cover 必须是同一场景中确实存在的顶层对象或原生组；连接符会放在它正下方，后续更靠前的对象同样在引线之上。若同一层有多根线，保留声明顺序。未设置 paint_before 的旧方案仍把连接符放在最后。连接符仍只有一个，不切成几段假线，不加白色补丁；移动无连线跨界的遮挡组后，原来的隐藏区可自然露出。它不计算 3D 深度、追踪被遮挡的数据点或判断箭头的科学意义。交替穿插但不能由一个根级层序表示时，请人工核对另行建模，勿把局部像素外推出隐藏结构。普通图不需要这个选项，也不会因启用它多出光效。

**裸文字标签也可以是端点。** 已审阅的参考图 Scene IR 中，顶层普通二维 text 对象只要有实际可见文字、固定的 x/y/width/height，并明确设置 style.text_alignment 为 left、center 或 right，就可以直接作 connections 的 source 或 target。它仍是真正不带底框的可编辑文本框；不是给文字后面多放一个透明矩形。连接点用**字体框的矩形边缘**（0 上、1 左、2 下、3 右），不是自动推测的字形轮廓；两根以上声明的引线可以使用同一文字对象。旋转、默认自动伸缩、空白/全透明、组内文字或三维目标不在本口径。观察不到引线就不建连接，不能根据标签和物体距离猜测。

例如有两个已核实的现象共用一个外部说明，可以声明两条 tail 为 none 的连接符，都使用同一标签 ID。如果只改该标签的单行文字，可把保存的 PPTX 交回现有改字入口，例如：把第1页标签“site_label”的文字改为“rims”，保留原格式。显式公式及原生上下标仍走其已有专门写法。更改文字不改变已固定的框和端点，长文字仍需检查是否溢出。此能力不解除对移动来源场景布局、移动多个连线端点或覆盖手改稿的限制，PPTX 单件不能代替完整审阅计划。

### 让装置内部的线、部件和标签作为一个原生组移动

例如：光路的两端是同一已声明 `Bench` 组中的椭圆光源 `emitter` 与矩形接收器 `detector`，中间的挡板 `shield` 盖在线上。照常把这三个对象写为组的直接 children，并在场景的 connections 声明：

```json
{"id":"ray","within_group":"Bench","source":"emitter","source_site":6,"target":"detector","target_site":1,"tail":"none","paint_before":"shield"}
```

说“按这份场景方案原样生成可编辑的 PPT”，然后对最新保存的文件说：`将第1页的组“Bench”整体向右移动 4 mm`。线保留真实原生端点，跟整组一起平移，并维持和挡板的前后关系。要明确移动某个组内元件而不是整组，可使用上面的 `move_connected` 操作；只有一端被移动时，另一端不变。

`within_group` 只接受明确声明的组；两个端点及可选 `paint_before` 必须是它的直接子对象。组可嵌套，但不能跨容器附着，也不能把组本身当作已知二维端点。未声明此字段仍限顶层，不猜最近的组或隐藏端点。两种范围的线宽 `width_pt` 都是绝对磅数，直线/原生肘形线不代表会自动绕障。

### 原图两端有各自的标记

审定的 `scene_ir.connections` 可分别给同一根线指定 `head`（起点，对应 `source/source_site`）和 `tail`（终点，对应 `target/target_site`）。例如 `{"id":"ReadingLink","source":"SamplingPort","source_site":2,"target":"Detector","target_site":3,"head":"diamond","tail":"triangle"}` 在源端保留菱形、靶端保留三角。两端可选 `none|triangle|stealth|arrow|oval|diamond`；原有默认仍是源端无标记、靶端三角，普通引线请按原图写 `tail:"none"`。不要因为有两端标记就交换源、靶，画两根重叠的线，或推测双向输运。

例如：“按参考图原样重建为可编辑原生 PPT，保留原连接线及其附着端点，源端与靶端可见的标记按原图分别保留。” 提供原图及匹配的审定方案后，既有原生端点和标记均保留。若线至少有一个方向性箭头且用明确 RGB 实线，可对保存的文件说：“把第1页箭头“ReadingLink”的线色改为#8755A0。” 线与已有端部随同改色；普通无箭头线不冒充此具名箭头入口。
