# Benchmarks

The script docs/benchmarks/measure.py measures the current CLI against public PPTX and OPJU inputs. It reports median subprocess time over repeated runs and source token counts against commit 0043056 using o200k_base when tiktoken is available.

The latest local run used the public electrochemical figure and two Origin panels:

- inspect default: median 0.0986 s
- inspect --summary: median 0.1152 s
- two-project Origin inventory summary: median 3.3890 s
- SKILL.md source tokens: 1,725, unchanged
- origin_figures.py source tokens: 12,789 versus 9,666 at the baseline, a 32.31% increase caused by the new workflows

These values describe one Windows workstation and subprocess execution. Token counts are source-text counts, not model billing. A fresh run is recommended after changing dependencies or Office/Origin versions.

## Workflow baseline · 工作流基准

[`workflow_measure.py`](workflow_measure.py) records cold subprocess and warm
in-process timings for capability lookup, Graphical Abstract assembly, native
dimension annotations, path text and VESTA SI planning. The VESTA case only
indexes a ZIP and creates a pagination plan. It does not launch VESTA.

The latest run stored in [`workflow_latest.json`](workflow_latest.json) used Python
3.13.17 on the same Windows workstation at commit `202d77c`:

| Workflow | Cold median | Warm median |
| --- | ---: | ---: |
| Semantic palette planning | 0.0549 s | 0.0008 s |
| Capability lookup | 0.0944 s | 0.0417 s |
| Evidence-aware layout | — | 0.0000 s |
| Graphical Abstract assembly | 0.2600 s | 0.0531 s |
| Dimension annotation | 0.2501 s | 0.0106 s |
| Path text | 0.2496 s | 0.0124 s |
| VESTA ZIP planning | 0.0574 s | 0.0018 s |

The report now includes semantic palette planning, evidence-aware layout and source-token estimates. These are bounded file and planning probes. They do not represent Office,
Origin or VESTA desktop startup, visual rendering, model-token billing or every
possible document size. Warm calls still create a new output file, so they do
not claim a persistent host-session speedup.

`workflow_measure.py` 记录能力检索、图文摘要、原生尺寸标注、路径文字和
VESTA SI 分页规划的冷启动子进程与热调用耗时。VESTA 项目只做 ZIP 文件发现和
分页计划，不启动 VESTA 桌面软件。结果受限于本机和探针规模，不能外推为 Office、
Origin 或 VESTA 实机渲染时间，也不能作为模型 Token 账单。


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

## Architecture-level agent path · 架构级 Agent 路径

[`architecture_measure.py`](architecture_measure.py) measures the unified task
entry, the explicit semantic index and a 24-object native batch edit. The local
run is stored in [`architecture_latest.json`](architecture_latest.json) and
used Python 3.13.17 on the same Windows workstation.

| Operation | Median |
| --- | ---: |
| Unified entry cold subprocess | 0.140773 s |
| Unified entry warm call | 0.090988 s |
| Semantic index build | 0.001379 s |
| Persisted semantic lookup | 0.000002 s |
| One 24-object batch edit | 0.033657 s |
| 24 sequential single-object edits | 0.662729 s |

The disposable 24-object edit cycle was 19.69 times shorter when sent as one
atomic batch call. This is a file-editing comparison on a small native deck. It
does not include model reasoning, Office startup, desktop rendering, visual
inspection or a full manuscript workflow. No model-token invoice was available,
so this benchmark reports no token reduction claim.

## Independent agent validation · 独立 Agent 验证

[`agent_validation_latest.json`](agent_validation_latest.json) records a fresh,
read-only Codex thread that explicitly loaded the Skill and ran five natural
language requests against the current workspace. The unified entry completed all
five in **808 ms** total and selected these existing workflows:

- C117 with `edit_native.py` for local object color edits
- C116 with `figure_reflow.py` for panel order and spacing
- C115 with `vesta_plan.py` for grouped SI structures
- C057 with `path_text.py` for editable path labels
- C118 with `paper_series.py` for manuscript and SI linkage

The session did not modify files, start Office or VESTA, render a figure, or
invoke a model-token billing API. Its result validates discovery and reuse, not
visual quality or end-to-end drawing time.
