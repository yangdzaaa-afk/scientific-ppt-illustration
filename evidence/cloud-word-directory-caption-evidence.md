# 图目录中的旧标题既不是实际题注，也不是正文引用

基线 `3c58cc0c13c5b3f00bc6bd398bfac4abc3f9be8b`。先冻结六对独立合成主文/SI、预期和原始回执，以同一条“按 JACS 的投稿要求检查正文和 SI”真实执行 `--brief --audit-json`；不从用户论文取样。问题在题注证据的读取，不在目录插入或编号器。

| 原稿 | 原联合核查 | 修复后 |
|---|---|---|
| 正文引 S7、S1，SI 的 S7 只出现在旧图目录，S1 才有实际题注 | 两项均报精确找到，SI 被计为两条 Figure 题注 | S7 缺实际题注、S1 仍精确，SI 计一个。旧 S7 行仍留在文档 |
| 主文图目录抄了一次 Figure 2，旧标题还提 Table 9；实际只有真实 Figure 2 | 同号歧义、重复号、缺 Table 9，另计一条早已失效的 Figure 3 | 真正的 Figure 2 唯一命中；不加幽灵图表、不报虚假缺项 |
| 同段真实引用旁含简单目录、目录中的数字片段、Figure 5 真实题注被插入缓存“(d)” | 误报 S77/Table 9，缓存数字能拼出不存在的号，跨稿 5d 被证实 | 真实 1/S2 仍中，真实缺 S99 仍报；5a 有作者原文，5d 只获证父图，需看图。目录缓存边界和文献字段边界分别计数 |
| SI 原生目录没结束，S7 的性质不能判定 | 缓存内 S7 当作真题注 | 范围未证；保留能确知的 Figure 1 位置，不宣称 S7 命中或缺失，不断言未引用 |
| 普通无目录、普通 REF、未识别插件、字面写着 TOC 的正文 | 原来正确的引用和缺项 | 完整保留，不按样式名称或单词黑名单猜测 |

复用现有原生域索引在一次扫描中区分文献与目录；简单/拆分/跨段/嵌套结果均保留真实来源，空结果也形成硬边界。未确认的动态操作符不被拼成已验证的目录。正式报告分别列出带目录边界和文献边界的段落数，而不泄露整个缓存内容。仅约束已辨认的原生 TOC 域，**不**把手工输入的目录、任意未知插件或普通文本一律排除。参见 [Microsoft：TOC 可由标题、样式、题注等生成，域结果不同于源材料](https://support.microsoft.com/en-us/word/field-codes-toc-table-of-contents-field)。

独立 ZIP/lxml 审核重新遍历实际文档，核对每个候选的文件哈希、真实段落及其字符是在域内还是域外。旧回执有三个第一手原生位置实际来自目录缓存；新回执中十个位置均来自目录外的实际文字，进一步按来源确认子图字母。两次真实 JACS 排版+主文/SI 联查，主文产生 2/12 处格式修订，7/14 个原有原生保护记录（包括既有修订、OMML、书签、REF/引文以及缓存字符，按样本适用）和所有原文字不变，SI 副本与源的字节相同。另用带物理嵌入图像、四格数表、原生 SEQ 与 REF 的独立控制：两份稿件的引用均指向主文第 5 段真正题注，原生 REF 缓存可证匹配，图像、绘图/XML、数表和目录不动。三份云端 LibreOffice PDF 仍呈现旧目录行和真实题注；不是删除可见内容，也不是 Word 桌面、图像语义或实时域刷新验证。

Independent integration on `da420c0`: all six frozen real main/SI pairs, direct native XML/cache scope checks, JACS candidates and an additional actual image/SEQ/REF/bookmark/native four-cell numeric table control passed. S7 cache-only entry was missing, duplicate real Figure 2 resolved once, genuine external-cache author prose survived, unclosed directory target scope stayed unverified. JACS changed only allowed format elements (2/12) and kept 7/14 source records, native media hash and SI bytes unchanged. Root focus regression 202 passed; development 368 passed. Auxiliary rendering retained stale visible directory text; no native field refresh.
