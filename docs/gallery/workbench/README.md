# 可编辑作品台 · Editable workbench

[中文首页](../../../README.md) · [English home](../../../README.en.md) · [完整图库](../README.md) · [Full gallery](../index.en.md)

在 PowerPoint 的选择窗格中展开图形，或在原生图表上选择「编辑数据」。浏览器里的图只是预览，不是可编辑性的证据。每个目录保留了可下载的原生文件和输入；比较不同版本前，先另存副本。

Open the Selection Pane for a drawing, or **Edit Data** for a chart. The previews show actual exports; the editable PPTX files and source inputs are the evidence. Save a new copy before experimenting.

| 输入 / Input | 可以试的编辑 / Try this |
|---|---|
| [金红石 · Rutile](rutile/README.md) | 只标记一个球面，保留遮挡 / Mark just one sphere without changing the rest of the projection |
| [海缆 · Submarine cable](cable/README.md) | 改一个渐变色标，不重画纤维 / Change one gradient stop without rebuilding the fibers |
| [穿带 · Interlocking ribbon](ribbon/README.md) | 跨两个遮挡层换材质，保护同色定位片 / Recolor one material across depth groups and protect an unrelated chip |
| [合成测量 · Signed measurements](grouped-data/README.md) | 核对正负柱、样本数及误差棒 / Check signed means, sample sizes and error bars against the CSV |

<a id="replay"></a>

## 复演 / Replay

先按照[安装与运行环境](../../../scientific-ppt-illustration/references/runtime.md)准备 Python；如已安装 Skill，可直接把案例中标出的文件附上并使用给出的请求。命令行示例从各案例目录运行。先将 `CLI` 指向实际的 `scientific-ppt-illustration/scripts/scientific_ppt.py`，并使用未占用的输出路径。

Set `CLI` to the script in your installed checkout, then run a case from its own directory, using a new output path. The quoted natural-language requests are the exact tested Chinese prompts; the adjacent English text explains the requested change.

```bash
# In any of the four case directories:
CLI="../../../../scientific-ppt-illustration/scripts/scientific_ppt.py"
```

这些案例在 Linux 上生成或以 LibreOffice PDF 核图；没有以此代替 Windows PowerPoint、Origin 或 ChemDraw 实机操作。附带案例的许可和原作署名见[图稿来源](SOURCES.md)。
These are Linux-generated or LibreOffice-rendered examples, not Windows desktop acceptance tests. See [source credits and reuse terms](SOURCES.md).
