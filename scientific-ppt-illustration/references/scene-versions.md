# 显式保存接受与版本迁移检查

`scripts/scene_versions.py` 是接受基线系统的只读证据层。它比较保留的前一状态与候选保存文件，保留 `compare_pptx()` 的严格对象字段，补充逐包成员的原始字节 SHA、XML 内容差异、ZIP 元数据和资源完整性检查。它不修改 PPTX、不反解路径或三维参数，也不将任意保存文件自动确认为 Scene IR 真值。

## 公开接口

```python
report = inspect_save(
    before, after, expected_scene_sha256, scene_ids,
    expected_before_sha256=None, expected_after_sha256=None,
)
decision = validate_acceptance(report, selected_tokens)
versions = runtime_manifest()
migration = migration_dry_run(recorded_versions, current_versions=None)
```

`scene_ids` 必须是 Scene IR 已知且唯一的稳定身份全集；传映射时使用其键。身份仍是 `(source_sha256, scene_id)`。报告包括 `report_sha256` 指纹、两份输入的绝对路径/精确 SHA、版本化 classifier/policy/runtime manifest、原始严格比较、`review_items`、`resource_probes` 和不可接受的 `refusals`。报告是确定性的 JSON 数据，列表及元组在返回前规范化，不依赖检查时间。

每项 `review_items` 有独立 `token`、`kind`、`part`、`scene_id`、`field`、`classification`、`known_normalization` 和具体 `evidence`。token 绑定两份输入路径/SHA及该项内容。对象项保留严格前后快照；包成员项保留前后未压缩内容 SHA/大小，XML 还包含按树位置列出的 tag、attribute、text、tail、comment 和处理指令差异。树位置只用于说明同一包成员的差异；对象匹配继续使用 provenance，不以名称或树位置猜身份。

同一个 slide 可能同时具有对象字段项和原始包成员项。二者都要明确选择，包项覆盖严格对象摘要无法解释的内容。所有变动成员均形成项，主题、母版、备注、关系、内容类型、未分析扩展和二进制资源不会因来自 PowerPoint 保存而消失。ZIP comment、成员顺序/时间/压缩方法等容器元数据变化单独列出；内容及这些元数据都相同但整包 SHA 不同，也要求接受原始包表示差异。

`validate_acceptance()` 返回 `accepted`、`status`、`accepted_tokens`、`pending_tokens`、`refusals` 和输入重查结果。未选择全部项时 `accepted=False`、`status=review_required`，这不是硬性身份错误；调用方必须检查 **`accepted`** 才能发布新基线。已知正常化也需要 token，不提供 `accept_all` 或 wildcard。调用者需逐项审阅并明确传入所选 token。

默认会核对报告 SHA、当前实现/runtime，按报告中的精确输入 SHA重新读取和重算报告，再比较指纹。仅修改报告并重算外层 SHA不能伪造证据；文件并发变化、旧版本实现或未知 token 均拒绝。`recheck=False` 仅供内存分析，不能作为发布 bundle 的验证依据。报告哈希提供完整性与过期检查，不是身份签名。

这些保存 review token 与 [scene-resolution.md](scene-resolution.md) 的冲突决策 token 独立。默认 [scene-update](scene-update.md) 仍拒绝同属性冲突；显式 resolution 只为已验证 bundle 的有限根级二维位置、已有 RGB 和简单单 run 文字核对 B/A/C/D，并选择保留当前 C 或采用修订源 D。该选择不批准包成员、容器元数据或 PowerPoint 保存差异。接受解析输出后若仍存在 D/C local override 或包上下文覆盖，[接受基线](scene-baseline.md) 会继续阻止从 IR 全量再生。

## 仅有的已知正常化

`pptx-save-classifier-v1` 的 known 规则只针对空段落中无 attribute、child、text 或 tail 的 `a:endParaRPr` 增删。此具体现象来自仓库记录的 PowerPoint 16.115.2 验收。除去这些节点后，包含注释的 C14N 必须完全相同，才可标记 `known_normalization`。增加字号、字体、文本、尾空白或其他属性仍作为实际内容/未知内容接受项。已有 `scene_diff` 分类的 strict 字段及原分类原因同时保留，不因本层认识这个规则而删除差异。

`docProps/core.xml` 和 `docProps/thumbnail.*` 只有专门的 `explicit_core_properties_review` / `explicit_thumbnail_review` 分类，均不是自动可忽略的正常化。每个实际变动 part 的 token 都要选择。调用方接受包上下文后还需把它保留为本地覆盖，并据其语义阻止从 IR 全量再生覆盖用户内容；接受本层报告不代表上下文已写回 IR。

## 不可通过选择洗白的状态

以下状态生成 `refusals`，即使选择全部 token 也不会接受：

- 基线或候选出现未知、foreign、缺失、新增或重复对象身份，父身份不能唯一解释，原 provenance 不匹配。
- 已知对象不覆盖传入身份全集；未引用 slide part、无法库存的未知形状树子项、缺失或重复原生 identity、多个 provenance extension 或 JSON 重复键。
- 缺少内部关系 target、悬空 `r:id/embed/link`、无效/重复关系 ID、缺少或不一致的 content types、结构审计错误。已知 PresentationML、主题、关系和属性 XML 的 root 与 MIME 必须匹配；例如把 `p:sld` 声明为 `text/plain` 属于硬拒绝，不能通过 token 接受成无法读取的基线。未知扩展资源仍保留原始内容和审阅证据，不声称完成全部 OOXML schema 验证。
- 损坏 XML、DOCTYPE、重复 ZIP 成员、非规范包路径，或超过输入/展开/差异预算。

资源探针复用 `audit_pptx` 对全部包 XML 的关系检查，并额外验证内容类型和解析约束；外部 relationship 只记录且不访问。探针不是完整 OOXML schema 证明，不评价主题渲染、科学含义或 PowerPoint实际显示。

输入 PPTX 上限 64 MB，展开成员上限 256 MB；一个变动 XML part 上限 5,000 条具体差异，超过时硬拒绝，不以截断列表代替完整审阅。已有差分仍执行 10,000 形状预算。

## 版本迁移 dry-run

`runtime_manifest()` 返回 `schema_version`、`policy`、`classifier_version`、`runtime_versions` 和 `runtime_hashes`。runtime 包含 Python/lxml 版本和本模块、`scene_diff.py`、`edit_native.py`、`audit_pptx.py` 的精确源文件哈希。所需文件缺失时不能静默省略。

`migration_dry_run()` 还接受 bundle 的显式适配格式：

```json
{
  "schema_version": 1,
  "policy": "accepted-scene-baseline-v1",
  "classifier": "pptx-save-classifier-v1",
  "runtime_sha256": {"scene_diff.py": "<64 lowercase hex digits>"}
}
```

该格式应同时提供 `recorded` 和 `current`；省略 current 时使用本模块 runtime manifest。只比较版本元数据和哈希，不试图执行旧代码或重写 bundle。结果是 `compatible`、`explicit_accept_needed` 或 `refused`；变动文件列在 `changed_files`。不支持 schema、格式错误/非SHA哈希、当前缺少旧清单文件不可接受；policy、classifier、runtime version 或已存在文件 SHA 变化要求明确接受。调用方负责重新检查当前 Scene/PPTX、创建新 bundle、追加 lineage，并保留旧 manifest。dry-run 的 `writes_performed` 恒为 false。

两种 manifest 均可增加 `dependencies` 映射，记录实际使用的 Python实现/版本、lxml、python-pptx等运行依赖。该映射的新增、版本变化或移除全部要求明确接受，不将缺项当作兼容。未使用可选几何扩展的流程不要求安装 Shapely；是否需要该依赖由调用方记录实际运行范围。

保存分类器的 `runtime_manifest()` 与 bundle 的版本清单作用不同。bundle 及独立 resolution 还绑定 `scene_resolution.py` 和实际参与验证的更新、编译、编辑模块；实现或依赖变化会使相应报告、计划和 journal 失效。接受了保存差异不能消除这种 runtime 过期，需用当前实现重新形成计划，或按显式迁移流程建立新的 bundle，保留原始证据。

## CLI 与真实保存校准

从 skill 根目录执行，所有输出路径必须不存在：

```bash
"$PYTHON" -B scripts/scene_versions.py inspect-save \
  --before before.pptx --after powerpoint-saved.pptx \
  --scene-sha256 SOURCE_SCENE_SHA256 \
  --scene-id body --scene-id label --scene-id curve \
  --scene-id assembly --scene-id child --report save-review.json

"$PYTHON" -B scripts/scene_versions.py validate-acceptance \
  --report save-review.json --token SPECIFIC_REVIEW_TOKEN \
  --result acceptance-decision.json

"$PYTHON" -B scripts/scene_versions.py migration-dry-run \
  --recorded recorded-version-manifest.json --result migration-review.json
```

真实保存流程由主会话串行在 PowerPoint 执行：先保留已应用输出及 SHA，另存为新的保存文件，然后运行上述 inspect，审阅所有字段与包 token，再由 bundle 接受工具创建新目录。这里的“正常化”分类不能代替查看实际保存差异。

若参考输出来自 resolution，使用同一份经验证的 resolution plan/journal 调用 `scene_baseline.inspect_acceptance()` 与 `accept_bundle()`，以实际保存 candidate 相对工具输出生成新的保存报告。不得复用冲突 token、示例 token 或上一份保存报告的选择；新基线接受后再开始下一轮 source 更新。

`tests/test_scene_versions.py` 默认生成原创文件级模拟副本。需检查真实 before/after 文件时，显式设置以下环境变量；测试只读文件并保留前后 SHA：

```bash
SCENE_SAVE_BEFORE=/absolute/before.pptx \
SCENE_SAVE_AFTER=/absolute/powerpoint-saved.pptx \
SCENE_SAVE_SCENE_SHA=SOURCE_SCENE_SHA256 \
SCENE_SAVE_IDS=body,label,curve,assembly,child \
"$PYTHON" -B -m unittest discover -s tests -p test_scene_versions.py
```

运行此文件级检查不构成 PowerPoint 显示、鼠标编辑或保存重开验证；这些结果由主会话单独登记。
