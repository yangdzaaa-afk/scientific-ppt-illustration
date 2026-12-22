# Engineering dimensions for scientific schematics

`scripts/dimension_annotations.py` adds explicit, native PowerPoint dimensions to a new schematic page. It draws extension lines, a dimension line, two editable triangle heads, and an editable label for each declared horizontal or vertical measurement.

```json
{
  "page": [1200, 675],
  "dimensions": [
    {"id": "channel_width", "axis": "x", "start": [180, 260], "end": [520, 260],
     "offset": 34, "label": "2.0 mm", "color": "354F66"},
    {"id": "cell_height", "axis": "y", "start": [650, 150], "end": [650, 450],
     "offset": 42, "label": "5 mm"}
  ]
}
```

Run `python scripts/dimension_annotations.py request.json dimensions.pptx`.

The endpoints and labels are supplied by the user. The module does not measure a raster image, infer a scale, or alter the apparatus geometry. Coordinates are logical pixels and endpoints must be inside the declared page. Labels may use the existing scientific text markers such as `Cu_{1}` and remain native text. The result is a new presentation, so source artwork is untouched.

Horizontal and vertical dimensions are supported. Oblique dimensions, automatic collision resolution, tolerance stacks and CAD-style associative constraints are outside this bounded entry. PowerPoint rendering has been structurally tested through the native audit. Desktop Office display has not been separately qualified for every build.
