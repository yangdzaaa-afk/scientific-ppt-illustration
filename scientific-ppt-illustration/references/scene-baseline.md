# 连续编辑中的显式接受基线

`scripts/scene_baseline.py` 为受限局部更新保留可以反复使用的接受状态。一个 bundle 同时绑定当前 Scene IR、当前 PPTX 的完整原始字节、原始身份命名空间、已批准的局部覆盖、具体保存差分、运行时与依赖版本，以及修订链。创建、接受和迁移都写**新的目录**，不改变原始用户文件或前一版 bundle。

Scene IR 表达源意图，PPTX 保留实际接受内容。两者存在显式覆盖时，manifest 的 `full_regeneration_allowed=false`，`require_regeneration_safe()` 明确拒绝全量重生成。不能仅取 bundle 中的 `scene.json` 重新编译，然后声称保留了手改内容。

## 建立有来源的初始状态

`seed_bundle(scene, pptx, destination, actor=..., reason=...)` 只接受与当前编译器输出等价的原始状态。工具重新编译同一源，核对包成员与内容，仅将 `docProps/core.xml` 的 created/modified 两个生成时间字段规范化。其他包内容、形状、来源身份和有限属性必须相符。更改 IR 坐标使其恰好等于用户移动结果，也不能改写 PPTX 原有的 source namespace 来伪造新 seed。

已有 PowerPoint 保存文件、添加过批注/备注/主题的文件或手工修改文件，应先建立可验证的生成 seed，再通过逐项接受流程进入下一状态。未知、重复、缺失或其他来源身份，以及缺失内部资源、悬空关系和内容类型不完整等问题属于硬拒绝，选择所有 review token 也不能把它们洗成有效基线。

## bundle 内容与验证

目录包含以下明确文件，不使用 ZIP 包装：

| 文件 | 用途 |
| --- | --- |
| `manifest.json` | 规范化 envelope 哈希、成员 SHA、当前版本、身份映射、覆盖及全量再生决定 |
| `scene.json` / `baseline.pptx` | 当前源修订与接受的实际 PPTX |
| `origin.scene.json` / `origin.pptx` | 原始生成状态与稳定身份命名空间 |
| `acceptance.json` | 接受人/原因、具体证据报告、选择 token、有限 writeback 决定 |
| `source-comparison.json` | 当前源输出与接受文件的属性差异、依赖图、局部覆盖与包上下文覆盖 |
| `lineage.json` | 各 revision 的前项哈希、父 bundle 哈希、场景/PPTX/接受记录哈希 |
| `history/NNNN/` | 旧 manifest 和该 revision 的全部非 history 成员，包含源、PPTX、接受记录、plan/journal 与覆盖证据原始副本 |
| `update.plan.json` / `update.journal.json` / `update-reference.pptx` | 存在源更新时的本次计划、应用 journal 与保存前参考输出 |
| `resolution.report.json` / `resolution.selection.json` / `resolution.base-plan.json` / `resolution.plan.json` | 使用独立显式冲突解析时归档的四值证据、逐项选择、原始 guarded 基础计划和解析计划 |

load 会核对全部 manifest 成员、无清单外文件、当前源/属性覆盖证明、原始 seed、完整历史链及归档成员 SHA；再检查实际 package 资源和身份。bundle 可整体复制到新位置；接受后不依赖原始外部用户文件继续存在。生成 plan 的时候则把 bundle 的全部成员哈希纳入输入守卫。

限制为 32 个接受 revision、256 MB 总内容和 2048 个列明成员。历史不自动裁剪。成员路径必须在 bundle 内，不能用 symlink 或 `..` 指向外部文件。哈希表明完整性和声明的接受来源，不是身份签名或科研正确性证明。

## 显式接受保存及人工覆盖

先调用 `inspect_acceptance(bundle, candidate, plan=None, journal=None)`。它调用 [scene_versions](scene-versions.md) 产生具体字段和包成员级证据，每项含内容绑定的 review token；报告保留严格差异，并给出源与实际 PPTX 的覆盖状态。

调用者明确选择已审阅 token，再调用 `accept_bundle(..., selected_tokens=..., report_sha256=..., actor=..., reason=...)`。不支持 wildcard、全局“忽略 core/thumbnail”或只批准已知正常化而漏掉其他变化。即使无属性的空 `a:endParaRPr` 已有 PowerPoint 证据，也仍须选择该项。接受前会重新读取输入并计算报告，旧文件、过期指纹、少选/重复/伪造 token 均拒绝。

已批准变化分成两类：

- **PPTX local override**：保留实际 XML。位置、RGB 或文本与源不同会记录 source/accepted 值；富文本、主题填充、组移动、路径控制点、尺寸和其他不支持内容保留原属性与指纹。背景、备注、主题、关系、注释、PI、扩展尾文本等包/上下文差异也会触发全量再生保护。
- **明确有限 writeback**：只有调用者另外选择的根级二维、单一可反解属性写入 IR。位置要求源 x/y 是直接数值、没有 transform/layout、没有依赖对象；不回推参数表达式。RGB 要求不透明 source RGB 字符串；文本要保持单行与可支持的单 run 结构。组/路径/3D、未知几何、依赖传播或复杂填充的 writeback 拒绝。

只有接受范围完整后才考虑 writeback，不能用 writeback 代替 token 审阅。接受了局部位置覆盖但未 writeback 时，默认 `plan_from_bundle` / `scene_update` 会拒绝下一轮同属性源更新；即使源目标恰好等于覆盖值，也要求明确解决覆盖。受支持的有限属性可进入 [scene-resolution.md](scene-resolution.md) 的独立四值解析流程。源修改不同的 RGB 或另一处文本可以按默认有限更新继续。位置写回后成为明确源值，后续位置更新重新按普通三方规则执行。

## 已审阅的高级组件：直接用自然语言继续

例如，手动调整了 `oxygen-upper-right` 的高光，还要把独立的 `water-drop-0` 向右移 12 px。先对**真正的手改 PPTX** 执行下文的 `inspect`。报告会列出该组的 `native_component_contents` 和实际修改的包成员；查看具体 XML 差异，逐项决定，随后用该报告的指纹和所选 token 执行 `accept`。只说“移动水滴”不等于批准高光变化；名称相同的另一份 PPTX 也不能替代已审阅文件。

有了接受的目录 `accepted-1/`，下一轮直接执行：

```bash
python scripts/scientific_ppt.py --brief --execute --request "把 water-drop-0 向右移动12px" \
  --source accepted-1/scene.json --output moved-drop
```

保持整个 bundle 完整。此入口会核验它并读取**已审阅的 `baseline.pptx`**，不从 `scene.json` 重新绘制；输出 `moved-drop/updated.pptx` 保留高级组里的原生 XML。若源 JSON 在其他位置，结构化 scene-workflow spec 可显式填写 `accepted_bundle` 目录，源必须与 bundle 中的场景相同。若后续再次手改了该组，仍需新一轮审阅。本流程不会把高级组反推出可写回的几何参数，也不会自动更新接受基线。

### 不误报受布局约束的标签已移动

同一套来源绑定中，`FreeNote` 这类独立文本和 `BoundNote.layout.target` 可能在 PPT 里看起来完全一样。只给 PPT 时仍拒绝猜。使用实际已审 `reviewed/scene.json` 时，“把 BoundNote 向右移动2毫米”对于**根级、无其他依赖、已有数值二元 `layout.offset` 的单一文本**，只更新其相对位移；不改 self_anchor、target_anchor、target、原始几何和其他对象。brief 会列出原/新布局。必须产生一个符合指定方向和距离的非零原生标签位移，不再因原始 geometry.x 被 layout 覆盖而报告成功。表达式、未声明的偏移、影响别的对象、复杂手工关系或合并意图都不自动处理；请用经过审阅的 revised_scene 及真实保留的基线，不能把逻辑锚当原生引线。PPT 和原始 source/report 不被重写，候选不会自动成为已审基线。

在有作者标定缩放的图稿上，明确写“把 IncidentSpot 向右移动4毫米”或“向上移动6px”指**幻灯片平面**上的物理距离/逻辑像素（1 场景 px = 10160 EMU；1 mm = 36000 EMU），不是把源 geometry.x/y 的数值直接增加 4 或 6。在受支持的根级原生矩形、椭圆、文本上，换算只调整局部 x/y，不改它的 scale、translate 或其他物件；已有布局标签会按原 layout.target 关联重新排位。brief 的 `page_space_moves` 对非单位缩放列出源比例、局部差值和目标页位移。不要把这种逻辑布局说成 PowerPoint 的物理引线或实时跟随；手工拖动需另行核查。根级叶标签的 layout.offset 已是页坐标，不作二次缩放。省略单位或直接提交结构化 JSON 的 ops.dx/dy 仍为原有源属性差值；嵌套组件、物理连接器与手改冲突仍执行原来的来源和保存检查，不会强行脱线或覆盖。

## 多轮有限更新与前移基线

`plan_from_bundle(bundle, revised_scene, latest_pptx)` 使用 bundle 的源和接受 PPTX 建立三方计划，沿用原始身份 namespace，不批量重写现有对象元数据。新增兼容入口不会放宽旧 `create_update_plan()` 的行为；未提供 bundle 的计划仍按原规则校验源哈希、有限字段和全部上下文。

已批准的覆盖继续限制目标操作：同属性 local override 默认阻止相关源更新；复杂几何或变换覆盖仍按既有资格规则拒绝，不能由冲突选择绕过。对于已验证 bundle 中根级二维完整位置向量、已有显式 RGB 或现有单段单 run 文字，可显式调用独立的 `scene_resolution`，按 `preview → resolve → apply → inspect/accept` 逐项决定。它重新核对源基线 B、已接受实际值 A、最新实际值 C 和修订源目标 D；`keep_local` 保留 C，接受后 source 推进 D 并继续记录 D/C 覆盖，`take_source` 只将选定有限属性设为 D。其他覆盖按现有 `edit_native` 和逐成员/严格 C14N 保留证明留在最新文件中，local override 与包上下文的全量再生保护继续生效。

当应用完成后，以 `plan` 和 `journal` 调用接受流程，工具验证：

1. 计划绑定当前父 bundle，且按当前实现重新计算通过。
2. journal 的 schema、policy、runtime、plan 哈希、base/revised scene 哈希和 bundle 关联相同。
3. journal 的 retained input 必须是计划那份**精确输入**，不能替换为另一份执行了相同操作的文件。
4. 保存前输出 SHA 相符，并独立复验其只修改授权属性。
5. candidate 相对保存前输出的所有额外变化均明确接受。

接受工具按计划 kind 分派 guarded update 或独立 resolution 验证；两者均需匹配父 bundle 和精确应用输入。冲突决策 token 只授权 keep/take，不能代替 candidate 相对工具输出的保存 review token。resolution 计划还会重新推导选择与有限操作，并确定性重放 journal 的原生编辑后核对输出字节和保留证明；旧 guarded plan/journal 不使用新规则放宽。

因此可把支持的 source 修订前移为下一版 `scene.json`，同时保留 manual override 为下一版实际 PPTX。新 revision 记录两者的关系和 lineage；不是从任意 PPTX 恢复 source 真值。改变源 JSON 却不提供绑定的 apply plan/journal，不能通过这个入口无证据地推进源版本。

## 运行时版本与迁移

bundle 绑定 schema、接受 policy、分类器版本、相关实现文件 SHA（包括独立 `scene_resolution.py`）、Python 实现/版本、lxml 和 python-pptx 版本。普通 load/plan 对不匹配版本拒绝；guarded 与 resolution 的 plan/journal 都保持严格 runtime 检查。实现或依赖变化后需显式迁移 bundle，或在最终源码下新建工作流；不能修改旧指纹来复用计划。

`migration_report()` 不写文件，列出需要明确接受的源码或依赖版本变化。不支持的 schema、缺少运行文件等返回冲突；损坏 bundle 不能通过迁移洗白。`migrate_bundle(..., report_sha256, actor, reason)` 只迁移一个完整有效状态到新 bundle，重新验证几何/覆盖/资源，保留 PPTX 完整字节和所有 override，同时附加 migration lineage。改变实现导致原始几何证明不再成立时仍拒绝，不能只改版本号。

## CLI

从 skill 根目录执行，输出目录或文件必须不存在：

```bash
"$PYTHON" -B scripts/scene_baseline.py seed \
  --scene original.scene-ir.json --pptx original.pptx --bundle accepted-0 \
  --actor "reviewer" --reason "Accept exact generated source"

"$PYTHON" -B scripts/scene_baseline.py plan \
  --bundle accepted-0 --revised-scene revised-1.scene-ir.json \
  --latest user-edited.pptx --output-plan round1.plan.json

"$PYTHON" -B scripts/scene_update.py apply \
  --plan round1.plan.json --output round1.pptx

"$PYTHON" -B scripts/scene_baseline.py inspect \
  --bundle accepted-0 --candidate saved-round1.pptx \
  --plan round1.plan.json --journal round1.journal.json --report save.preview.json
```

审阅 `save.preview.json` 中的 `save_report.review_items`，把明确选择和源报告哈希写入新的 selection JSON：

```json
{
  "report_sha256": "<save_report.report_sha256>",
  "selected_tokens": ["<one concrete reviewed token>", "<another reviewed token>"],
  "writeback": []
}
```

```bash
"$PYTHON" -B scripts/scene_baseline.py accept \
  --bundle accepted-0 --candidate saved-round1.pptx \
  --plan round1.plan.json --journal round1.journal.json \
  --selection reviewed.selection.json --output-bundle accepted-1 \
  --actor "reviewer" --reason "Reviewed each field and part listed in the report"

"$PYTHON" -B scripts/scene_baseline.py migration-report \
  --bundle accepted-1 --report migration.json

"$PYTHON" -B scripts/scene_baseline.py migrate \
  --bundle accepted-1 --report-sha256 "<migration.report_sha256>" \
  --output-bundle accepted-2 --actor "reviewer" --reason "Reviewed version change"
```

没有 source 更新、只接受人工编辑或保存时，inspect/accept 都省略 plan/journal。candidate 可以是原工具输出本身；若没有新增差异，token 列表为空，但 actor/reason 与 revision 仍显式记录。原始用户输入和旧 bundle 始终保留。

输出先在同目录私有临时目录完成，使用 exclusive atomic directory rename 发布，不替换已有目录。发布前后复核输入和完整 bundle；普通并发失败撤回仍未被用户改动的本任务目录，用户并发创建/改动的路径保持。支持 macOS `renamex_np(RENAME_EXCL)` 和提供 `renameat2(RENAME_NOREPLACE)` 的 Linux；不支持的系统明确拒绝，不降级为覆盖式 rename。

## 两变体连续工作流与 PowerPoint 校准

```bash
"$PYTHON" -B examples/build_baseline_benchmark.py --out-dir /absolute/new/baseline-output
```

三个结构工作流各有矩形/椭圆两变体、至少两轮：source 改色加 user 位移再 source 改文字；模拟保存后明确接受再 source 更新；同属性冲突明确选择 local override 后继续其他更新，并确认覆盖目标在默认 guarded 入口仍拒绝。该基线示例不替代 [独立 resolution 示例](scene-resolution.md) 的 keep/take 解析验收。成功路径生成分步 bundle、plan、journal、preview、selection、lineage 与可编辑原生 PPTX；每步执行精确撤回检查。模拟保存均明确标为文件级模拟。

可用上一轮**与验收 SHA 一致**的 `updates-delivery` 目录追加真实已保存文件两变体：

```bash
"$PYTHON" -B examples/build_baseline_benchmark.py \
  --out-dir /absolute/new/baseline-with-real-fixtures \
  --accepted-fixture-root /absolute/path/to/round2-acceptance-20261203/updates-delivery
```

工具按 `assets/validation/round2-integration-macos-20261203.json` 核对保存文件和原生移动保存文件的 SHA，只读取原目录。使用同生成批次基线进行新的有限更新，再显式接受真实保存文件及上下文，执行下一轮文字更新；只有目标标注变化，真实手改和其余文件内容保留。

每个 finite 案例提供 `powerpoint-calibration.json`，列出主会话可执行的真实 render/save、inspect、accept、下一轮 plan/apply 命令及对象。selection 需要基于实际报告逐项填写；工具不因调用 render 就把整包变化自动批准。本 worker 不操作 PowerPoint。复用旧保存文件只能证明输入来源和文件级流程，本轮输出的实际显示、编辑和保存重开仍由主会话验证。

将当前任务选择的解释器赋给 `$PYTHON`；生成的校准命令使用运行 benchmark 的 `sys.executable`，不固定开发机路径。若后续换用其他依赖环境，按 runtime 迁移流程重新建立证据与计划。

## 原始可移植球体发行文件

如果原生参考重建 bundle 的 `figure.pptx` 是启用了 `portable_spheres:true` 的**未编辑原件**，可以把它与匹配的 `scene.source.json` 作为本章 seed 的输入，不要用重编的另一个 PPTX 代替原件。核验时从源 IR 独立准备全部精确计划、几何、光照系数、原子/拥有者记录、原始基色及源哈希；只用已核验的原发行编号对齐同一次发行，最后对整个包的成员和内容作原 seed 的严格比较（保留原有 core 创建/修改时间豁免）。不读取当前外观来给旧文件补发记录。原用户文件不被写入。该核验需要能够复演实际初始几何的编译环境；跨解释器的受限改色能力不代表跨环境一定能够 seed。

已换色、改几何、丢标记、错来源或不兼容的文件不能当作这个 seed。保留真正原件，然后对**实际已换色 PPTX** 执行 `inspect`，核对具体 XML 变化，逐一选择报告列出的 review token 后 `accept`。不要批量全选，也不要给同名新文件复用旧 token。核对过的继承示例：

```bash
python scripts/scene_baseline.py seed --scene original/scene.source.json --pptx original/figure.pptx --bundle seed --actor REVIEWER --reason "verified original source and deck"
python scripts/scene_baseline.py inspect --bundle seed --candidate coloured.pptx --report colour-review.json
# 用 colour-review.json 的 save_report.report_sha256 与你实际审核的 token 写 selection.json，再运行：
python scripts/scene_baseline.py accept --bundle seed --candidate coloured.pptx --selection selection.json --output-bundle reviewed --actor REVIEWER --reason "reviewed the concrete Target edit"
python scripts/scientific_ppt.py --brief --execute --request '把 FreeNote 向右移动2毫米' --source reviewed/scene.json --output moved
python scripts/scientific_ppt.py --brief --execute --request '把第1页球体“Target”的基色改为 #547CA3' --source moved/updated.pptx --output recoloured.pptx
```

这里只举有该确切对象的独立标签；`reference_anchor_move` 的平面逻辑锚不是高级 Scene IR 的相对布局。发行拥有者及相关包上下文保守记录为需要保留的 override，`full_regeneration_allowed=false`（普通重新编译可能丢失可移植编辑记录）。seed 不会替后续改色免除审阅，移动也不表示源或科学图已获人审。仅 PPT 时不要推断一个标签是否受源布局约束。旧已审 bundle 的运行时变化仍受原 migration 守卫，非自动接受。
