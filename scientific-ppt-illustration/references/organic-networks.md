# 合成路线折行与耦合催化网络

在有机绘图配置的 pages 中使用 `route`、`cycle` 或 `network`。参见 [双环样例](../examples/network.json)。示例仅展示半反应的形式电子收支，不声称存在特定基元步骤、反应速率或实测产率。

## 多步路线

`route` 默认将过长的单链按蛇形折到下一行，转折步的条件写在竖箭头侧面。第二行从右向左阅读。按行高与横向剩余空间共同选断点，避免某行只放一根过长的箭头。每个中间体在本页只出现一次，跨页重复衔接结构，保持全篇键长。设置 `"wrap":false` 可使用原有逐页排版。汇聚和发散路线保留 stage 与 branch 分层。单一闭环用 `cycle`。

## 网络

- `cycles` 按边方向列出一个或两个环的节点 ID 数组，末尾不重复起点。每条闭环边仍须出现在 `edges`。自动双环可共享一个中间体，或通过环间边相连。两个独立环各自的首节点朝向另一环，便于安排跨环电子转移。可为每环给一条 `cycle_labels` 文字。
- 节点需要唯一字符串 id，结构填 smiles，价态或配合物简记填 text，两者选一。label 为下方补充说明。文本支持 Unicode 上下标或 `Ir^{III}` 一类显式写法。文字简记没有分子连接信息。节点 padding 为电子标注预留逻辑像素，90 px 等于 1 英寸。
- 额外分支、回流和跨环转移也在 edges 中声明。附加节点会尝试落在空白处。用节点 pos 或边 label_pos 指定中心，均为相对标题和脚注之间可用区域的 [x,y]，左上角为 [0,0]，右下角为 [1,1]。框内还须留足结构和文字空间。更复杂拓扑可省略 cycles 并给各节点 pos。边 bend 以逻辑像素指定相对弦中点的弯曲量，正值向行进方向右侧偏移。
- `relation` 默认为 reaction 单向箭头。equilibrium 为逆向成对半箭头，resonance 为双头单线，retro 为双线开口箭头。SET 是净单电子转移，用虚线箭头，缺少 label 时标明 SET。原子级电子运动需另给明确位点。highlight 设 true 时采用当前样式的强调色。
- 各边可写 label、conditions、yield_text、selectivity_text、footnote。箭头在替代文字中保存源、目标、关系和原始条件，便于核对。手动修改文字不会同步改写箭头的记录。
- 网络保持单页完整连通，自动尝试多种环尺寸。密集网络可调整 pos、bend、label_pos 或增大画布。布局尽量减小箭头交叉，交叉点不表示连接。脚本不推断配位方式、电荷平衡、催化剂氧化态或机理真实性。

程序接口为 `render_routes(canvas,page,scheme,*,band=None,node_overlay=None)`。嵌入每个 ChemDraw 对象后调用 `node_overlay(canvas,item,drawing,box,scheme,name)`，其中 box 是实际结构的左、上、宽、高（逻辑像素），不含 padding 与下方说明。返回每页的 slide 编号、nodes 与 edges，边序号从零开始。
