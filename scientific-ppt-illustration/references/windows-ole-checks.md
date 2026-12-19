# Windows 原生对象复核记录

2026-12-18，Windows 桌面版 PowerPoint、OriginPro 2027，使用合成数据和新副本。结论只适用于下列用例。

| 项目 | 实测结果 |
| --- | --- |
| Origin 激活 | 在 PowerPoint 对单个 Origin95.Graph 调用 OLEFormat.DoVerb(1)，打开独立 Origin 编辑窗口。未验证鼠标双击及编辑窗口直接保存回写 |
| Origin 修改与替换 | 从内嵌工程恢复 4 对 XY 值，在 Origin 将线宽由 3 pt 改为 6 pt，刻度由 18 pt 改为 20 pt。用 Copy Page 制作替换对象，成对替换 OLE 与 EMF，再用 PowerPoint 另存重开。工程与预览均更新，位置及类型未变。再次从嵌入流读回 6 pt、20 pt 和原始 8 个数值 |
| 多图投影 | LSV、CV、i–t、XPS、XRD、Nyquist 和原位 Raman 叠绘共 7 个对象，4 页宽屏。各图估算最终刻度 17.47 pt，交换两系列顺序后颜色与身份一致。实际检查四页 PowerPoint 导出图，XPS 从高到低。重新抽取并逐值比较 1,137 个数值全部相等 |
| ChemDraw 保存往返 | 6 个结构经 PowerPoint 另存、关闭、重开。逐项比对 SMILES、CDX 和 EMF 均未变。当次注册的 ChemDraw 26 本地服务器签名校验为 HashMismatch，未激活编辑器。不能据此认定双击、编辑或回写通过 |
| 上下标 | H、Fe、CO 的短后缀分别由小字号、手动偏移、独立文本框生成。修复后重开，读取 PowerPoint 基线 −25%、+30%、−25%，复查无对应候选 |

## 独立采样与误差棒追加测试

- 用 `examples/origin_curves_demo.py` 生成合成工作簿。两条曲线分别为 21 和 17 行，采样网格不同。观察 Bode 模值和负相位、带 Y 误差棒的 Tafel 散点与 Raman 叠谱。经 Origin 工程重开、Copy Page、PowerPoint 保存和重开、提取内嵌数据后，共比对 342 个有效数值。交换相位图的列序后物质颜色保持一致，误差棒与所属系列同色。
- 另测 XPS、XANES、EXAFS R 和 k 空间、FTIR，600 个数值核对一致。断点示例核对 13 个有效数值和缺口位置。临时隐藏图例后用实测墨迹选位，检查 PowerPoint 导出预览。单例结果不能代替任意模板或仪器格式的验收。
- 从上述已有工程副本提取字体、刻度、轴题、轴宽、线宽和比例，复用时按用户配置将线宽从 3 pt 覆盖为 2.5 pt，工程重开读数一致。单图 OPJU 路径另用 4 对 XY 数据验证。

## 有机合成样稿补测

[Windows 补测](../assets/validation/organic-chemistry.json)使用 PowerPoint 16.0 与 ChemDraw Professional 26.0.0.6141。在正常编辑视图用 `DoVerb(1)` 激活 3c，将氯改为氟，在 ChemDraw 保存并返回，PPT 另存后关闭重开。再次激活读到 20 个原子、23 根键及一个氟，化学警告为零，异构 SMILES 与 3b 相同。其余 52 个对象和预览均未变。此用例为 COM 激活，未测试鼠标双击。早期六分子记录保持独立。

## 复测方法

1. 仅用受信任的测试副本，记录 PowerPoint 版本、对象名、ProgID、注册服务器及数字签名。若签名与文件不符，先用可信安装介质修复并重新检查，不启动该文件。
2. 保存原始检查结果。用 PowerPoint 鼠标双击目标对象，分别记录是否启动正确编辑器、是否显示预期工程或结构、能否选中图线或原子。调用 DoVerb 的结果单列。
3. 在编辑窗口更改可识别的样式，使用编辑器的更新或返回命令。在 PPT 另存、关闭、重开，再次激活确认改动仍在。检查其他对象、图框、预览和数据或结构是否如预期。排除只更新预览、另存到外部文件或另行替换的情况。
4. Origin 用 `scripts/origin_figures.py compare before.pptx after.pptx`，原始构建用 recover 验证数值。修改后的对象须重新抽取对应版本并核实修改项。ChemDraw 用 `scripts/check_chemdraw.py before.pptx --edited after.pptx` 对照变化。仅文件哈希变化不足以证明回写。
