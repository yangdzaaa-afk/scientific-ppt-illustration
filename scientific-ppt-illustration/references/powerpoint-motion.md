# PowerPoint 原生运动路径

给已有 PPTX 中的顶层原生形状、对象组或图片添加一条分段直线运动路径。对球棍图先把需要一起移动的原子、键和标注编组。现有文件作为输入，新文件可继续在 PowerPoint 动画窗格编辑；作者工具使用 Windows 桌面 PowerPoint 生成时间线。

```powershell
python scripts/powerpoint_motion.py source.pptx motion.json animated.pptx
```

```json
[
  {
    "slide": 1,
    "name": "CO molecular group",
    "points_mm": [[0, 0], [22, -7], [46, -12], [67, 0]],
    "seconds": 2.8,
    "delay": 0.65,
    "trigger": "after_previous"
  }
]
```

页码从 1 开始。对象使用一个唯一的 `name`、数值 `shape_id`、Scene IR `semantic_id`、`role`、`text_equals` 或 `text_contains`。文本和角色选择器同样要求唯一命中。路径在该对象的原始位置以 `[0, 0]` 起步，偏移单位为幻灯片毫米，向右和向下为正。每个目标在同一请求中使用一条路径。时长默认 1.2 秒，延迟默认 0 秒，触发默认 `on_click`，也可用 `with_previous` 或 `after_previous`。

新文件仅回写目标页的原生动画时间线。命令返回对象 ID、路径、时长和发生变化的文件部件。需要交付播放效果时，在桌面 PowerPoint 重开并放映或导出 MP4，核对起点、途中位置和终点；PNG 只显示原始位置。科研动画应说明路径来源与时间含义。仅有示意路点时，在页面中写明坐标与播放时间用于示意。

此命令接受未签名的 PPTX，目标页的动画时间线须独立于外部关系资源。
