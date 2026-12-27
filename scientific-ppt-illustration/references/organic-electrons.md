# 电子从哪里出发

## 声明式机理事件

事件名也接受 `single electron transfer`、`proton-coupled electron transfer`、`OxidativeAddition`、`ReductiveElimination`、`LigandExchange`、`MigratoryInsertion` 和 `β-H elimination` 等写法。它们使用与规范名称相同的位点、电子和产物检查。旧稿的事件名可复用，旧箭头和反应数据仍须符合当前规则。

在 Skill 目录运行 `python scripts/origin_figures.py organic examples/organic-events.json ../work/events.pptx`。见[完整输入](../examples/organic-events.json)和[四页图稿与文献（在线仓库图库）](https://github.com/yangdzaaa-afk/scientific-ppt-illustration/blob/main/docs/gallery/chemistry.md)。从 `4146e20` 升级时请重新生成原两页示例，旧版错误箭头不能靠更换标签修复。

`mechanism.steps[]` 中的事件需要完整的 `reactants` 和 `products`，每个物种有唯一的 `id` 和 `smiles`。重复计量用多个独立记录。程序计入隐式氢、已展开的氢、同位素和形式电荷，报错差值按产物减反应物计算。HAT、SET、PCET、ligand_exchange、oxidative_addition、reductive_elimination、migratory_insertion 和 beta-H elimination 会在内存中按指定位置修改反应物副本，并将分子图、自由基状态、键级和化学计量与给定产物比较。photoexcitation 与 energy_transfer 检查参与者身份和光学态。完整步骤不能用手写箭头绕过这些规则。

| 事件 | 需要指定的锚点与绘图逻辑 |
| --- | --- |
| `HAT` | `radical` 是真正的单自由基位点，`hydrogen` 指定供氢母原子。两支鱼钩汇入新键，第三支把原 X–H 键的另一电子留给 X。可省略 `sigma`，若填写必须正好是所选 X–H |
| `SET` | `from` 与 `to` 分别指向反应物中的给体和受体。仅一支鱼钩，局部形式电荷分别加一和减一，切换相应位点的未配对电子，不允许同时改键 |
| `PCET` | `electron` 按 SET 指定。`proton.from` 为已展开的 H，`proton.to` 为质子受体。质子路线是蓝色虚线开口箭头，不写 `electrons`。它标示净位移，不能据此断言反应协同发生 |
| `ligand_exchange` | 给出 `incoming`、`metal`、`leaving`。离去原子必须通过指向金属的配位键连接。两支双电子箭头分别表示给体配位和电子对回到离去原子。保留氨和水的氢数 |
| `oxidative_addition` | 给出 `metal`、`oxidation:[before,after]` 和反应物 `bond:{mol,sigma:[i,j]}`。必须是未连接的中性主族 X–Y 单键，产物形成 M–X 和 M–Y 两条键，氧化态增加 2 |
| `reductive_elimination` | 给出金属复合物中的 `a`、`b` 和 `oxidation`。M–a、M–b 必须存在且 a、b 尚未相连，产物形成 a–b，氧化态降低 2 |
| `migratory_insertion` | 烯烃模式给 `migrating`、`alpha`、`beta`，要求 M–R 和 C=C。羰基模式给 `carbonyl`，要求定向 `[C-]#[O+]→M`。规则分别形成 R–β、M–α 或 acyl–R，并保留局部电荷 |
| `beta_h_elimination` | 给 M–α、β–H 的 `alpha` 和 `hydrogen`。要求 α–β、β–H 和无 M–β，产物形成 α=β 与 M–H |
| `photoexcitation` / `energy_transfer` | 每个物种必须有 `state`。前者要求同一分子的 S/T 态上升，后者要求供体激发态回到 S0、受体进入指定 singlet 或 triplet 态，且两侧结构身份相同。它们只记录光学事件，不自动绘制电子箭头 |

SN1、SN2、E1、E2、nucleophilic_addition、nucleophilic_acyl_substitution、芳香取代、自由基链/级联、cycloaddition、rearrangement、resonance、proton_transfer、hydrogen_bond、coordination 和 transition_state 也可作为声明式事件名称。它们要求用户提供显式 `arrows`，程序只校验箭头语法和电子数，不替用户推断省略物种、区域选择性或反应可行性。

例如 `CC(C)(C)[O]` 从 HBr 夺氢，产物为 `CC(C)(C)O` 和 `[Br]`。HBr 输入为 `{"id":"acid","smiles":"Br","hydrogens":[0]}`。所有索引按输入 SMILES 从 0 开始。先展开 `hydrogens` 指定母原子的氢，再用 `hydrogen_index` 从同一母原子的多个氢中选一个，单氢可省略。

```json
{
  "type": "HAT",
  "radical": {"mol":"alkoxyl","atom":4},
  "hydrogen": {"mol":"acid","hydrogen":0},
  "sigma": {"mol":"acid","sigma":[0,1]}
}
```

- 手绘局部步骤和循环节点继续使用 `arrows`。完整步骤可选 `balance:true` 做总量核对。半反应中独立电子用 `{"id":"e","particle":"electron"}`，按 −1 计并输出原生上标。普通文字不计作化学物种。
- `balance:"polar"` 额外检查两支双电子箭头，第一支由亲核体指向非手性中心或显式氢，第二支由断开的 `sigma` 键指向离去原子。见第 1 页的质子转移和取代。暂不推断手性反转。
- 四类金属基元事件通过 `scripts/organic_elementary.py` 执行局部图重构并回读检查。它们检查键型、金属中心、氧化态声明、配体位置和两侧结构身份。`flow:true` 时生成可编辑双电子箭头，`flow:false` 只隐藏电子流而保留结构检查。`photoexcitation` 与 `energy_transfer` 仅生成事件标签，不把光过程伪装成电子流。元素和电荷守恒但成键位置错误的产物同样会被拒绝。
- 分子可给 `near:[i,j]` 优先选择使两位点接近的二维布局，或给 `square_planar:[i,j,k,l]` 指定四个单原子配体从左上角顺时针的绘图顺序。二者与 `core` 互斥。后者要求四个指向金属的配位键，顺序只约束绘图，不编码金属立体化学。
- 这些规则服务于人工给定机理的确定性绘制与结构校验。共振重排、金属多自旋、复杂电子离域和多步合并可由研究者分步表达或使用显式示意。程序不替研究者决定反应物、可行性、能垒、速率或激发态，独立箭头不从氢核取电子。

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


明确要求“按提供的事件 JSON 画 PCET 机理图”时，统一入口将要求作者在完整反应步骤的 `events` 中声明 PCET；仅在标题写 PCET、给一个 SMILES 或两支普通箭头不足以证明该机制。HAT、SET 同理。声明匹配不是化学可行性验证，科学结构/电荷和电子锚点仍由原机制编译器核验。请求“只画”指定事件时，如原计划还有其他页/事件，必须给出已选择的完整步骤，不擅自删掉其他反应。未点名这些事件的已有普通显式箭头和多步路线仍可按原计划绘制。

**Saved deck, after a translation.** For example, “第 2 页分子已平移，请把电子箭头重新对齐到原来的原子和键，保留分子结构和其他页面”. Supply the saved PPTX, that single slide number, and a new destination. The brief checks slide-local authored anchors against the actual embedded ChemDraw structure/preview and reports affected bindings and shapes. This repositions only the existing electronic layer: it does not establish new atom identities, change electron count or infer a reaction. Rotations, mirrored/resized frames, missing or changed anchors, or manually reshaped affected arrows require the author to review the source instead. If no linked frame moved, no output is created by the unified entry.
