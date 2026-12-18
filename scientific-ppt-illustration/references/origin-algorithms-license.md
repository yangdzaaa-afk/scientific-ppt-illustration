# Attribution for selected Origin algorithms

Adapted from [Origin-Sci-pipeline-Skills](https://github.com/Jakiewbe/Origin-Sci-pipeline-Skills/tree/a4f21d152bad97c70508b79ffb1764a8a09b8385/skills/origin-sci-pipeline/scripts) at commit `a4f21d152bad97c70508b79ffb1764a8a09b8385`. `scripts/origin_layout_page.c` adapts Layout::InsertGraph and linked-object checks from `origin_compat.py`. The area-normalized pseudo-Voigt kernel in `scripts/origin_analysis.py` adapts `fitting.py` with explicit positive widths. The local helper `scripts/origin_algorithms.py` includes selected routines from `tabular_core.py`, `origin_theme.py` and `origin_builder.py`. Changes include strict ambiguity checks, tick option validation and precision preservation. No upstream skill installation, MCP server or external runtime is required.

```text
MIT License

Copyright (c) 2026 Jakiec

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
