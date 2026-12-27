# Origin 多图页局部修订

先用 inventory 或 review 确认图页短名、零起始层号、数据集名称、顺序及链接。只对可信文件的副本动手。一次请求把同一工程内多个图页、多个图层的改动合并，保存和重开各一次。任何一步失败均不把待验工程作为完成品发布。保留已有版本。

```sh
python scripts/origin_figures.py inventory source.opju
python scripts/origin_figures.py edit source.opju patch.json revised.opju
python scripts/origin_figures.py undo revised.opju source.opju restored.opju
```

示例仅说明字段。提交前替换成实际工程名称、关联数据集和明确要求的参数。独立工程可在顶层给出 source_sha256 锁定原件。如果有多个图页，给每个改动写 graph，或在顶层给出唯一目标。仅修改一个图层可沿用单项格式。对于 PPT 内嵌图，把 changes 请求放到对应的 edits 项，去掉 graph、source_sha256，使用 PPT 的 pins 指定内嵌版本。嵌入图的全局字体修订仍单独使用 restyle 的 style。

```json
{
  "changes": [
    {
      "graph": "Graph1",
      "layer": 0,
      "x": {
        "range": [1, 3],
        "followers": [{"layer": 1, "range": [1, 3]}]
      },
      "groups": [{
        "index": 0,
        "datasets": ["Book1_B", "Book1_C", "Book1_D"],
        "members": [{}, {"line_pt": 3.2}, {"line_style": 2}]
      }]
    },
    {
      "graph": "Graph1",
      "layer": 1,
      "linked": true,
      "y": {"title": "Rate", "range": [0, 50]}
    },
    {
      "graph": "Graph2",
      "layer": 0,
      "contours": [
        {"index": 0, "dataset": "MBook1", "levels": [0, 0.25, 0.5, 1], "minors": 1},
        {"index": 1, "dataset": "MBook2", "levels": [0, 1, 2, 3], "minors": 0}
      ]
    }
  ]
}
```

- 修改共享范围时，在控制轴上声明全部受影响层的预期最终范围，包括间接链接。followers 仅用于检查，不写入子层，不覆盖比例或转换关系。缺失子层、未知父层、循环、重开后范围不符均拒绝。子层独立轴直接指定 linked 和轴选项。
- groups 的 index 为组首曲线序号，datasets 与 members 一一对应，空对象表示保护此成员。支持 line_pt、line_style、symbol_size、color。同一条曲线的改动写在一起。检查整组名称和排序，不解组。原生联动样式传播到未选成员时停止。
- contours 按序号和数据集共同定位等高线。若属分组，另加 group 列出整组有序数据集。levels 严格递增，minors 默认 0，每段相同。重开核对目标分级和其他图的数据。矩阵逐平面检查数据类型、形状和数值摘要，避免把多个平面堆叠为单一类型后遗漏精度变化。
- 独立 OPJU 的 undo.json 记录目标图层以及数据、保护项、请求、前后文件的摘要。撤销时同时核对两份文件，按原件字节恢复到新路径。保存重开检查全部图页的主要样式、标签、坐标范围和层关系，同时检查工作表值、列公式及矩阵坐标映射。例外只适用于明确改动的属性和相应联动范围。图页另存可能改变内部二进制表示，外部链接、任意自定义脚本、特殊对象及其隐藏参数仍需专项验证。

给已有的单层普通折线组**一次性换整组色表**，不要把改色拆成逐条 `members[].color`：

```json
{"layer":0,"group_palette":{"datasets":["PanelData_B","PanelData_C","PanelData_D"],"colors":["#0072B2","#D55E00","#009E73"]}}
```

从 inventory 读取整组真实、有序的数据集短名。该操作只接受占满单层的既有同轴折线组（系数每次递增 1）；拒绝未分组、不同图型、多层或以其他序列替代的图，不会强行合并。独立 OPJU 的 edit 和内嵌图的 edits 都写**组自身的增量色表**，重开后读回整个色表并检查既有保护项；不改变样品数据或已验收的放大窗口。

单个 OPJU 只有一页一层、该层恰好就是一个原生曲线组时，可直接说“把 Origin 这组曲线的配色依次换成 #0072B2、#D55E00、#009E73”，给出源工程、新 OPJU 目标并允许 Origin 宿主。入口会先检查工程，按原图顺序绑定、锁定源文件摘要，不要求手写 JSON。颜色数不等、存在多个候选或还要求其他改动时，不自行猜测。

已有 Origin 工程可说：“把已保存的 Origin 工程中这组曲线的配色按顺序改为 #0072B2、#D55E00、#009E73，保留原始数据和图例”。只给 OPJU 时不要求自写 JSON；是否确有一个完整原生折线组由 Origin 读取工程后决定。若同时给一份旧的修改 JSON，只有它明确绑定同一顺序色表、没有额外改动且可选来源摘要匹配时才交给原生编辑器。未带来源摘要的旁件还须与当前工程唯一原生组的图页与有序数据集逐项一致，不用旧文件挑选多个相似组。坐标轴/线宽改动、反序列色、不同工程的摘要、未核对的复合请求会停下，不擅自执行旧配置。发现回执只说明文件与请求绑定，不代表已改图；生成新的 OPJU 仍需要私有 Windows OriginPro。这里既不修改原 PPT 里的 OLE，也不改变已有的放大窗联动。

**局部时间窗与联动层：** 保存、重开后，主层与每个声明的跟随层分别核对自己预期区间的两个端点。窗口必须仍然有限、递增；允许的舍入误差相对于窗口跨度受限，不用绝对时间戳的量级掩盖偏移。不同跟随层可以有各自声明的换算范围，不要求与主层数值相同。任何一层回读到另一处脉冲、塌缩或颠倒，都不会发布输出副本或成功回执。这个核查不修改工作表，不从信号猜测窗口。
