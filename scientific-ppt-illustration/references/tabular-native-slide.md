# 从原始表出一页原生图表，不借用参考图

单个 CSV + “用可编辑 PPT 图表呈现这批数值”不是参考图重建。先核对第一列是不是共享的定量 X、哪些列是 Y 以及它们的共同单位。不要凭标识符猜轴单位、把不等 X 间隔变成等宽类别、把重复测量当误差，或补写未审定的结论。

需真正生成时，提供原 CSV（UTF-8，2–10,000 个有限数值观测行、一列 X 和 1–4 个命名 Y）以及**另外附上的**小型 JSON。示例为示意配置；SHA 替换为附件实际字节的 SHA-256。列全名及顺序须完全一致：

```json
{"native_xy_slide":{"source_sha256":"<CSV SHA-256>","x":"time_min","series":["Run A","Run B"],"axes":["Time (min)","Current (mA)"],"title":"Measured current","text":"Approved, copy-ready Results or caption."}}
```

请求：**按审定的原生 XY 单页配置和 CSV 原样生成可编辑 PPT。** 英文也可使用 “Use the reviewed native XY slide plan and its CSV as-is.”。原指令含科学约束时，先完成该方案的审阅，不把裸 CSV 当作认可助手编写的科学文案。单要图时 text 设为空字符串。将 `--output` 指向新的 .pptx；不需 Office、Origin、参考图片、bundle 或宿主授权。原生 XY 散点图、逐系列标记和图例由公共图表写入器创建，所有系列引用内嵌表中的同一 X 列。执行会核对单页图、缓存数值、公式与内嵌表，以及可复制文字；不等同于已在 PowerPoint 完成目视验收。

`from,to,meaning` 是有向关系，不是三个数值数据列。含反馈环时不能用无环流程自动布局或将其解释成待临摹图像。先核对节点、边及标签并审定 Scene IR 的布局、连接点、箭头端与原文图注，再用现有“按这份场景方案原样生成可编辑的 PPT，保留前后遮挡关系。”入口编译该 JSON。源 CSV 本身不会被自动转换为成品场景。
