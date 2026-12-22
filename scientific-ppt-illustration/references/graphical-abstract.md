# Graphical Abstract

`scripts/graphical_abstract.py` assembles one new, single-slide graphical abstract from user-supplied image panels and selected slides from existing native PPTX files.

## Input

The request is a JSON file next to the supplied panel files. `page_mm` is `[width, height]` in millimetres. Every panel requires a unique `id`, a relative `source`, and a `[x, y, width, height]` `box_mm` inside the page. Image panels use `kind: "image"`. Native panels use `kind: "native"` and a one-based `slide` number.

```json
{
  "page_mm": [180, 100],
  "title": "CO₂ reduction",
  "subtitle": "Supplied panels only",
  "panels": [
    {"id": "data", "source": "curve.png", "kind": "image",
     "box_mm": [8, 28, 78, 55], "caption": "NO_{3}*"},
    {"id": "model", "source": "model.pptx", "kind": "native",
     "slide": 1, "box_mm": [94, 28, 78, 55], "caption": "Cu_{1} site"}
  ],
  "arrows": [{"from": "data", "to": "model", "label": "H^{+}"}]
}
```

Run:

```powershell
python scripts/graphical_abstract.py request.json graphical-abstract.pptx
```

Titles, captions and arrow labels are native text. Chemical-style braces and Unicode scientific text are converted through the existing scientific text helper. Arrows are native connectors with a DrawingML triangle tail. Native source panels preserve their copied shape tree and remain editable within the supported import boundary. Image panels remain image objects.

## Scope and limits

The script only uses supplied files and labels. It does not invent scientific content, infer a mechanism, train a model, or change source panel files. It creates a new presentation and does not modify a donor deck. Panel sources must remain under the request directory. `box_mm` values use page coordinates, while internal source bounds are derived from the source dimensions so mixed image and native panels can be assembled safely.

The current layout is explicit. It does not automatically infer a publication grid, resolve caption collisions, or export a journal-specific PDF. Use `figure_panels.py`, `origin_figures.py print`, or the relevant quality gate after the abstract is approved.

The JSON result includes measured `timing_ms` values for validation, panel assembly, decoration, saving and the total build. These are local wall-clock measurements for the supplied request and are useful for regression comparisons. They are not fixed performance guarantees and do not include a later Office rendering or PDF export.

Validation currently covers mixed image/native assembly, native text labels and arrows, output shape identities, and path containment. PowerPoint desktop rendering has not been separately qualified for every Office build.
