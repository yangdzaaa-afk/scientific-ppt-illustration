# 可恢复科研图工作流

统一入口 `scripts/scientific_ppt.py` 现在同时返回路由边界和一个声明式工作流计划。计划默认是 `plan_only`，不会启动 PowerPoint、Origin、VESTA、Word 或 ChemDraw，也不会把路由命中当作任务完成。

## 计划与执行边界

计划包含以下阶段

1. `freeze_sources` 冻结输入路径和来源指纹。
2. `resolve_entities` 可对计划中提供的别名做候选解析。直接执行使用已提供的选择器和绑定，省去通用扫描。需要另查实体来源时执行只读扫描。
3. 只执行主路由，其他候选仅供检索。
4. `delivery_gate` 汇总每个文件的成功、失败、待确认和阻断状态。

```powershell
python scripts/scientific_ppt.py --request "修改 Figure 3 后同步正文、SI 和汇报"
```

输出中的 `workflow` 字段遵循 `scientific-ppt-workflow-v1`。使用 `--execute --brief` 直接运行内置动作，省略 `--brief` 可查看完整记录。

```powershell
python scripts/scientific_ppt.py --execute --brief --request "把24个氧原子改为#CC3344，保留O/2不变" --source input.pptx --output revised.pptx
python scripts/scientific_ppt.py --execute --brief --request "论文编号检查" --source article.docx
python scripts/scientific_ppt.py --execute --brief --request "修改 Figure 3 后同步正文、SI 和汇报" --source series.json --source changes.json --output round2 --allow-host
python scripts/scientific_ppt.py --execute --brief --request "画个三电极池示意图" --output cell.pptx
python scripts/scientific_ppt.py --execute --brief --request "请根据 SMILES：N[C@@H](C)C(=O)O，绘制一张可编辑的分子结构图。" --output molecule.pptx
python scripts/scientific_ppt.py --execute --brief --request '把第1页的“气体”改为CO_{2}，使用原生上下标' --source input.pptx --output formula.pptx
python scripts/scientific_ppt.py --execute --brief --request "准备 NEB 能量路径" --source job.json --assemble --output trajectory
python scripts/scientific_ppt.py --execute --brief --request "将审稿意见映射到论文修改位置" --source original.docx --source revised.docx --source replies.json
python scripts/scientific_ppt.py --execute --brief --request "替换 ChemDraw 分子结构" --source input.pptx --source edited.cdx --source replace.json --allow-host --output updated.pptx
```

- 一句话改色要求单页或指定页、对象名如 O/1、数量准确且填充可直接修改。复杂选区请用 `--operations` 传入非空操作数组。
- 论文编号检查可追加第二个 `--source` 指定规范。只读报告输出到标准输出。Word 修改需提供原件、修改清单和新输出路径。
- 论文系列登记时给补充材料指定 `role: si`，正文和汇报分别使用 `main` 和 `talk`。联动、汇报、Origin、ChemDraw 对象替换及两种 VESTA 导出均需 `--allow-host`。默认 `--renderer direct` 仍会启动 VESTA，`--renderer powerpoint` 还会使用 PowerPoint。
- 审稿回复按原稿、带书签的修改稿、回复清单的顺序传入。清单如 `[{"comment":"0","bookmark":"charge","reply":"Added."}]`。没有对应书签的意见须复核。
- ChemDraw 替换按原 PPT、已另存的 CDX、替换要求的顺序传入。替换要求如 `{"key":"1/Compound A","expected":{"smiles":"NC(N)=O"}}`。审计的 Hybrid 表示含嵌入对象或混合内容，实际编辑要用对应软件验证。
- H 型池、流动池和三电极池支持概念图。装置与原生场景指定 `.pptx` 就写单个新文件，指定新目录则写其中的 `scenes.pptx`。明确 SMILES 只画给定分子。反应机理、产率、尺寸和自定义管线需提供材料。
- “把参考图拆成可编辑 PPT”可以直接传入白底、不透明、彼此分开的纯色矩形和椭圆 PNG。自动识别逐像素检查，抗锯齿、复杂轮廓和文字应提供带对象边界的重建计划。指定 `visual_review` 还需 `--allow-host`。仅要求插入图片时可用“不要重绘，直接插入图片”并指定新 PPTX。
- 显微图、场数据和三维渲染加 `--assemble`，用新目录接收 `figures.pptx`、`assembly.json` 和 `panels/`。便携模式使用 Office 原生图表或图像加独立标注。显微像素和三维主体仍是位图。有数据曲线时加 `--allow-host` 可调用 Origin。省略组装时，显微图和场数据按原入口准备面板，三维渲染写单独的 PNG。
- 缺参或未绑定的动作不会报告执行成功。候选生成后仍需核对视觉效果。工作流交付只接受上游输出且哈希匹配的单文件，整套输出或待复核结果须另行验收。

`--brief` 输出新增 `parameters`（按任务类型给出 `journal`、`documents`、`targets`、`entities`、`xrd`、`operations` 等已解析参数）与 `missing_inputs`（缺少的输入材料），并与 `capabilities` 去重，只保留计划实际引用的能力。`parameters.protected_scope` 记录用户声明的保护范围（如"其他地方保持不变""保留 Origin 原生联动""只读核对不要修改"），同时以 `preserve_unspecified` 标记未指定对象必须保持原样；执行时须保持该范围。否定条件（"不要修改""不要用模板"）在路由阶段过滤，不会命中被否定的动作。

## 跨图统一配色

使用 `--request "跨图统一配色" --source palette-job.json --output revised-figures`。下例只改两个文件中明确匹配的铜原子，第一份排除指定对象。每份文件都要给出排除后应匹配的数量。所有文件均回读通过后才发布新目录，保留原稿。没有 `documents` 时仅写色板建议，输出应为新的 JSON 文件。

```json
{
  "entities": [{"id":"Cu","role":"catalyst"}],
  "existing": {"Cu":"#00585B"},
  "documents": {
    "a.pptx": {"source":"a.pptx","palette_bindings":[
      {"entity":"Cu","select":{"prefix":"Cu/"},"except":{"names":["Cu/2"]},"expected":2}
    ]},
    "b.pptx": {"source":"b.pptx","palette_bindings":[
      {"entity":"Cu","select":{"prefix":"Cu/"},"expected":4}
    ]}
  }
}
```

公开分享前检查 Office 属性。默认最后修改者取本机用户名，可在生成前设置 `$env:SPI_AUTHOR = "Research Group"` 指定署名。

自定义动作可通过 Python 的 `scientific_ppt.execute_plan(plan, registry=registry)` 注入。使用独立命令行加载注册模块时，模块应暴露 `register(registry)`。

```powershell
python scripts/workflow_actions.py plan.json --execute --actions-module my_actions.py
```

## 实体来源图

使用 `scripts/scientific_entity_graph.py` 建立跨文件来源登记。每条来源包含文件 SHA-256、文件类型和对象定位。实体解析只接受显式别名、metadata 或人工绑定。文件名和图片外观不能单独证明两个对象是同一科研实体。

已有正文、PPT、Excel、PDF、CSV 或 VESTA 来源可以先用 `scripts/entity_source_scanner.py` 做只读候选扫描。扫描结果只产生 `unique`、`ambiguous` 和 `pending` 候选，不会直接写入实体图。确认后的结果再通过人工 binding 写入来源图。

```json
{
  "entities": [
    {"id": "Cu-1", "aliases": ["Cu1"], "role": "catalyst"}
  ],
  "sources": [
    {"entity": "Cu-1", "path": "main.docx", "object": {"paragraph": 18}, "method": "manual"},
    {"entity": "Cu-1", "path": "figure.pptx", "object": {"slide": 3, "name": "Cu1"}, "method": "manual"}
  ]
}
```

`paper_series.py register` 可以通过 `entity_graph` 字段把来源图固定到论文系列 manifest。后续改稿会检查来源图是否变化。来源图变化后必须重新登记或明确提交新的人工确认。

## 多文件交付

宿主适配器应先生成 candidate，再交给 `scripts/delivery_protocol.py`。`DeliveryTransaction` 会记录 candidate 和目标文件的哈希、目标修改前状态、逐文件状态和事务事件。

```powershell
python scripts/delivery_protocol.py prepare entries.json delivery.json --mode atomic
python scripts/delivery_protocol.py publish delivery.json
```

`atomic` 模式在任一文件失败时恢复已发布文件。`best_effort` 模式允许独立文件先发布，并把失败文件留在 manifest 中供恢复。两种模式都要求重新核对 candidate 哈希，不能把部分发布报告为整批成功。

## 交付声明

任何宿主编辑或跨文件更新都必须单独记录

- 输入和输出路径
- 每个文件的源哈希和结果哈希
- 宿主版本和平台
- 保存、重开和视觉检查状态
- review、pending、failed 和 blocked 项

结构审计、文件存在和 Python 测试不能代替 PowerPoint、Origin、VESTA、Word 或 ChemDraw 的视觉验收。

对已附来源的“样品身份 / 别名冲突”请求，统一入口的 `--brief` 先列出实际绑定的来源；`--brief --execute` 只读扫描全部来源，逐文件列哈希、跳过原因与候选行数，最多给 8 条可定位示例（优先不同来源和有歧义的位置）。数字统计的是候选行，不是已确认样品或独立实验；确认身份仍需人工复核。需要每一行证据，保留相同请求、相同来源和 `--execute`，只去掉 `--brief`。

<a id="source-to-figure-and-prose"></a>
### 一份已授权的数据，新做图并撰写正文或图注

只有在**该附件就是指定数据源**、作图和成文都是真正要求时，Agent 才按下表拆解用户原话。引用示例、风格参考、不要读取、已有稿修订或只要单项，不走这张表；原话变更或来源不清时只处理能确认的部分，不索要假参考图或不存在的前后稿。此处是 Agent 的可读取交接约定，不是新的执行模式。不要把整串目标原样交给单动作 CLI 后硬做不相干的建议。

<!-- inventory-handoff -->
```json
{
  ".prj": {
    "inventory": "列出这份 Athena PRJ 的谱组和通道",
    "select": "从 Athena PRJ 导出组 <ID> 的 x 和 <channel> 为 CSV",
    "outputs": ["selected.csv", "source.json"],
    "plot": "按审定的原生 XY 单页配置和 CSV 原样生成可编辑 PPT。"
  },
  ".vms": {
    "inventory": "列出 VAMAS XPS 谱块和通道",
    "select": "将 VAMAS 第<block>个谱块的第<channel>个通道绘制为原生可编辑 PPT",
    "outputs": ["figure.pptx", "selected.csv", "source.json"]
  }
}
```

1. 在原附件上执行对应的只读 inventory（统一入口 --brief --execute，不传输出）。这是源类型验证，不是凭后缀认定格式。用真实清单把用户指的对象绑定到组 ID 或谱块号和通道号。标签重名、两个数组错长或来源不明，不借另组、不截断、不补值；若只需记录无法配对，清单就是依据，无需故意发一次注定失败的导出。
2. 按源格式执行 select，尖括号仅是占位符。PRJ 的绘图另按[原生 XY 单页](tabular-native-slide.md)绑定选列后的真实 CSV 哈希和已核轴标题；VAMAS 的这一步已经同时给出原生图，不要再画一次。需查更多组时逐项绑定；只有无法从原指令与材料确定的科学选择才需问作者。
3. 把已取的表、来源回执、实际图以及未能成立的比较交给撰稿环节；可使用独立的科研表达 Skill，但并非运行时依赖。以图与回执核对正文和图注，区别同一文件、同一通道、同一次测量及独立重复。稿件与图能分别验收才报告完成；清单、模板或计划本身不等于交付。
