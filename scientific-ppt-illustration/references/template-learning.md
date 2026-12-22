# 从已有 PPT 学习课题组样式

`template_profile.py` 从明确选择的对象中读取字体、字号、文字颜色、线宽和填充颜色。它同时记录母版和主题信息，输出 JSON 供审阅。学习过程不会修改原文件。

## 学习

```json
[
  {
    "role": "figure_labels",
    "slides": [1, 2],
    "select": {"suffix": "_label"},
    "fields": ["font", "font_pt", "text_rgb"]
  },
  {
    "role": "arrows",
    "slides": [1],
    "select": {"metadata": {"role": "scientific_leader"}},
    "fields": ["line_pt", "line_rgb"]
  }
]
```

```powershell
python scripts/template_profile.py learn source.pptx roles.json profile.json
```

输出会列出每个角色的匹配对象、统一值、缺失字段和冲突值。混合字体、主题继承或保护对象会进入 `conflicts`，不会被自动压平。

普通文本框按文字片段读取显式字体、段落和文字默认样式，并解析所在页母版的拉丁主题字体。占位符继承链和主题覆盖遇到无法解析的字体时进入复核。省略 `fields` 时学习匹配对象中可读取的样式。同一角色的混合字体和部分缺失字段逐项记录，需要对应字段的明确取值。应用时可在普通文字中补写字体、字号和适用的 RGB 填充。

## 应用

```powershell
python scripts/template_profile.py apply target.pptx profile.json styled.pptx
```

在应用样式前可以检查目标文件的母版和主题是否兼容。

```powershell
python scripts/template_profile.py check target.pptx profile.json
```

检查覆盖母版数量、母版名称、版式名称、主题字体和主题颜色。它不会把两个不兼容的母版强行合并。

## 在 PowerPoint 中复用母版

模板复用需要用户明确提供 `.potx` 文件。命令在私有 PowerPoint 会话中打开目标副本，调用 PowerPoint 的 `ApplyTemplate`，保存后回读新文件。原始模板和目标 PPTX 都保持不变。

```powershell
python scripts/template_profile.py reuse-master lab-template.potx source.pptx styled.pptx
```

该操作会验证输出包可以重新打开，并返回模板、来源和输出指纹。主题替换可能改变字体回退、占位符、页眉页脚、动画和版式继承。交付前仍需在 PowerPoint 中查看每页和动画窗格。

目标 PPT 只会修改与角色选择器匹配的对象。模板文件的指纹会被核对，目标文件保持独立。存在冲突时需要显式批准对应角色的值。

```json
{
  "figure_labels": {"font": "Arial", "font_pt": 8.5}
}
```

```powershell
python scripts/template_profile.py apply target.pptx profile.json styled.pptx --overrides approved.json
```

选择器仍需提供足够明确的对象范围。主题继承、母版占位符、嵌入字体、复杂渐变和图片填充不会被推断为可编辑的显式样式。应用后需要用 PowerPoint 实机打开、保存和检查换行、图例、公式与 OLE 对象。
