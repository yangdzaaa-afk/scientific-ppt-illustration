# 科研图稿与论文联动

以最新 PPTX 和作者确认的供图为输入。更新数据时，先在 Origin 副本中用现有 `origin_figures.py build` 准备可编辑供图。面板位置和图源分别使用 PPT 对象键与内容指纹。正文与 SI 使用独立的 DOCX 输入。

~~~powershell
python scripts/figure_revision.py request.json new_revision
~~~

~~~json
{
  "base": "main-figures.pptx",
  "donor": "updated-plot.pptx",
  "panels": {"3/kinetics": "1/new-plot"},
  "preview_slide": 3,
  "documents": {
    "main.docx": {
      "source": "manuscript.docx",
      "image": {"part": "word/media/image4.png", "expected_sha256": "<existing media hash>"},
      "replacements": [{"find": "Figure 3. Original caption.", "replace": "Figure 3. Updated caption.", "expected": 1}]
    },
    "SI.docx": {
      "source": "supplement.docx",
      "review": [{"find": "10 mV", "expected": 1}]
    }
  }
}
~~~

- `chemdraw` 用现有框的键绑定供图路径 `donor`、供图对象键 `drawing` 和核验规则 `expected`（例如 SMILES）。可用 `expected_ole_sha256` 锁定当前结构，沿用原框位置并按比例缩放。
- `panels` 接受普通面板映射或带实测矩形的 Origin 替换映射。可用 `pins` 按目标键指定旧 OLE 内容指纹。若已准备原始数据和 Origin 构建配置，用 `origin_build: {"config": "build.json", "keep_projects": true}` 代替 `donor`，同一命令会先用 Origin 建立供图，可输出对应 OPJU。构建中另行引用的数据依赖可加到 `origin_build.inputs`。`native_edits` 接受局部编辑操作数组，例如同步更新该页的子图标签。
- Word 插图可以使用包部件名，也可以用包围嵌入图片的 Word 书签定位。原生题注、公式、三线表、变更核查及学术汇报入口见 [论文对象、核查与汇报](manuscript-objects.md)。
- `preview_slide` 选择一张完整 Figure，Windows PowerPoint 输出 PNG。Word 的现有 PNG 必须唯一引用且比例兼容。插图可与明确授权的图注、正文修订一起应用，沿用原尺寸和裁切。
- `review` 把配置中声明的样品名、数值或条件的命中次数记录在 `revision.json`。存在差异时仍可交付修订稿。科学结论由作者确认，脚本只应用明确写出的替换规则。
- 纯核查文档记录于报告。带修改的文档输出到同一新目录。报告保存源文件指纹、Origin 前后指纹和已修改的文档部件。
- [局部编辑](local-editing.md)的 `atom_rgb`、`group`、`fit_mm` 和 `ungroup` 可放入 `native_edits`。修订报告会记录对象 ID，以及相应的材质基色、成员 ID 或组框变化。

## 开发顺序

1. **精确修改和版面修订**（本阶段已有）靠语义或对象身份定位，修改球面渐变、箭头描边和原生化学式。已有 Origin 面板可按实测绘图区调整，组图可用列跨度与毫米排布。ChemDraw 与 Origin 局部更新共享 Word 插图、图注和 SI 的交付入口。
2. **论文对象索引**。统一 Figure、Table、Equation、Scheme 的稳定身份，支持原生题注和交叉引用。逐步加入 OMML、三线表、单位和图表样式复用。优先保护修订记录、批注和引用管理器字段。
3. **跨宿主更新**。从明确的源数据改动追踪受影响面板，复用 Origin、ChemDraw 与原生对象编辑。维护正文和 SI 中的引用、数据来源及待复核结论。
4. **辅助核查和期刊样式**。分项检查样品命名、配色、数值、单位、实验条件和图号。PDF 复用现有 PyMuPDF 样式提取，后续加入图表定位及最终 PDF 显示比对。
5. **科研展示**。按任务补充母版、有限矢量转换和动画。科研图稿可复用到组会与答辩，继续保留数据、引用和原生编辑关系。

参考图的重点包括多面板跨栏和共享图例、天然产物路线的密集标签、等值面的视角对应，以及显微图裁切后的比例尺管理。
