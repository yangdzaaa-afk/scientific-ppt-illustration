# Benchmarks

The script docs/benchmarks/measure.py measures the current CLI against public PPTX and OPJU inputs. It reports median subprocess time over repeated runs and source token counts against commit 0043056 using o200k_base when tiktoken is available.

The latest local run used the public electrochemical figure and two Origin panels:

- inspect default: median 0.0986 s
- inspect --summary: median 0.1152 s
- two-project Origin inventory summary: median 3.3890 s
- SKILL.md source tokens: 1,725, unchanged
- origin_figures.py source tokens: 12,789 versus 9,666 at the baseline, a 32.31% increase caused by the new workflows

These values describe one Windows workstation and subprocess execution. Token counts are source-text counts, not model billing. A fresh run is recommended after changing dependencies or Office/Origin versions.


## Windows PowerPoint quick preview · Windows 快速预览

On the public materials deck, the selected-slide PNG was available in **0.85 s**
with quick preview and **16.87 s** with the synchronous command. The PNG bytes
matched. Cleanup completed at approximately 17 s. A two-deck quick batch made
both exports available in **1.03 s** on the same workstation. The timings
describe this test case, with output readiness and host exit measured separately.

公开材料示例单页实测图片就绪时间为快速预览 0.85 秒、同步命令 16.87 秒。
两者的 PNG 字节一致，后台清理约 17 秒完成。同一工作站两份稿件的快速批量预览在
1.03 秒就绪。数据适用于该样例，区分成果就绪与宿主退出。

[Quick preview implementation and test revision](https://github.com/yangdzaaa-afk/scientific-ppt-illustration/commit/05f633b) · [Validation records · 验证记录](../../scientific-ppt-illustration/assets/validation/)

## Publication example · 论文示例

The new [VESTA and Word example](../gallery/publication-study/README.md) contains
three actually exported views, an editable PPTX and a DOCX with native Word
fraction and integral. The formula preview was exported by desktop Word.

[VESTA 与 Word 示例](../gallery/publication-study/README.md)包含三个实际导出的视图、可编辑 PPTX 和带原生分式及积分的 DOCX。公式预览由桌面 Word 导出。
