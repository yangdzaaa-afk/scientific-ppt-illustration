# 论文级视觉设计系统

## 运行边界

该系统维护科研图稿的视觉身份和文件关系。它根据用户提供的文字、实体、数据和布局关系生成确定性建议，不能替代实验分析、反应预测或科学结论判断。

## 实体与化学式

`scientific_entities.py` 将 Unicode 下标、电荷、普通数字、空格和支持体斜杠归一到 canonical ID。自定义 aliases 与默认注册表合并时，任何同一 alias 指向两个实体的情况都会报错。正文、SI、PPT 和色板文件应复用同一 canonical ID。

## 连续色标

`scalar_fields.interpolate_color` 和 `ColorScale` 保存 `domain`、`center`、`clip`、`stops` 与 `interpolation_space`。越界值默认拒绝。只有显式 `clip=true` 才会截断显示位置。共享色标必须使用相同的量、单位、归一化方式和数值域。

## 锁定策略

`color_policy=locked` 要求提供现有颜色。后续色板更新会比较颜色、marker、line style 及 aliases。任何变化都会停止该轮修订并给出实体与字段，避免跨 Figure 产生静默漂移。

## 语义分析与绑定

`manuscript_visual_semantics.py` 只根据显式关键词生成 evidence role 和 palette proposal。`semantic_bindings.py` 只接受唯一别名命中。多实体命中进入 review，未命中进入 pending。用户确认后才把 binding 传给 `figure_styles.py` 或 `paper_series.py`。

## 验证

`docs/benchmarks/visual_publication_validation.py` 使用 `docs/gallery/publication-study` 的 DOCX、PPTX 和 PDF 运行结构级检查。它会报告实体、Figure 页面、色板和证据布局，并将 Office、Origin、VESTA 和印刷视觉检查标记为 `not_run`，除非实际启动对应宿主完成验证。
