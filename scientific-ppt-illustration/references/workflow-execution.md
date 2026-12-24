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

## 实体来源图

使用 `scripts/scientific_entity_graph.py` 建立跨文件来源登记。每条来源包含文件 SHA-256、文件类型和对象定位。实体解析只接受显式别名、metadata 或人工绑定。文件名和图片外观不能单独证明两个对象是同一科研实体。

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

## 交付声明

任何宿主编辑或跨文件更新都必须单独记录

- 输入和输出路径
- 每个文件的源哈希和结果哈希
- 宿主版本和平台
- 保存、重开和视觉检查状态
- review、pending、failed 和 blocked 项

结构审计、文件存在和 Python 测试不能代替 PowerPoint、Origin、VESTA、Word 或 ChemDraw 的视觉验收。
