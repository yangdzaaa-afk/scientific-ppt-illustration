# Windows 论文与 Origin 扩展验收

2026-12-25 在本机 Python 3.13、Word、PowerPoint 和 Origin 环境使用临时合成稿。没有修改原论文或归档用户实验数据。

| 路径 | 验收结果 | 适用范围 |
| --- | --- | --- |
| 刊名到 Word 规则 | 安装版从 [PLOS ONE 投稿指南](https://journals.plos.org/plosone/s/submission-guidelines) 取得正文双倍行距，生成 JSON 后应用到 DOCX，回读 2.0 且保留 Calibri | OpenAlex 和官网可能限流或拒绝访问。菜单中的 Symbol 进入复核。规则限已识别的字体、字号、行距 |
| 论文系列自动配色 | 一轮执行约 41 秒。正文中的 Trace A 对应 PPT 原生色块以及嵌入工程两层的同一数据集，均回读 #332288。另一系列保留 #CC6915。Word 重开正文及 SI 各有 4 条修订和一幅内嵌图，拒绝修订测试通过 | 已登记的文档和面板，原生对象需要唯一名称证据 |
| XRD 原生标注 | 合成参考位置 2.6、容差 0.4，按峰顶添加测试文字。重开核对原生标签、工作表指纹及 XY 数据 | 无物相判定。缺峰和多候选由单元测试覆盖 |
| XPS、XANES、EXAFS 局部修改 | 通过统一入口逐项执行，设置线宽和颜色、关闭曲线填充，保存后核对属性、工作表和实际 XY 数据 | 用同一合成曲线验证编辑机制，未验证任意拟合模型和复杂分组 |
| Word 结构排版 | 两节独立页眉、页码、合并表头、原生目录自动更新，重开读到 Introduction 和 Results | 私有 Word 会话，未做任意模板逐页视觉验收 |
| 双圈放大图 | 线性、双对数、Y 断轴、X 对数配 Y 断轴、跨 X 断点取样。五份 OPJU 重开后检查移动、缩放及放大窗位置 | 调用 Origin 原生移动事件。新轴型没有逐一从 PPT 手工鼠标拖动验收 |

本轮相关模块回归共 385 项测试、70 个子测试通过。8 条警告来自现有 VTK 与 NumPy 的弃用提示。新增回归见 [test_extended_workflows.py](../scientific-ppt-illustration/tests/test_extended_workflows.py)。本机安装文件逐个比对哈希，Skill 结构校验通过。
