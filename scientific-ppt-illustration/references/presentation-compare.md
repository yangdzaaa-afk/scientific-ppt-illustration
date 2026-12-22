# PowerPoint 版本比较

`presentation_compare.py` 比较两份 PPTX 的幻灯片数量、形状身份、文本、父组、语义元数据、Origin OLE 内容、媒体文件和动画时间线。它适合在连续改稿中确认局部编辑影响范围。

```powershell
python scripts/presentation_compare.py old.pptx new.pptx --output ppt-diff.json
```

`slide_changes` 按持久幻灯片 ID 和页内形状 ID 匹配，另记前后页序、父组、层位和坐标。该匹配适用于同一演示稿的后续版本。样式快照记录显式色值、线宽、字体和字级，并以 XML 指纹追踪渐变、透明度、原生材质、相机、路径及文字格式。母版、主题和版式部件变化见 `theme_part_changes`。

`origin_changes` 记录按当前页序和对象名称定位的 OLE 内容指纹与图框。`media_changes` 记录嵌入资源变化。`animation_changes` 比较原生时间线。`byte_identical` 单独给出逐字节比较结果。

这份报告描述文件结构和嵌入资源的变化。图稿中的科学含义、动画播放效果、字体回退和复杂主题继承仍需结合 PowerPoint 导出页核对。
