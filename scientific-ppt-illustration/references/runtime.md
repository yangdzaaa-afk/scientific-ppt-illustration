# 执行与环境

仅在需要运行生成器、审计器、PowerPoint 导出或排错时读取。构造方法按当前对象读取对应文档，不预读全部源码。

## 环境与输出

先核对本机 Office / Codex bundled Python 和渲染工具；有 Python 环境清单时遵循清单。仅当所选环境确实缺依赖且任务允许时，在隔离环境安装 `requirements.txt`，不自动升级共享环境或安装可选工具。

`SKILL_PYTHON` 表示已核验且包含 `python-pptx`、`lxml` 的解释器，`TASK_OUTPUT` 表示任务输出目录。以下命令从 skill 根目录运行；先设置这两个变量并创建输出目录，确保文件名尚未使用。不把运行产物写回 skill。

```bash
"$SKILL_PYTHON" -B examples/build_native_scenes.py --parameters examples/native-scene-parameters.json --out "$TASK_OUTPUT/native-scenes.pptx"
"$SKILL_PYTHON" -B scripts/audit_pptx.py "$TASK_OUTPUT/native-scenes.pptx" --native-only --strict --out "$TASK_OUTPUT/native-scenes-audit.json"
"$SKILL_PYTHON" -B scripts/render_powerpoint.py "$TASK_OUTPUT/native-scenes.pptx" --out-dir "$TASK_OUTPUT/native-scenes-preview" --roundtrip
```

这些是原创能力示例，不是通用场景解析器。新装置仍需按部件和科学关系编写组合逻辑。各示例的用途见 [examples.md](examples.md)。

PPTX 默认拒绝覆盖。明确重新生成自己创建的产物时才使用 `--overwrite`；PowerPoint 预览使用新的输出目录。临时解析、测试文件进入任务 `work/`，交付物进入指定输出目录。

## 按功能调用 helpers

| 要完成的操作 | 入口 |
| --- | --- |
| 路径、圆柱、投影、渐变和分组 | `scripts/pptx_primitives.py` |
| 复合开孔板、锚点对齐、阵列、分层容器、梳齿电极和连接符 | `scripts/scientific_components.py` |
| 形状三维、组级场景与二维组变换 | `scripts/native3d.py` |
| 连续自由轮廓与配方几何 | `scripts/contour_geometry.py` |
| 层状、蜂窝、帽状阵列和核壳示意 | `scripts/material_architectures.py` |
| 原生性、ZIP/XML、关系、枚举与参数检查 | `scripts/audit_pptx.py` |
| 任务指定参考 PPTX 的三维属性、图片依赖与组级归属 | `scripts/catalog_native3d.py` |

按需要调用 helpers；仅为修复、扩展或理解参数时读取相关实现。基础能力不足时补通用构造，保留原有模块边界。分组、坐标单位及返回值约定见 [geometry.md](geometry.md)。

## PowerPoint 导出与编辑

`render_powerpoint.py` 通过 macOS PowerPoint 原生文档接口打开隔离副本，导出 PDF，再由 `pdftoppm` 生成 PNG；`--roundtrip` 另存往返 PPTX。需要现有 Microsoft PowerPoint 与 `pdftoppm`，不执行点击、键盘或 computer use，不关闭用户已有文档。

逐页查看导出预览，再单独验证任务需要的编辑动作，并对往返副本重新审计。导出成功不能证明视觉或编辑已通过。结构审计、显示、编辑与保存重开分别按 [quality-gates.md](quality-gates.md) 留证。PowerPoint 或接口不可用时记录具体未验证项，不切换替代引擎冒充验收。

`render_pptx.py` 是保留的 LibreOffice 兼容性诊断工具，仅在用户明确允许时使用，输出不作为 PowerPoint 验收。用户未要求兼容性诊断时不读取或执行它。

维护 helpers 或审计/渲染脚本后，按改动运行相关测试；需要完整回归时从 skill 根运行 `"$SKILL_PYTHON" -B -m unittest discover -s tests -v`。改几何、分组或材质后还需重建受影响示例并在 PowerPoint 检查；纯文字修订不扩大成绘图验收。
