# 论文配色与图例

按任务将下列可选字段加入 build 配置。只为需要统一的原始数据图标明 series。正文与 SI 分开生成时，把第一份 index.json 里的 series_colors 作为下一份的同名输入。保留已确认配色，只为新增物质分配颜色。

```json
{
  "palette": {"mode":"auto", "primary":["Sample"], "controls":["Blank"], "previews":true},
  "request":{"compact":true},
  "figures":[{"panels":[
    {"id":"a","source":"a.csv","series":["Sample","Blank"],
     "axes":["Time (s)","Signal (a.u.)"],
     "legend_policy":{"corner":"top-left","regions":[{"role":"event","box":[0.3,0,0.4,1]}]}}
  ]}]
}
```

- series 按输入 Y 列排列。堆叠组合图仍按数据列绑定，独立 X 曲线按 curves 顺序绑定。精确复用同一物质的名称。没有可靠身份时保留原图，避免按颜色推断物质。primary 和 controls 指明主样和对照。显式 colors 与 series_colors 优先，同一物质冲突时报错。默认从名称生成配色候选，可用 palette.seed 选择其他方案。palette.background 以 #RRGGBB 指明对比度检查背景，默认白色，不改变图页底色。
- mode 选 auto 补齐未指定的颜色，check 只检查完整的指定色表。检查同图曲线及相邻的已标识子图，结果在 index.json 各 panel 的 palette_check 中。灰度亮度差、正常及三类模拟色觉下的 Lab 距离、背景亮度对比只用于筛查。若标记风险，用不同线型、点型或直接标注辅助识别，再查看实际成图。previews 在常规 PPT 导出目录另存灰度和三类色觉模拟页，采用 [Machado 等人的线性 RGB 模型](https://doi.org/10.1109/TVCG.2009.113) 的 [最大强度系数](https://github.com/njsmith/colorspacious/blob/master/colorspacious/cvd.py)，不替代印刷打样。
- 新建 XY 图的 legend_policy 按实际渲染曲线、符号、误差棒和预留内容选择框内空白。box 为轴框内左、上、右、下的 0 至 1 比例，左上为原点。role 可选 peak、event、label、inset、scale、reaction、sample。corner 可选 top-left、top-right、bottom-left、bottom-right。默认优先沿边放置，edge_only 设为 false 允许框内其他位置。找不到无冲突位置时保留原位并标记复核。已有图页不自动移动图例。
- compact 按实测墨迹、标注和完整 OLE 外框求解间距，取消继承的默认行距和列距，保留显式约束和最小净距。仅在自动定幅时收紧画布，组会固定画幅不变。
