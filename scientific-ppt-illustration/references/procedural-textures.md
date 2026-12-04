# Procedural vector texture marks

`procedural_texture.py` adds an explicit, opt-in pass for creating native editable marks inside a supplied `PathRegion`. It does not register a material or alter `Canvas`, the material compiler, or the shared geometry kernels. The caller owns the domain geometry and chooses where this pass sits in the drawing stack.

For common-region material/texture/grain/highlight/inner-edge coordination and
publication density checks, use the explicit [visual region Scene adapter](visual-region.md).
It consumes this kernel rather than maintaining a second texture implementation.

## Supported appearance

Two bounded patterns are available:

- `brushed`: parallel finite-width straight marks with optional deterministic row jitter.
- `fibers`: a staggered lattice of finite-length parallel marks with deterministic length and position variation and reserved gaps.

The seed uses a fixed SplitMix64 step and stable row/column indices. It does not use Python's process-randomized `hash()` or a global RNG. Repeating an input produces an equal immutable plan across processes and `PYTHONHASHSEED` values. Different fiber seeds change the mark layout.

## API

```python
from procedural_texture import TextureSpec, prepare_texture, emit_texture

plan = prepare_texture(path_region, TextureSpec(
    kind="brushed", color="DDE5E9", seed=24117,
    angle_degrees=4, spacing=10.5, width=1.35, jitter=0.4,
))
group = emit_texture(canvas, "Alloy / brushed texture", plan)
```

`PathRegion` carries normalized outer rings, holes, and separate islands. Each proposed mark is first represented as a closed finite-width polygon, then intersected with that region through the existing bounded path-region Boolean pipeline. The resulting native path preserves the clipped concavities, holes, and disconnected pieces. Each accepted candidate becomes one individually editable path inside a semantic group; the base material remains a separate caller-owned shape.

`prepare_texture` rejects non-`PathRegion` inputs, degenerate extents, invalid parameters, excessive candidate counts, aggregate Boolean work, native shape/command costs, collapsed native features, and unavailable Shapely/GEOS. It does not fall back to un-clipped paths. `emit_texture` deterministically rebuilds the plan before creating shapes, then removes only shapes created by the operation and restores prior order if a path or group operation fails.

## Budgets and interpretation

`TextureBudget` independently caps candidate segments, vertices, aggregate work vertices, emitted shapes, and DrawingML path commands. The projected row count and the full fiber row/column product are checked against `max_segments` before allocating candidate offsets or calling the region Boolean kernel; nonfinite projected ratios refuse explicitly. Budgets are hard limits; lowering them can cause a deterministic preflight rejection. The default limits are implementation safety bounds rather than performance guarantees.

These marks are conceptual appearance cues. Their seed, spacing, width, length, and jitter are authoring controls; they do not represent measured pore sizes, fibre distributions, grain boundaries, physical microstructures, optical response, or simulated material behavior. The current API does not create finite pores, grains, or crystallographic boundaries. It does not infer microstructure from a photograph or derive statistics from data.

Boolean geometry follows the supplied polygonal path exactly within its coordinate representation, but the eventual native PowerPoint path uses the existing Canvas local path and EMU grids. Benchmark records therefore compare decoded OOXML paths with a separate centerline-and-width clipping oracle and report measured quantization differences; these are case-level checks, not global ideal-geometry bounds or PowerPoint pixel-equivalence claims.

## Benchmark

Run the three complete examples with the geometry interpreter:

```sh
<geometry-python> \
  examples/build_procedural_texture_benchmark.py \
  --out-dir work/procedural-texture-benchmark-r7
```

The output is a new directory containing one editable PPTX and one JSON sidecar per case, plus `benchmark-manifest.json`. The cases cover a perforated alloy plate, a concave ceramic support, and a separated polymer composite. The benchmark decodes the emitted DrawingML paths independently, compares their areas with clipped centerline strokes, measures overlap and excursions outside the material domain, and runs the strict native audit. The final three cases were also rendered, visually inspected, saved and reopened in PowerPoint 16.115.2; a semantic texture group and one strand were moved, with the strand recolored, in a disposable copy and reopened. Tracked PowerPoint previews are available for the [perforated alloy](../assets/validation/previews/round7/perforated-alloy-powerpoint.png), [notched ceramic](../assets/validation/previews/round7/notched-ceramic-powerpoint.png) and [fiber matrix](../assets/validation/previews/round7/fiber-matrix-powerpoint.png). The [acceptance record](../assets/validation/round7-procedural-texture-macos-20261204.json) binds these previews and edits. Original editable PPTX files remain in the task `work/` directory. Visual review found the brushed lines dense at this display size; choose spacing against the final publication dimensions.
