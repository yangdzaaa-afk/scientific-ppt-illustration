# Bounded two-dimensional path geometry

`scripts/path_geometry.py` is a standalone, standard-library module for existing absolute `M/L/C/Q/Z` tuples. It does not change SVG parsing, scene preparation, or DrawingML emission. A caller should first apply all transforms that define the final page coordinate system, then compute bounds or flatten at a positive tolerance in logical page pixels. Transforming sampled output later also transforms its geometric error.

```python
from path_geometry import flatten_path, path_bounds
from svg_paths import parse_svg_path

commands = parse_svg_path('M0 0 C20 90 80 -30 100 40 Z')
bounds = path_bounds(commands)                       # double-precision extrema estimate, no stroke
result = flatten_path(commands, tolerance=0.25)      # final page logical px
editable_lines = result.to_commands()                # absolute M/L/Z
```

`path_bounds` returns `(min_x, min_y, max_x, max_y)`, or `None` for an empty input. It includes move-only anchors, segment endpoints, line closure, and interior derivative-root candidates for both Bezier degrees. It solves and evaluates analytic extrema in IEEE double precision, including both parameter directions to reduce endpoint-root loss. The result is a numerical bounds estimate, not an outward-rounded interval enclosure; it must not be used as proof of strict containment or separation. It does not include strokes, effects, or DrawingML quantization. Scene layout continues to use its existing declared bounds; this standalone API does not change those semantics.

`flatten_path` returns immutable subpaths with `points`, `edges`, and an explicit `closed` flag. A following command after `Z` begins from the subpath start, preserving absolute SVG close semantics. Each edge records its original command index, parameter interval `[t0,t1]`, and conservative geometric error bound. The reported bound is in the input coordinate units, so callers use logical pixels by transforming before evaluation. It bounds curve and chord under the same parameter value; that paired bound also bounds the two traced sets' Hausdorff distance. It is geometric, not PPT integer-coordinate or EMU quantization error. SVG arc commands already converted to cubics carry their parser's independent cubic-approximation error; these APIs do not combine error budgets.

Flatness elevates the endpoint chord to the Bezier degree and bounds the Bernstein difference curve by the maximum norm of its control differences. Convex-hull containment proves this same-parameter error bound. It detects curve reversals and loops even when endpoints coincide or a midpoint happens to lie on the endpoint chord. De Casteljau subdivision splits accepted intervals at half-parameter. A floating-point allowance scales with coordinate ULP and subdivision depth; if the requested tolerance cannot be distinguished from numeric resolution, the function raises `PathPrecisionError`.

Input commands, values and options are checked strictly. Nonfinite values, booleans, relative or lowercase commands, malformed arity, commands before the first move, and non-real coordinates are rejected. Default caps are 20,000 commands, 200,000 output vertices, 200,000 binary subdivisions and depth 32 (hard maximum 52). The budgets span every subpath. If any cap is reached before the bound meets tolerance, `PathBudgetError` is raised and no partial result is returned. `PathGeometryError`, `PathBudgetError`, and `PathPrecisionError` are public error classes.

`examples/build_curve_geometry_benchmark.py --out-dir <new-directory>` builds a native-only editable PowerPoint comparison: native cubic reference curves beside a fixed-parameter baseline and two adaptively flattened outputs. Its manifest reports line vertices, path object count, reported edge error bounds, native cubic count and audit status. The example proves generation and structure only; actual Microsoft PowerPoint rendering and visual review remain separate checks.

Scope excludes stroke expansion, SVG clip paths, Boolean geometry, self-intersection resolution and topology repair.
