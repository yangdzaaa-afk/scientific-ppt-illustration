# 化学式、分子标签与 3D 分子模型

## 化学式文字

普通 `Canvas.text()` 会转换已有 Unicode 上下标，但不猜普通数字的科学含义。新写化学式、离子电荷、同位素或反应条件时使用 `Canvas.formula_text()`，同时遵守[全局科研文字规范](native-scripts.md)。

```python
c.formula_text('co2-label', 'CO2', 100, 100, 160, 40, size=18)
c.formula_text('sulfate-label', 'SO_4^2-', 100, 150, 220, 40, size=18)
c.formula_text('amine-label', '*N(CH_3)_2', 100, 200, 260, 40, size=18)
```

规则：

- 普通数字会按分子式习惯转为下标，例如 `CO2`、`Er2O3`、`HCON(CH3)2`。
- 对电荷和价态使用显式 `^`，例如 `Fe^3+`、`SO_4^2-`、`+e^-`；不要让自动下标猜测电荷。
- `*`、括号、连字符和键号保持为可编辑文本；一份公式由多个原生 run 组成，而不是 Unicode 下标字符或图片。
- 交付前检查 `a:rPr/@baseline`、run 文本、字号和 PowerPoint 导出结果。自动适配可能改变文本框高度。

## 分子几何

分子式只说明元素计数，不能唯一确定键连通性、异构体、键级、构象、手性、吸附端位或表面姿态。必须按下列优先级提供几何依据：

1. XYZ/SDF/MOL/CIF 或计算得到的笛卡尔坐标＋键表；
2. SMILES/InChI，再用独立工具生成并记录构象；
3. 只有分子式时，只能画明确标注为示意的标签或简化结构，不能声称还原真实 3D 分子。

`scripts/molecules.py` 接受显式原子坐标、元素、键级和投影参数，生成可编辑的原生球棍模型。它通过元素半径、键级、深度排序和固定视角保持相邻步骤的一致性；径向渐变与分层键线增强球体深度，所有效果仍是可编辑对象。`native_atoms=True` 可实验性地给原子椭圆加 PowerPoint 原生倒角。输出仍是固定视图投影，不是可任意旋转的分子 CAD。`bond_valences()` 提供逐原子键级和供场景层检查；电荷、配位和自由基的允许价态由调用方明确判断。屏幕坐标模式 `projected_illustration.projected_molecule()` 的可选 `depth_scale` 控制近大远小的投影球径；默认 0 保持原始尺寸，调节后仍须分别检查键端点和遮挡。

如果只有 SMILES，`examples/prepare_molecule_model.py` 可以在已有 RDKit 的环境中生成一个近似 3D 构象 JSON，再由 `MoleculeModel.from_json()` 读取。该构象用于插图，不等于实验或量化计算坐标；有 SDF/XYZ/计算坐标时优先使用原始坐标。

不要用“几个彩色球＋任意线段”替代真实拓扑。表面吸附图还要记录锚点、吸附原子、法向、倾角、遮挡和表面晶格；没有这些依据时，标签应写成 schematic / illustrative。

对 O→Cu、C→ZnO 这类原子选择性吸附，先绑定原子 index/元素与目标材料/位点，再从该原子的可见边缘生成吸附线。不能把分子中心或默认第一个 C 当成所有吸附线的起点。同一分子双位点吸附应复用同一组原子；保存后检查线的实际端点及其最近的原子，并与目标表面材质核对。吸附虚线与分子内部共价键分别维护。

## 参考图的判断

按图复现时，可以根据原图记录可见原子的屏幕位置与遮挡，使用 `projected_illustration.projected_molecule()` 绘制；这与 `molecules.py` 的笛卡尔坐标投影是不同输入模式。屏幕位置不能声称为实验或计算的三维坐标。具体流程见 [reference-reproduction.md](reference-reproduction.md)。当前 C–N 示例使用该模式，并以独立化学键表保留甲基 H 和酰胺 N 的三条键；表面是示意堆积，不表示晶体学结构。
