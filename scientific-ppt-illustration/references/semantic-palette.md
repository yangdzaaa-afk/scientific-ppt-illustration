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

## Scope and limitations

The built-in palettes are small project-owned seed palettes. They are starting
points for deterministic planning. They do not reproduce the full Scientific
Colour Maps, ColorBrewer, Colorcet or Glasbey catalogs. External palette assets
can be added later after version and license review. The current planner does
not automatically parse a manuscript or decide whether an experimental result
is positive, negative, proven or hypothetical.
