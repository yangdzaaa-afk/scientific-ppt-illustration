# Benchmarks

The script docs/benchmarks/measure.py measures the current CLI against public PPTX and OPJU inputs. It reports median subprocess time over repeated runs and source token counts against commit 0043056 using o200k_base when tiktoken is available.

The latest local run used the public electrochemical figure and two Origin panels:

- inspect default: median 0.0986 s
- inspect --summary: median 0.1152 s
- two-project Origin inventory summary: median 3.3890 s
- SKILL.md source tokens: 1,725, unchanged
- origin_figures.py source tokens: 12,789 versus 9,666 at the baseline, a 32.31% increase caused by the new workflows

These values describe one Windows workstation and subprocess execution. Token counts are source-text counts, not model billing. A fresh run is recommended after changing dependencies or Office/Origin versions.
