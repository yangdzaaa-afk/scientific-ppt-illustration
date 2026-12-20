# 电子从哪里出发

## 声明式机理事件

复杂机理可在步骤或循环节点中使用 `events`，由程序展开为普通电子箭头。事件编译只做语法归一化，不推断中间体、催化剂价态、反应可行性或产物。所有电子来源、目标和氢原子都必须由输入明确给出。

```json
{
  "type": "HAT",
  "radical": {"mol": "r", "atom": 1},
  "sigma": {"mol": "donor", "bond": [0, 1]},
  "hydrogen": {"mol": "donor", "hydrogen": 1, "hydrogen_index": 0},
  "target": {"mol": "r", "atom": 1}
}
```

`HAT` 编译成两个单电子鱼钩。`PCET` 使用 `electron` 和 `proton` 两个显式通道。`SET`、氧化加成、还原消除、配体交换、迁移插入、β-H 消除、光激发和能量转移均接受 `arrows`，或接受一个明确的 `from` / `to` 对。事件的 `label` 会追加到条件行，便于在高密度机理图中辨认事件类型。

`hydrogen` 指的是已经在该分子的 `hydrogens` 列表中展开的母原子。程序会将它映射到实际的显式氢锚点。母原子只有一个氢时可以省略 `hydrogen_index`，有多个氢时必须给出从零开始的 `hydrogen_index`，避免把电子转移错误地连到另一个氢。对于带 −1 正式电荷的氧、氮、硫、碳、氟、氯、溴和碘，紧凑模式仍只绘制带圈负号，电子箭头从负号圆周出发。中性供体才绘制参与当前箭头的一对孤对电子。

完整的可复现实例见 [`examples/organic-events.json`](../examples/organic-events.json)，生成的 PowerPoint 和 PNG 预览见 [`docs/gallery/output/organic-events/`](../../docs/gallery/output/organic-events/)。

在 Skill 目录运行 `python scripts/origin_figures.py organic examples/electrons.json ../work/electrons.pptx`。这份[可改的输入](../examples/electrons.json)把甲氧负离子和甲醇放在同一页。两者都向同一羰基碳供电子，只有甲醇的氧显示一对点。

## 先给化学关系，再选画法

每步用 `reactants`、`products` 和 `arrows` 说明实际参与者和电子移动。机理页和带局部电子箭头的循环节点默认使用 `electron_style: "compact"`。按 RDKit 解析原始 SMILES 的顺序从 0 编号。程序不根据元素名称推断反应。

| 电子来源 | 写法示例 | 默认表达 |
| --- | --- | --- |
| 原子正式电荷为 −1 | `{"mol":"a","donor":1}` 或 `["a",1]` | 圈负号替代普通负号，箭尾贴着圆周。旧输入中指向此原子的显式孤对来源也会归到圈边 |
| 中性供体 | 同一写法 | 画出参与进攻的孤对，避让分子键和 H、同位素、电荷等标签。普通结构式不自动补齐未用的电子 |
| 已有键 | `["b",0,1]`、`{"mol":"b","sigma":[0,1]}` 或 `{"mol":"b","pi":[0,1],"side":-1}` | 从键的中部或所指的 π 键一侧起笔。带电分子也按所指的键起笔 |
| 自由基 | `{"mol":"r","electron":4}` | 从预览里实际自由基点旁起笔。只接受 `electrons: 1`，鱼钩的 `wing` 可取 1 或 -1 |
| 显式电子位点 | `{"mol":"n","site":"pair1"}` | 从指定孤对或示意轨道起笔。空轨道和文字不能供电子 |

例如将下例中供体的 `C[O-]` 改成 `CO` 时，需要同步给出相应的带正电加成物。程序不代写产物。

```json
{
  "style": "mechanism",
  "pages": [{
    "kind": "mechanism", "title": "Carbonyl addition",
    "steps": [{
      "label": "Addition", "complex": true, "gap": 55,
      "reactants": [{"id":"a","smiles":"C[O-]"},{"id":"b","smiles":"O=C(Cl)c1ccccc1","rotation":150}],
      "products": [{"id":"c","smiles":"COC([O-])(Cl)c1ccccc1"}],
      "arrows": [
        {"from":{"mol":"a","donor":1},"to":{"mol":"b","acceptor":1},"side":-1},
        {"from":{"mol":"b","pi":[0,1],"side":-1},"to":["b",0],"side":1}
      ]
    }]
  }]
}
```

- **位置与电荷**。供体按原子局部形式电荷判断，包括氮、氧、硫、碳、游离卤离子和两性离子。`[Cl-]`、`[F-]` 用独立 CDX。`text` 只作标注。多价负电荷、部分电荷、净电荷和自旋不归并成单个负号。需要逐对教学时在根或页设置 `electron_style: "detailed"`，用 `sites` 显式指定各组。圈负号是 EMF 预览的矢量字形，原子在 CDX 中保留 −1。ChemDraw 更新预览后可能显示普通负号。
- **孤对与轨道**。分子上可加 `"sites":[{"kind":"pair","id":"pair1","atom":1,"angle":90}]`。向右为 0°，向上为 90°。省略角度自动选空隙。`orbital` 画实心示意瓣，`vacant` 画空心瓣，`label` 另给 `text`，可标 `δ+`、氧化态或自旋。仅对常见主族 Lewis 结构做孤对数上界和显式电子来源用量检查。轨道形状没有波函数含义。
- **目标与弯曲方向**。`to` 可以引用原子、键、`acceptor`、`metal`、空轨道或 `{"forming":[["a",1],["b",0]]}`。形成新键时两个原子须尚未相连，鱼钩指向中点，双电子箭头靠近第二个原子。箭头外层 `side` 选弧的方向，`pi` 内层 `side` 选键侧，两者相互独立。密集区域需检查立体方向和箭头落点。
- **质子与相互作用**。`"hydrogens":[3]` 展开第 3 号原子上全部普通氢，按母原子索引升序附在原始原子之后。乙酸 `CC(=O)O` 的羟基氢因此是 4。`contacts` 每项含 `from`、`to` 和 `kind`，可用 hydrogen、pi-stack、ion-pair、lewis、steric、forming、breaking、contact。`transition_state` 填要括入的分子 ID 列表，配合 `complex: true` 隐去加号。只画明确给出的关系和 ‡，不分配能垒。
- **循环**。`cycle` 或 `network` 的分子节点可直接声明 `sites` 和 `arrows`，用 `padding` 预留空间。节点内部箭头仅指该节点的原子。节点间净转移另用 `relation: "SET"`。详见[网络](organic-networks.md)。

## 移动后重排

在 PowerPoint 中平移本工具生成的未组合分子，保持大小与方向，保存到副本。然后运行

```sh
python scripts/origin_figures.py relink ../work/moved.pptx ../work/linked.pptx --slide 1
```

省略 `--slide` 会查找所有页。程序从 PPTX 的局部标记读取分子 ID、原子相对坐标、真实电荷和自由基位置、箭头关系和结构与预览指纹。它比较平移前后的几何，只写回变化的电子层几何，保留原始 CDX、标注文字和画笔。`linked` 为找到的绑定数，`updated` 为发生位移的绑定数，`shapes` 为改动的标记数。

这是一次显式重排。普通反应箭头、条件和图注不跟随。改变结构、缩放、旋转、删除或重组标记可能使绑定失效。缺少原始绑定或结构与预览已变时，回到配置重核原子并只替换相关局部。不要在关联层上用直接换分子代替重建锚点。保留手改前的版本。

依据包括 Clayden 等《有机化学》第 2 版第 5 章正文 118–121 页、第 15 章 331 页以及 [Marvin 电子流](https://docs.chemaxon.com/latest/marvin_electron-flow-arrows.html)、[ChemDraw 孤对工具](https://support.revvitysignals.com/hc/en-us/articles/4408233152148-ChemDraw-How-do-I-use-the-Lone-Pair-option-in-ChemDraw)、[ChemDoodle 2D](https://web.chemdoodle.com/demos/2d-sketcher)。圈负号是本项目机理图的默认排版约定。
