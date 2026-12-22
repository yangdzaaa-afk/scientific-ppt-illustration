# VESTA 构型与 Word 原生公式 · VESTA plates and native Word equations

三个示意 CO 位置与手写晶格坐标用于演示，多面板图由 VESTA 实际导出，再生成 PPTX 和 SI。Word 中的独立分式与积分由项目生成 OMML。坐标为教学示意，未进行结构优化或能量计算。

Three illustrative CO placements on a hand-specified Cu lattice demonstrate the workflow. VESTA generates the views, and the toolkit builds the PPTX and SI. The Word fraction and integral are native OMML. Coordinates are illustrative; the example has no relaxation or energy calculation.

| 产物 · Artifact | 编辑方式 · How to edit |
| --- | --- |
| [PNG](plate.png) · [PDF](plate.pdf) · [PowerPoint](SI_Figures.pptx) | VESTA 位图与 PPT 原生标签 · VESTA images and native PPT labels |
| [VESTA 工程 · Project](view-a.vesta) | 在 VESTA 中修改模型视图 · Edit the model view in VESTA |
| [Word SI](SI-with-equations.docx) · [Word 实机预览 · Word preview](equations.png) | 图注和 OMML 公式可编辑 · Editable captions and OMML equations |

运行前安装本机 VESTA 及 [SI 输出所需依赖](../../../scientific-ppt-illustration/references/vesta-si.md)。从仓库根目录运行以下命令。命令生成所有 VESTA 工程、整页 PNG/PDF 和 Office 文件。公式预览由桌面 Word 导出 PDF 后截取。

Install VESTA and the [SI export dependencies](../../../scientific-ppt-illustration/references/vesta-si.md), then run from the repository root. The command generates VESTA projects, plate PNG/PDF and Office files. The equation preview was cropped from a desktop Word PDF export.

```powershell
python docs/gallery/publication-study/rebuild.py "D:/Software/VESTA-3.90.9a/VESTA.exe" work/public-si
```
