# 多节论文：按指定节改写默认页眉/页脚，不把修订标记泄露给其他节

基线 `90dc926a7e2efed27eadc9c938d7ec6a3aa17657`。七份三节原生 DOCX，全部经“按照提供的规范排版 Word 论文正文”与一份列明节号的本地 JSON 规则运行；不将实验室稿件标记当作期刊强制规范。

| 实际请求/原生关系 | 旧候选 | 新候选或守界结果 |
|---|---|---|
| 仅第1节增加 Review only；其后两节都继承默认页眉 | 三页都显示 Review only，仍报成功 | 不交付越界候选；指出未选受影响节，不自动拆开它的链接 |
| 第2节默认页脚加 Calibration only 和 PAGE；第3节继承它 | 第3节也显示该标记和编号域 | 指出传播到第3节，无候选 |
| 第2节要求的文字已在继承页眉中，同一部件还有另一段、原生 REF 和图片 | 断开继承，用同名文字重建；第2/3节丢失原有字段和图件 | 整份 DOCX 逐字节不变，不新建部件 |
| 第1节普通页与首页显式共用同一简单页眉部件，其他节普通页独立 | 默认改写污染首页 | 目标默认引用绑定到内容保真的私有简单部件，原首页关系/部件及其他节不变。另做四页辅助渲染，只有第1节的第二页显示新文字 |
| 仅给原来无页脚的第3节加 PAGE | 读取时还给第1节生成了空页脚定义 | 只有第3节出现新定义，前两节仍无页脚 |
| 原本独立的第2节；或全部三节明确要求同一改动 | 可写，但后一种产生不必要的新独立定义 | 正常改且保留有效继承；独立示例只有第2页显示新增文字 |

原生 Word 页眉、页脚是分开的 story。复用既有编辑入口和原生格式，按原件的当前节序、关系类型/内部目的和 default/first/even 类型建立索引；不能证明唯一的关系拒绝。每个物理部件的 XML 和关系只在单轮盘点时计一次，32 个继承节的测试实测 64 次节/类型直接关系检查（初次盘点及重开后的盘点），不是耗时或 token 估算。只处理明确授权的默认引用；不克隆包含图片、域、修订、书签、复杂样式或持久标识的共享部件，不覆盖新增部件名位置的孤立原件，也不为了做成局部效果偷偷调整未选节。普通合法变更仍通过重新打开的候选验证，未动页眉/页脚保留原件编码字节。

独立 ZIP/lxml oracle 不用项目范围解析器：跟踪同类顺序继承与各个 Document Relationship 到物理部件，核对精确默认/首页/偶页引用、REF、PAGE、图像和正文。在有真实合成 Zotero/REF、书签、OMML 与既有协作插入的 JACS 主文/SI 上，先产生 8 处正文格式修订，再对第2节独立页眉追加文字；再次比较全包，只有 `word/header2.xml` 改变，正文 XML 与既有修订不动，SI 逐字节相同。

云端 LibreOffice 仅辅助对照真实成页结果，不是运行 Microsoft Word。没有刷新或认证动态字段、跨所有 Word 视图的分页、未在文档中保存的外部模板或审阅决定。无私人稿件、用户设备或在线 CI。[Microsoft 页眉引用与分节规则](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.headerreference)；[python-docx 页眉页脚说明](https://python-docx.readthedocs.io/en/latest/user/hdrftr.html)。

Independent integration on `4971830`: all seven frozen three-section scenarios and their native relationship oracle passed (five legitimate outputs, two refused without output). The separate four-page auxiliary rendering changed only page two; the JACS candidate preserved eight tracked formats and all other native parts, with only header2.xml edited and byte-identical SI. Combined latest-tree root regression: 226 passed, five opt-in Windows skips. Separate development regression: 256 passed.
