# PowerPoint 版本比较

`presentation_compare.py` 比较两份 PPTX 的幻灯片数量、形状身份、文本、父组、语义元数据、Origin OLE 内容、媒体文件和动画时间线。它适合在连续改稿中确认局部编辑影响范围。

```powershell
python scripts/presentation_compare.py old.pptx new.pptx --output ppt-diff.json
```

`slide_changes` 按幻灯片和形状 ID 报告前后对象。样式快照包含填充颜色、线宽、线色、文字字体、字号、粗斜体和文字颜色。`origin_changes` 使用 OLE 内容指纹区分图框移动和数据内容变化。`media_changes` 记录嵌入图片或矢量资源替换。`animation_changes` 比较每页原生时间线。文本相同而位置变化时，报告中的 `bounds_emu` 会显示变化。

这份报告描述文件结构和嵌入资源的变化。图稿中的科学含义、动画播放效果、字体回退和复杂主题继承仍需结合 PowerPoint 导出页核对。
