# Word 页脚：区分 IF 指令里的页码操作数与独立 PAGE 域

基线 `49718302a689fdb6f55b1f7b734ef4fd5cbb0e21`。九份冻结合成 DOCX，分别通过实际统一入口“修改 Word 原生样式并设置页码”和第一节 `page_number:true` 的本地规范运行。旧版只要字段清单里出现 PAGE 就报已具备页码：IF 指令里的复杂 PAGE（分成 PA/GE 两段）以及独立存储形式的 fldSimple PAGE 两种操作数都误过，实际整包未改；残缺的 IF 反而写出了无法核实范围的新文件。

- **确实没有独立 PAGE**：两种 IF 操作数样本各仅在原页脚末尾增加一个原生 PAGE。原 IF 指令/分隔、显示缓存 Chapter、作者已有的插入修订、文献域及数值数据都原样保留。PAGEREF PAGE、NUMPAGES 的普通反例仍按需添加。
- **已经有独立 PAGE**：顶层简单 PAGE（带锁、dirty、罗马数字开关）、拆开 run 的大小写复杂 PAGE、条件操作数旁另有真实 PAGE，都整份 DOCX 字节一致；不更新、不解锁、不因数字为空或陈旧而重复插入。
- **出现“PAGE”但无法核实独立显示**：只在其他字段的结果缓存，或只在待处理插入修订里，均不生成候选，不猜测是否该重复；未闭合范围也拒绝。测试另覆盖删除/移动修订、条件替代、文本框、普通内容控件、跨段完整复杂域、重复分隔和可能拼错字段名的嵌套情况。已有明确独立 PAGE 时无需仅因其他可疑候选再加一个。

独立 ZIP/lxml 核验先定位正确的 document→footer 关系，再检查真实字段的 XML 顺序、原始缓存和变更后的字段指令。成功新增的三例仅 `word/footer1.xml` 有变化，原段落 exclusive C14N 一致，新 PAGE 只有待更新字段结构，不伪造缓存的 1、2。在两页显式样本的辅助 LibreOffice PDF 中，原稿仅有 Chapter 及其协作备注；新稿仍有原标签，分别另见页码 1、2。不是 Microsoft Word 实机证明，不能由此断言所有宿主、字体或修订视图的版式。

JACS 主文/SI 合成工作流先产生 3 处格式修订；随后补页码只改页脚部件，正文、文献域、书签与协作修订均保持，再次运行整包逐字节不变，SI 相同。与上一轮多节范围补丁按顺序应用后同样保守：只改所有者会传到未选节、只改继承节会丢失非简单来源，两种均无候选；两个继承节获同一明确授权时真正只加一个独立 PAGE，不改变原 IF 或继承链接。无真实私稿、用户电脑或在线 CI。

实现只替换现有 `_has_page_field` 的委托，不改既有布局写入、跨节归属或通用引文/域索引；新增的检查器仅识别是否保存了结构上独立的 PAGE，复杂域只保留识别操作符所需的短前缀，不解析或外发完整引文元数据。参见 [Microsoft FieldChar](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.fieldchar) 和 [FieldCode](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.fieldcode)。

Independent integration on `dad516c`: nine frozen actual unified CLI cases and the separate XML oracle passed. Three genuine missing standalone PAGE cases added exactly one field; three valid existing PAGE cases returned byte-identical files; three uncertain stories refused without candidate. JACS three previous formatting marks, body/bookmark/field content and SI were preserved, only footer1.xml changed in the page-number round, repeated application whole-file identical. Root relevant regression 121 passed; separate development 268 passed and overlapping combined-section 75 passed. Auxiliary LibreOffice is not desktop Word certification.
