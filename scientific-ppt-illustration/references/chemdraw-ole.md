# ChemDraw OLE 二维结构（实验性）

结构替换后读回原生分子，查看 `structure_review` 中的目标和同页同结构对象。只提示复核已绑定的编号、条件、数值与机理；同结构可能对应不同工况，不合并记录，不自动改写数值。仅排版或换色不要重建分子。

[六分子单文件 PPTX](../assets/gallery/chemdraw-ole/ChemDraw-Embedded.pptx) · [Mac PowerPoint 实际预览](../assets/gallery/chemdraw-ole/slide-1.png)

仅在用户需要嵌入式化学结构时启用。每个分子的 OLE 存储和矢量预览都随 PPTX 传输，不需要外部 CDX、模板、字体文件或链接。原生图形与原生文字仍可在同页使用。这里的原子和键由化学编辑器管理，不能在 PowerPoint 中解组逐键编辑。若用户需要全原生 DrawingML，请保持默认原生路线。

## 调用

从 Skill 根目录运行。按 `requirements-chemdraw.txt` 配置生成环境，核实 RDKit 实际含 ChemDraw 扩展。示例输出要求使用新文件名。

```bash
"$SKILL_PYTHON" -c 'from rdkit import Chem; assert Chem.HasChemDrawCDXSupport()'
"$SKILL_PYTHON" examples/build_chemdraw_ole.py "$TASK_OUTPUT/molecules.pptx"
"$SKILL_PYTHON" scripts/check_chemdraw.py "$TASK_OUTPUT/molecules.pptx"
"$SKILL_PYTHON" scripts/audit_pptx.py "$TASK_OUTPUT/molecules.pptx"
```

在现有构图中，将 `scripts` 加入 Python 模块搜索路径。使用 python-pptx 的 slide 和以 pt 表示的左、上、宽、高。不要传入 Canvas 的逻辑像素。每个对象使用页内唯一名称。

```python
from chemdraw_ole import add_chemdraw

shape = add_chemdraw(slide, "Vanillin", "COc1cc(C=O)ccc1O", (60, 52, 240, 160))
```

使用 [SMILES 与布局约束](chemical-layout.md)中支持的结构。单价游离离子需采用统一的 SchemeScale，单个原子按标签尺寸定位，没有实测键长。结构写入 CDX 后重读并比较规范异构 SMILES。核对输入的手性、质子化与电荷仍需独立参照。

[有机合成与构象](organic-synthesis.md)详述 `journal`、`mechanism`、`illustration`、自动择优布局、公共骨架对齐和电子转移标注。`layout="rdkit"` 和 `layout="coordgen"` 可指定后端。

## 存储与显示

结构采用 ChemDraw.Document.6.0 和类标识 41BA6D21-A02E-11CE-8FD9-0020AFD1F20C。格式依据来自一个真实 Office 文档内的 ChemDraw 19.1 对象。按其标识和流约定新建 CFB v3，CONTENTS 直接存储新生成的 CDX，另外写入 CompObj、Ole、ObjInfo 控制流。没有使用原文档的分子、预览或二进制模板。

用同一二维构象生成可带强调色的 EMF 预览，文字转为路径，键线展开成有宽度的填充轮廓。PPT 中的 p:embed 与矢量预览各自使用内部关系。常规结构审计和 check_chemdraw 应分别通过。全原生审计会拒绝此模式中的预览，不能放宽全原生标准。预览采用 RDKit 画法，ChemDraw 重新排版后字形、边距和显示尺寸可能变化。

## Windows 验收方法

只把样稿 PPTX 复制到安装桌面版 PowerPoint 和 ChemDraw 的 Windows 电脑。在正常编辑视图中双击 (a) 的结构本体。记录系统、两个应用的版本以及实际打开的应用。如遇受保护视图或组织策略限制，记录提示，不修改安全策略。若成功进入 ChemDraw，将香草醛的甲氧基末端再接一个碳，预期结构为 `CCOc1cc(C=O)ccc1O`。返回 PPT，确认 (a) 的结构图已刷新，其余五个对象保持原样。文字图注独立，此探针暂时保留原文。另存一份，完全关闭该副本后重新打开并再次双击，确认改动仍可编辑。

将改后副本带回生成环境，对可信样稿运行以下检查。只读解析，不触发 OLE 激活。

```bash
"$SKILL_PYTHON" scripts/check_chemdraw.py "$TASK_OUTPUT/molecules.pptx" --edited "$TASK_OUTPUT/edited.pptx"
```

按页码和对象名查看 changed_fields。检查目标的 smiles、cdx_sha256 和 preview_sha256，结合实际显示复核。预览重新编码也会改变哈希。其他对象重新序列化时应核对其化学内容。仅支持本生成器的顶层对象。Windows 写回若改变类名、结构流或预览组织方式，应留存副本继续分析，解析失败本身不能证明编辑失败。

[Mac 原记录](../assets/validation/chemdraw-ole.json)覆盖六个结构的生成、显示、保存、独立重开和提取。[Windows 实测](../assets/validation/organic-chemistry.json)覆盖 67 个结构的独立另存与一个对象在 PowerPoint 正常编辑视图中经 `DoVerb(1)` 激活、修改、保存和重新激活。隐藏窗口直接修改曾仅更新预览，须按保存后的 CDX 判断。



[本轮 Windows 检查](../assets/validation/organic-depth.json)区分独立 CDX 另存、嵌入对象编辑和整页重开。拖动分子后，对带绑定的机理图使用 [relink](organic-electrons.md)。圈负号是矢量预览中的电荷字形，ChemDraw 读取原子正式电荷。宿主更新预览时可能改回普通负号。更换结构或重新排布原子后需要重新指定锚点。
