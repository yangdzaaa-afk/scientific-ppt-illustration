# 图表编号的来源不能来自另一篇论文的题名

基线 `49083498b36e5a118dd2d20c5cc829cb636a2244`。三套合成主文 + SI、两个独立缺陷样本和一个正常对照；统一入口为“按 JACS 的投稿要求检查正文和 SI”，同时使用 `--execute --brief --audit-json`。另用真实“按 JACS 投稿要求排版正文，然后核查正文和 SI 的图注、原生 Word REF 域和书签”生成两套候选。没有私稿或实际外文论文。

| 冻结输入 | 旧版 | 现在 |
|---|---|---|
| 明确 Bibliography 样式的参考题名以 Figure S7. 开头；另一个编号条目提及 Figure S1 和 Table 48。实际正文只引用 Figure 1、S2，SI 还引用未提供的 S7 | 将题名当作可用 S7 图注、S1 误作已引，反而报缺 Table 48。格式候选把第 6 段文献题名写成 Figure | 正确报 SI 缺 S7 与其 S1 未被正文引用，不再报 48。候选实读该段修改后的段落样式，使用 reference_item 规则，其 basedOn 仍为原 Bibliography；真实 Figure 1 不变 |
| 主文的普通正文两侧夹有 Zotero 引文域；另一个 CSL 域仅显示“2”。SI 的 Zotero 书目域跨两段，缓存里有 Table S7. 以及外文 Figure S1、58 | 联合回执产生 10 条图表引用；错误拼出 Figure 2，外文题名遮住真正缺的 S7 表 | 剩下 5 条实际本稿引用。两端真实 Figure 1、S2 仍精确命中；真正缺 Table S7、Figure S99，S1 未被作者正文引用。域结束同一段的真实 Figure S2 继续命中 |
| 参考文献后的新结果章节、普通 Word REF 和一个未知插件结果 | 2 条正常跨图命中、2 条实际缺号 | 相同的 4 条结果；不把所有域或“参考文献之后”一律屏蔽 |

复用已保存正文 story 的 Word 域结构与现有引用管理器识别逻辑，保留跨段/嵌套来源、前后普通文本与原 XML，不列长篇书目信息作为证据；条件不明时不推断作者在引用哪一张图。普通 REF/SEQ 不会因缓存是数字而被删除。未知插件不冒充已识别管理器。已识别的未闭合文献域返回范围未证；此前能看到的候选位置保留，但不声称唯一、不报绝对“未引用”。短回执保留实质缺号、文献范围计数和既有投稿提示；冻结的混合样本由约 19.7 kB 到 18.6 kB，另一个本来就正确的对照因解释范围略增。字节数不是模型 token，未测模型用量。

用 ZIP/lxml 独立计数原表述、样式 ID、跨段 begin/separate/end、真实指令和缓存、书签及公式，核对源 SHA-256 和每一个命中目标的来源哈希。两套 JACS 副本新增 6/8 处格式修订，SI 副本皆逐字节相同；混合源的两个引用管理器域、原 REF、书签、OMML 与既有协作修订共 7 个子树经 exclusive C14N 验证不变。LibreOffice 辅助 PDF 仍显示那条 Figure S7 外文题名；它仅不能作为本稿图注，不是把文字隐藏或删除。没有启动桌面 Word、更新域或认证最终投稿。

范围：只覆盖图表题注/正文引用及明确文献段落的角色，不搜索外部资料、不推断未标记的普通外文标题、不保证其他抽取器或自定义分页规则使用相同筛选。[Zotero 字段与文献库](https://www.zotero.org/support/kb/word_field_codes)；[Microsoft Word 域清单](https://support.microsoft.com/en-us/word/list-of-field-codes-in-word)。

Independent integration on `62f81e2`: replayed all three frozen main/SI pairs with the separate native XML oracle. Confirmed 12 real bindings across the three cases; true missing Figure S7, Table S7, Figure S99, Figures 3 and 15 remained identified, uncited S1 was not silently resolved. JACS candidate changed 6 and 8 formatting elements, with the bibliography style retained and all seven protected native subtrees unchanged; original inputs and SI preserved. The only patch conflict was adjacent documentation from the quantity-script fix; both notes retained. Combined latest-tree regression: 222 passed, 2 Windows opt-in skips.
