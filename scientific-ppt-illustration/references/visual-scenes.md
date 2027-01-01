# 材料与装置原生组图

运行 python scripts/origin_figures.py scenes scene.json new_folder。每个场景占一页，输出 new_folder/scenes.pptx。只处理概念示意。真实晶体请用[周期结构](periodic-solids.md)，定量图使用 Origin。光路、离子、表面位点及反应器为可调整的简图，需按实际装置和样品核对。

~~~json
{
  "canvas":[1200,675],
  "slides":[
    {"components":[
      {"kind":"flow_cell","id":"cell","gap":89,"box":[40,80,600,470],"label":"Flow cell"},
      {"kind":"lattice","id":"sites","columns":6,"rows":5,"layers":2,"elevation":33,
       "sites":[[1,2,2],[1,3,2]],"vacancies":[[1,2,1]],"box":[730,100,420,430],"label":"Surface sites"}
    ]},
    {"components":[{"kind":"pump"},{"kind":"valve","scale":0.62},{"kind":"separator"}],
     "links":[{"points":["pump.outlet","valve.inlet"],"route":"hvh"},
              {"points":["valve.outlet","separator.inlet"],"route":"hvh"}]}
  ]
}
~~~

画布为 90 逻辑像素每英寸。每页按列均分，或用 box 给出左、上、宽、高。按实际外框等比适配，调整 scale 取 0.05–1 控制相对显示尺寸。radius、pitch 等是组件内部尺寸，比较粒径时明确指定各自的 box 或 scale。图例和标签要标明示意比例。可用 id 区分同类对象，label 和 size 设置独立可改文字和磅数，color、accent 为六位 RGB，用于适用的主体和强调部件。材料和装置使用同一组图接口。

| kind | 参数或表达 |
| --- | --- |
| core_shell、hollow | radius、layers、core_fraction、start_deg、sweep_deg 控制核或空腔与多层壳剖面 |
| polyhedron、cage、flower | 棱柱与框架调 facets、azimuth、elevation，花形用 petals |
| rod、tube、fiber | count、radius、length，管内径比例 bore。棒、管材质可用 material 指定 steel、carbon、copper、ptfe、glass |
| lattice、honeycomb、heterojunction、cof | rows、columns、pitch、layers、azimuth、elevation、strain。方格可用 twin 表示镜面对称错切。异质层用 second 改上层色 |
| foam、mesoporous | pore_radius 控制网棱粗细或介孔半径，foam 使用 SciPy Voronoi 和固定 seed 提供可复现示意 |
| polymer、solvation、double_layer | chains 控制交联链数，count 调配位图标数，双电层默认负表面 |
| mea、flow_cell | 分层电极、膜、扩散层和流道。两端流道朝向膜，左板可见流道用实线，右板背面的流道用虚线透视表示。gap 调展开距离，membrane 调膜厚。间距为零时部分后层被遮挡 |
| three_electrode、h_cell、rde、rrde | 电极体系与旋转盘底面，溶液高度分数 level |
| raman、atr、xas | 侧窗拉曼、底部棱镜红外和荧光检测光路 |
| furnace、mesh、microfluidic、autoclave、sputter | 炉膛剖面、编织网、蛇形流道、反应釜剖面、溅射装置 |
| pump、valve、separator、reactor | 泵、阀门、分离器和搅拌釜，可由 links 连接。后两种用 level 调液面 |

sites 和 vacancies 为 [层, i, j] 列表，层从底部 0 开始。方格 i、j 为从零起的列和行，蜂窝网按横向半晶格宽度、纵向半边长编号，可在选择窗格查看 Node 层.i.j。位点颜色用于突出指定节点。蜂窝网络仅描述拓扑，未推断真实化学结构或物相。

## 电解池分解和横向异质界面

以下两幅为本项目原创几何示意。完整 JSON 位于源码仓库的 `docs/gallery`，在仓库根目录运行以下命令。每项输出一页 1200 × 675 的可编辑原生图。使用全新输出目录。

```sh
python scientific-ppt-illustration/scripts/origin_figures.py scenes docs/gallery/flow-cell.json work/cell
python scientific-ppt-illustration/scripts/origin_figures.py scenes docs/gallery/interface.json work/interface
```

两种 diagram 均独占一页，不能同时给 components、links、annotations、dimensions 或 site_views。source 记录构造来源，尺寸、配色、纹理和间距仅用于展示。改字后检查文本宽度与引线，PPT 内手动编辑不会联动重算。

### 电解池的独立流路

`electrolyzer` 将流场板、多孔传输层、催化层、离子传导膜及另一侧对应层依次展开。两层催化剂与膜归在同一个可展开的组内，便于单独修改膜或涂层。多孔层同时承担流体和电子传输，催化层标出电极反应发生位置。未指定膜种类、离子迁移方向、反应物或电流方向。

两块板的通道朝膜。左侧为正视沟槽，右侧剖去外壁以显露内侧通道。两路各自由顶部侧接头进入，穿过该侧连续的蛇形通道，从底部同一边的接头流出。白色箭头指向每一直段的下游，颜色只区分两侧流路。passes 可取 4、6、8、10，奇数会改变出口边。颜色和进出口文字由 anode、cathode 设置。图中省略密封圈、压紧件和外部回路，不能作为装配尺寸、孔隙率或流场仿真结果。

### 同一界面上的替位与空位

`lateral_interface` 使用两种颜色区分同一蜂窝面内的两个材料区域。原始索引 `[i,j,k]` 从 0 开始，分别为列、重复单元行和行内的两个节点。未起伏时，面内坐标为 `(i√3/2, 3j + 1.5(i mod 2) + k)`。seam 是右侧区域首列。以晶格步长为单位，ripple 控制显示起伏，azimuth、elevation 以度计。连接只表达理想网格的邻接关系，不赋予元素、键级或真实晶相。

substitution 和 vacancy 必须是跨界面相邻的两个节点。前者更换颜色和显示半径，后者删除节点及全部邻边，用空心虚线圆标记其理想位置。以两点中点为中心，detail.radius 在起伏前的面内选取节点。局部图复用同一坐标、投影和截取后的邻接关系。椭圆是平面选区的投影提示，起伏后的边缘节点可能与椭圆相交。两条虚线仅指示放大关系。源模型为原创假设，未用显微图、私人数据或论文图像，不能据此认定真实缺陷结构或形成机理。

## 同源位点放大与机理对照

在技能目录运行 `python scripts/origin_figures.py scenes assets/site-mechanism-example.json new_folder`。这份[一页示例](../assets/site-mechanism-example.json)用同一对 A、B 位点比较 X 在表面转移与向体相脱附的两种假设。构图借鉴[双位点论文的图 4a](https://doi.org/10.1038/s41565-025-01866-8)中淡化载体和突出路径的方法。坐标、位点和路径都是原创示意，X 只用文字表示，未赋予真实物种或键表。

每页的 site_views 可以单独使用，也可与 components 共同布局。按以下顺序准备输入。

1. 用 source 写明结构来源和单位，azimuth、elevation 给出所有视图共享的角度。atoms 的每行依次为 `[id,[x,y,z],半径,六位RGB,角色]`，角色可用 support、site 或 adsorbate。Y 轴向上，半径和坐标统一单位。每个 id 唯一且不含点、冒号或 roi_ 前缀。
2. 显式填写 connections，每行形如 `["A","X","contact"]` 或 `["X","Y","bond"]`。没有声明连接时填空数组，距离不生成连接。细节只保留两端都在 selection 列表中的连接。投影、遮挡和接触线处理见[多中心吸附](adsorption-scene.md)。
3. overview 和 details 数组中的每个对象只设 id 和 box。总览外框内至少留出 8 像素给选框。细节按所选 ID 重画，保持相机和相同比例，使用相同宽高的 box 即可。总览上的矩形包围所选对象，投影落入框内的其他原子不会自动加入细节。放大倍数只表示显示比例。
4. annotations 中用 `{"text":"A","anchor":"hop.A","extent":[54,46],"offset":[0,0],"size":19,"color":"FFFFFF","bold":true}` 将文字中心绑定至位点。以逻辑像素设置宽高和偏移。hop.A 表示中心，hop.A:top、:bottom、:left、:right 指向投影圆边缘。输入变化后重新生成会更新端点和标注，编辑 PPT 时仍需自行调整。

links 中的 role 指定关系，meaning 可记录具体含义。箭头与放大线的角色、端点和来源信息保存在原生对象的扩展属性中。

| role | 表达与约束 |
| --- | --- |
| magnify | 灰色虚线无箭头，从总览选框的 roi_ne、roi_se、roi_left 或 roi_right 连至细节的 roi_left 或 roi_right |
| flow | 蓝色实线三角箭头，表示作者指定的输送方向，线宽不编码流量 |
| mechanism | 红褐色箭头。evidence 必填，proposed 用点线，calculation 用虚线，experiment 用实线。后两者还需 reference，并在图中给出可见索引。两个横向分开的端点可用 lift 指定弧线中点相对弦的上抬量 |

请核查选定位点是否被遮住，标签与路径是否交叉。程序不推断反应机理、证据真伪或投影后的可见性。

## 管路和电极接线

从技能目录运行 `python scripts/origin_figures.py scenes assets/visual-scenes-example.json new_folder`。第一页的两个泵分别接入芯片上下两个入口，合流后进入搅拌釜。第二页可检查铜管内壁、环形端面和展开流场板。示例仅说明几何关系，流向和管口用途按实物核对。

每页 links 的 points 接受显式 [x,y] 坐标、外框锚点 id.left、right、top、bottom、center 和下列功能锚点。管口位置随 box、scale 和标签占位重新计算。外框中点用于布局或标尺寸，与管口可能不同。

| 组件 | 可接线或标注的锚点 |
| --- | --- |
| pump、valve | inlet、outlet |
| microfluidic | inlet_a（上）、inlet_b（下）、outlet |
| reactor、separator | inlet（侧进料）、drain（底出口）。separator 另有 gas（顶出口），搅拌釜顶部是电机和轴封 |
| furnace | inlet、outlet、boat（舟中心） |
| three_electrode、h_cell、raman、atr、xas | working、reference、counter 对应三根电极上端 |

例如 `{"points":["chip.outlet","tank.inlet"],"route":"hvh","radius":18,"width":3}` 先水平出管、在两端横坐标中点竖向转折，再水平进管。两点之间的 route 可用 hv、vh、hvh、vhv，h 表示水平，v 表示竖直。默认转弯半径 14 逻辑像素。省略 route 或设置 direct 时依次直连所有给定点，默认半径为 0，指定正 radius 可平滑中间折点。半径过大时按邻段长度收小。折返需给两个分开的拐角。

统一执行回执的 `scene_review` 只提示显式 flow 跨部件或外接路径与已声明进出口可能不符的端点（列前六处）。结合工况核实，不阻断或自动改向；未提示不代表科学审查通过。

用 arrow、width、color 设置末端箭头、宽度、颜色。电极引线一般设 `"arrow":false`。单条连线是独立的原生可编辑路径，按声明顺序绘制在组件上方。遇到遮挡请显式指定途经点，程序不会自动绕开其他部件。PPT 内移动组件后需同步调整路径。

annotations 接受含 text、box、size 的文字对象。dimensions 接受 {"from":"cell.left","to":"cell.right","axis":"x","offset":24,"text":"120 mm"} 形式的列表，轴可选 x、y。仅使用用户已提供的真实尺寸，预留标注空间。无标定时省略尺寸。
