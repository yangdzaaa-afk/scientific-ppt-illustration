# 字体度量、标签布局和引线

该扩展以 `scripts/font_metrics.py`、`scripts/label_layout.py` 与 `scripts/route_paths.py` 提供可组合的二维标注接口。坐标使用最终 Canvas 页面逻辑像素，字体大小使用 PowerPoint point；几何必须在调用前转换到该坐标系，度量与障碍不得混用单位。

```python
from pathlib import Path
import sys

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

from font_metrics import measure_text, resolve_font
from label_layout import ForbiddenZone, LabelSpec, layout_labels
from planar_geometry import PolygonRegion
from route_paths import NamedObstacle, RoutePort, RouteRequest, route_requests

font = resolve_font("Arial", fallback_families=("Helvetica Neue",))
metrics = measure_text("Pore radius 2.0 nm", font, size=11, padding=(3, 2, 3, 2))
shell = PolygonRegion(shell_ring, holes=(pore_ring,))
label = LabelSpec("pore-note", "sample:pore", metrics, (420, 260),
                  preferred=("NE", "NW", "E", "W"), leader_anchor=(420, 260))
layout = layout_labels((label,), obstacles=(("sample:shell", shell),), canvas=(900, 600))
```

`FontFace` records an exact font path, family/style, TTC face index and requested/fallback family. `TextMetrics` keeps original font point size, Canvas px metrics, a shaped whole-run advance when RAQM is selected, isolated `glyph_advances`, ink rectangles, typographic ascent/descent, explicit padding, a separate configurable layout margin, the measurement method, font-file SHA-256 values and a 1/4, 1/8 or 1/16 logical-pixel raster-oversampling resolution. Pillow measures horizontal BASIC runs. A run containing supported Arabic, Indic, Thai, or combining-mark scripts requires Pillow RAQM support and explicit direction plus BCP-47 language; a single such run cannot span fallback font files. `glyph_advances` are isolated per-character BASIC measurements and must not be summed to infer context-shaped RTL/Indic/combining-script width. Use the whole shaped run advance for that text. Newline is the only line-break rule. Text wrapping, vertical scripts, emoji sequences and cross-run kerning are not inferred. Superscript/subscript-like scale and baseline shift are separate runs, so callers should use formula-specific primitives for exact chemical notation.

The advances and ink bounds come from identified local FreeType font files; they are **not PowerPoint glyph bounds** and the layout margin is a policy allowance rather than a confidence interval. PowerPoint substitution, mixed-font fallback, baseline, line spacing, bidi shaping, paragraph margins, wrapping and textbox auto-fit still need calibration with `font-calibration-probe.pptx` and `font-calibration-metrics.json` in the generated benchmark folder. Calibration sample shape names are stable (`PPT sample Arial 8` through `24`, `PPT sample mixed 1`–`3`, `PPT sample multiline 1`–`3`, `PPT sample RTL Arabic`).

`layout_labels` uses Shapely polygon predicates against obstacle outlines, interiors, and genuine holes. Label frames are conservative rectangles from the text bounds. It ranks deterministic compass candidates, accounts for page edge, forbidden zones, other frames, leader lengths and leader crossings, preserves explicitly pinned frames, returns scores and violations, and reports every unplaced label and exhausted candidate budget. Each optional geometric operation imports Shapely lazily; without the geometry extra, module import succeeds and geometry calls refuse clearly.

`route_connector` and `route_requests` construct bounded visibility graphs from exterior rings and hole rings. The caller supplies free-space source/target ports (and any additional alternatives), obstacle IDs, desired net clearance, a maximum buffer-round approximation error, and limits for nodes, visibility edges and A* search states. Straight polyline segments are returned without smoothing; a target arrow adds one explicit terminal segment, exempt only from its named target. Search rejects crossings with previous routes and returns a failure reason when no feasible port pair exists or budgets run out. `RouteResult` exposes polyline length, bend-aware search cost, bends, net obstacle clearance, tested nodes and edges, port indices, round-buffer error and terminal exemption. Layout is a snapshot: moving shapes in PowerPoint does not recompute labels or routes.

The buffer error controls clearance approximation only; text, source geometry, page-coordinate transforms, PowerPoint's EMU/object quantization, and rendered glyph edges have separate errors. Polygonal input must already be valid. This API does not automatically repair invalid regions, build automatic shared-trunk trees, route splines, or assert chemical/material meaning.

## Benchmark and PowerPoint calibration

Run `examples/build_labels_routing_benchmark.py --out-dir <new-directory>` with the geometry interpreter. It creates six schematic layouts: a hollow device, crowded material islands, and a concept network, each with two parameter variants, plus a four-slide font calibration deck. The JSON report records source IDs, score totals, unplaced labels, route failures, route costs/clearances, source path/point/hole/area counts before and after annotation, annotation object deltas, and independent Shapely intersection/clearance probes. A strict structure audit rejects images, XML errors and warnings.

The example material is geometric only. It contains no atomic lattice, experimental results, or asserted chemical mechanism. Structure generation and audits do not establish PowerPoint visual fidelity; a serial native PowerPoint render, inspection, selected object moves and the font calibration comparison remain integration checks.

Verification commands:

```sh
"$GEOMETRY_PYTHON" -B -m unittest discover -s tests -p 'test_labels_routing.py' -v
"$OFFICE_PYTHON" -B -m unittest discover -s tests -p 'test_labels_routing.py' -v
"$GEOMETRY_PYTHON" examples/build_labels_routing_benchmark.py --out-dir <new-directory>
```

Pillow's `getlength()` and `getbbox()` return pixel measurements; RAQM options for direction and BCP-47 language are documented in the [Pillow ImageFont reference](https://pillow.readthedocs.io/en/stable/reference/ImageFont.html). These are local FreeType measurements and still need native PowerPoint comparison.
