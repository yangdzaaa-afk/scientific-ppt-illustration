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
     "links":[{"points":["pump.right","valve.left"]},{"points":["valve.right","separator.left"]}]}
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
| mea、flow_cell | 分层电极、膜、扩散层和流道。gap 调展开距离，membrane 调膜厚。间距为零时部分后层被遮挡 |
| three_electrode、h_cell、rde、rrde | 电极体系与旋转盘底面，溶液高度分数 level |
| raman、atr、xas | 侧窗拉曼、底部棱镜红外和荧光检测光路 |
| furnace、mesh、microfluidic、autoclave、sputter | 炉膛剖面、编织网、蛇形流道、反应釜剖面、溅射装置 |
| pump、valve、separator、reactor | 泵、阀门、分离器和搅拌釜，可由 links 连接。后两种用 level 调液面 |

sites 和 vacancies 为 [层, i, j] 列表，层从底部 0 开始。方格 i、j 为从零起的列和行，蜂窝网按横向半晶格宽度、纵向半边长编号，可在选择窗格查看 Node 层.i.j。位点颜色用于突出指定节点。蜂窝网络仅描述拓扑，未推断真实化学结构或物相。

每页 links 的 points 接受显式 [x,y] 转折点或 id.left、right、top、bottom、center 对应组件外框。用 arrow、width、color 设置末端、宽度、颜色。端点在生成时计算，PPT 内手动移动后需同步调整。精确连接管口请给出坐标。annotations 接受含 text、box、size 的文字对象。dimensions 接受 {"from":"cell.left","to":"cell.right","axis":"x","offset":24,"text":"120 mm"} 形式的列表，轴可选 x、y。仅使用用户已提供的真实尺寸，预留标注空间。无标定时省略尺寸。
