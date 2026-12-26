# 主文/SI 联查：连续或离散的括号子图号不能只查第一个

基线 `81c94f6e3c498b6eb39ead6ae83e86eede5dda9c`。五对独立合成 DOCX 先在未改统一入口执行“按 JACS 的投稿要求检查正文和 SI”，保留简报、完整审查 JSON 和输入 SHA；修改后在同一输入重放。使用现有定位器和声明证据，没有新增路由、改动论文、从图像猜面板或自动更新 Word 域。

| 已存稿件文字 | 原联合审查 | 修复后 |
|---|---|---|
| 主文引用 `Fig. S3(a)–(d)`，SI 的 Figure S3 只明列 a、c、d | 只列 S3a，一条警告也没有指出 b 未获证实 | 查看四项。S3a/c/d 指回同一份 SI 的第 3 段；S3b 标为父题注存在但字母未核实，建议看原图 |
| SI 的 Figure S1 题注写 `Fig. 7(a), (c), and (e)`，正文 Figure 7 只列 a、b、c | 只列 7a，没查 7e | 只查 7a/c/e，不擅自补 7b/d；7e 的待复核记录保留来源为 SI 题注、候选为正文第 3 段 |
| 倒序 `Fig. S8(d)–(a)` 及跨图 `Fig. 5(a)–6(c)` | 分别缺尾端或缺范围警告 | 核对四个明示端点，分别报告范围未证；不推断内部 |
| 两稿各有 Scheme 2，文中点名 `Scheme 2(A) and (C)` | 仅 A 报歧义 | A/C 均给两份候选；不因只有一份题注明列 C 而猜中 |
| 普通 `Fig. 2a–c` 加 Figure、Scheme 引用 | 五条正常定位 | 保持同样五条，原来可用的简写不必改 |

独立 ZIP/lxml 回查各条的候选文件 SHA、段号、原生段落标签和实际列出的字母。十个输入均未写回；受保护的 Zotero 缓存内包含一段伪子图范围，不计为稿内引用。两次真实“按 JACS 投稿要求排版正文，然后核查正文和 SI 的图注、原生 Word REF 域和书签”分别产生 9/8 处格式修订，复现相同提示，SI 副本均字节一致。独立比对主文所有原文字、6 或 7 个受保护 XML 子树（OMML、REF、Zotero、书签及协作修订）、未涉包部件。其中一个样本的 S3 来自缺书签的 REF **显示缓存**：文字路径仍查 SI，原生路径同时明确报告 `not_found_in_main_story`；另一处 REF 正常匹配。未把文字命中冒充有效原生跨文件链接。另一对稿件的云端 LibreOffice PDF 独立显示正文的 (a)/(b)/(c) 声明及 SI 题注中的 (a)/(c)/(e)；并非 Word 实机或检查绘图内容。

仅继承已经明确的 Figure/Scheme 父编号，支持由连接词、逗号、连续号连起的 ASCII 单字母（含大写及括号）；不把英文单词、单位、独立括号或引文域两侧拼成子图，不凭倒序、混合父图或复合端点补项。没有解析任意自由英语、罗马多级子图或任意学科面板系统；题注未列不等于图中没有。

Independent integration on `2472101`: five real main/SI pairs yielded 20 binding records and 22 candidate locations under the direct native XML oracle. S3b/7e remain parent-only unverified for visual review, reverse/cross-parent ranges visibly warn, duplicated sources remain ambiguous. Native REF and text-caption target evidence remain separate, JACS candidates retained 7/6 protected native subtrees with 9/8 formatting changes and byte-identical SI; auxiliary rendering does not replace Word/figure-content validation. Root combined regression: 252 passed, one opt-in skip; independent development 355 passed.
