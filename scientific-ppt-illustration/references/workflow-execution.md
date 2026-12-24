# 可恢复科研图工作流

统一入口 `scripts/scientific_ppt.py` 现在同时返回路由边界和一个声明式工作流计划。计划默认是 `plan_only`，不会启动 PowerPoint、Origin、VESTA、Word 或 ChemDraw，也不会把路由命中当作任务完成。

## 计划与执行边界

计划包含以下阶段

1. `freeze_sources` 冻结输入路径和来源指纹。
2. `resolve_entities` 解析唯一别名，并保留 `review`、`pending` 和 `ambiguous` 状态。
3. 一个或多个 `route:*` 节点接收前两步的 artifact。
4. `delivery_gate` 汇总每个文件的成功、失败、待确认和阻断状态。

```powershell
python scripts/scientific_ppt.py --request "修改 Figure 3 后同步正文、SI 和汇报"
```

输出中的 `workflow` 字段遵循 `scientific-ppt-workflow-v1`。真正执行时，调用方必须为节点注册宿主动作，再用 `scripts/workflow_engine.py` 的 `WorkflowEngine.run()` 执行。缺少动作、输出文件或依赖时，节点会进入 `failed` 或 `blocked`，不会形成成功状态。

Python 调用方也可以使用 `scientific_ppt.execute_plan(plan, registry=registry)`。默认执行会为未注册的 `route:*` 生成安全的直接入口交接记录，保留脚本入口、缺失输入和宿主边界，不启动专业软件，也不伪称文件已完成。对已有参数的原生 PPT 局部编辑，内置适配器可直接调用 `edit_native.patch_pptx`。需要实际宿主或自定义工作流时，显式注册 route action，批处理可用 `require_host_actions=True` 拒绝 handoff-only 计划。

命令行执行需要显式提供动作注册模块。注册模块必须暴露 `register(registry)`，不会因为路由名称自动启动任何宿主软件。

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
