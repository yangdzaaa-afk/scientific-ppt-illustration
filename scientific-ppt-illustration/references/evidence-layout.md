# 论文 Figure 的证据排版 · Evidence-aware Figure layout

已有 PPTX 先用 `edit_native.py inventory figure.pptx --slide 1` 核对面板和标号名称。把下面的数组保存为 `layout.json`，在 Skill 根目录执行以下命令。

```shell
python scripts/edit_native.py patch figure.pptx revised.pptx --operations layout.json
```

```json
[{
  "slide": 1,
  "reflow": {
    "flow": "publication", "print_width_mm": 178,
    "min_native_pt": 5.5, "min_tick_pt": 5.5,
    "gap_mm": 3, "label_pt": 8, "relabel": true,
    "panels": [
      {"name":"sample", "label":"a_label"},
      {"name":"control", "label":"b_label"},
      {"name":"scheme", "label":"c_label", "span":2, "compact_native":true}
    ],
    "evidence_layout": {
      "columns":2, "preserve_order":true,
      "panels":[
        {"id":"sample", "role":"performance", "paired_with":"control",
         "shared_axis":"activity", "plot_frame":[0.12,0.08,0.8,0.8]},
        {"id":"control", "role":"control", "shared_axis":"activity",
         "plot_frame":[0.1,0.12,0.82,0.78]},
        {"id":"scheme", "role":"mechanism", "weight":1.3}
      ]
    }
  }
}]
```

- `evidence_layout.panels` 的 ID 与所选顶层对象名一一对应。保留指定阅读顺序时写 `preserve_order:true`，按这里的描述顺序排。否则先按 `primary`、证据角色和原顺序排序，再聚合对照组。配对和共享轴的连通组并排，单列时连续纵排。列数、跨栏、强制换行或固定顺序有冲突会给出原因。没有声明证据关系时可继续使用嵌套面板。
- `plot_frame` 是相对于面板外框的 [左、上、宽、高] 四个比例，默认整框。并排时对齐绘图区的上、下边，单列时对齐左、右边。该操作只调几何位置和等比缩放，未核实坐标轴单位、取值范围、归一化或显著性。
- `publication` 比较已有网格和自适应分行算法，根据固定对象遮挡、版面利用、权重、最小可测字号和视觉重心排序，输出候选及分项。明确给出 `column_weights` 时只用网格，指定 `row_gap_mm` 时只用自适应分行。固定对象覆盖以包围盒估算，最终检查实际预览。普通 `grid` 和 `balanced` 仍可直接指定。
- 单个顶层原生组可选择 `compact_native:true`，按组内直接子对象的旋转外框收紧多余画布，并保留边距。带复杂组变换或组特效时保留外框。文字溢出和阴影范围需看实际预览。与其他面板共用同一比例尺时应先核对可见范围。
- `print_width_mm` 是整页成稿宽度。字号门槛只在明确设置时生效。原生正文和标号依据可确定的字号估算，Origin 刻度沿用可测 EMF 信息。仅依赖母版的未知字号列入 `unresolved_runs`。图片内文字需看实际输出。不要把排版评分当成视觉验收或科学结论。
- reflow 可选 `text_font` 统一移动面板的原生文字字体（保留字号与基线）；报告 `warnings` 提示标签字号超出预留行高，`moved_overlap` 提示移动面板之间的重叠，需结合预览判断。

## English usage and limits

Inspect the named panels with the inventory command above, then apply the JSON operation to a new file. Evidence IDs must match direct panel names. Supply the scientific roles and relationships yourself or use the manuscript map. Set `preserve_order` to keep descriptor order. Otherwise explicit primary panels, roles and input order determine the reading sequence. Paired and shared-axis components stay together across row breaks. A single column stacks them. Conflicting spans, breaks or locked order produce a diagnostic. Nested blocks remain available without evidence descriptors.

The optional `plot_frame` is a fractional [left, top, width, height] within the artwork. Rows register plot tops and bottoms, stacks register left and right edges. Data, units and scale domains remain unchanged. `publication` ranks grid and balanced plans by fixed-object overlap, coverage, weighted area, readable type and balance. Column weights select grid, row spacing selects balanced. Use `compact_native` on one native group to tighten unused margins around rotated child bounds. Verify text overflow, shadows and shared physical scales in a real preview.

Print sizes refer to the entire slide at `print_width_mm`. Minimums are opt-in. Native estimates use explicit sizes and local paragraph or list defaults. Unknown inherited runs are counted separately. Origin estimates require readable EMF ticks. Raster labels and host font substitution need visual inspection. Keep every panel and check captions after any renumbering.
