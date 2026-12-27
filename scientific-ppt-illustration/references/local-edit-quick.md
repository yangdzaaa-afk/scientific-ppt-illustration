# 从当前 PPT 做一次定点修改

已绑定并成功执行的请求不必补读本卡。普通原生矩形色带的颜色、方向、序号明确时直接尝试统一入口；只有几何与颜色都唯一时自动绑定。若简报只缺 `operations`，且作者已给出确切修改，按以下步骤对最新原稿另存副本。遇到重名未消歧、权限或格式拒绝，不换低层接口强行修改。

1. 只盘点有关页：`python scripts/edit_native.py inventory source.pptx --slide 2`。核对来源 SHA、页、名称、ID、父组、当前属性，只读清点到此结束。清单不是权限证明；若存在隐藏/锁定、关联对象等疑点，须核实专用约束，不要靠填充字段猜可改。无法验证唯一性、适用性或范围则停下。
2. 将本次明确授权的操作写为一个数组。例如原生显式实色：`[{"slide":2,"shape_id":7,"fill_rgb":"507A83"}]`。页和 ID 必须来自本次盘点；同名子对象用已核实的 `within` 父组消歧。不要把渐变、主题色或富文本降为普通颜色或纯文本。
3. 一次提交，不覆盖原稿：`python scripts/edit_native.py patch source.pptx NEW.pptx --operations edits.json --expected-sha256 来源SHA`。核对变更对象、页和属性，重开新副本验值；视觉或桌面效果另验。不要把生成图稿的配方当成回写权限。

若回执为 `Source-described scene label` 且确有对应源 Scene IR，不再按可见文字强行回写。Agent 核对原始场景 ID 和真实基线 PPTX，按[场景工作流](scene-compiler.md)提供 `scene`、`baseline_pptx` 与明确的单对象 `ops`；有用户手改时再提供真实 `edited_pptx`。另存候选并复查图面，保持原生对象及其来源关系。缺源、锁定或不匹配时不要绕过。

多属性或特殊对象在[原生局部编辑详册](local-editing.md)内检索 `gradient_stops`、`atom_rgb`、面板、共享图例等对应小节；不要打印全册。
