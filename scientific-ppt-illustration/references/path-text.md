# Native labels along explicit paths

`scripts/path_text.py` places one editable PowerPoint text box per character along a user-supplied polyline. It is useful for bounded flow labels, reaction-route annotations and curved apparatus callouts where each character must remain independently movable.

```json
{
  "page": [1200, 675],
  "labels": [
    {"id": "flow", "text": "CO₂ flow",
     "points": [[120, 360], [300, 260], [520, 300]],
     "size": 16, "spacing": 3, "color": "354F66"}
  ]
}
```

Run `python scripts/path_text.py request.json path-labels.pptx`.

The path and label text are explicit inputs. Characters are centered on the polyline, rotated to the local tangent and kept upright when the tangent reverses. The output uses native text boxes, so a user can edit or move each character. The module does not infer a route, solve collisions, curve glyph outlines, or provide a single PowerPoint text-on-path object. Braced chemical notation should be supplied as plain label text or handled with the existing formula helpers when native subscript semantics are required.
