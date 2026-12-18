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
