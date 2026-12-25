# Explicit periodic symmetry and native solid crystals

`periodic_symmetry.py` expands the explicit operation loop of one CIF1 source;
`periodic_solid.py` connects that scientific record to existing
`finite_structure`, finite `CylinderBond` geometry and `SphereMaterial`.
`CrystalGeometry` supplies the unchanged lattice and requested Miller context.
Neither module changes a scientific site to improve overdraw or infer bonds.
PowerPoint rendering, actual object edits and save/reopen remain a separate main
session qualification step. Python package save/reopen is not Office evidence
and these local tests are not GitHub Actions.

The [R13 qualification](../assets/validation/round13-integration.json) records
actual PowerPoint source-mapping and edit/save/reopen checks separately from the
build records. The [published quartz example](../assets/gallery/round13/periodic/quartz-1.pptx)
uses the unchanged source coordinates. The same-question ZnO first transfer did
not emit: the original `_atom_site_U_iso_or_equiv` column is outside this strict
subset. Its scientific preflight is not native or visual qualification.

## Scientific expansion

```python
from periodic_symmetry import expand_cif, ExpandedPeriodic
expanded = expand_cif(raw_cif_bytes, source_name='source.cif',
    provenance=('Explicit source citation and URL',))
expanded.validate()
transport = expanded.record()
assert ExpandedPeriodic.from_record(transport) == expanded
periodic = expanded.periodic
```

The existing `parse_cif()` remains a P1-only parser and still rejects non-P1
sources. Its behavior is unchanged. The only old-module hook permits the
`cif1-expanded` source-format literal in `PeriodicStructure.validate()`.
`ExpandedPeriodic.periodic` keeps the **original non-P1 CIF text and exact byte
SHA**, the original HM/Hall/IT declarations, source loop/field values and
canonical metric. It does not replace the source with a synthetic physical P1
phase. A generated P1 input is used internally only to reuse existing cell,
numeric, occupancy and nominal-volume validation.

The source must contain one explicit XYZ operation loop. The installed
Pymatgen CIF tokenizer and `SymmOp.from_xyz_str` parse source syntax; no group
operation is guessed from a name or a number. Rotations must have integral
entries in [-2,2], determinant +/-1 and preserve the source cell metric.
Translations are checked against their literal source rational, with denominator
at most 48 and magnitude at most 1,000; a tiny nonzero shift is not rounded to
identity and a large integer cannot lose precision in a library float. Source operation
order is retained. Identity, uniqueness modulo integer translations and every
ordered product are checked. Finite closure of this invertible table includes
its inverses. The default bounds are 192 operations, 36,864 ordered products
and 20,000 source-site/operation images; `SymmetryBudget` only lowers them.
The existing 2 MB/200,000-token CIF budget is still applied first. Source
fractional rational tokens have an additional 128-character bound.

Metric acceptance uses the dimensionless residual
`abs((R.T*G*R)[i,j]-G[i,j]) / sqrt(G[i,i]*G[j,j]) <= 1e-9`, scaled by each pair
of source axes. No absolute angstrom-squared floor or largest-cell-axis scale
can hide a large error on a short axis. The existing absolute
`metric_max_residual` field is retained as diagnostic data, not as this test's
acceptance threshold.

**Group checks establish properties of the explicit operation table. They do
not infer a physical phase or certify that the declared named spacegroup is
equivalent in an arbitrary setting.** Numeric IT aliases, when supplied, must
agree and be in 1..230. Original names, Hall symbols and suffixes are retained
verbatim as source declarations, with this evidence boundary recorded.

Each source nominal fractional decimal/exponent becomes an exact rational;
the operation maps it to `R*f+t`. Integer `image_shift=floor(R*f+t)` is retained
for every alias, so `raw = wrapped + image_shift`. Special-position aliases
merge only when their exact modulo-one rational coordinates match **for the
same source site**. Different source labels/occupancies never merge. All
original one-based operation indices, XYZ strings, raw fractional values and
integer shifts remain in `site_aliases`. Declared multiplicity, if supplied,
must equal the exact nominal expansion. Near-special-position coordinates are
not rounded into place. Expanded Cartesian values are finite nominal doubles
computed in the unchanged original lattice.

The canonical stored double must remain in `[0,1)` and its raw-operation double
must preserve the exact integer cell side. Inputs such as
`0.99999999999999999`, which would round the canonical value to `1.0`, reject
before producing an expanded record. They cannot silently become a different
periodic image when the finite adapter wraps again. Exact source literals and
integer aliases remain authoritative; this restriction does not add an exact
coordinate payload to the data model.

An explicit elemental or elemental-oxidation `type_symbol` is required; no
element is inferred from the site label. Type oxidation and a supplied
oxidation table must agree. Original site scalar uncertainties remain in the
source-site token record, occupancies and occupancy SU are copied to every
image, and oxidation numbers stay distinct from formal charges. Transformed
fractional/cartesian covariance is not invented; expanded fractional SU is
`None`, with the original source uncertainties preserved separately.
No implicit attached hydrogens or dummy sites are materialized.

The exact nominal occupancy literal must lie in `[0,1]` before float conversion
is accepted. Opaque solid preparation additionally checks that every original
source occupancy literal is exactly `1`, including when a valid partial value
such as `0.99999999999999999` rounds to a stored double of `1.0`. The original
literal is already retained in the source-site record; no occupancy field or
realization model is added. A nominal `1.00000000000000001` is out of range and
rejects at import.

This bounded importer rejects magnetic/transformed symmetry, anisotropic
atom-site tensors, unsupported atom-site semantics and source bond categories.
Partially occupied and coincident independent source sites can be retained as
scientific data; the opaque solid adapter explicitly refuses their realization.
CIF2, missing explicit occupancy/type, generated symmetry from names, disorder
selection, symmetrization and position repair are outside this protocol.

## Explicit periodic image connections

```python
from periodic_solid import PeriodicBond, select_periodic
bond = PeriodicBond('caller-link-1', 'Si1@1', 'O1@3', (0,0,-1), 1,
    'Caller-selected intersite vector, not a source-CIF bond assignment')
selection = select_periodic(expanded, ((0,0,0),), bonds=(bond,),
    boundary_policy='include_endpoints')
```

`a` and `b` name expanded scientific sites; `image_shift` is an explicit integer
triplet relative to the selected anchor cell. `order` is an explicit 1..3 strand
count. It is not inferred chemical bond order. Every connection needs its own
caller identity and source statement. An explicitly empty table is accepted.

Canonical orientation uses original expanded source-site order, then integer
shift for a same-site connection. `(a,b,s)` and `(b,a,-s)` represent one periodic
edge. Canonicalization happens **before** anchor-cell replication, so reverse
input order does not create a translated duplicate. All caller identities and
source statements remain attached to the resulting finite edge; conflicting
orders reject. The complete literal source table and native edge/image/source
mapping are retained. This canonical anchor convention is part of the finite
display protocol, not a minimum-image search.

Both supported policies are explicit:

- `include_endpoints` includes the half-open sites of the selected cells and
  only additional image sites actually referenced by the supplied edges.
- `require_inside` refuses any referenced site outside those selected cells.

No implicit rod clipping or translated whole-cell completion occurs. The
implementation calls the established `finite_structure` on the bounded union
of needed cells, then selects its exact endpoint coordinates and remaps the
explicit finite bond table. The `FinitePeriodicSelection` wrapper keeps the
complete periodic parent, occupancy, PBC, original symmetry and source SHA;
the bare intermediate XYZ is not presented as a lossless periodic format.
Default maximum is 128 finite atom images/256 source connection declarations,
and the existing cylinder budget applies to strands, pairs and actual output.

## Native solid composition

```python
from periodic_solid import prepare_periodic_solid, emit_periodic_solid
from spatial_geometry import Camera
from crystal_geometry import Supercell, MillerPlane
plan = prepare_periodic_solid(expanded, ((0,0,0),),
    Camera(azimuth=18,elevation=27,origin=(385,380),scale=47),
    (('Si',.21,'C39863','ceramic'),('O',.18,'CB6C75','matte-polymer')),
    bonds=(bond,), boundary_policy='include_endpoints',
    supercell=Supercell((1,1,1)), planes=(MillerPlane((1,0,1),1,'Miller'),))
root = emit_periodic_solid(canvas, 'Periodic crystal', plan)
```

Radii are required display controls in source angstrom units. Sphere centers,
scientific site coordinates, integer images and lattice are never moved or
silently resized. The existing `BallStickCamera.from_spatial_camera` converts
the shared orthographic camera's screen-y convention. SphereMaterial and rods
share the existing world light. The cylinder kernel still requires separated
opaque spheres/solids, complete incident end discs inside endpoint spheres,
noncollapsed projection and conservatively separated exterior cylinders.
Unsupported intersections, tangency and budget exhaustion reject; the adapter
does not shrink a sphere or move an atom to force acceptance.

The cell edges and requested Miller sections are **X-ray reference context
behind opaque solids**. Their science uses the same source lattice/camera, but
they are not jointly depth-clipped translucent materials. No duplicate point
glyph atoms or in-cell long labels are emitted. A compact coordinate table in
the example provides scientific identity without moving geometry.

Root/atom/rod names are stable for editing:

- `Periodic crystal`
- `Periodic crystal / context`
- `Periodic crystal / solids / atom 1` and `... / base-00`
- `Periodic crystal / solids / bond 1 / cylinder 0`

Per-atom metadata binds expanded site identity, integer cell, original source
SHA, occupancy, all source symmetry aliases and illustrative radius semantics.
Rod metadata binds exact periodic endpoints and every deduplicated caller
connection. Root metadata binds source/expanded/plan hashes and cost. Full CIF
text, all operations and source fields remain in the required JSON sidecar;
the 16 KiB per-native-object metadata limit is respected. Editing a native
shape does not refine the structure or automatically recalculate neighbors.

Preparation and emission are frozen, deterministic and bounded. Emission
reprepares the complete scientific selection, cylinder plan, crystal context
and cost before touching Canvas. Existing slide XML, original recursive node
identity, text/tail and child order are checked on success and restored on
failure, including injected silent mutations. No Office process or file-level
transaction is implied by this slide-XML guarantee.

## Reproducible sources and checks

```bash
python -m unittest discover \
  -s tests -p test_periodic_solid.py -v
python -B \
  examples/build_periodic_solid_benchmark.py --out-dir /absolute/new/directory
```

Four pages use unchanged original non-P1 NaCl COD 1000041 (225) and nonorthogonal
low-quartz COD 1011159 (154, gamma=120 degrees), each at two camera poses with
white/colored background. Rods are deliberately an explicitly authored subset
of intersite vectors; the source CIFs do **not** contain chemical bond tables,
and no complete chemical coordination or automatic bonding is claimed.
The NaCl source has 2 asymmetric sites, 192 operations and 8 expanded sites;
quartz has 2/6/9. The finite selections include 11/12 atom images and 6/4 rods.
Native component costs are 78/81 shapes including groups, 940/973 path commands
and 569/552 gradient stops. Sphere shading follows the existing bounded visual
proxy; native interpolation is not a calibrated physical renderer.

Independent validation layers are deliberately distinct:

1. `CifParser(..., site_tolerance=1e-10, frac_tolerance=0)` with
   `primitive=False` compares actual source structures, species, occupancy,
   modulo-one coordinates and cell volume; no coordinate rounding is enabled.
2. A separate exact `Fraction` evaluator of the source operation strings checks
   every source-site/op/integer-wrap alias without calling the production
   SymmOp parser or expansion algebra.
3. Saved DrawingML is decoded through actual native path frames and group
   transforms. Independent CIF metric/trig equations check sphere center and
   radius, paint order, source identity/occupancy/aliases, cell edges and Miller
   intersection vertices. Explicit periodic rod endpoint/source aliases are
   also compared.
4. The existing independent closed-solid world-ray oracle checks final native
   rod ink and normal-derived encoded color against the actual source solids.
   Sample/boundary exclusions are measured evidence, not a global bound.
5. Every file passes native audit/ZIP CRC/XML parsing and python-pptx readonly
   reopen; new-path Python resaves undergo the same science/ray checks.

Negative probes move a real native sphere frame, change occupancy, change a
periodic endpoint image, alter a Miller vertex and reorder native atom groups.
Each must fail its saved-OOXML science oracle. Other tests cover exact aliases,
source transport tampering, missing identity/nonclosure/nonisometric operations,
wrong multiplicity, duplicate/reverse/order-conflicting edges, partial occupancy,
lowered budgets, frozen-plan tampering and nested original-node rollback.

The main session owns actual PowerPoint render/edit/save/reopen. It should look
at the four original PPTX files, move the root and one atom or rod in a new
copy, recolor `... / atom 1 / base-00` or rod 1, save independently and reopen.
Scientific validation of the unedited source does not imply manual edits retain
scientific consistency; the negative oracle intentionally detects such changes.

## Sources

- [COD 1000041 original NaCl](https://qiserver.ugr.es/cod/1000041.cif),
  Abrahams & Bernstein (1965), DOI
  [10.1107/S0365110X65002244](https://doi.org/10.1107/S0365110X65002244).
  Reuses the archived R12 original 225 source, not its derived P1 file.
- [COD 1011159 original low quartz](https://qiserver.ugr.es/cod/1011159.cif),
  Machatschki (1936), *Kristallstruktur von Tiefquarz*, Fortschritte der
  Mineralogie 20, 45-47. Firecrawl `rawHtml` returned 2034 exact CIF bytes;
  original public-domain statement and full citation are retained in the file
  and `r13-cod1011159-source.json`. No paper PDF is downloaded or redistributed.
- [Pymatgen CIF API](https://pymatgen.org/pymatgen.io.html#pymatgen.io.cif.CifParser),
  read through Firecrawl 2026-12-05. Its documented `frac_tolerance=0` disables
  ideal fractional-position rounding for the independent reference parser;
  production uses the bounded lexical/explicit-operation path described above.

The considered COD 1011097 source has nominal Si z=0.3333 at a declared
multiplicity-3 site. Its exact nominal expansion does not meet that multiplicity;
it was not silently repaired or substituted into the benchmark.

## POSCAR / CONTCAR：按一条几何规则画示意近邻，不用逐根列键

在统一入口提供原始坐标和**自己选择的**绘图规则。例如：

```sh
python scripts/scientific_ppt.py --brief --execute --request '把 CONTCAR 画成原生球棍示意图，Na–Cl 2.6–2.9 Å，包含跨晶胞近邻' --source CONTCAR --output nacl-display
python scripts/scientific_ppt.py --brief --execute --request '把 POSCAR 做成原生球棍图，按共价半径之和的 1.1 倍画示意连接，仅晶胞内' --source POSCAR --output carbon-display
```

第一种只绘出指定元素对中落在闭区间内的原子间连线，可列多个不重复的元素对及区间，单位接受 Å / 埃 / angstrom 或 nm。第二种明确选择半径规则，距离不超过倍数乘两元素共价半径之和时绘一根杆；未写倍数即 1。半径来自包内 ASE 3.30.0 元素表，不使用绘图球半径；Bk 及更重元素不采用缺省占位值。两者都**不是化学键探测、键级/价态指认或晶体学配位分析**；对离子晶体、吸附物、金属和多中心配位尤其不要混用这些概念。像 VESTA 的配色/风格本身不授权猜连接，未选规则时只提示这两种选择。

`仅晶胞内`（默认）保留同一显示晶胞中的实际连线；`包含跨晶胞近邻`会以源晶胞全部位置为中心，一次补齐符合所选规则的周期像端点，不递归扩展新端点。因而显示的杆数与无限晶格里不重复的平移等价边数不同。倒易基矢确定距离球所需的整数像范围，不硬限 27 个相邻晶胞。输出目录的 `scene.record.json` 保存源 SHA、原始与包裹分数坐标、晶格、阈值、整数晶胞偏移、实际距离和有限原子映射；图中杆的单股仅为绘制选择。原生球、柱和手调稿保持可编辑。若要改科学参数，保留原坐标再生成新稿，不能把 PPT 中移动球当成结构数据。当前只支持单晶胞的一层近邻，至多 128 个显示原子、256 根杆和 25 万个待验周期像；占位无序、极近重合、无匹配或预算不足时返回具体缺项，不自动换化学阈值、不删周期像、不回退成位图。

方法参考：[VESTA 第 8 章：元素对距离范围与绘制范围](https://jp-minerals.org/vesta/en/doc/VESTAch8.html)，[ASE neighborlist：距离与整数周期偏移](https://docs.ase-lib.org/ase/neighborlist.html)。运行时使用已有几何与球柱模块；测试以 ASE 独立核对元素对、周期像和距离。
