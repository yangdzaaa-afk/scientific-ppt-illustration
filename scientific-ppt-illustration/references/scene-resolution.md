# 有限属性冲突的显式逐项解决

`scripts/scene_resolution.py` 在现有接受基线和有限局部更新之间增加独立的 `preview → resolve → apply → inspect/accept` 协议。它只处理已验证 accepted bundle 中根级二维 `rect/ellipse/text` 的完整位置向量、已有显式 RGB 值和现有简单文本内容。默认 `scene_update` 或 bundle `plan` 仍然对同属性冲突整批拒绝；新工具不修改旧计划的拒绝条目，也不将一个被阻止的旧计划伪装成可应用计划。

本工具不从 PPTX 恢复任意参数，不更新路径、组、网格或三维模型，不重编译替代幻灯片。所有操作作用于 latest PPTX 的新副本，原 source、baseline、latest、旧 bundle 和历史文件保持原状。接受的 local override 会继续阻止从 IR 全量再生覆盖实际内容。

## 四个值与两个明确选择

每项决定以稳定的 `(identity_namespace, scene_id, property)` 绑定身份，并记录原生 slide/shape locator。形状名和列表顺序只用于显示，不能决定对象身份。

| 值 | 可重新核对的来源 |
| --- | --- |
| B | 父 bundle `scene.json` 表达的源基线值 |
| A | 父 bundle `baseline.pptx` 中已接受的实际 XML 值 |
| C | 本轮 latest PPTX 中的当前实际 XML 值 |
| D | 本轮 revised Scene IR 的源目标值 |

普通三方状态满足 A=B。接受过人工移动、改色或文字时可能 A≠B；新协议要求重新验证父 bundle 的 source-comparison、具体 local property 和真实 XML，才能把这项有来源的覆盖列为可选择冲突。没有证明的基线不一致仍然是硬拒绝。

每个报告项必须明确选择 `keep_local` 或 `take_source`：

- `keep_local` 保持 **C**，不是回退到 A，也不是将 C 写入源。接受后 source 推进到 D，PPTX 保持 C；若 D≠C，下一版重新记录 D/C local override。下一轮 source 再改同属性，默认仍被阻止，需新报告和新决定。
- `take_source` 只把受支持的叶属性设为 **D**，保留其余人工 XML。若 C=D，可以记录已满足而不重复写入。接受后只按实际源/PPTX 比较消除已不再存在的这一项覆盖；同对象其他覆盖和包上下文继续保留。

position 是完整 `[x,y]` EMU 属性，不能分别合并两轴或叠加用户位移。RGB 只拥有现有 `a:srgbClr@val`，保留 alpha/tint/shade 等转换。简单文本只拥有原本受支持单段单 run 的 `a:t` 内容，保留字体、颜色和 run 格式，不压平富文本。即使 C 恰好等于 B 或 D，已接受覆盖仍需本轮明确决定后才能恢复源所有权。

不同对象、同一对象的不同属性可混合 keep/take；没有冲突的原有限操作可以同批继续。所有需要选择的项必须完整解决，存在任何硬拒绝时整批不能应用。选择 keep 不能绕过尺寸、旋转、翻转、连接符附件、嵌套组、路径、mesh、native3d、富文本、theme/noFill/复杂填充、缺失/重复/foreign 身份、缺资源或未知包/slide 上下文的保护。

## 内容绑定的独立协议

公开 API：

```python
report = preview_resolution(bundle_path, revised_scene, latest, scene_files=())
plan = resolve_report(report, selection)
journal = apply_resolution(plan, new_output, journal=None)
revert = revert_resolution(output, source_journal, new_output)
```

`ResolutionReport`、`ResolutionPlan` 和 `ResolutionJournal` 使用 schema 1、policy `explicit-four-value-resolution-v1` 和各自 `finite_resolution_report`、`finite_resolution_plan`、`finite_resolution_journal` kind。payload 存成规范化不可变快照；`.payload` 和 `.record()` 返回副本。它们不冒充旧 `guarded_update_plan`/`guarded_update_journal`。`load_resolution_plan(path)` 和 `ResolutionReport.from_record(record)` 核对完整 envelope 和 SHA。

preview 保留完整旧基础 plan 的 record、原拒绝原因、B/A/C/D、locator、有限编辑资格和上下文证据。报告绑定父 bundle 的 SHA/revision/namespace、全部成员守卫、base/revised 场景、具体源文件、baseline/latest 绝对路径与精确 SHA、解析模块和实际验证模块指纹、依赖版本。每项 token 绑定具体属性与整份输入摘要，不能跨对象、属性、namespace 或报告复用。

指定的 source 文件不仅检查字节哈希，还必须准备为本次修订 D 的同一场景；重复 source 路径和用无关文件充当源证据均拒绝。新 ZIP comment、成员容器元数据或非形状 slide 注释/处理指令/tail 变化也会明确阻止解析，需先进入独立接受流程。

selection 严格使用以下结构，actor/reason 不能留空：

```json
{
  "report_sha256": "<exact resolution report sha256>",
  "actor": "named reviewer",
  "reason": "specific reason for these property choices",
  "decisions": [
    {"token": "<exact item token>", "choice": "keep_local"},
    {"token": "<another exact item token>", "choice": "take_source"}
  ]
}
```

不提供 wildcard、默认选择、名称模糊匹配或少选后忽略。重复/多余/伪造 token、未知 decision key、错误类型、重复 JSON key、非有限值和过期输入均拒绝。resolve 和 apply 会重新读取所有输入，重新导出资格、报告 token、决定和操作，再比较精确 plan SHA。修改 B/A/C/D、locator、choice 或 operations 后只重算外层哈希，无法代替这次独立重验。

## 冲突 token 与保存 review token 分开

冲突决定只授权有限 source 属性的所有权选择。PowerPoint 保存后新增的 core、thumbnail、关系、主题、slide 上下文或具体正常化字段，仍由 `scene_versions` 的保存报告单独列项，必须通过 `scene_baseline.inspect_acceptance()` / `accept_bundle()` 的具体 review token 接受。

父 bundle 与 latest 之间有新的未接受包上下文时，resolution 给出硬拒绝。先独立 inspect/accept 到新父 bundle，再重建 preview；不能在 conflict selection 中顺便批准包变化。已接受的包上下文保持完整字节和全量再生保护，也不会因工具认识 core 或 thumbnail 而全局豁免其他成员。

apply 之后，candidate 可以是精确工具输出，也可以是另存后的真实 PowerPoint 文件。后者需要以新 resolution plan+journal 调用接受预览；candidate 相对工具输出的所有额外变化都要选择新的保存 review token。两种 token 的报告 SHA、范围和用途不同，不能交换。

## 应用、保留证明与撤回

apply 将完整预验证的操作交给现有 native editor，仅在 latest 新副本上修改授权的 off 坐标、RGB val 或 `a:t`。没有操作的 keep-local 批次仍生成精确字节副本和完整 journal。输入文件、source namespace 和原计划不被修改。

每次成功 apply 同时证明：包成员集合与 ZIP comment 一致；非目标成员的未压缩内容字节完全相同；目标 slide 仅屏蔽授权属性后，含注释的 C14N 一致；独立读取的最终属性符合 keep=C 或 take=D。注释、处理指令、tail、格式空白、非目标形状和其他包资源都在保留范围内。输出重新序列化目标 XML 时，不声称整份 ZIP 二进制不变。

新协议另比较包含根节点外兄弟节点的完整 slide 文档上下文。现有原生编辑器只序列化根元素，不能保留目标 slide 根节点之前或之后的用户注释/处理指令；即使该内容已明确接受，新协议仍拒绝对这个目标的有限编辑，keep 选择也不能绕过。暂存输出在文档根之外新增或丢失内容同样拒绝，不会发布一份错误的保留证明。

输出与 journal 在同目录 staging 后 exclusive 发布；目标必须不存在，symlink 也拒绝。发布前后复核输入和输出身份/哈希。失败只撤回仍属于该事务的任务文件，不删除用户并发替换内容，不留下部分有效的应用输出。两个独立文件不是进程崩溃下的单一原子事务。

`revert_resolution()` 使用完整可信 journal、精确未改动输出和 retained input 的 SHA，将原输入的完整字节恢复到**新路径**。它不计算反向位移，不编辑后续用户内容。输出被 PowerPoint 保存、重压缩、改动或替换，或者 retained input 被更换，即使视觉内容相同也拒绝撤回。显式撤回文件不会原地删除 accepted revision 或改写 lineage；从旧状态重做必须显式使用保留的历史 bundle 建新工作流。

journal 校验还会从计划绑定的精确 retained input，在独立临时目录确定性重放同一批原生编辑。重放的完整输出 SHA 和 native editor 报告必须与 journal 相符，输入守卫前缀必须与计划一致；仅重算 journal 外层哈希，无法删去守卫、伪造验证通过或把重压缩文件冒充原应用结果。接受前也执行同一校验。

## 接受、历史与运行时版本

`scene_baseline.inspect_acceptance(..., plan=..., journal=...)` 和 `accept_bundle(...)` 按 kind 显式分派新协议。必须同时提供可独立重验的 plan 与 journal，并匹配父 bundle、revised source、精确 retained input 和 apply 输出。原旧 plan/journal 分支继续严格重算，不用 resolution 规则放宽旧入口。

新 bundle source 为证实的 D，实际 PPTX 为明确接受的 candidate。它重新计算 local override，归档原始基础 plan、resolution report、逐项 selection、resolved plan、journal、reference 和输入摘要，旧 revision 的原始成员保留于 history。冲突决定不隐式 writeback；若调用者需要有限写回 IR，仍须使用原独立 writeback API 的明确选择和资格检查。

解析模块及实际参与验证的模块进入 runtime 指纹。实现或依赖变化后，旧 plan/journal 过期是预期保护；语义兼容不等于跨 runtime 自动接受旧文件。旧 bundle 使用显式 migration-report/迁移，或者从最终源码在新目录重建有来源的 seed→accept 流程。不能编辑旧 manifest、指纹或 source-comparison 来通过验证。

## CLI 与真实保存校准

从 skill 根目录执行，`PYTHON` 指向运行任务的 Office 或 geometry 解释器。每个输出路径必须不存在：

```bash
"$PYTHON" -B scripts/scene_resolution.py preview \
  --bundle accepted-0 --revised-scene revised-1.scene-ir.json \
  --latest latest-user-edited.pptx --report resolution.preview.json

# Read all B/A/C/D and hard_refusals, then write an explicit selection JSON.
"$PYTHON" -B scripts/scene_resolution.py resolve \
  --report resolution.preview.json --selection reviewed-resolution.selection.json \
  --plan resolution.plan.json

"$PYTHON" -B scripts/scene_resolution.py apply \
  --plan resolution.plan.json --output resolved-1.pptx

"$PYTHON" -B scripts/scene_baseline.py inspect \
  --bundle accepted-0 --candidate resolved-1.pptx \
  --plan resolution.plan.json --journal resolved-1.journal.json \
  --report acceptance.preview.json

# Review the separate save_report and write its exact save-token selection.
"$PYTHON" -B scripts/scene_baseline.py accept \
  --bundle accepted-0 --candidate resolved-1.pptx \
  --plan resolution.plan.json --journal resolved-1.journal.json \
  --selection reviewed-save.selection.json --output-bundle accepted-1 \
  --actor "named reviewer" --reason "Specific reviewed source and actual-file state"

"$PYTHON" -B scripts/scene_resolution.py revert \
  --output-pptx resolved-1.pptx --source-journal resolved-1.journal.json \
  --output retained-input-copy.pptx
```

真实 PowerPoint 保存流程先保留 apply 输出及其精确 SHA，再对新副本 render/save、原生移动/改色或文字编辑、保存重开。以真实 candidate 重新 inspect，并逐项接受 actual save report；之后基于该新 bundle 构建下一轮 resolution report。不要复用示例 token，也不要为了撤回而修改保存后的输出。

## 六变体、每类两轮的可复现案例

```bash
"$PYTHON" -B examples/build_resolution_benchmark.py \
  --out-dir /absolute/new/resolution-delivery \
  --accepted-fixture-root /absolute/path/to/round2-acceptance-20261203/updates-delivery
```

| 工作流 | 两个参数变体与核对内容 |
| --- | --- |
| `fluid-rect` / `fluid-ellipse` | 根完整位置向量和另一个对象简单文本冲突，交叉 keep/take，未冲突 RGB；第二轮再改保留覆盖与另一属性，其他人工 note 保留 |
| `materials-rect` / `materials-ellipse` | 同对象位置/RGB 混合选择；已明确接受的组移动、路径控制点和注释始终保留；触及组/路径仍硬拒绝 |
| `saved-context-roundtrip` / `saved-context-native-moved` | 两份真实历史保存/原生移动文件按根证据 SHA 核对并重新 seed→accept；已接受文本覆盖再次与源冲突；模拟新的 core 保存差异独立审阅，第二轮继续更新 |

saved-context 两种参数变体分别继承历史 roundtrip 与 native-moved 文件；原始真实 fixture 只读保留。开发会话交付时的新文本/core 修改明确标为文件级模拟，其当时的本轮输出实际显示、原生编辑及保存重开均未执行；后续主会话实机检查与这份历史状态分别记录。

生成器保留各轮默认 blocked plan、preview、逐项 selection、resolved plan、journal、精确 revert、acceptance report/selection、bundle/history/lineage。独立 XML reader 从原生 provenance 找对象，核对最终 EMU/RGB/text，并对非目标成员与非授权形状 XML 比较。每个成功 PPTX 做 native audit、ZIP CRC、XML parse 和 python-pptx 只读加载；历史副本不计为独立实机页。

根 `integration-manifest.json`、`verification-summary.json` 和每例 failure artifacts 记录源码/输入/产物 SHA、命令、解释器、决定与实际值、保留/撤回结果、成本和全部路径。`powerpoint-calibration.json` 指向各变体绝对校准命令，包含真实报告 selection 模板；模板需要主验根据实际报告填写，生成器不批准外部文件。

## 主会话实机验收（2026-12-03）

主会话已在 PowerPoint 16.115.2 对六个变体的 round2 输出完成实际渲染、保存和独立重开；fluid 矩形与椭圆两变体的 `cell` 还完成了真实原生移动、改色和保存。

主会话已逐项审阅两份真实保存的共 84 个 token，分别接受到新基线；下一轮保持原生 cell 位置/颜色与 note，采用修订源标签，完成 apply、精确输出撤回和新 bundle 接受，并再次在 PowerPoint 渲染、保存重开。最终工具输出和 PowerPoint 重写副本分开保留，后者不能用于原 journal 的精确撤回。证据与限制见 [第四轮冲突解决验收记录](../assets/validation/round4-resolution-macos-20261203.json)。两次显式恢复原 printer settings/core 的任务候选均留有记录，不是自动保存修复规则。

本轮实现的下一项边界是：将审阅者需要逐项理解的有限差异证据展示得更直接，同时保持内容绑定与完整拒绝。复杂几何、组变换和 path/mesh 参数仍保留为显式 local override；要允许它们成为 source 更新目标，需要独立、可验证的参数映射及更细的编辑资格协议，不能增加一个 force 选项替代这些证明。
