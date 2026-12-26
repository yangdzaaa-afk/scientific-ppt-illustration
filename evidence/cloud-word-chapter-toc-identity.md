# 章节目录与图表目录必须按域的来源区分，不能只找字面 TOC

基线 `24721015a351f658fa768b3a2a14923c646fa4ec`。普通论文请求“按照给定规范，设置 Word 自动章节目录，保留原有图表目录”，使用既有的 `{"layout":{"toc":3}}`，另用“设置 Word 页眉页脚和自动目录”“按规范排版 Word，添加章节目录，不刷新已有域”交叉复演。十二份独立合成 DOCX，不使用真实论文。旧行为、原生指令、缓存和源文件哈希先冻结，输入复用而不重造。

| 原文实际域结构 | 旧行为 | 现在 |
|---|---|---|
| 只有 `TOC \c "Figure"`，或只有 `TOC \a Table` | 报已保留章节目录，实际只有图目录或表目录 | 原目录及缓存不动，另加一个 `TOC \o "1-3" \h \z \u`；明确待桌面更新。重跑不再插入 |
| 正常 Word 自动目录内容控件，章节指令拆成三个 run，缓存跨两段并含 PAGEREF | 漏认已有目录，又加一个章节目录 | 识别完整章节来源，沿用原先 1–2 级、原缓存和控件；此例输出与源字节相同 |
| 章节目录加两个图表目录；完全没有目录；简单域形式的章节目录 | 对照中原有功能正常 | 保持原有三套、首次只添加一个、正常沿用；回执区分已存章节目录数与保留的题注目录数 |
| 两个章节目录、IF 结果中的 TOC、待定修订或跨修订的指令、自定义样式及书签内的局部目录 | 六例均报告 preserved，掩盖真实范围问题 | 六例均拒绝且无产物。不擅选、不删除、不接受修订、不刷新旧缓存 |

使用原有页码域扫描器抽出的共享扫描函数，按字段所有者读取当前指令、隔离结果/修订/控件，不拼接动态操作数。判据来自 [Microsoft：TOC 域所选来源与开关](https://support.microsoft.com/en-us/word/field-codes-toc-table-of-contents-field)：普通目录或已验证的章节/大纲来源与 SEQ 题注来源不同；TC 标记、自定义样式、书签局部范围或未知/混合指令不冒充可证明的整篇章节目录。保守支持常规配置而非模拟全部 Word 域语言。

独立 ZIP/lxml 复核六份成功候选：三份未改文件完全同字节；三份新增目录有独立 begin/指令/separate/end，dirty 标志为真、结果区尚无缓存。仅删掉这一新增段后，整个 document.xml 的规范化树与源相同；其他包部件逐个哈希相等。每份源都保留既有 Zotero、原生 REF 与书签、OMML 和协作插入。额外的授权用例明确区分通用 host 权限、单独要求刷新、禁止刷新及原件中仍有其他目录；未启动 Office。云端 LibreOffice 只在独立转换中辅助产出四对 PDF，原图表目录/章节缓存和正文可见内容保持；它不验证 Word 页码，也不意味着已刷新新目录。本轮不访问用户电脑、不更新网页链接、不自动验收排版。

Independent integration on `3c58cc0`: 12 real unified CLI cases and direct native package oracle confirmed three inserted chapter TOCs, three byte-identical retained TOCs and six uncertain/duplicate scopes safely refused. The six additional permission scenarios confirmed ordinary allow-host did not trigger a refresh; negative, silent, mixed-directory and absent authorization cases failed safely. Four auxiliary LibreOffice before/after pairs retained the visible source content and directory caches. Combined latest-tree root regression: 348 passed, one opt-in skip; development 270 passed. No Word COM refresh or desktop Office execution was performed.
