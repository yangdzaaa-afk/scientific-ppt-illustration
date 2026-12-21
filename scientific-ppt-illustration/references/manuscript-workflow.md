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

## 按面板身份核对图注和 SI

把[现有 Figure 重排](local-editing.md)操作写入 `native_edits`，指定同一页 `preview_slide`。在每份文档中按需加入下列配置。例子只做核查。

~~~json
{
  "documents": {
    "main.docx": {
      "source": "main.docx",
      "panel_review": {"bookmark":"rde_figure","mentions":{
        "cold":"({mark}) O2 scans at 5 °C",
        "hot":"({mark}) O2 scans at 25 °C"
      }}
    },
    "SI.docx": {
      "source": "SI.docx",
      "panel_review": {"mentions":{"cold":"runs 0026–0029 at 5 °C (Figure 1{mark})"}}
    }
  }
}
~~~

`mentions` 用主对象名绑定作者给定的短语。脚本按对象 ID 回读最终标签，把一个 `{mark}` 替换为实测字母。带书签时只核对对应 Figure 题注，省略时检查可检索的 Word 文字。每个短语预期命中一次。面板标号重复、书签缺失、漏写或重复提及等情况记入 `panel_checks` 和 `review`，不阻止输出。只检查声明的映射，建议短语包含温度、样品或运行编号，避免其他段落偶然命中。

文档可另给 `manuscript_edits`，使用[论文对象编辑](manuscript-objects.md)相同的 JSON。先完成明确指定的图像和文字替换，再处理原生公式、题注、引用和表格，最后对修订稿做核查。只读核查不会产生额外的 Word 副本。对照来源时用 `manuscript_review.py` 复核量值，确认科学结论仍成立后再修改相关表述。

## 长期规划与续做顺序

各阶段可复用同一批科研材料交叉验证。优先处理反复修改已有图稿时遇到的问题。以下按能力范围记录进展。

| 阶段 | 已有入口和范围 | 仍需推进 |
| --- | --- | --- |
| 1 图稿质量与版面 | `figure_panels` 与 `figure_reflow` 已支持原页分栏、跨栏、重排、标签统一和已有插图随动 | P0 复核最终印刷字号、固定图例遮挡和嵌套面板，扩展共享图例、局部放大和显微标尺 |
| 2 PPT 与 Word 原生局部修改 | `edit_native` 已有单原子改色、描边、编组和有限解组。Word 有原生科学上下标、题注和引用、三线表、分式、积分、矩阵、多行公式、张量指标与反应式 | P0 按科学角色跨页统一样式，补图层重命名与次序、表格合并和长公式排版。P1 路径与连接线修改、限定矢量转换、旧图重建、期刊模板、批注及修订处理 |
| 3 数据与图稿联动 | `figure_revision` 已能用 Origin 构建或供图替换、ChemDraw 更新、原生重排、Word 换图和 SI 面板核对。支持输入指纹 | 持续绑定稳定面板身份、运行编号和数据来源，追踪多次改稿中的名称变动，以及一张图在多份文档中的复用 |
| 4 论文辅助核查 | `manuscript_review` 可核对工作簿、正文、SI 量值和部分单位、显式填充色。PDF 可定位图表候选、提取区域并比较显示 | 扩展样品别名、条件冲突、FE 和产率公式与数据对应、参考文献域一致性及最终 PDF 字体和图片质量提示 |
| 5 科研汇报与交付 | `academic_talk` 和 `powerpoint_motion` 可复用指定母版、图件与运动路径 | P2 将有来源的图件和论点编排为文献汇报、组会、开题和答辩，关联审稿意见与修订位置 |

**下一项 P0** 先对同一论文多页图稿按科学角色盘点字体、字号、线宽和配色，列出例外，再按指定范围修改。保留上下标、主题色、渐变、未选对象与嵌入数据，比较修改前后的 PowerPoint 导出效果。后续视觉样例覆盖复杂 Scheme、TOC、实验装置、计算化学与显微组图。外部参考图只作为质量目标。
