# 哪些请求会用到科研工作流

日常可以直接说明要处理的文件、操作和保留范围。若要指定这一套流程，最短的已测方式是在原话前加 `$scientific-ppt-illustration`。例如：

> $scientific-ppt-illustration 核查 main.docx 和 SI.docx 中图、表、公式和 Scheme 的原生 Word 交叉引用和书签，列出同号错绑和缺失。不刷新域、不改稿，另存核查 JSON。

Windows Desktop 实测中，这个文本前缀使会话读取主包，并实际运行了统一入口。这是一次成功记录，未验证点击选择器、所有版本或每个工作目录。按 [OpenAI 技能文档](https://learn.chatgpt.com/docs/build-skills)，ChatGPT 可用 `@` 选择技能，Codex CLI 和 IDE 可用 `$`。所用界面若有技能选择器，请以本机显示为准。

| 已安装的技能 ID | 选择器显示名 | 用途 |
|---|---|---|
| `scientific-ppt-illustration` | 科研绘图、Origin 分析与 Word 稿件 | 主入口，支持跨文档和数据任务 |
| `word-manuscript-si-crossrefs` | Word 论文、SI 与 PPT 换图 | 原生域、书签、排版、按指定图号换图 |
| `originpro-spectra-grouped-curves` | Origin 光谱分析与分组曲线 | 光谱计算、原生曲线组和图例 |

两个薄入口通过相对路径读取同一主包。安装后可在仓库运行 `python tools/skill_bundle.py --check <技能目录>` 核对三个目录的文件。这个检查不能证明某次会话已选择技能。使用已有的三个目录名，避免并存名字相同的旧副本。

## 怎么确认实际执行

1. 查看该次工具记录中实际读取的 SKILL.md 路径。只读到入口说明，还不能证明执行了脚本。
2. 检查主包 scripts/scientific_ppt.py 的执行结果及 route。Word 核查常见 manuscript_lint，已归一化谱的只读半高交点分析用 xanes_report。按图号换图用 word_figure_sync，先核对审阅包，另行批准候选稿。只审阅时不改稿。
3. 对照新文件、源文件指纹与实际内容。即使通用工具也得出正确答案，独立生成的清单也不能当成此入口签发的换图收据。

## 自动选择的边界

本机三项均已启用。allow_implicit_invocation 为 true 允许自动选择，不会把任务锁给某个技能。显示名、简述和默认提示用于选择器。它们不等于模型开始时一定能看到的文字。官方说明 CLI 从 0.176.0 起默认省略初始描述，不能由此推断每个 Desktop 会话。名称和路径有助于区分任务，无法证明某次模型选择的具体原因。

[三次独立会话及结果](../evidence/windows-skill-selection-20261226.md)记录了两类任务。已有工作目录可在自己的项目说明中写明科研文件优先使用的入口，本项目没有修改用户全局设置，也没有靠修改测试目录指令触发技能。
