# Opt-in Scene IR labels and routes

`scripts/scene_label.py` adapts the existing font, polygon-aware label-layout, and visibility-graph route helpers to Scene IR. It is intentionally **opt-in**: call `register_label_scene` on a Python `GeneratorRegistry` before constructing `SceneCompiler`. The adapter is not in `default_registry()` and JSON cannot register modules, select arbitrary Python resources, or provide font paths.

```python
from font_metrics import resolve_font
from scene_compiler import PreparedGeometry, SceneCompiler, default_registry
from scene_label import register_label_scene

registry = default_registry()
register_label_scene(registry, PreparedGeometry, font_faces={
    "sans": resolve_font("Arial"),
    "han": resolve_font("Hiragino Sans GB"),
})
compiler = SceneCompiler(registry=registry)
compiled = compiler.compile(scene)
```

The unified entry and default extended CLI registry provide a portable Latin `sans` alias and, **when installed**, a portable simplified-Chinese `han` alias. Use `"font":{"family":"sans","fallbacks":["han"]}` for mixed labels such as `催化剂 β / Cu²⁺ 与 TiO₂`. Registration alone does not enable substitution: a label with no declared fallback refuses missing Han glyphs. For an exclusively Han label, `"font":{"family":"han"}` is also supported. Do not list a fallback from the same font file twice. Unicode scientific superscripts/subscripts and explicit braced indices are measured using the same base glyphs and baseline shifts that are emitted as editable native runs; plain digits remain plain.

Discover the actual font availability with `python scripts/scene_compiler.py --list-kinds`. Generic Han tries Noto Sans CJK SC, Noto Sans SC, Microsoft YaHei, Hiragino Sans GB and PingFang SC in that order. `metadata.registry_han_family` or `metadata.registry_sans_family` pins the corresponding exact installed family; absence is an error, not permission to choose a different face. The registry receipt lists the real family, style, TTC index and whether the registered choice was an alternative; a text leaf's separate font_evidence identifies the actual glyph faces/file hashes used. Fonts are not embedded, and destination Office layout still needs native-host review.

The aliases passed by Python are the only font choices JSON can make. Registration reparses the font at the declared path/TTC index and rejects a `FontFace` whose claimed family or style differs from that file. It records the file-content SHA-256, which preparation and emission verify again. JSON `font.family` names an alias; `font.fallbacks` is an ordered list of registered aliases. Each editable text leaf records the alias, path, TTC index, actual family/style, requested alias and registered face identity, fallback flag, and SHA-256 for every font file its measured runs use. Font bounds use local FreeType/RAQM measurements and an explicit layout margin. They are not PowerPoint glyph measurements or calibrated confidence bounds.

## Geometry

The required geometry object has `canvas`, `obstacles` and `labels`; `forbidden` and `routes` are optional arrays, `leader_width` is optional, and `budgets` may lower hard ceilings. Every local position and distance is in logical pixels in this adapter's pre-transform local coordinates. Label `size` is in PowerPoint points. Obstacles are valid polygon geometry with source identity, not bounding boxes. A simple obstacle uses `outer` with optional `holes`; a multipart obstacle uses `parts`, each with its own `outer` and optional `holes`.

```json
{
  "canvas": [440, 280],
  "obstacles": [{
    "id": "porous-plate",
    "source_id": "device:plate",
    "outer": [[20, 20], [420, 20], [420, 260], [20, 260]],
    "holes": [[[160, 85], [280, 85], [280, 205], [160, 205]]]
  }, {
    "id": "feed-port",
    "source_id": "device:feed",
    "outer": [[170, 80], [180, 80], [180, 120], [170, 120]]
  }],
  "forbidden": [{
    "id": "legend",
    "source_id": "device:legend",
    "outer": [[335, 30], [415, 30], [415, 65], [335, 65]]
  }],
  "labels": [{
    "id": "pore-callout",
    "source_id": "device:pore",
    "text": "Pore / 孔径",
    "anchor": [220, 145],
    "preferred": ["N", "S", "E", "W"],
    "font": {"family": "sans", "fallbacks": ["han"]},
    "size": 10,
    "leader_anchor": [166, 145],
    "min_gap": 3,
    "max_candidates": 32
  }],
  "routes": [{
    "id": "feed-link",
    "source_id": "device:feed",
    "target_id": "device:plate",
    "source_ports": [{"point": [185, 100]}],
    "target_ports": [{
      "point": [270, 100],
      "arrow_tip": [280, 100],
      "obstacle_id": "porous-plate"
    }],
    "clearance": 2.5,
    "tolerance": 0.1,
    "width": 1.2,
    "max_nodes": 260,
    "max_visibility_edges": 30000,
    "max_search_states": 30000
  }]
}
```

Rings are finite, open vertex arrays with at least three unique points; do not repeat the first vertex at the end. PolygonRegion validates shell/hole topology without repair. `parts` forms one multipart PolygonRegion while retaining each ring and source ID. Local IDs are unique across obstacles, forbidden zones, labels and routes. Route source/target IDs must resolve to a declared obstacle/forbidden-zone or label source ID. Arrow tips must name an obstacle and lie on or inside it; source-side arrow segments and invalid exemptions fail preparation.

The geometry schema rejects unknown fields at every level. All numeric values use `PreparationContext.numeric`, including its bounded arithmetic-expression grammar; booleans, nonfinite values, unsupported calls, malformed rings/ports, duplicate IDs, bad font aliases, stale font hashes and unresolved references refuse. The adapter validates input counts and JSON limits before polygon construction and font measurement.

## Coordinate transforms and native output

Layout and routing solve in the local coordinates in the JSON. The adapter maps every text-frame corner, leader vertex and route vertex through `context.point()` once. Canvas distances, leader/route widths, clearance and round-buffer tolerance, and font sizes use the same positive uniform `context.scale`. Scale never changes clearances anisotropically. The adapter reads but does not mutate `context.style`.

The output is a real native group containing text boxes with separately formatted font runs and native straight leader/route paths. Each local identity is namespaced under the containing Scene IR object ID in shape names and semantic metadata. Text leaves have zero margins, no wrapping and no auto-fit; the adapter separately positions each inner text frame inside its larger conservative layout frame using the measured padding and ink origin. The adapter declares the group plus all descendants in `PreparedGeometry.shape_count`; every route/leader `M` and `L` is included in `path_commands`. It verifies the emitted group descendants and native path commands against those declarations before returning the group. Bounds cover the full conservative label frames and expand each path for stroke and arrowhead extents.

Preparation calculates labels, routes, fonts, bounds and costs before the compiler emits an object. Any required unplaced label, pinned-position violation, leader crossing, failed/over-budget route, invalid region, or declared/emitted native cost mismatch refuses. Search uses the requested local canvas and real polygon contours/holes. Moving or editing shapes in PowerPoint does not trigger a new layout or route.

`PreparedLabelScene` is frozen and carries the local-to-source identity map, layout scores/violations, route lengths/costs/bends/clearances/ports and tested node/edge counts, font evidence, budgets, input rings/holes, a measured maximum route-point quantization displacement, and exact native shape/path-command costs. Search-state consumption is not exposed by the existing route kernel; the adapter reserves a disjoint bounded A* state allowance per route and records the reserved total rather than claiming a measured expansion count. Before emission it mirrors the Canvas path local-grid/EMU mapping and rejects collapsed route segments. Route clearance expands the requested centerline clearance by half the native line width before visibility-graph planning.

Default ceilings are 128 obstacles, 128 forbidden zones, 128 labels, 128 routes, 16 source/target ports per route end, 32 polygon parts and 128 holes cumulatively per obstacle/zone across all its parts, 5,000 vertices per obstacle/zone, 20,000 input ring vertices total, 10,000 text characters total, 50,000 candidates, 2,000 route graph nodes total, 1,000,000 visibility edges and reserved search states, 20,000 path commands, and 2,000 output shapes. The compiler's `max_shapes` and `max_path_commands` further constrain the adapter's output. Budgets are not process-isolation limits.

## Benchmark and limits

Run the six-variant native-only benchmark in a fresh output directory:

```sh
"$GEOMETRY_PYTHON" -B examples/build_label_scene_benchmark.py --out-dir <new-directory>
```

The generator explicitly uses `default_registry()`, registers `label_scene` with `PreparedGeometry` and resolved font aliases, and compiles six complete Scene IR variants. The manifest maps scenes, objects, local/source leaf identities, font evidence, declared costs, page bounds, output hashes and strict native-only audit results. An independent Shapely probe rebuilds source rings and maps the saved DrawingML route coordinates through their serialized EMU viewports before checking obstacle stroke clearance and crossings. Cases cover a true-hole device callout, concave plus multipart material islands, and a conceptual network with explicit non-crossing route ports. Nested uniform scale and translation are included.

The adapter does not provide PowerPoint font calibration, pixel-accurate glyph extents, automatic port inference, dynamic re-layout after editing, chemical/material inference, general Scene IR diff/update, SVG clipping or polygon repair. PPTX/XML audit qualifies native structure and accounting only; PowerPoint rendering, movement, and save/reopen require the main serial integration pass.
