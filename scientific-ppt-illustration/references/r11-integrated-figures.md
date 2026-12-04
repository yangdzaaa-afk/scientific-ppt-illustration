# R11: an authored whole figure in one world

`examples/build_r11_integrated_benchmark.py` composes the generic receiver
material/grain, planar-shadow, continuous curved-sweep, hollow-revolution and
automatic label/C1-arrow APIs. It adds no drawing kernel or default registry.

The two source variants in `r11_integrated_cases.py` are original spatial
concepts. Model units are illustrative, not manufactured dimensions or measured
material parameters. The curved feed remains separate from the cavity. No
reaction, fluid continuity, adsorption or transport result is inferred.

The mechanical assembly components share the declared orthographic Camera and world light.
The original azimuth 20/elevation 25 has XY-plane/view dot product about .852,
above the curved-sweep supported-domain minimum .8. The same receiver rings,
including its true aperture, drive the metallic base, finite grain ink,
planning obstacle and shadow domain. The exact hollow boundary mesh and a
declared 16-by-8 discrete mesh from the same cubic/plane/radius feed source
drive one-direction hard shadows. This is finite mesh evidence, not a bound on
the difference between an ideal swept-solid shadow and its discretization.

Each variant is emitted with shadow off/on. The example requires every
nonshadow native slide element to remain byte equal after removing mechanical
shape IDs. No camera, light, geometry, material, size or label change is allowed
to improve the shadow comparison.

All text, including title, source context and parameter text, enters the same
actual-font label planner. The receiver's serialized region, a conservative
convex hull of the hollow's visible native polygons, and the curved feed's source cubic control hull expanded by
a circumscribed octagon at the projected tube radius are obstacles. That last
region is explicitly checked to cover the actual native path control hull;
it spends routing nodes on the body envelope rather than on shading patches.
The hollow hull similarly removes redundant visibility-boundary vertices for
routing; the actual finite native wall faces are still emitted unchanged.
The curve planner checks the complete shaft, arrowhead and
leaders. Its direction is conceptual; its endpoint is outside the cavity.

Three small native surface marks query the public `curved_sweep.surface_point`
API at declared segment/t/phi coordinates. Their world positions, normals and
page positions are frozen. An independent Bernstein and vector-product probe
checks the source values and the saved ellipse centers. They are sparse
geometric reference marks, explicitly not atomic or adsorption sites; they
do not require extra long labels or imply functionalization chemistry.

Run from the skill directory:

```sh
/Users/yangz/Python/tools/ppt-scidraw-geometry/bin/python -B examples/build_r11_integrated_benchmark.py --out-dir /absolute/new/output
```

Per-PPTX parameters, annotation Scene IR, source mesh, native costs, audit,
saved-OOXML text/body/arrow checks, semantic edit targets and scientific limits
are frozen beside the output. The manifest records the exact generator hash
and A/B result. The worker generation manifests retain their historical
`not run` application fields. The final main-session [PowerPoint evidence](../assets/validation/round11-integrated-figure.json)
covers all four files, direct visual review, save/independent reopen and three
native edit probes. Local font metrics and saved XML alone do not establish
PowerPoint appearance.

Native gradient interpolation remains uncalibrated. Curved-sweep patch seams,
finite-sector hollow faceting and local font substitution must be assessed in
the actual application. Independent native edits do not regenerate shadows,
routes or source relationships.

The main session's actual PowerPoint preflight of the first composition,
before addition of the separate molecular inset and three reference marks,
showed clear labels, an open plate hole and a readable projected shadow. It
also visibly showed the hollow wall's vertical facets and thin white seams.
Those defects are retained; this example does not add cover-up outlines,
silently raise tessellation budgets or call the wall continuously shaded.
The four final combined files subsequently passed their own serial main-session
inspection. The same facets and fine seams remain visible and are explicitly
retained in the release qualification, including the second source variant.

The separate water inset uses the source files installed with the accepted
structure-data module. They preserve the three ideal coordinates and two
explicit single bonds from [RCSB CCD HOH ideal SDF](https://files.rcsb.org/ligands/view/HOH_ideal.sdf),
under the [recorded RCSB data policy](https://www.rcsb.org/pages/policies).
No chemical coordinate, bond, hydrogen or optimization is generated here.
Before preparation the example checks the XYZ/sidecar atom and bond values
against the retained original SDF text. After saving it checks each native
atom's world coordinate, source hash and identity again.

This inset retains the BallStickCamera default local screen convention
(`down = view × right`), while the assembly Camera uses the opposite screen Y.
Its local right/down/view vectors, world light, display radii and independent
angstrom source are recorded explicitly. It is not part of the assembly's
model-unit world, a claimed adsorption pose, an actual fluid feed composition
or a reaction mechanism. Native display radii and planar bond widths are
illustrative. The picture says “independent inset” and preserves that separation
in its source and geometric obstacle protocol.
