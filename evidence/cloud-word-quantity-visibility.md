# 可见的负号不是 ZIP 中出现的负号：Word / SI / Excel 只读证据
基线 `51e0c78260a79f1aa6a4531df80bfea1befac068`（含单位/参比完整边界保护）。三个独立合成 manifest，六份原生 DOCX、三个 XLSX；冻结哈希，实际调用 `scientific_ppt.py --request "把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值" --source <manifest> --execute --brief --audit-json <file>`。没有私人科研数据。

| 已保存的选区 | 旧行为 | 新结论及独立对照 |
|---|---|---|
| 工作簿 −10 mV，主文只有“−”启用 run 隐藏属性、SI 普通 | 两份均 found −10，差 0 | 主文待审（w:vanish / direct run）；SI found。单设网页隐藏的主文也单列待审，不猜普通 Word 打印视图 |
| SI 表头 mA cm⁻² 的原生上标“−2”带继承的隐藏字符样式；另一个表格数值继承隐藏段落样式 | 两条误报 found | 分别点名单位第 1 行及数值第 2 行与样式来源；不发送猜测的数值、换算或差值 |
| 原生单位指数仅依赖两级 vanish 开关抵消 | found | 标记 style_toggle_cancellation_unverified。规范中样式属性为开关；本云机 LO 仍不显示该指数。不能靠解析器理论结论认证跨阅读器可见 |
| 独立普通原生上标；显式 run 关闭继承隐藏；明确后缀外有隐藏批注及无效的 REF | 普通及明确关闭可匹配 | 仍 found；其他位置独立审阅。−11/−10 mV 的真差保留为 −1，表中 13/12 的真差为 +1 |

新判断只在绑定的普通字符区间/表坐标执行。文档默认、段落与字符 basedOn、声明的表格样式纳入；只检查活动属性，历史 `rPrChange` 中的旧设置不修订现值。条件样式涉及隐藏、不唯一或循环的样式链、非法布尔值不当作已证可见。直接 off 不等于样式级 false；后者不解除已有 vanish。不同确定性原因不混同，未验证的结构性单位/参比优先。忽略普通文本之外的段落标记专用属性，不以 specVanish 单独断言普通 glyph 消失。

独立 ZIP/lxml 读取源 XML、样式绑定、原生表格/上标、XLSX 单元格值和单位，核对所有输入 SHA-256；LibreOffice PDF 辅助显示主文只有“10 mV”，普通 SI 显示“−10 mV”，普通表头/直接 off 保留指数。PDF 并非 Microsoft Word 证据；LibreOffice 在本例中不显示 webHidden 字符，不意味着微软的普通打印视图同样隐藏。另用一条真实 JACS 格式+SI 联合入口生成待审副本，新增 6 处格式修订，重新对账结论不变；原文、活动隐藏设置/字符样式、单独的 REF 域代码和保存缓存保持，SI 副本逐字节相同。未接受修订/刷新域，也没有诊断所有可能的视觉隐藏（颜色、剪裁、图片文字、宿主显示开关等）。

原始规范依据：[Microsoft Open XML：Vanish 样式切换与直接覆盖](https://learn.microsoft.com/en-us/office/open-xml/word/how-to-remove-hidden-text-from-a-word-processing-document)、[WebHidden 仅针对网页视图](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.webhidden)、[SpecVanish 的适用范围](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.specvanish)。此处只审阅，未用示例中的删除操作。

Independent integration on `3c5433b`: three frozen actual CLI groups, raw saved Word XML/workbook/original-hash oracle and a separate real JACS candidate roundtrip all passed. Hidden direct sign/webHidden and inherited table exponent/value no longer certify a number; visible ordinary rows, explicit direct-off and bounded notes remain valid, actual differences retained. Six actual formatting revisions preserved active flags and saved REF/text; the original and SI remain unchanged. Independently ran 112 relevant tests. No desktop Word run; the also-frozen inherited superscript (1² misread as 12) is a separate open limitation, not counted as fixed by this visibility change.
