# 有界场景差分与人工修改检测

`scripts/scene_diff.py` 在重新生成前报告会涉及哪些对象、哪些人工修改会被覆盖。它只读 Scene IR、`CompiledScene.record()` 侧车和两份 PPTX，输出新的 JSON 分析报告；不会改 PPTX、合并人工修改或回写源场景。

受限三方更新另见 [scene-update.md](scene-update.md)：先产生不可变计划，再把支持的少量二维属性应用到手改文件的新副本，并保留 journal 与显式撤回入口。场景差分支持范围不等于局部更新支持范围。

应保留三份独立输入：原始源场景/侧车、与之对应且未手改的原始 PPTX、用户修改后的最新 PPTX。原始 PPTX 是属性比较基线，不能用最新的手改文件冒充。可用已记录的 PPTX SHA-256 绑定基线。形状中的源哈希是来源声明，不是内容签名，也不能证明基线从未被修改。

## CLI

下面的 `PYTHON` 指向项目的 Office 或 geometry 解释器；涉及 `region` 的场景使用 geometry 解释器。命令从 skill 根目录执行，所有 `--report` 路径必须不存在。

```bash
"$PYTHON" -B scripts/scene_diff.py scene \
  --base-scene baseline.scene.json --revised-scene revised.scene-ir.json \
  --report scene-diff.json

"$PYTHON" -B scripts/scene_diff.py pptx \
  --source-pptx baseline.pptx --edited-pptx user-edited.pptx \
  --report manual-edits.json

"$PYTHON" -B scripts/scene_diff.py analyze \
  --base-scene baseline.scene.json --revised-scene revised.scene-ir.json \
  --source-pptx baseline.pptx --edited-pptx user-edited.pptx \
  --scope full_scene --report regeneration.json
```

`pptx` 与 `analyze` 接受 `--expected-source-sha256`、`--expected-edited-sha256`，值为相应 **PPTX 文件字节**的 SHA-256。`pptx` 另接受 `--expected-scene-sha256`，值为编译器计算的 **源场景**规范化哈希。两种哈希用途不同。PPTX 包含多个场景来源时，必须明确选择期望场景哈希；`analyze` 自动使用基线场景的哈希。

输入路径和文件 SHA-256 写入报告的 `input_files`。读取后和报告发布前分别复核文件哈希；发现变化则拒绝发布。报告先写同目录临时文件、刷新数据，再以不替换已有文件的原子链接发布。目标已存在、目标是软链接、目标与输入同路径、发布期间输入变化或目标被并发创建时均不会覆盖现有文件。CLI 正常输出报告路径；`has_conflicts=true` 是有效分析结果，不作为命令执行失败。

## 场景差分的三种集合

场景侧沿用 `SceneCompiler.prepare()` 完成验证、参数求值、变换和几何准备，不创建 Canvas。适配层用已准备边界与 `scene_layout.resolve_layout()` 取得根布局依赖图，不把该图计算出的平移再施加一次。连接符端点使用现有原生连接点和相同 EMU 舍入方式计算。

`changes` 报告新增/删除、类型、几何、样式、原生三维设置、元数据、父子层级和绘制次序变化，并单独记录源表达式、布局绑定及参数依赖变化。`parameter_changes` 包含定义、值和参数依赖；对象参数使用位置只取数值字段。文字 `"width"`、SVG path d、RGB、区域操作名等字面量不会被当成参数引用。

三个对象集合的含义不同：

- `declared_changed_ids`：声明、依赖或求值结果有变化的对象。把 `width` 改写为同值的另一个参数也会出现在这里。
- `dependency_candidates`：沿旧/新参数使用、父组、组边界、布局和连接符关系可能涉及的对象。父组与子对象之间可有相互依赖，此集合是保守候选集。
- `affected_ids`：准备后几何、边界、实际使用的样式、原生三维、元数据、类型或层级实际不同的对象。无用参数变化、同值表达式改写、仅改变矩形不使用的字号不会误列为输出变化。页面尺寸变化涉及全部对象。

`replacement_ids` 在 `affected_ids` 上再展开受影响组的旧/新后代。若某个子对象改变组边界，整个组可能需要替换；另一个几何未变的子对象也会被列入替换范围。数值比较采用已准备场景数据，不以实际 PowerPoint 渲染结果或像素相等作为判断依据。

侧车必须含可验证的 `source_scene`、匹配的 `source_sha256`，且 `objects` 的键必须覆盖相同场景 ID；侧车缓存的参数、布局和名称不被直接信任。当前类型白名单含 `group/rect/ellipse/text/path/svg_path/region/mesh_scene` 及顶层连接符。内置网格通过明确的 [mesh 比较协议](scene-diff-mesh.md) 检查原始/求值/准备后几何、相机、层色、预算和实际输出成本；未知第三方扩展仍明确拒绝，不猜测不透明 payload。场景继续使用编译器现有节点、嵌套、路径与 2 MB 源场景预算；CLI 侧车文件上限为 8 MB。

## PPTX 比较与身份

PPTX 侧复用 `edit_native.read_inventory()` 和现有加载、形状及元数据读取实现。当前无扩展公开 API 的 XML 属性由适配层补充读取，不修改 `scene_compiler.py` 或 `edit_native.py`。

唯一身份为 `(source_sha256, scene_id)`。名称、PowerPoint 数字形状 ID 和绘制序号仅作为诊断定位信息，不能作为跨文件匹配依据。PowerPoint 数字 ID 重编号后，只要场景元数据唯一且来源一致，仍能匹配；复制形状造成重复场景 ID 时保持歧义。连接符的原生数字目标 ID 在各自文件内通过实际关系解析为场景身份，随后才比较附着点。

每个身份的 `status` 为：

| status | 解释 |
| --- | --- |
| `unchanged` | 已比较的显式属性相同 |
| `changed` | 唯一对应形状的显式属性有变化 |
| `missing` | 修改后副本中找不到同来源身份 |
| `added` | 修改后出现新的同来源场景身份 |
| `ambiguous` | 任一侧存在多个同身份形状，保留所有候选定位信息 |
| `provenance_mismatch` | 同一 scene_id 仍存在，但修改后来源声明不同或无效 |
| `missing_baseline_identity` | 源场景要求的身份在基线 PPTX 中缺失 |
| `unresolved_hierarchy` | 已识别子对象的祖先身份缺失或有歧义，无法确认层级变换 |

`fields` 区分移动 `move`、尺寸 `size`、文字内容 `text`、文字编码/格式、显式填充、变换、层级/幻灯片、绘制次序、连接符附着、名称/替代文字和其他显式属性。原生局部路径改变记录为 `local_geometry_override`，三维 XML 改变记录为 `native3d_override`；这些变化不能反解为原始几何或三维参数，`inverse_geometry` 明确为 `unsupported`。简单位置变化也不自动写回参数。

`field_classification` 对严格差异附加分类，保留原始 `fields` 和 `status`。只有已核对的狭窄规则才标为 `known_normalization`：空段落中无属性、无子项、无内容的 `a:endParaRPr` 增删，已在 PowerPoint 16.115.2 验收保存文件中实际观察。文字值或 off 坐标是唯一变化时，其文本/变换编码差异为 `coupled_encoding`；其他未知差异为 `override_or_refuse`。增加带字号的段末格式、旋转等不会被这条规则吞掉。整个包和幻灯片上下文没有全局正常化忽略规则。

包成员与 XML 命名空间都按实际结构读取；属性顺序、前缀和纯格式空白不会构成形状属性差异。包成员字节变化仍会出现在 `changed_package_parts`。文字 run、填充编码、几何等用结构哈希比较，前后快照保留文本、显式填充摘要和父坐标系 EMU 边界。组自身变换变化时，子对象即使局部边界未变也会标记 `ancestor_transform`。

未带有效身份的形状分别列入 `unidentified_source_shapes` / `unidentified_edited_shapes`；其他来源形状分别列入 `foreign_source_shapes` / `foreign_edited_shapes`，不会尝试通过名称补配。两侧任何一类非空都会在重生成分析中要求保守复核，即使基线中的未知或其他来源对象已在修改副本中消失。备注、主题、关系、核心属性等未做语义分析的包成员变化，以及背景、时间线等非形状幻灯片上下文变化，分别列为 `unanalyzed_changed_parts` 和 `unanalyzed_slide_contexts`。不解析主题/继承后的最终视觉颜色，也不计算旋转/组变换后的页面包围框。PPTX 输入上限为 64 MB，展开成员合计上限为 256 MB，形状上限为 10000。

## 重生成覆盖风险

`analyze` 默认 `--scope full_scene`，与当前编译器新建完整场景的行为一致。这个范围会列出所有可能丢失的人工修改，包括求值后没发生变化的对象上的手工文字、移动等。

`--scope affected_objects` 只分析未来按 `replacement_ids` 替换对象的提议范围；它不执行局部替换，也不表示编译器已经具备增量写回。组替换范围会包含手工新增且带身份的后代。`overwrite_risks` 列出范围内的人工变化/缺失/歧义，`manual_changes_outside_scope` 列出范围外的人工变化。身份未解决、基线出现源场景之外的同来源身份、未知形状或未分析的包/幻灯片上下文变化都会保守置 `has_conflicts=true`。

`has_conflicts=false` 只表示本报告支持的检查范围未发现冲突。它不证明可把新场景写回现有 PPTX，不替代 PowerPoint 显示、真实编辑和保存重开验证。

## 文件级可复现示例

```bash
"$PYTHON" -B examples/build_scene_diff_example.py --out-dir /absolute/new/output-directory
```

示例复用概念微流控场景，保留原始 `baseline.pptx` 和 `baseline.scene.json`，将 `chip_w` 从 760 改为 820。先用现有编辑器调整 `inlet-label` 的文字和位置、`upper-outlet` 的填充，再在独立副本中修改 `channel` 的贝塞尔控制点和 `chip-cover` 的尺寸。另一个副本复制 `upper-outlet`，故意形成身份歧义。

示例检查以下可复现结果：

- 整场景覆盖风险含 `channel/chip-cover/upper-outlet/inlet-label`。
- 提议的组替换范围覆盖 `channel/chip-cover/upper-outlet`；`inlet-label` 在范围外。
- `upper-outlet` 几何未因参数变化而改变，但随 `chip` 组替换，属于附带影响。
- 复制后的 `upper-outlet` 保持歧义，不选择某一个副本继续操作。

输出包含四份 PPTX、两份场景记录、三份报告和 `integration-manifest.json`。示例核对原件 SHA-256 未变、PPTX 原生结构审计、ZIP 完整性和 XML 可解析性；全部是文件级模拟，清单中的 PowerPoint 渲染、编辑和保存重开均为 `not_run`。待主会话实机检查的对象为 `chip/channel/chip-cover/upper-outlet/inlet-label`。

## Python API

```python
scene_report = diff_scenes(base_ir_or_record, revised_ir_or_record)
manual_report = compare_pptx(baseline_path, edited_path,
                            expected_source_sha256=retained_pptx_sha256)
report = analyze_regeneration(base_record, revised_ir, baseline_path, edited_path,
                              scope='full_scene')
write_report(new_report_path, report,
             input_hashes=[(baseline_path, retained_pptx_sha256)])
```

API 也接受 `CompiledScene` 实例作为场景输入。纯分析 API 返回内存对象；自行调用 `write_report()` 时应传入相应文件哈希，以启用发布前的输入复查。CLI 自动收集并复核全部四类输入文件。
