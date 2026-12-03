# 保护人工修改的受限三方更新

`scripts/scene_update.py` 将已接受的基线 Scene IR、修订 Scene IR、基线 PPTX 和最新手改 PPTX 联合分析，先形成不可变计划，再将少数可核对的属性应用到**最新手改文件的新副本**。它复用 `scene_diff` 的稳定身份和依赖分析，以及 `edit_native.patch_pptx()` 的定点 XML 编辑，不重生成整页，不移植组件，不写回源参数。

连续多轮编辑使用 [scene-baseline.md](scene-baseline.md) 的显式接受 bundle：保留 source、实际 PPTX、local overrides 与 lineage，逐项接受保存变化并前移有限源修订。`create_update_plan(..., accepted_bundle=...)` 是经验证的兼容入口；未提供 bundle 的旧流程仍执行原有严格检查，不把包变化自动忽略。保存分类与迁移证据见 [scene-versions.md](scene-versions.md)。

第一版只支持根级二维 `rect/ellipse/text` 的显式位置、已有纯色 RGB 中的颜色值，以及现有单段单 run 的一行文本。只有源修订要求改变的有限属性才进入计划；其他人工修改按原 XML 保留。编辑器明确拒绝的操作不会通过重建形状绕过。

本页描述默认 guarded update 协议。需要明确解决同属性冲突时，使用已验证 accepted bundle 进入 [scene-resolution.md](scene-resolution.md) 的独立 `preview → resolve → apply → inspect/accept` 流程；它不修改 blocked `UpdatePlan`，也不让旧 apply 跳过拒绝。

## 三方属性所有权

默认计划的每个候选属性具有三个值：源基线 B、修订源的目标 D、最新手改文件的当前值 C。首先要求基线 PPTX 的实际属性与 B 相符，再按以下规则处理：

| 条件 | 计划决定 |
| --- | --- |
| C = B，D 有变化 | `apply`：只应用这个有限属性 |
| C = D | `already_satisfied`：保留，不重复移动或重写 |
| C 与 B、D 都不同 | `conflict`：默认 guarded apply 拒绝整批应用；可另建显式解析报告 |
| 基线实际值与源值不相符 | `refused`：没有可信的三方属性基线 |

位置以完整 `[x,y]` 作为一个属性，并采用已有 Canvas 的 EMU 舍入。源和用户分别修改不同坐标轴也会保守拒绝，不推断位移叠加意图。RGB 更新只拥有现有 `a:solidFill/a:srgbClr@val`；用户的 alpha、tint、shade 等变换保留。文本更新只拥有现有 `a:t` 的内容；同一个 run 的字号、字色、字体与其他属性保留。移动只拥有显式 `a:off@x/y`。

允许的典型情况：源修改矩形 RGB，用户已将矩形移到别处并修改另一处标注，计划仅改 RGB；用户位置和其他标注继续保留。双方把同一 RGB 改为不同颜色时，默认整批计划为 `blocked`，即使另一个文字更新本来可以执行也不发布部分结果。

独立 resolution 额外核对父 bundle 已接受 PPTX 的实际值 A；A≠B 时，必须由已接受覆盖准确证明该差异。通过完整资格核对后，有限根级二维 `position`、已有显式 RGB 或简单单 run 文字才可逐项选择 `keep_local`（保持 C）或 `take_source`（写为 D）。接受后 source 推进 D，仍保留的 D/C 差异继续成为 local override，并阻止不安全的全量再生。该选择不能取消本页的尺寸、组/路径/网格、身份、资源或其他硬拒绝，也不批准后续 PowerPoint 保存变化；后者仍用独立保存 review token 接受。

## 不可变计划

`create_update_plan(base, revised, baseline, edited)` 返回冻结的 `UpdatePlan`。payload 存成规范化 JSON 字符串；`payload` 和 `record()` 每次返回独立副本。文件 envelope 包含 `plan_sha256`。输入场景、两份 PPTX 的绝对路径/哈希、源场景哈希、差分、逐属性决定、保留项、拒绝原因、操作清单与运行时源码指纹都进入计划。

状态为 `ready`、`noop` 或 `blocked`。`noop` 仍可写一份字节完全相同的新副本并生成 journal；它不会重复施加位移。`blocked` 计划可供审阅，但 apply 会在创建输出前拒绝。非法场景、损坏的计划 envelope 或无法验证来源属于输入错误，不伪装为成功计划。

resolution 使用独立的 report/plan/journal kind、逐项 token 与确定性重算，不是把本页计划改为 ready 的选项。两个协议的输入和运行时指纹都会过期；修改或重哈希旧计划不能替代新预览、明确选择或 bundle 迁移。

应用时校验 plan 哈希、policy 和 runtime 源码指纹，核对所有输入哈希，重新计算完整三方计划并比较 plan 哈希。仅修改操作列表并重算外层哈希，也不能绕过三方重算。更换文件、改动源 JSON、改变基线或手改 PPTX、使用旧实现生成的计划，都需要重新生成计划。

Scene IR 数值与几何继续由编译器 prepare 验证。`scene_diff` 可比较内置 `mesh_scene` 的模型/相机/准备后输出，但这不会使网格或其无独立身份的面片成为可安全更新的对象。

显式网格处理的实现文件 `mesh_processing.py` 也进入 runtime 指纹；处理诊断与映射沿用差分的内置处理协议。更新器仍保留上述根级二维属性边界，不根据处理映射推断 PPTX 面片身份。

## 保守边界

以下源修订拒绝整批应用：新增/删除对象、尺寸、类型、绘制顺序、页面尺寸、组或嵌套坐标重建、路径/mesh/3D、原生三维、描边/效果、字号/字色、元数据和填充编码/opacity 改变。挂有连接符的移动继续由原编辑器拒绝，不静默移动目标后留下旧端点。

目标若出现旋转/翻转、局部几何/三维覆盖、尺寸/层级变化或未知非位置变换，也拒绝。富文本无法通过压平 runs 来完成源文本更新。没有唯一同来源身份、复制后重复身份、基线或修改侧未知/其他来源对象、对象缺失，以及未分析包成员或非形状幻灯片上下文变化，同样拒绝。上一轮已修复的“未知基线对象从最新文件消失”仍然会触发拒绝。

未被本次源修订针对的组移动、路径控制点修改、文字格式等可作为 `preserved_manual_changes` 保留；不反解其含义或参数。局部更新保留最新文件的现有来源命名空间，journal 单独记录修订 Scene IR 的哈希。它不批量改写所有形状 metadata，也不宣称产生一个可用修订 IR 自动重生成的完整同步侧车。用原基线与同一修订源对已更新输出重建计划时，已满足属性成为 `noop`；开始新的接受基线仍需明确保留和核对相应文件。

## apply、逐成员保留证明与 journal

apply 在目标同目录的独立临时目录中调用 `edit_native` 构造候选。有实际操作时沿用原编辑器预验证、结构审计及 python-pptx 只读加载；noop 复制精确原始字节。两种情况都完成结构审计及保留证明后，才发布新的 PPTX/journal 对：

1. 包成员集合、ZIP comment 和幻灯片映射必须保持。
2. 非目标 slide part 及其他所有包成员的未压缩内容字节完全相同。
3. 对目标 slide，仅屏蔽计划拥有的 off 坐标、RGB val 或 a:t 内容，再用含注释的 C14N 比较整个 slide。注释、处理指令、扩展混合内容的尾文本和格式空白均受保护。这里使用比视觉差分更严格的比较，不沿用会忽略注释/尾文本的差分摘要。
4. 独立核对所有计划属性的实际目标值，记录修改前后清单。

journal 包含 plan 哈希、输入/输出哈希、修改对象/属性、逐属性三方决定、人工覆盖保留原因、拒绝项、原编辑器报告、逐成员保留证明和真实验证范围。目标 slide XML 会重新序列化，因此不声称整个 ZIP 二进制与输入相同。

新 PPTX 与 journal 必须位于同一目录，且路径不存在。发布使用 exclusive hard link，不替换已有目标；发布前后复核输入，发布后复核两份已发布文件的 inode 与 SHA。普通失败会撤回本事务刚创建且仍与暂存内容相符的链接。若用户并发替换或修改刚发布的文件，保留该用户内容并报错，不宣称事务成功。两个路径不是进程崩溃时的单一原子事务；journal 也不是签名。

## 显式撤回

`revert_update(output, journal, new_destination)` 只接受本工具的 apply journal，核对 envelope/policy/runtime、精确输出 SHA、保留的最新手改输入 SHA 和 journal 文件 SHA，再将保留输入的**完整原始字节**复制到新路径，另生成 revert journal。不会按反向位移去猜测恢复，也不会反向编辑后续新增用户内容。

如果工具输出后来被 PowerPoint 保存、手工改动、重压缩或替换，即使视觉上相同，精确哈希也会拒绝撤回。保留输入被移动或修改同样拒绝。原始输入、apply 输出、apply journal 都不被覆盖。

## CLI 与复现

从 skill 根目录执行，`PYTHON` 指向 Office 或 geometry 解释器。涉及 region 的场景使用 geometry 解释器。所有输出路径必须不存在：

```bash
"$PYTHON" -B scripts/scene_update.py plan \
  --base-scene base.scene.json --revised-scene revised.scene-ir.json \
  --baseline-pptx baseline.pptx --edited-pptx latest-user-edited.pptx \
  --plan update.plan.json

"$PYTHON" -B scripts/scene_update.py apply \
  --plan update.plan.json --output updated.pptx

"$PYTHON" -B scripts/scene_update.py revert \
  --output-pptx updated.pptx --source-journal updated.journal.json \
  --output reverted.pptx
```

plan 支持 `--expected-baseline-sha256` / `--expected-edited-sha256`。apply/revert 可用 `--journal` 指定同目录新 JSON 文件，否则使用对应输出的 `.journal.json`。CLI 自动将源 JSON 文件及 plan/journal 文件纳入适用的并发输入检查。blocked 计划正常保存分析结果；对它执行 apply 会报错且不落盘输出。

完整原创/复用概念场景示例：

```bash
"$PYTHON" -B examples/build_guarded_update_benchmark.py \
  --out-dir /absolute/new/guarded-update-output
```

示例复用 `anchored-flow.json`、`microfluidic-splitter.json`、`mesh-polyhedra.json`，没有专用科研对象生成器。包括成功的 RGB/文字/位置更新、别处手改保留、同属性冲突、组重建、路径重建、富文本、未知基线对象删除和背景上下文的拒绝；成功案例还执行精确撤回、已满足重建计划及 noop 副本检查。每个案例保留计划及拒绝原因，失败案例检查无部分输出。所有交付 PPTX 执行原生审计、ZIP 校验和 XML 解析。

## 已有 PowerPoint 保存基线流程

指定上一轮验收的 scene-diff 输出目录可增加真实保存文件测试：

```bash
"$PYTHON" -B examples/build_guarded_update_benchmark.py \
  --out-dir /absolute/new/guarded-update-with-accepted-fixture \
  --accepted-fixture-root /absolute/path/to/accepted/scene-diff
```

该目录须包含 `baseline.scene.json`、`baseline.pptx`、`baseline-powerpoint/powerpoint-roundtrip.pptx`。脚本按照仓库 `assets/validation/parallel-integration-macos-20261203.json` 核对原始和 PowerPoint 保存文件 SHA，复制到自己的新输出目录后，在保存基线上模拟另一处文字手改，再应用源标注更新并精确撤回。输入验收文件保持原 SHA。

已有的 `native-edit/native-moved.pptx` 也会按验收 SHA 核对并产生计划。当前真实文件相对已保存基线还改变了 `docProps/core.xml` 和缩略图；这些包上下文没有被全局忽略，计划保守阻止应用。另一个独立案例明确选择**这份已有独立验收 SHA 的原生移动文件**作为接受的 PPTX 状态，然后只修改仍与源值一致的 `inlet-label`。它成功应用和撤回，检查只有 `inlet-label` 改变，真实 PowerPoint 手改的 `chip` 位置保留。选择已接受状态不同于静默忽略未知上下文；任意未知用户文件不能因此自动重新指定为基线。目标的有限字段仍须与源基线相符，其他已接受覆盖按原 XML 保留。

原始生成文件到 PowerPoint 保存文件之间的空段末格式被标为已知正常化，但版式、关系、打印设置、主题等其他包变化仍完整列出。

各成功案例输出 `main-powerpoint-workflow.json`，包含绝对路径的生成、plan、apply、PowerPoint render/roundtrip 和 revert 命令，以及原生移动检查对象。主会话串行执行这些命令和现有原生编辑接口；本 worker 不操作 PowerPoint。继承的保存文件验收只证明上一轮已保存文件的来源，不算本轮输出的实际显示或编辑验收。

## 重点验证

```bash
"$PYTHON" -B -m unittest discover -s tests -p 'test_scene_update.py' -v
"$PYTHON" -B -m unittest discover -s tests -p 'test_scene_diff*.py' -v
```

覆盖不可变 payload、重算后拒绝篡改、重复应用、stale 输入/runtime、已有路径与软链接保护、失败不落盘、撤回后字节相同、非目标成员/属性/注释/尾文本精确保留、第二次发布竞争及发布后并发改动不会误报成功。几何/文件测试与原生 PowerPoint 显示、编辑、保存重开分别记录。
