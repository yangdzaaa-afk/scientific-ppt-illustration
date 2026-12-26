# 主文与 SI 的原生数值上下标：不是把所有字符接成十进制

基线 `f6e796158c95dc986775f756f8cdde652398f3b6`。四组非私人、冻结的 Excel + 主文 + SI 对账清单；真实统一命令以“把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值”执行，保存 brief 与完整 audit。表中各控例均有原生 ZIP/XML 与 XLSX 单元格的独立核验。

| 实际选中内容 | 旧版结果 | 修改后 |
|---|---|---|
| 表中是 12 mA。主文“1”后“2”通过字符样式 basedOn 继承上标；SI 是普通 12 | 两稿都报 found 12 | 主文列明上标及来源，待审不猜；SI 仍 found |
| 单位行的 `−2`：主文真正上标、SI 真正下标；另一列的值为主文 1₂、SI 通过显式 baseline 恢复的 12 | 都报告不同文档的数值匹配 | 上标的 mA cm⁻² 与基线 12 仍匹配；SI cm₋₂ 及主文 1₂ 分别点名所在单位行、数值行，不换算 |
| 工作簿 10 mV/s；两份稿都是 1×10⁻² V s⁻¹，一份直接格式、一份继承；另有完整下标 RHE，普通真差 13/12 | 继承记数法误报 not_scalar | 直接与继承都换算 10 mV/s，RHE 保留、13/12 仍 different |
| “2”只有 `w:position` 样式抬升；SI 显式写入零抵消继承 | 两稿都 found 12 | 抬升不是指数也不是基线数字的证据；这台 LO 仍把 SI 的 2 抬升，单列复位未证。没有继承偏移的普通零设置单测仍匹配 |

共用已发布的样式级联与已有标量、单位、参比电极解析，不从字符字体大小推敲指数。每个普通 run 解析一次，按原字符区间存显示风险与上下标；多个查询可复用结果。对已识别的标量语法，只接受完整科学记数指数、已支持单位末指数以及整体下标的确切参比名；其余科研量保守复核。原先单位/参比被修订或域截断、数字或符号被隐藏的两类诊断优先，不能被较弱的“上下标未证”盖过。已验证前两轮的冻结集和真实 CLI；没有接受/拒绝修订、刷新域或改变源数据。

辅助 LibreOfficeDev 26.8 的冻结 PDF：普通“1”的基线 y=82.45 pt，主文“2”的 y=78.05 pt（高 4.40 pt）；普通 SI 的 12 同一行和大小。单位上、下标与同一行普通字的 y 差分别为 −4.40/+1.00 pt；直接/继承的正确科学记数法在这个渲染器几何一致。它不是原生 Word；特别是不能将一次偏移复位的规范预期当成所有阅读器下的显示证据。JACS 候选新增 2 处真实格式修订，重新对账仍保留上述结果；SI 逐字节不变，主文的 OMML 上标公式、REF 指令与缓存、书签和已有协作修订共 5 个受保护 XML 子树按 exclusive C14N 一致。此核查不计算任意幂、重建图像内文字或证明最终输出的普遍显示。

来源：[Microsoft：VerticalTextAlignment](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.verticaltextalignment)、[Microsoft：Position](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.position)。可复核脚本及全部合成资料随本轮证据存档。

Independent integration on `4908349`: four frozen real unified CLI cases, standalone actual Word/Excel and glyph-baseline oracle, plus a separate JACS candidate with two native formatting changes passed. Raised `1²` and lowered `1₂` or `cm₋₂` remain unresolved rather than transformed into a ground-state scalar or density unit; actual direct/inherited scientific notation and complete subscript RHE match the declared reference; true differences remain. Position-only and inherited reset uncertainty remain review items. The independent raw XML check confirmed five protected subtrees unchanged, including OMML, REF/cache, bookmarks and collaborator revision. Independently ran 102 focused tests including the two prior structural/visibility controls. No actual Word desktop session.
