# Three-dimensional structure presets

## Named style registry

The style implementation is in `scripts/structure_styles.py` and can be used
without opening the installed applications:

```python
from structure_styles import available_styles, atom_displays, prepare_ball_stick

available_styles()
displays = atom_displays(structure, "jmol")
plan = prepare_ball_stick(structure, camera, "licorice", chemistry="organic")
```

The registered styles are:

| Name | Source or convention | Geometry controls |
| --- | --- | --- |
| `vesta` | Local VESTA `elements.ini` derivative | Compact matte spheres and gray rods |
| `jmol` | ASE `jmol_colors` and covalent radii | Compact ball-and-stick |
| `cpk` | ASE `cpk_colors` and covalent radii | CPK palette with covalent display radii |
| `chem3d` | Existing neutral molecular style, exposed as a named preset | Metallic sphere material and restrained rods |
| `licorice` | VMD representation convention | Thin rods and small atoms |
| `spacefill` | VMD/CPK convention with ASE van der Waals radii | Large opaque atoms and narrow connector rods |
| `soft_light` | Project rendering preset | Jmol palette with softer light direction |
| `coordination_polyhedra` | Existing explicit polyhedron scene geometry | Requires declared vertices or ligand geometry |

`coordination_polyhedra` is a geometry family and cannot be inferred from an
atom list. The renderer refuses to create it from a ball-and-stick call when
vertices or ligand geometry are missing.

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

The JSON Scene compiler exposes the same preset without manually expanding an
atom display list.  `structure` is a frozen `StructureData.record()` with an
explicit bond table, so the convenience field only selects colors, radii and
material defaults:

```json
{
  "schema_version": 1,
  "page": {"width": 900, "height": 600},
  "objects": [{
    "id": "molecule",
    "type": "ball_stick",
    "geometry": {
      "structure": "<explicit StructureData.record()>",
      "camera": {"origin": [450, 300], "scale": 100},
      "style": "vesta",
      "chemistry": "organic"
    }
  }]
}
```

For custom atom colors or radii, add the existing `displays` list.  It takes
precedence over the named preset while the preset still supplies omitted bond
defaults.  `coordination_polyhedra` remains a separate explicit geometry
family because its vertices cannot be inferred from a normal bond table.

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

## Reusable design decisions from open scientific tools

The implementation follows a small set of stable conventions shared by ASE,
pymatgen, VMD and RDKit. Element palettes and radius tables are data assets,
geometry controls are separate from palette data, and a display style never
changes the supplied topology. VMD-like names describe representation controls
such as `licorice` and `spacefill`; they do not imply that a VMD renderer is
bundled. RDKit is used only for the optional sanitization gate, so the package
does not infer bonds or conformers as a side effect of drawing.
