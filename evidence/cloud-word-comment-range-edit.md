# 主文重复用语：按一条明确的原生 Word 批注修改，不猜第几处

基线 `63ce17fdae8167cb898864a66f826612baabbeff`。已有底层 `manuscript_objects.py apply` 使用批注 ID 和精确 anchor 能写出正常修订；但真实自然语言入口即使点名同一个批注，旧版仍只返回 needs_input。这里绑定作者亲自给出的完整批注文字、原文和新文，并复用原有原生修订机制，不新建评论、不让评论内容变成操作指令。

| 合成原稿及用户的明确请求 | 旧版真实入口 | 新版真实入口与原生结果 |
|---|---|---|
| 正文两处 arrival time，Zotero 缓存也有同词；仅限批注“统一采样术语” | 需要输入，不产出文件 | 一个命令仅改第二处，保留第一处及引文。再分别接受与拒绝时只处理该批注的修订对；拒绝后的 document.xml 与原稿按 exclusive C14N 相同 |
| 两个同文且作者/时间相同的原生修订对，分别有不同批注；只拒绝第二个 | 需要输入 | 只处置第二对 ID 41/42，保留 31/32 和另一协作者的 ID 170，不按“全稿搜索后取第一对”决定 |
| 正文中有基线 SO4；另一个选区含原生下标 SO₄ group，明确只改为 SO₄ signal | 需要输入 | 真实插入和删除都保留下标的 4；独立 PDF 观察到接受后的 4 仍低于正文基线 1 pt 且字号较小，而普通 SO4 不变 |
| 普通全稿唯一、两个同文批注、批注只选了原短语后半部分 | 正常唯一的能改；批注请求不支持 | 普通唯一仍可改。另两种明确拒绝，不回退到稿件其他位置，不出候选 |

`--brief` 先读计划能核对原文件 SHA-256、段落号、已核实的批注 ID；写入前重绑，写后重开核对同一范围与修订 ID/最终字形。只需一份当前 DOCX 和新输出路径，未声称测过模型 token。结构损坏、引用关系不明、批注重复、所选语义与原文不符时保守处理。带内嵌科学字位或复杂对象的批注正文不作模糊匹配；所选原稿的上下标仍需独立验证。

六种冻结 DOCX 测试不读私人论文。逐一读取原生 comments 部件、文内选区起终点与引用节点。独立 oracle 将新稿仅此选区的子节点换回旧节点后核对整个 document.xml；所有非目标包部件（包括批注、图片、样式、关系）逐字节相同。JACS 主文/SI 候选先产生 13 处格式修订，再按同一批注局部改稿、单项拒绝；精确恢复 JACS 候选的 XML，SI 与原件相同。不启动原生 Word、更新域、删除/解决批注或接受其他协作修订；LibreOffice/PDF 只是辅助显示。[Microsoft：Word 评论与范围](https://learn.microsoft.com/en-us/office/open-xml/word/how-to-insert-a-comment-into-a-word-processing-document)。

Independent integration on `90dc926`: six frozen source cases plus two accept/reject executions passed. Repeated prose, repeated revision pairs, scientific subscripts and ordinary unique edits were checked by the separate XML reader; duplicate comment text and mismatched selection produced no candidate. JACS 13 tracked formatting revisions followed by the selected edit/reject preserved other parts and restored the candidate document XML exactly; SI was byte-identical. Combined latest-tree root regression: 222 passed, three Windows opt-in skips.
