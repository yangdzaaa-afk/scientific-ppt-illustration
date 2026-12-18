# 科研文字的原生上下标

此规则适用于整个 Skill。标题、正文、图例、图注、坐标轴、单位、机理箭头条件、表格、页眉页脚与备注均需检查。分子式、离子电荷、同位素、变量、指数、单位及数学符号按科学含义标记。保留原字体、标称字号、颜色、字重及其他样式，优先在同一文本框或段落内分 Run。不得用 Unicode 上下标、多个框、缩小字号或手工偏移模拟。图片和矢量轮廓不能替代文档公式。

- PowerPoint 用 `a:rPr/@baseline`，下标默认 -25000，上标默认 30000。普通 Run 不加偏移。用 `Canvas.formula_text(..., auto_subscripts=False)` 明确声明，例如 `^{13}CO_2`、`SO_4^{2-}`、`j_{max} (mA cm^{-2})`。多字符用花括号。保留测量用的墨迹缩放与原生标称字号之间的区别。
- Word 用 `w:r/w:rPr/w:vertAlign`，设置 `w:val="subscript"` 或 `w:val="superscript"`。保留字体和字号属性。避免靠 `w:position` 模拟。
- 数学公式使用原生 OMML，如 `m:sSub`、`m:sSup`、`m:sSubSup` 和 `m:f`。编辑已有公式时保留其结构、运算符和语义。ChemDraw 的 CDX 是独立化学对象，文档图注仍用原生 Run。

## 每次检查

从 Skill 根目录运行，使用含 lxml 的解释器。首次检查发现残留时转换到新路径。已有文档同时运行下方候选检查。不得覆盖原件。已签名文件、域、修订属性或已有数学公式内的特殊内容若无法安全拆分，须在原生编辑器内核查再交付。

```bash
"$SKILL_PYTHON" scripts/native_scripts.py "$SOURCE"
"$SKILL_PYTHON" scripts/native_scripts.py "$SOURCE" --output "$NEW_COPY"
"$SKILL_PYTHON" scripts/native_scripts.py "$NEW_COPY"
```

工具扫描常规 DOCX、PPTX 包的 WordprocessingML 和 DrawingML 文字以及 OMML 文本。仅自动转换可安全拆分的普通文字 Run，保留超链接、换行、无关包成员和结构。严格审计也报告 PPT 中残留的 Unicode 上下标。普通数字、图片内字符、图表缓存和嵌入对象仍须单独核实。按上下文检查原生属性与实际渲染，特别注意化学计量、电荷、同位素与编号的区别。若改动了已追踪的场景文件，使用新文件重新审阅并接受基线。

## 识别用格式模拟的上下标

```bash
"$SKILL_PYTHON" scripts/native_scripts.py "$SOURCE" --review
"$SKILL_PYTHON" scripts/native_scripts.py "$SOURCE" --decisions "$DECISIONS" --output "$NEW_COPY"
"$SKILL_PYTHON" scripts/native_scripts.py "$NEW_COPY" --review
```

助手根据上下文审阅 JSON 列出的每一处。决定文件是 UTF-8 JSON 对象，键原样取候选 ID，值为 `"sub"` 或 `"super"`。省略不确定的项。不把字号单独作为方向证据，尤其检查样品名、年份和图号。候选 ID 包含部件摘要，原文变化后重新审阅。操作仅写新副本，也会同步做常规 Unicode 转换。

- 检查有明确字号的相邻普通 Run。小于等于前段字号 85% 的短后缀、非标准偏移或 Word 的 position 进入复核。选中后恢复前段字号并使用原生属性。非标准 PowerPoint baseline 可能是有意排版，保留有依据的例外。
- PPT 独立小文本框需在右侧紧邻、上下错位且唯一匹配。只合并简单单行单段、无旋转的顶层文本框，保留后缀 Run 样式并扩展原框。复杂组、动画、连接线、继承字号、前置同位素和有歧义的布局须另查。已签名文档不改写。
- 在 PowerPoint 或 Word 实际重开，检查换行、裁切、大小和读序。无候选不能证明所有上下标正确。
