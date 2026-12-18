# 堆叠双轴与事件分隔

使用 origin_figures.py build 的常规 panel。先确认原图中的堆叠次序、各列归属和两轴单位。沿用原组合只需复用 stack、right 和轴题，可在输入列重排后按列名重新绑定。若只有 OPJU 或嵌入对象且组织不明，保留原对象，先核对其分组和数据绑定。

```json
{
  "id": "performance",
  "kind": "stacked_combo",
  "source": "performance.csv",
  "axes": ["Potential (V vs. RHE)", "FE (%)"],
  "stack": ["Product A", "Product B", "Product C"],
  "right_title": "Yield (%)",
  "right": [
    {"column": "Measured", "kind": "line_symbol"},
    {"column": "Reference", "kind": "scatter"}
  ]
}
```

首列为严格单调数值 X。其他表头各引用一次，列名唯一。stack 由下到上，至少两列非负实测值，保留原值，不自动归一化。right 可混用 line、line_symbol 和 scatter，所有右轴指标共用单位。series 与 colors 按原始表格中各 Y 列的顺序给出。单个右轴系列使用对应颜色标识右轴，多系列使用图例关联。重开后检查双层联动、分组、列序、原始数据和实际可见色块。过细或被曲线完全遮挡的色块可能无法验证，检查图例、图幅和实际渲染。

普通共享 X 折线、散点、点线图可用事件分隔。下例 X 为秒，Y 为任意单位强度。使用实验记录中已确认的时间，核对标签与曲线位置。

```json
{
  "id": "dems",
  "kind": "line",
  "source": "signals.csv",
  "axes": ["Time (s)", "Intensity (a.u.)"],
  "events": [{"x": 120, "label": "Addition"}]
}
```

events 的 x 位于原始 X 范围内部，label 可省略。分隔线是绑定坐标的原生对象。数据保留在同一工作表，不进行切分、扣背景或重设时间零点。
