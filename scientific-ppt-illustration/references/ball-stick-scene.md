# Explicit structure ball–stick scenes

This adapter keeps scientific coordinates/topology separate from display radii,
native sphere materials and a fixed orthographic camera. `ball_stick` is
available in the default JSON Scene registry. The Python registration helper
remains available for custom registries and changes no legacy molecule, sphere,
spatial or Canvas code.

```python
from structure_data import read_xyz
from ball_stick_scene import (AtomDisplay, BallStickCamera,
    prepare_ball_stick, emit_ball_stick, annotation_geometry)
structure = read_xyz('explicit.xyz', bonds_path='explicit-bonds.json',
                     length_unit='angstrom')
camera = BallStickCamera(azimuth=30, elevation=20, origin=(400,300), scale=100)
displays = tuple(AtomDisplay(a.index, .15, '6D747C') for a in structure.atoms)
plan = prepare_ball_stick(structure, camera, displays)
group = emit_ball_stick(canvas, 'Explicit structure', plan)
anchors_and_contours = annotation_geometry(plan)
```

For the complete VESTA elemental palette, use `vesta_palette` instead of
copying element colors into each caller. Pass `chemistry="organic"` for a
single organic molecule so invalid valence, disconnected topology or failed
RDKit sanitization stops before emission. See
[structure-presets](structure-presets.md) for the `vesta`, `coordination` and
`periodic` validation modes.

`StructureAtom(index, element, position, source_position, charge=0)` and
`StructureBond(index,a,b,order)` have contiguous source-ordered 1-based indices.
`StructureData` preserves exact source-byte SHA256, optional sidecar SHA256,
source format/name/unit/records and immutable transform provenance. Canonical
coordinates use angstrom. `validate()` replays declared unit conversion and
proper orthogonal rotation/positive uniform scale/translation and checks frozen
integrity. `record()` / `from_record()` transport explicit data only; a changed
position, topology or source fingerprint is rejected. Hashes identify supplied
bytes, not the truth of an experimental attribution.

`parse_xyz` accepts one conventional symbol/x/y/z frame, explicit units and a
`{"schema":"structure-bonds-v1","index_base":1,"source_sha256":"<SHA256 of exact XYZ bytes>","bonds":[{"a":1,"b":2,"order":1}]}`
sidecar. Compute its binding with
`hashlib.sha256(Path('explicit.xyz').read_bytes()).hexdigest()` before writing
the sidecar; the hash includes comments, spacing and line endings, with no text
normalization. A supplied mismatching SHA rejects; omission is accepted for an
explicit in-memory topology but file workflows should bind it as above.
`read_xyz` additionally preserves exact file/sidecar bytes. No bonds,
hydrogens, valence, optimization, periodic structure or units are inferred.
Extended XYZ, trajectories, malformed/extra columns, duplicate/unknown JSON
keys, invalid elements, nonfinite coordinates, self/duplicate/out-of-range bonds
and byte/count excess reject. The parser's bounded library ceilings are higher
than the small native scene budget; callers should set lower input ceilings for
untrusted files.

`parse_mol_v2000` / `read_mol_v2000` support a strict single-record subset:
explicit 3D header tag, fixed-width xyz, real elements, explicit order 1/2/3,
charge codes and `M  CHG`. Presence of M CHG overrides atom-block charges and
sets unlisted atoms to zero, following the original CTfile specification.
Stereo/query/aromatic/isotope/radical/implicit-H/valence/reaction/auxiliary fields,
V3000 and SDfile delimiters/properties reject. A planar coordinate set carrying a
3D header is accepted as declared; no stereochemical meaning is invented.

World spheres are opaque and have explicit illustrative radii; intersecting or
tangent display spheres reject. Projected disc overlap is supported. For
nonintersecting sphere surfaces, a local depth equality would imply a shared
3D surface point; after validating world separation, the front/back order cannot
switch within a connected projected overlap. The implementation retains this
proof boundary and world evidence rather than claiming centre sorting works for
intersecting spheres. `sphere_material` supplies continuous native sphere layers,
shared world light and explicit empirical specular support scale **0.70**; that
scale's renderer qualification remains the sphere module's documented scope.

The direct Python `prepare_ball_stick` API retains its finite-width opaque
planar-ribbon plan for existing callers. JSON Scene IR `ball_stick` now uses
the native finite-cylinder implementation in `cylinder_bonds.py`. That route
preserves editable atom groups and bond paths, applies the same explicit bond
orders and chemistry validation, and accepts `camera.automatic_view: true` to
select a view using the existing generic bond-projection scorer. The caller
still supplies the scale and origin. Label placement continues to use the
existing measured `label_layout` interface.

For a reader comparing an **angle**, an attractive general oblique view may
distort the very feature at issue. Keep that overview and, when a second view
is useful, set `camera.face_triplet: [a, vertex, c]` on a detail view using
explicit 1-based indices from its own source. This orthographic observer is
normal to the selected site plane, so the two projected arm lengths and their
enclosed angle are unforeshortened. It does not identify bonds, assign a
mechanism, estimate uncertainty, or clear unrelated occluders; isolate only
an explicitly identified subset if the reader cannot see the relation.
Reversing the endpoint order reverses the observer. Do not combine this with
azimuth/elevation, an angular frame, or automatic view. A degenerate plane
refuses instead of silently choosing an arbitrary angle.

A single bond seen along its axis can be present in the source yet have **no
visible native rod**. For a projected axis under 0.25 logical pixels, the
finite-cylinder adapter issues no rod only if its entire projected footprint
and forward depth are strictly behind the nearer endpoint sphere. It still
checks physical separation, preserves both endpoints and the declared bond
order, and includes the strand in the fixed-view receipt's unissued count.
A near-axial rod without that proof, or a collapsed multiple bond, still
refuses. Use an explicitly different view to show those bonds rather than
removing them from the input or drawing a misleading dot.

**The legacy direct plan uses finite-width opaque planar ribbons.** Each
strand spans the projected 3D endpoints, has constant transverse depth and
affine depth along its length. Every transverse point participates in visibility.
The sphere front at page point p is `cz+sqrt(R²-|p-c|²)`. For ribbon depth
`d=g·(p-c)+k`, the hidden set is `d<0` in the sphere disc, union the positive-d
part of `|p-c|²+d²<R²`. The latter is an analytic ellipse. Disc/ellipse boundaries
are polygonized with explicit chord sagitta tolerance (default .04 px), combined
and emitted as one compound native path per surviving strand, retaining holes
and islands. Connected endpoint joins are clipped to the sphere surface; a
nonincident sphere/ribbon penetration rejects. Two visible ribbon surfaces are
compared over their actual finite overlap; coplanar overlap or physical crossing
reject, separated overlaps use their affine depth difference. No centreline
hidden-interval calculation is substituted for full ink.

Raw GEOS numerical slivers are normalized on a .001 px valid-output precision
grid. Component loss above 1e-7 px² rejects; symmetric area change must be within
`perimeter*.002 px`. Topology-preserving simplification at .002 px precedes
existing `prepare_native` checks of path/EMU quantization, validity, winding,
minimum clearance and budgets. These allowances are explicit local operations,
not a global topology or Hausdorff certificate. Features collapsing at native
precision reject instead of silently deleting a scientific feature.

`BallStickBudget` caps atoms, bonds, strands, pair work, per-conic curve segments,
all native shapes (including groups), path commands and gradient stops. Costs
and frozen records are recomputed exactly before touching Canvas. Emission
snapshots the **whole slide root**, including tags, attributes, raw text/tail,
topology and existing node identities. Failure restores the same nodes; success
rejects any mutation of prior content. This is an in-memory slide transaction,
not a general file/relationship transaction.

`BallStickCamera.basis` exposes world `(right,screen_down,toward_viewer)`;
`project()` returns page x/y and depth in **page pixels**, nearer is larger.
Default screen down is `view × right`, matching SphereFrame. Existing
`spatial.Camera` has opposite screen y. Use
`BallStickCamera.from_spatial_camera(camera)` for an explicit orthographic
conversion with unchanged world coordinates, right/view/light and exact matching
page projection. The retained `screen_y_sign=-1` reflects the **native atom
material group** about its page centre; it never reflects scientific positions
or world light. The default output remains unchanged. `world()` reverses the
page projection. This camera protocol exposes everything required by a separate
receiver/shadow adapter; no shadow or solid mesh is inferred here.

```python
from scene_compiler import SceneCompiler
compiler = SceneCompiler()
# geometry: structure.record(), camera dict, and either a named style or
# explicit displays list, with optional chemistry='organic|coordination|periodic'
```

The named style path can omit `displays`. It derives explicit display records
from the frozen structure and never infers bonds or hydrogens. Supplying a
`displays` list keeps full per-atom control and overrides only those display
values. `coordination_polyhedra` is intentionally rejected by this adapter
because polyhedron vertices must be declared by a separate geometry scene.

Camera/display numeric controls accept the existing Scene arithmetic expressions.
Local uniform page scale/translation changes camera origin/scale, preserving
scientific coordinates and units. Structure records remain literal frozen input,
not expression/code/file loaders. Bounds support root anchors and secondary
prepare. World positions, ribbon corners, source identity/SHA and visible
contours remain queryable through the frozen plan and `annotation_geometry`.

Reproducible six-page benchmark:

```bash
python -B \
  examples/build_ball_stick_benchmark.py --out-dir /absolute/new/ball-stick
```

Three families × two views are external ideal H2O, a declared coordination
concept and an explicit connected lattice-like fragment with spectator atom.
Concept coordinates/connections are package-authored, not measured phases.
Legacy A is drawn by unchanged `molecules.draw_ball_stick`, using identical
positions/topology/camera/display radii/width and multiple-bond spacing. An
explicit page-y reflection aligns its intrinsic legacy screen convention with
B without modifying scientific coordinates. A's shadows/glints/gradients retain
fixed legacy lighting, which is **not equivalent to B's declared world light**.
Only scientific geometry, topology, camera and display sizes/spacing are common;
B's material and lighting are additional changed appearance controls. Each page
includes a protected source/relationship panel
and an identity label/leader. These finite overview labels are not a general
automatic label planner; caller layout can consume exported contours/anchors.

The independent saved-OOXML oracle decodes actual group transforms, native path
coordinates and metadata. It separately projects source coordinates and samples
five transverse positions per bond length sample, computing all sphere-front
and other finite-ribbon depths. Boundaries within an explicit .12 px default
band are excluded and counted; measured boundary residuals are recorded. It is
not the production layout/mask function, a global Hausdorff certificate, or a
PowerPoint rendering. Path moves and source identity corruption must fail.
Tests also include a wide bond occluded differently at off-axis points, a local
crossing where mean-depth order fails, sphere overlap, frozen replay and whole
slide mutation injection. XML/package/native audit is separate from PowerPoint:
all worker render/edit/save-reopen statuses are **not run**.

The final main-session checks rendered and directly inspected all six pages in
PowerPoint 16.115.2, saved and independently reopened them. A ball-stick root
move, finite bond-ribbon leaf move/recolor and atom base-gradient move/stop edit
also passed. See [actual evidence](../assets/validation/round11-ball-stick.json)
and [gallery](figure-gallery.md). This is a bounded native display and edit
qualification; neither native pixel interpolation nor cylindrical bond volume
has been calibrated. The six A/B files use the default local camera convention;
`from_spatial_camera` additionally has analytic/XML tests, not a separate
quantitative PowerPoint lighting calibration.

Sources read through Firecrawl on 2026-12-04:

- [MDL CTfile Formats, October 2003](https://www.daylight.com/meetings/mug05/Kappler/ctfile.pdf): original vendor V2000 specification, including charge precedence. Reference only; no PDF redistributed.
- [RDKit Book: Mol/SDF](https://www.rdkit.org/docs/RDKit_Book.html#mol-sdf-support-and-extensions): mature implementation's 2D/3D header semantics. The parser intentionally supports a smaller declared subset.
- [RCSB HOH ideal source](https://files.rcsb.org/ligands/view/HOH_ideal.sdf) and [RCSB policies](https://www.rcsb.org/pages/policies): CC0 1.0 PDB archive data. The original returned text is retained in `examples/data/r11-water-source.json`; canonical XYZ/sidecar are an explicit unchanged coordinate/topology transcription. It is an **ideal database conformer, not experimental coordinates**. Original text, canonical XYZ and sidecar hashes are independently recorded in the benchmark manifest. The raw SDF lacks the required 3D tag and strict MOL import intentionally rejects it.

Remaining domain gaps: real cylinder silhouettes/depth at arbitrary orientation,
intersecting display spheres, exact coplanar tie semantics, transparency,
perspective, periodic CIF/POSCAR import, and PowerPoint calibration of material
appearance. Display radii and ribbon width are illustration controls, not ionic,
covalent or van der Waals measurements.

### 从原始 MOL 或 XYZ 直接得到可编辑的球棍图

例如，把一份标为 3D 的单记录 V2000 MOL 给统一入口，说：**把附件中的分子结构画成原生可编辑的球棍图，使用 Jmol 样式，坐标单位为 Å，方位角 30°，仰角 20°。** 不必先手写 Python 或复制整个结构 JSON。另一种输入是一份单帧 XYZ 与其显式、从 1 编号的键表 JSON，两个文件顺序不限。键表里的 `source_sha256` 必须与其原始 XYZ 字节一致；如不一致应先核查配对，不要用距离猜键，亦不要擅自更改摘要。

坐标单位必须明确（Å/埃/angstrom、nm/纳米或 bohr）；未指定样式时使用已披露的 Jmol 紧凑哑光显示，支持现有球棍命名样式。两项角度可同时省略（固定展示默认为 30°/20°）。自动居中/缩放只改变二维展示相机，不改科学坐标、元素、形式电荷或键序。这不是从照片还原结构，不加氢、不优化构象、不确定立体化学。普通图片和原生样式修改不需要这个入口。

`--brief` 会区分原始键、声明的分支杆数和保存成品中实际可见的原生杆件数；完全被挡住的杆不要当作画出来了。源形式电荷按原子保存、回执显示净形式电荷及带电原子数；不自动把电荷标成文字。原子在原生组 `Molecule` 里按源序号命名，可调整已确认的显示样式；说 `将第1页的组“Molecule”整体向右移动 4 mm` 可以平移全组。单独移动原子或键杆会脱离原子坐标、键端与遮挡关系，这种位移不能充当结构更新；应修改原始坐标/原始拓扑后用新目的地重绘，已存 PPT 不会双向回写。输出目录模式另有保存原始结构、相机等参数的 scene.record.json；PPT 单文件的现有对象仍是固定视图下的 DrawingML，不是可自由旋转的 3D 模型。最终视觉须在目标 PowerPoint 复查。


### 单记录 SDF、明确坐标系与保存后的原子基色

可直接提供一个 UTF-8、仅含一个 3D V2000 连接表的 `.sdf`。保留源顺序、元素、三维坐标、显式单/双/三键及本解析器已支持的形式电荷；读完整个受限记录并核对唯一末尾 `$$$$`，绝不默认拿第一帧。已有 MOL 解析器仍不接收 SDF 尾部。普通 SD 数据项保留在源记录中；不把其文本当成指令、手性、键表或用于补氢。简报的 `source_sha256` 对应**整份文件字节**，`single_sdfile.ctab_sha256` 对应从标题至 `M  END` 的原始 MOL 区块（包括原换行）；二者不是同一身份。支持常规 `>  <NAME>`、可选括号数字和由空行结束的有限数据项；多记录、重复/不受支持的字段头、2D/V3000 或未支持的结构语义均拒绝。可在原话明示 Å、nm 或 bohr；单记录 SDF 也可采用 CTAB 标题区第三行明确的 “Coordinates in angstrom; explicit bonds.” 等受支持声明，用哪一种会记录。不会仅凭扩展名选择单位，明确冲突要先核实。

示例：“把这份 3D SDF 按给定原子坐标、键表和键级画成一页原生可编辑的 Jmol 哑光球棍图，坐标单位为 Å，采用方位角 36°、仰角 24°（中心指向观察者，方位从 +X 向 +Y、仰角从 XY 面向 +Z），不补键、不优化结构，保留按源编号单独改原子基色。” 明确的 XY 基准表示朝观察者的单位方向 `(cos(e) cos(a), cos(e) sin(a), sin(e))`，图像向右为方位切向，向上为投影的 +Z；极点由明示方位确定滚转，原子世界坐标不旋转。未指定这个约定的既有请求保持旧的 native 相机约定，其旧计划摘要不变。不要把两个约定的相同数字混用。

当下一步需要在**保存的**稿里逐个原子换色，初次写稿即加“保留按源编号单独改原子基色”，复用[可移植原生球体签发](portable-native-spheres.md)的既有数量/字节预算，超过时拒绝而不降质。未请求时不增加凭证或宣称已签发。下一次例如：“请在已保存的 PPTX 副本中，只把第 1 页“Molecule”组内源原子 14（Cl）的基色改为 RGB(162, 103, 191)，其他原子及所有键保持不变。” 同时核对源编号和元素，错误时不改同色邻居；只改基色/相关着色，不改元素/键序、坐标、光源或球材质。原件保留，渲染像素不等于 XML 基色。没有签发凭证的旧稿不能事后伪造来源；请用真实结构另存新稿。


### Undirected shared double bonds

A double bond on a unique shortest explicit cycle can be drawn towards that
cycle's interior, subject to the endpoint-sphere clearance. If two or more
alternate routes tie for shortest, the topology does not select a particular
ring: draw the two rods symmetrically about the source axis. In this ambiguous
case, reversing the endpoint record or consistently renumbering the same
coordinates at the same camera does not swap the two named native cylinders.
This is a drawing convention, not inference of aromaticity, a chemical
direction, a hidden ring, or a change to the source bond order.

**核对声明的坐标单位。** 单帧 XYZ 的第二行注释或 V2000 MOL/SDF 的第三行注释若是独立、受支持的坐标单位声明（例如 `Coordinates in angstrom.`），与请求单位冲突时不签发 PPT。如文件写的是 Å，却把同一组数当成 nm，原子间距会放大十倍；请核对来源，而不是凭图的外观选一个。MOL 和 XYZ 仍须显式给请求单位；不扫描文件名、SD 属性或自由注释中的单位词，不从键长猜单位。单记录 SDF 原有的明确注释入口不变。
