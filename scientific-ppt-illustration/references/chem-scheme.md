# ChemDraw 跨图比例与结构核查

新建同篇论文的结构时先用已确认样图或用户的尺寸定义一份 `SchemeScale`，在不同页、不同文件中复用。以下为示例，单位为 PPT 上的 pt。脚本按实际绘制的原子中心距离统一中位键长、原子标注字号和普通键线宽。相同结构的等价 SMILES 复用统一朝向。框过小时扩大分子区域或重新排版，禁止只缩小一张分子图。

[有机合成配置](organic-synthesis.md)默认使用 `journal`，从 ACS Document 1996 的 14.4 pt 标准键长、10 pt 原子标签和 0.6 pt 普通线宽起步。`layout="auto"` 比较 RDKit 与 CoordGen 等候选，输出时核对 CDX 立体化学。`scope` 对齐公共核心，`route` 保持步骤间比例。无显式 `scheme` 的低层 `add_chemdraw` 仍按目标框适配。

```python
from chemdraw_ole import SchemeScale, add_chemdraw
scale = SchemeScale(bond_pt=20, label_pt=9, line_pt=0.9)
add_chemdraw(slide, "Reactant", "CCO", (30, 40, 140, 90), scheme=scale)
```

多文件只读检查用 `python scripts/check_chemdraw.py main.pptx --peer si.pptx --native --tolerance 0.05`。可重复给出 --peer。混合 PPT 只扫描 ChemDraw。--native 允许桌面软件保存后的控制流和预览格式，对脚本原始输出优先使用默认的严格校验。--edited revised.pptx 可按页码和名称列出结构、文字、二进制、预览及尺寸变化。

要核对身份，提供 `--expected expected.json`。例如 `{"1/Reactant": {"smiles": "CCO"}, "1/Salt": {"text": "NH4Cl"}}`。只用可靠的独立参照。立体化学及同位素也参与比较。CDX 纯文字及只有单个标注、无顶层键的简写按文字核对，不能据此判定分子连接关系。未提供参照的条目单列。多分子、复杂配位与嵌套结构需人工检查。

`scales.review` 列出跨文件中位数离群、同一结构比例变化、形变与无法核查的对象。桌面原生图的尺寸用 CDX 几何、EMF 物理框及 PPT 比例估算。重新保存后几何信息过期时不会继续使用旧记录。需结合 PowerPoint 实际预览核对，必要时在独立副本中验证 ChemDraw 激活和回写。

## 单个对象回写

对本机可信文件，在 ChemDraw 单独保存修改过的 CDX。先确认目标页、对象名及独立化学参照，然后执行 `python scripts/chemdraw_update.py source.pptx "1/Reactant" drawing.cdx result.pptx --smiles "CCO"`。文字标签用 --text。可指定 --bond-pt，超过原框则停止。未指定时按原框等比居中，复核全图比例。仅支持未分组且独占 OLE 及 EMF 部件的对象。

脚本经本机 PowerPoint 生成原生对象，核验 CDX 和其他分子，交付前重新打开并检查实际结构和预览。仅修改内存中的对象然后保存 PPT 可能丢失修改。检查修改后存档的 CDX，不以窗口内状态判断成功。

## 配位与立体化学

在上述检查命令中增加 `--chemistry`，逐结构记录组分数、总形式电荷、金属原子邻接及供受方向、RDKit 可识别的手性原子和双键构型。编号按规范化 SMILES 读回后的原子顺序从 1 起算。金属邻接的 donor 表示相邻原子供电子给中心，acceptor 表示箭头由中心指向相邻原子。普通单键与显式配位键分别保留。参考 SMILES 中的点保留离子和断开片段，映射序号不参与身份比较。

```json
{
  "1/Complex": {
    "smiles": "N->[Pt+2](<-N)(<-[Cl-])<-[Cl-]",
    "opposites": ["Pt:Cl-N", "Pt:Cl-N"]
  },
  "1/Product": {
    "smiles": "F[C@H](Cl)Br",
    "require_stereo": true
  }
}
```

默认严格比较连接、同位素、形式电荷和已声明立体化学。未指定的参考构型不能自动替代图中明确的构型。有相同未指定立体信息的两份图时，`require_stereo` 额外拒绝 RDKit 能识别但未指明的立体中心或双键。复杂立体组、通配或查询原子、无法完整解析的片段需要另行核验。

`opposites` 仅核验四配位十字形投影的相对位置。按中心及对位供体原子的元素名比较，对位两端按字母排序，重复项保留。单个 CDX 含多个相同金属中心时使用合并的配对表。同元素不同配体、倾斜视图、八面体异构、轴手性等需独立三维参照，不能用平面邻接作为验收证明。图中读取的 E/Z、R/S 也只反映图示，不证明实际样品的构型。
