# Semantic palette and visual encoding

Use `scripts/semantic_palette.py` when a paper needs a stable mapping from
explicit scientific entities to color, marker and line style.

```powershell
python scripts/semantic_palette.py request.json palette.json
```

Add `--export-dir palette-assets` to also write `palette.json`, `palette.csv`
and `palette.css` for downstream Origin, spreadsheet or vector workflows.

The request records the entity identity and the caller-confirmed role. A role
does not assert a scientific conclusion. Existing colors are retained exactly,
and only missing entities receive a deterministic candidate color.

```json
{
  "background": "#FFFFFF",
  "palette": "categorical",
  "entities": [
    {"id": "Cu", "role": "catalyst", "confidence": "confirmed", "source": "user request"},
    {"id": "Ag", "role": "catalyst"},
    {"id": "experiment", "role": "sample"}
  ],
  "existing": {"Cu": "#00585B"}
}
```

An entity may also declare `meaning`, `scale_type`, `domain`, `unit`, `center`,
`confidence`, `source` and `color_policy`. A continuous variable should carry
its fixed domain and unit. A diverging variable should carry its explicit
center. `proposal` is the default confidence so an AI-suggested mapping remains
visible for user confirmation.

The output contains a color mapping, redundant visual encoding, pairwise
CIEDE2000 and OKLab screening, background contrast, and Machado severity-1
screens for normal, gray, protan, deutan and tritan views. The thresholds are
screening values. They do not certify print output, color management or every
form of color-vision deficiency.

Use `sequential` for an explicitly ordered scalar domain, `diverging` only when
the request declares a meaningful negative/neutral/positive polarity, and
`cyclic` for a periodic variable. Record `vmin`, `vmax`, `unit`, and `center`
in the consuming plot request when a continuous scale is used. The planner
does not infer those values.

For Origin, the resulting `colors` mapping can seed the existing series
registry in `origin_palette.py`. A future document-level manifest can reuse the
same entity IDs for PPT, Word, VESTA, ChemDraw, SI and PDF checks. Never infer a
scientific identity by comparing an existing RGB value alone.

## Existing-entry integration

An Origin request may point to the generated result with
`"semantic_palette":"palette.json"`. The build resolves the path relative to
the request, seeds `series_colors`, and rejects a conflicting explicit color
for the same series. Supported marker and line encodings seed `series_styles`
only where the request has not already supplied a style. The complete mapping
remains in `index.json` for review.
VESTA structure helpers accept the same result through `semantic_palette=` and
override only named element symbols. Element radii, materials and all
unmentioned elements keep the selected VESTA preset.

`paper_series.py register` accepts the optional `semantic_palette` field and
pins its source in `series.json`. A later `step` can replace the mapping and
records the before/after palette in `changes.json`. This currently updates the
versioned mapping metadata only. It does not recolor existing PPT, Word or OLE
objects without an explicit figure edit.

For PowerPoint native shapes, `figure_styles.py` accepts the same palette with
explicit `palette_bindings`. Each binding names an entity, selects objects by
the existing `semantic_id`, `role`, `names` or other supported selector, and
chooses `fill_rgb`, `line_rgb` or `text_rgb`. A binding can target more than one
property. The planner emits ordinary `edit_native.py` operations and checks the
declared match count before writing. The selection remains mandatory because a
palette cannot identify a PPT object by color alone.

```json
{
  "semantic_palette": "palette.json",
  "palette_bindings": [
    {"entity": "Cu", "select": {"semantic_id": "Cu"}, "field": "fill_rgb", "expected": 1}
  ]
}
```

## Scope and limitations

The built-in palettes are small project-owned seed palettes. They are starting
points for deterministic planning. They do not reproduce the full Scientific
Colour Maps, ColorBrewer, Colorcet or Glasbey catalogs. External palette assets
can be added later after version and license review. The current planner does
not automatically parse a manuscript or decide whether an experimental result
is positive, negative, proven or hypothetical.

## Cross-format bindings

The same approved palette can be consumed by the existing drawing paths without guessing an identity from an RGB value.

- `scripts/origin_figures.py build` merges it into `series_colors` and compatible marker or line styles.
- `scripts/figure_styles.py` applies explicit `palette_bindings` to native PPT shape fields.
- `scripts/vesta_plan.py` accepts `--semantic-palette` with repeated `--palette-element Element=Entity` bindings. `vesta_si.py` and `vesta_revise.py` reuse the same mapping for batch and incremental views.
- `scripts/vector_palette.py` recolors explicit SVG IDs or ChemDraw CDXML IDs while preserving all unselected XML and chemistry attributes.
- `scripts/organic_synthesis.py` and the `organic` Origin entry point pass explicit highlight entities into ChemDraw OLE and native route rendering.
- `scripts/paper_series.py` carries the palette and bindings through a revision manifest, applies the native figure update, refreshes selected Word/SI pictures, and records source hashes.
- `scripts/palette_assets.py` exports portable color assets and publication style metadata. PNG and PDF proof sheets are screening previews and do not certify ICC print output.

## Paper-level sample palette

`plan_sample_palette(spec)` plans colors keyed by the full sample identity produced by the shared material parser (`sample_identity(name, strict=True)` resolves `Cu&Ag–TiO₂/Ti` as one sample, not element fragments). Request keys: `samples` (required), optional `controls`, `existing` (previously approved identity → hex colors, preserved and extended), `aliases` (spelling → identity), `background` (default `#FFFFFF`) and `palette: "categorical"`. Requests with `samples` route through `scripts/semantic_palette.py request.json palette.json`.

- Colors depend on sample identity, not list position: re-ordering samples or adding a new sample keeps earlier colors; colors freed by a renamed/removed sample are kept as `retired_colors`/reserved so later samples do not reuse them silently (`reserved` in the underlying `plan_semantic_palette` request).
- Controls use low-chroma colors plus dashed line style, giving main samples a visual hierarchy while remaining distinguishable without hue.
- Each series carries redundant encoding (color + marker + line style), and the result reports a `screen` block with contrast, CVD (deuteranopia/protanopia) and grayscale separation metrics. Thresholds: contrast 3:1, normal-vision color difference 12, CVD difference 8, grayscale difference 8. Values below threshold are warnings only; marker and line-style redundancy remains the fallback when a large sample set cannot meet all thresholds simultaneously.
- `existing` colors are never regenerated; a retired color is re-adopted only when the same identity returns.

A binding is always explicit. The palette planner records scientific role and confidence, but it does not decide whether a result is positive, negative, proven or hypothetical.
For automatic sample binding, a charge magnitude and an atom count remain distinct:
Cu²⁺ (Cu^2+) is not Cu₂⁺ (Cu2^+), and CuCl₂·2H₂O is not CuCl₂. Native numeric
Word/PPT runs with explicit subscript or superscript formatting carry the same
distinction. A flattened single-element label such as Cu2+ is not sufficient
evidence to choose between them: provide an explicit sample alias or map that
object yourself. Oxidation numbers such as (II) or (IV) on a metal do not add
I or V to its constituent elements. This is not a general structure parser.
