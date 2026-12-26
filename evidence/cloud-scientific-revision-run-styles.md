# Word 科学文字修订：保留每一段原生格式，而不是复制选区首词

基线 `dad516cd94fb30bdc99af286bf7e49ac8da04f8a`。旧版的普通替换已做局部文字差异，但新文只要含上/下标，写入器就对所有新 run 使用旧选区第一个 run 的格式。仅核对修订 old/new 字符或上下标，发现不了字体、斜体、颜色与协作格式历史的漂移。

| 冻结的真实统一 CLI 情形 | 原结果 | 本轮 |
|---|---|---|
| `Kinetic SO₄ peak shifted → Kinetic SO₄ band shifted`，开头蓝色斜体、化学式红色粗体、后文深色常规 | 逐字符独立核验为 **16/24** 处错套首词格式 | **0/24** 漂移；包括未改的分子式 |
| 只把 `signal at 2 × 10⁻³ V` 的指数改成负四，量值/指数/单位有各自原格式 | **10/20** 处漂移 | **0/20**，指数仍在上标位置，并使用原指数对应属性 |
| 四个 run 各有独立作者/日期与先前字号记录；或全稿同语、仅限明确原生批注 | 前者因插入分支丢失格式历史而无法安全决定；后者虽能改，但也漂移 16 处 | 能生成、单独接受或单独拒绝；两例均 **0/24** 漂移。保留的历史内容/作者/时间不被接受，拆分副本分配不同的修订 ID |
| 不等格式的整个选区被改写为无可靠对应的新文字；或同一化学式不同颜色、删到只剩一份 | 仍报成功，沿用第一种格式 | 明确拒绝，不产出候选；重复化学式前后虽有相同上下文，也不据此猜测留下哪种颜色 |
| 无科学下标的普通替换；只存在于受保护域里的原文 | 前者正常、后者不写 | 行为保持 |

七份合成原稿分别执行实际自然语言替换，对成功稿再分别接受和拒绝；额外作了有两种颜色而外围文字可对齐的独立反例。独立 ZIP/lxml oracle 核对每个字形的整块 run 属性（只忽略为副本重分配的格式修订 ID）、实际文本、下标/上标与所有未选区域；未改动 Zotero/REF、书签、OMML、图片、既有协作文字修订和其他包部件，拒绝后的主文 C14N 与源相同。JACS 主文/SI 联合候选先产生 8 处格式修订，再局部改稿；24/24 个目标字形保持相应原生属性，SI 文件字节不变。

辅助 LO PDF 中，源 SO₄ 为 `#AE2632` 粗体，后文为 `#252525` 常规；旧接受稿中两者都成了 `#254A90` 斜体，新接受稿恢复对应表现，数字 4 相对基线仍低 1 pt。此为云端 LibreOffice，而非 Microsoft Word 桌面。新机制复用原生修订 target/range、保护规则、上下标继承解析和单项决定，不按首词统一样式；差异前后相同部分先截去，必要时才有界核查不同格式的等价来源，不计算模型 token。原稿不写回，不联网访问科研资料。[Microsoft：rPrChange 中的旧格式](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.runpropertieschange)。

Independent integration on `81c94f6`: seven real unified requests and the independent native package oracle measured zero formatting drift over the 24/20/24/24/25 glyph cases; protected and ambiguous inputs produced no candidate. The separate repeated-different-color tie was refused; all 24 glyph properties matched after JACS eight formatting revisions, paired rejection restored exact canonical document XML and SI bytes. Combined root regression: 264 passed, one opt-in skip; development regression 264 passed.
