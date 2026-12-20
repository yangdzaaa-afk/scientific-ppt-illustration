# Three-dimensional structure presets

`assets/vesta-elements.json` contains the complete 96-element VESTA-compatible
palette, plus VESTA's deuterium (`D`) and unknown-element (`XX`) records. The
table stores the source RGB values as sRGB hex colors and preserves the three
radius columns without assigning new physical meaning to them.

The package does not redistribute the VESTA executable or its distributed
`elements.ini`. The JSON is a derived style table. The local source can be
loaded for an installation-specific check:

```python
from vesta_palette import load_vesta_palette, atom_displays, periodic_colors

palette = load_vesta_palette(r"C:\path\to\VESTA\elements.ini")
displays = atom_displays(structure, path=r"C:\path\to\VESTA\elements.ini")
colors = periodic_colors(("Si", "O"), path=r"C:\path\to\VESTA\elements.ini")
```

The native ball-stick adapter can enforce the same palette and a chemistry
gate together:

```python
plan = prepare_ball_stick(
    structure, camera, atom_displays(structure), chemistry="organic"
)
```

`chemistry="organic"` checks explicit topology, connectedness, formal charge,
main-group valence limits and RDKit sanitization before any PowerPoint shape is
created. `coordination` permits metal-containing structures with broader
valence rules. `periodic` preserves disconnected crystal sites and focuses on
topology rather than molecular valence. None of these modes infer a bond or
claim a measured structure.

Other visual styles remain caller-selectable at the renderer level. The VESTA
preset uses the VESTA elemental palette, a neutral gray bond, a white page and
native matte sphere layers. Display radii are illustration controls. They are
scaled from the first VESTA radius column and are not ionic or van der Waals
measurements.
