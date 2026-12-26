# Open signed Cube surfaces: keep both sides, order their real overlaps

**Frozen input.** `486e5b7f47ec52af6fe4edfcd912ece0ed6c8cc6`. The Chinese request supplies the actual single-field Gaussian Cube, thresholds, length/scalar units and camera. The extractor found two correctly oriented, open sheets at the boundary of a skew 5×4×3 sampling grid. The previous native projection nevertheless treated them as a closed shell: the nominally near sheet could be entirely culled even where the other sheet did not cover it. The CLI returned success. This is a scientific visibility error, not a style or face-count opinion.

**Change.** If any extracted level is truncated by the sampling volume, use opaque two-sided faces. Reuse the bounded orthographic visibility kernel to classify positive-area projected overlaps by affine depth; topologically order the original whole faces far to near. Reject a depth crossing, dependency cycle, unsupported coincidence, native precision loss or budget overflow; do not clip tiny overlap fragments, fabricate end caps, use transparency, or guess a centroid order. An unobstructed topological tie is immaterial. Original source vertices, scientific winding, face IDs, material base colours, affine frame and requested camera survive; the group remains ordinary editable PPT paths. All-closed fields retain their previous path. This is not a general exact hidden-surface or interactive 3-D engine.

**Independent analytic test.** The Cube has Å grid vectors `(.62,.07,0), (0,.78,.03), (0,.14,1.32)`, origin `(-1.43,.18,-2.29)`, negative axis counts with explicit units, and dataset ID 23. Source SHA-256 for the planar control: `99cff0845a06d8de31c48a775ef0e1079f3dbedb2e0eb3cfd6207d04b7416e1f`. It samples `i + .11j + .13k − 2.3`. The independent folded control replaces the middle-axis term with linear interpolation of `[0,.41,-.17,.29]` and uses offset −2.301. These are finite synthetic scalar fields, not measured data or an orbital assignment. Each ray is intersected analytically with the bounded affine sheets; expected sign is that of the frontmost true intersection. The checker decodes the actual saved DrawingML paths in stacking order. Near sampling-box edges/fold boundaries are excluded (0.004 grid-index units). Coordinates, outward normals, shaded solid colours and per-face source IDs are independently checked.

| Field/view (azimuth/elevation) | Sampled rays | Rays hitting ≥2 sheets | Incorrect sign/coverage, baseline → fixed | Native triangles, baseline → fixed |
|---|---:|---:|---:|---|
| Plane ±0.63, 35°/25° | 16,116 | 1,997 | 3,756 → 0 | 0 positive / 48 negative → 48 / 48 |
| Plane ±0.093, 35°/25° | 16,105 | 3,724 | 4,007 → 0 | 0 / 72 → 72 / 72 |
| Folded ±0.093, −35°/13° | 16,051 | 3,738 | 4,081 → 0 | 80 / 0 → 80 / 80 |

Simply disabling backface culling **still misorders 300** of the narrow-plane test rays under centroid sorting. The correct whole-face order does not alter the original layer mesh in the saved Scene IR. Only the selected positive source face changed in an explicit single-face colour edit; every other face and package member outside the slide stayed identical. A genuinely flat user-authored label/bar control and an existing all-closed sphere emitted byte-identical slide XML before/after. No bitmaps, gloss or bevels were added. The synthetic examples completed in about 1.5–2.1 s per patched CLI process in this cloud run, not a scaling claim. LibreOffice PDF/PNG previews are supplementary only, not desktop PowerPoint validation.

**Limits.** Open sheets require the optional Shapely geometry backend and the visibility kernel's existing **512 total input-face** budget plus its topology/work/quality limits, even when the user specified a larger generic extraction budget. A 640-face test is refused with the source unchanged and no partial PPTX. Previously it wrote just one sign. No silent fallback to a Rendered/Hybrid bitmap or changed threshold. Visible at a fixed camera does not imply measured relative transparency, chemistry or hidden structural features. Strokes are omitted on the bounded two-sided path; native rasterizers may show anti-alias seams between separately editable faces.

**Replay** from `scientific-ppt-illustration/`:

```sh
python -m pytest -q tests/test_cube_open_visibility.py tests/test_native_cube_surface.py tests/test_volume_geometry.py \
  tests/test_mesh_visibility.py tests/test_scene_mesh_visibility.py tests/test_scene_diff_mesh_visibility.py \
  tests/test_scene_diff_mesh.py tests/test_scene_mesh.py tests/test_scene_mesh_processing.py tests/test_mesh_visibility_index.py
```

116 passed, 223 passing subtests. The companion evidence archive contains the source Cubes, both build receipts, original editable PPTX/Scene IR, the scoped colour edit, a backface-only counterfactual, the rendering previews, timing logs, and a standalone archive checker independent of the Skill implementation.

Independent integration on `aa0763f`: replayed the fixed public CLI from the three original Cubes, verified 48,272 non-boundary rays and exact original layer/camera coordinates, single-face edit, flat and closed controls, and explicit over-budget rejection with the independent archive checker.
