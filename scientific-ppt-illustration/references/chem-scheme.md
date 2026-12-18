# ChemDraw 跨图比例与结构核查

新建同篇论文的结构时先用已确认样图或用户的尺寸定义一份 `SchemeScale`，在不同页、不同文件中复用。以下为示例，单位为 PPT 上的 pt。脚本按实际绘制的原子中心距离统一中位键长、原子标注字号和普通键线宽。相同结构的等价 SMILES 复用统一朝向。框过小时扩大分子区域或重新排版，禁止只缩小一张分子图。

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
