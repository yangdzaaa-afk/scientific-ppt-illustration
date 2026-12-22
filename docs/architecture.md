# 技术架构 · Technical architecture

[中文首页](../README.md) · [English home](../README.en.md) · [完整能力 · Full capabilities](capabilities.md)

| 层 · Layer | 角色 · Responsibility | 源码 · Source |
| --- | --- | --- |
| 配置与 CLI · Configuration and CLI | 按任务读取 JSON、科研文件或原生 Office 包 · Read task JSON, research inputs or Office packages | [origin_figures.py](../scientific-ppt-illustration/scripts/origin_figures.py), [manuscript_objects.py](../scientific-ppt-illustration/scripts/manuscript_objects.py) |
| 几何与场景 · Geometry and scenes | 生成路径、遮挡、材质、标注和原生形状 · Generate paths, occlusion, materials, labels and native shapes | [场景协议 · Scene protocol](../scientific-ppt-illustration/references/scene-compiler.md), [geometry](../scientific-ppt-illustration/references/geometry.md) |
| 专业后端 · Optional backends | 调用 Origin、ChemDraw、VESTA、VTK 与 PyMuPDF · Integrate Origin, ChemDraw, VESTA, VTK and PyMuPDF | [运行环境 · Runtime](../scientific-ppt-illustration/references/runtime.md) |
| 组排与文档 · Layout and documents | 按页面组织图稿，定位并局部写入 OOXML · Assemble plates and patch selected OOXML objects | [figure_panels.py](../scientific-ppt-illustration/scripts/figure_panels.py), [office_text.py](../scientific-ppt-illustration/scripts/office_text.py) |
| 会话与复用 · Sessions and reuse | 管理私有 Office 会话，验证来源指纹，复用选页或构型成果 · Manage private Office sessions, validate source fingerprints and reuse relevant views | [office_session.py](../scientific-ppt-illustration/scripts/office_session.py), [vesta_cache.py](../scientific-ppt-illustration/scripts/vesta_cache.py) |

基础安装只面向 Python 原生制图。各专业宿主按需加载。可通过 CLI 或 Codex Skill 使用，均无需注册 MCP。

The base installation supports native Python drawing. Optional hosts load by task. Both the CLI and Codex Skill operate without MCP registration.

维护首页计数、分类作品和完整登记时，更新相应源索引并运行下列命令。CI 检查采用相同生成器。

Update the relevant source index and regenerate the home counters, gallery categories and inventory. CI uses the same generator.

```sh
python tools/publication_docs.py
python tools/publication_docs.py --check
```
