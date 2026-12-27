# Periodic scientific source and native lattice composition

Final main-source qualification: all six pages generated with
`--coordinated-labels` completed actual PowerPoint rendering, visual inspection,
save and independent reopen. The source records, lattice, camera, sites and
Miller geometry remain fixed. Concise local IDs and complete coordinate tables
replace crowded long in-cell labels; the original failed layout is retained.
Some IDs remain farther from their glyphs and no leaders are drawn. See the
[R12 application record](../assets/validation/round12-periodic.json) and
[native gallery](figure-gallery.md). Worker-stage pending entries below are
historical; they do not expand the bounded import or X-ray display domain.

`periodic_structure.py` imports explicit periodic coordinates without identifying
a phase, guessing bonding or reconstructing missing atoms. `scene_periodic_structure.py`
combines that scientific record with existing CrystalGeometry point glyphs,
half-open display supercells and declared Miller planes/slices. Old structure,
crystal, Canvas, ball-stick and compiler modules are unchanged.

## Input protocol

```python
from periodic_structure import read_periodic, crystal_input, finite_structure
structure = read_periodic('/absolute/POSCAR', format='poscar')
structure.validate()
record = structure.record()
```

The frozen `PeriodicStructure` retains UTF-8 source text and its exact original
byte SHA256, source format/name and provenance, canonical lattice vectors,
origin, PBC, unit, sites, scalar cell uncertainties, symmetry declaration and
canonical source-details JSON. Lattice vectors are stored as `(a,b,c)`; a
fractional triplet maps to `origin + f0*a + f1*b + f2*c`. Canonical length unit is
angstrom. Both supported input formats describe three-dimensional periodic
cells, so PBC is explicitly `(True,True,True)` and source origin is zero. CIF
nominal vectors use a along +x, b in xy with +y and c with +z; this is an explicit
Cartesian representation of the source metric, not a reflection of sites.

Each `PeriodicSite` contains identity, explicit real element, original nominal
fractional and Cartesian coordinates, occupancy in `[0,1]`, optional fractional
and occupancy standard uncertainties, optional three direct-axis selective
motion flags, and an optional **oxidation number**. Oxidation number is not
silently equated with StructureData formal charge. Occupancy describes the
source site; a drawn glyph is a site marker, not a realization of a disordered
cell. No random selection, partial atom generation or occupancy-to-radius rule
is applied.

`record()` / `from_record()` transport literal data. They validate source byte
SHA, nominal lattice-to-site consistency, immutable fields, finite numbers and
a source-derived canonical integrity fingerprint. Unknown keys or changed
fields/fingerprints reject. The fingerprint detects accidental or replaced
records; it is not a signature authenticating a source's scientific claims.
The original fields remain visible even when display representatives wrap.

Default `PeriodicBudget`: 2 MB source, 20,000 sites, 200,000 CIF tokens, 64 loops
and 1,024 fields. Every field is a bounded positive integer; parser budgets and
CrystalGeometry budgets are separate. Tokenization is bounded by source bytes
before the mature tokenizer runs, then checked against token/loop/field limits.
Nonfinite/overflow/underflow numbers and singular or ill-conditioned cells
reject. No parser launches external programs, loads JSON code or consults files
other than the explicitly requested `read_periodic()` input.

## POSCAR / CONTCAR positions subset

```python
from periodic_structure import parse_poscar
structure = parse_poscar(raw_bytes, source_name='caller structure',
                         provenance=('Explicit source attribution',))
```

Supported: scalar positive scale; scalar negative scale interpreted as desired
absolute volume; three positive scale factors applied to Cartesian x/y/z
components of every lattice vector and Cartesian atom position. A negative
target volume uses `s=(abs(Vtarget)/abs(det(Araw)))**(1/3)` without changing the
raw cell's handedness. Direct coordinates multiply the resulting lattice;
Cartesian coordinates multiply the same effective scale factors as the cell.

The species line must contain explicit real elements. Legacy counts-only files
require a caller `species=(...)` binding; no POTCAR or comment guessing occurs.
The record notes that standalone POSCAR species names have not been checked
against a calculation's POTCAR. Positive counts, exact row counts, Direct/D or
Cartesian/C/Kartesian/K, and optional Selective dynamics are accepted. The
selective T/F flags refer to the **direct lattice axes even when Cartesian
positions were entered**, following VASP's contract. Without selective dynamics
the stored flags are `None` (not an invented constraint record). One optional
trailing exact matching element symbol per position is accepted; arbitrary
per-atom fields refuse.

The importer is intentionally positions-only. Nonempty trailing velocities,
lattice velocities, predictor-corrector state, extra coordinate frames or
unknown content reject. Unknown coordinate-mode words reject rather than using
VASP's permissive implicit Direct fallback. Coordinates outside `[0,1)` remain
unchanged in the imported scientific record.

## CIF1 P1 subset and optional runtime

Selecting CIF input makes its parser a required task dependency. With existing
installation authorization, install the missing compatible packages and continue;
an ImportError or dependency-conditioned skip does not complete CIF validation.
`requirements-scientific.txt` includes the tested parser versions and native
drawing dependencies so import, source checks and PPTX emission can run together.

```python
structure = read_periodic('/absolute/full-cell.cif', format='cif')
```

The importer uses installed Pymatgen `CifBlock` tokenization / `CifFile.from_str`;
it does not implement a STAR lexer. A small guard rejects duplicate tags,
incomplete loop rows, multiple blocks, save frames and unsupported controls
before tolerant library parsing can overwrite or truncate them. CIF2 and
non-ASCII input are outside this first subset. The tokenizer helper is a mature
library internal API; this integration was checked with the locally installed
Pymatgen version and should be retested when that library changes.

Required semantics: six numeric cell lengths/angles, explicit P1 declaration,
only identity symmetry operation if supplied, and an atom loop with label,
explicit element type, fractional x/y/z and **explicit occupancy**. Missing or
unknown `.`/`?` values reject for required scientific fields; no element is
deduced from an atom label. Aliased IT/Hermann–Mauguin/Hall declarations must
all agree with P1. Non-P1, nonidentity operations, magnetic/transformed symmetry,
Cartesian/anisotropic atom-site columns, geometry/bond categories and other
unimplemented atom-site semantics reject. Unused metadata and publication
fields remain in `source_details` rather than being silently erased.

CIF `value(digits)` standard uncertainty is retained with decimal/exponent
scaling, e.g. `0.25(3)` has SU `.03`, and `1.25(2)e-1` has SU `.002`. Cell SU and
fractional SU are scalar metadata. No covariance matrix, derived Cartesian
uncertainty or uncertainty propagation into Miller geometry is computed.
Optional explicit atom-type oxidation-number tables are retained separately;
their element and oxidation columns must share one loop. Separate loops are
never paired by row number.
No space-group search, symmetrization, coordinate rounding or automatic
asymmetric-unit expansion occurs.

Use a Python installation with Pymatgen for import. If you keep the drawing
libraries in a separate environment, set SCIENTIFIC_PYTHON and GEOMETRY_PYTHON
to their respective interpreters. Both commands default to the active Python.

```bash
"${SCIENTIFIC_PYTHON:-python}" examples/periodic_structure_cases.py \
  --write-records /absolute/new/import-records
"${GEOMETRY_PYTHON:-python}" \
  examples/build_periodic_structure_benchmark.py \
  --records-dir /absolute/new/import-records --out-dir /absolute/new/periodic-pages
```

The first command performs scientific import only; the second consumes literal
validated records and checks their source text/SHA against the supplied source
files. Optional dependency absence gives an explicit ImportError for CIF
import; POSCAR and validated record consumption remain available.

## Public adapters and source retention

`crystal_input(structure, colors, counts=(1,1,1), start=(0,0,0))` returns a
`CrystalInput` wrapper with the full periodic parent, unchanged lattice, explicit
BasisSite records, Supercell and per-site integer source-image shifts. For
display it subtracts `floor(f)` from each source fractional coordinate and
replicates that representative over the half-open integer cell domain; the
original source coordinates remain on the parent record. Coincident wrapped
sites import successfully as data but refuse this CrystalGeometry adapter,
whose current kernel cannot represent coincident disorder independently.
The kernel's 64-basis/512-cell limits are kept. Occupancy is shown in generated
site labels and retained in native leaf/source metadata, including zero values.

`finite_structure(structure, cells, bonds=..., bond_source=...)` returns a
`FinitePeriodicSelection`: complete periodic parent, finite StructureData,
finite-index/source-site/integer-cell mapping and explicit bond-source record.
The caller must supply the selected cell list and a finite explicit bond table,
including an explicitly empty table. There is no periodic distance bond search
or rod rendering. Fractional uncertainties, occupancy, selective flags and PBC
remain in the wrapper parent; a bare XYZ cannot encode them. Consumers should
retain the wrapper when using its `.structure`. Display selection and bond-table
provenance are not claims that a partially occupied site is a full atom.

```python
from scene_periodic_structure import prepare_periodic_scene, emit_periodic_scene
from crystal_geometry import Supercell, MillerPlane
plan = prepare_periodic_scene(structure, {'Na':'8D6ABE','Cl':'42A86A'},
    Supercell((2,1,1)), camera,
    planes=(MillerPlane((1,1,1),1.4,'111 level'),))
group = emit_periodic_scene(canvas, 'Imported crystal', plan)
```

To use the bundled complete VESTA elemental preset for every element present
in the explicit structure, pass `colors="vesta"`. The adapter resolves this to
an explicit element-to-hex mapping before preparing the crystal and stores that
mapping in the frozen scene record.

This is a point-glyph/X-ray diagram. Miller equation is `h·f=offset`; planes and
slices use the unchanged original scientific lattice, not a normalized cartoon
cell. Each native glyph carries the complete source site (occupancy/SU/flags,
oxidation number), cell index, display fractional/world position, unit, PBC and
source SHA. The native root carries the complete periodic record and source
image mapping. `emit_periodic_scene` deterministically reprepares the whole plan
and costs before touching Canvas, emits one native group, then verifies the
entire prior slide. Exceptions and injected success mutations restore original
recursive node identities, tags, attributes, raw text/tail and XML topology.

Explicit Scene registration uses `register_periodic_structure_scene(registry,
PreparedGeometry)`. Geometry fields are `structure` literal frozen record,
`colors`, `supercell`, `camera`, `planes`, `slices` and `style`. Existing numeric
expressions apply to display controls. Local page translation/uniform scale,
root anchor secondary preparation and native costs are supported. They do not
rewrite lattice/sites or evaluate expressions inside a scientific source
record. `default_registry` is unchanged. Perspective is deliberately refused by
this combination adapter.

## Examples and qualification

Six new native pages cover COD NaCl, an explicitly authored skew selective
POSCAR and an explicitly authored partial-occupancy/SU P1 model, each with two
camera/supercell/Miller variants. Each page combines cell, sites, Miller plane,
scientific relation, explicit source/occupancy panel and a readable source-site
table. The authored examples are not measured phases or calculated properties.

Independent tests check scale/target volume, matrix determinant, inverse
fractional conversion, source origin/unit, direct-axis constraints and malformed
sources. For COD, a separate exact rational evaluator applies all 192 archived
operations to the two asymmetric sites and compares the resulting eight sites
with the saved P1 record. The saved OOXML oracle independently decodes native
group/path transforms, actual glyph centres, half-open source replication and
Miller intersections and compares all retained scientific fields. Moved glyph,
changed occupancy and changed PBC negative probes must fail. Budgets, frozen
replacement, whole-slide mutations and Scene secondary preparation are covered.
ZIP/XML/native audit is structural evidence; **worker PowerPoint render, visual,
edit and save/reopen remain not run**. Main owns actual Office inspection and
combined regression; no full test suite was run by this worker.

## Sources and boundaries

- [VASP official POSCAR specification](https://vasp.at/wiki/POSCAR), read through Firecrawl 2026-12-04: one/three scales, negative target volume, Cartesian scaling, species authority, direct-axis selective flags and optional velocity/MD blocks.
- [IUCr CIF1 file syntax](https://www.iucr.org/what-we-do/digital-standards/cif/cif1/file-syntax) and [core dictionary](https://cif-dictionaries.iucr.org/cifdic/dichtm.php?dic=cif_core), Firecrawl 2026-12-04: quoted/semicolon values, loop syntax, nominal numeric values/SU and angstrom cell lengths.
- [Pymatgen CIF API](https://pymatgen.org/pymatgen.io.html#pymatgen.io.cif.CifFile): mature low-level parser, used without its structure inference/symmetry-expansion API.
- [COD 1000041 source](https://qiserver.ugr.es/cod/1000041.cif) and [data card / CC0 statement](https://qiserver.ugr.es/cod/1000041.html), Firecrawl 2026-12-04: NaCl record attributed to Abrahams and Bernstein (1965), [DOI 10.1107/S0365110X65002244](https://doi.org/10.1107/S0365110X65002244). The original CIF, exact license-page HTML and CC0 legal text are bundled under `examples/data/r12-*`; source JSON records URLs, exact byte hashes, citation and every expansion mapping. Original physical symmetry is **F m -3 m (225)**; the derived full eight-site P1 file is an explicit encoding, not an inferred lower symmetry or a new experiment. Source a=5.62 Å gives volume 177.504328 Å³; archived 177.5 Å³ is its stated precision. No journal PDF is redistributed.

Remaining limits: arbitrary asymmetric-unit symmetry expansion, partial PBC,
disorder rendering at coincident sites, uncertainty covariance/propagation,
CIF2/multiple STAR blocks, MD restart state, inferred bonds, periodic cylinder
geometry and precise opaque crystal visibility are outside this module.

## Bounded example-only label revision after actual PowerPoint review

The main session's actual `cod-nacl-1/2` PNGs exposed long site labels pressing
through cell and Miller edges. Source tables and import data were correct; this
visual result was not accepted as a finished professional diagram. This revision
changes only the two example files and this reference. Scientific coordinates,
cell, occupancy, camera/view, Miller geometry, runtime/Scene modules and tests
remain frozen at the accepted core commit.

```bash
"${GEOMETRY_PYTHON:-python}" -B \
  examples/build_periodic_structure_benchmark.py \
  --records-dir /absolute/import-records --out-dir /absolute/new/label-probe \
  --case cod-nacl-2 --coordinated-labels
```

The flag is explicit; the original example output path remains available without
it. The revised view prints a concise **source site ID** next to every glyph.
IDs repeat on translated periodic copies; exact per-copy cell indices,
fractional coordinates and source fields remain in each native object's
metadata. The full source coordinate/occupancy table and provenance panel stay
visible. Axis text becomes an explicit fixed list of the three scientific direct
vectors, while all plane/slice statements retain their fixed upper-left area.
No site/axis/plane scientific label is silently discarded.

R10's full automatic leader planning was tried on the unchanged dense view but
returned explicit unplaced labels; those attempts emitted no accepted diagram.
The chosen bounded alternative is caller-controlled local ID placement. It
reuses R10 `crystal_obstacles` for actual native-width grid/section/glyph ink,
plus the actual allocated title/source/table/axis/plane frames. Existing
`font_metrics` measures the concise IDs, and public `label_layout` chooses finite
local candidates. No leader solver, new kernel or scientific coordinate movement
is introduced. Unplaced or excessively distant IDs reject output. Labels use no
leader connectors; association and readability still need actual visual review,
especially for dense projected copies. This is not a claim that the full R10
automatic leader layout succeeded.

The source periodic root and leaf metadata are retained. Non-text native shape
properties are compared exactly before/after text editing, and the existing
source-to-saved-OOXML oracle still checks all scientific glyphs, cell edges,
sections and source fields. The added example verifier also reuses R10's
independent final-OOXML decoder to check actual text boxes against complete grid
and glyph ink and against other text, then checks the visible disposition and
content of **every** original scientific label source. Costs are measured from
the revised saved shapes, not assumed from a discarded annotation plan.

The main session subsequently rendered, saved and independently reopened the
revised `cod-nacl-2` probe in actual PowerPoint and accepted the concise IDs,
complete right-hand site table and external axis/section statements as a clear
improvement. This accepted finite example policy is now generated for all six
pages with `--coordinated-labels` (omit `--case`). Each revised page passes the
saved-OOXML text/grid/glyph and full-source checks, with every original scientific
label accounted for. All six prior files and failed attempts are retained.
The main session will regenerate and serially inspect the final six-page set;
worker PowerPoint render/visual/edit/save-reopen remain **not run**. The single
accepted probe and zero decoded frame collisions are not a general automatic
layout or font calibration guarantee.

### 只有 CIF，希望做出原生球棍图

已支持的严格 CIF（P1，或显式对称操作可完整校验的 CIF）可同 POSCAR 一样使用已有的**周期显示近邻**，不再将晶胞棱线冒充“棍”。例如：“把这份 CIF 画成原生可编辑的球棍图，Si–O 1.45–1.8 Å，仅晶胞内。”需要边界外的邻居，请明确写“包含跨晶胞近邻”；只给文件、没有距离范围或共价半径规则时，先确认，不假定化学成键。已有化学键表、磁结构、无序或未解决的占位不是让程序自动补齐的许可。过密投影可能在已有原生轮廓精度门槛处拒绝；未生成文件时不能宣称已绘出。

距离在完整三维晶格中以 Å 计算，原分数坐标、显式对称和原始字节保持不变。输出的是固定二维视角的可编辑原子及杆，不是可自由旋转的 CAD、真实键级或价态。用新目录交付时 `scene.record.json → source_scene.metadata.periodic_source` 保存原 CIF 科学记录，包括声明、位点、单位、显式展开信息和确切原文 SHA；单个 PPTX 仅保留来源摘要与原生对象，须留存原 CIF/完整包用于换视角或重新计算。已有模型要单独改某个原子的颜色，请先按保存的原生组/原子身份盘点，再对选定的 `ball_stick_atom` 执行已支持的 `atom_rgb` 修改；不会因此改变原子位置或重新推断连接。

### 按晶格指数观察，不把晶面当作晶向

原生晶胞点阵及有明确距离规则的原生球棍图可绑定**源晶格给出的视线**：

- `把 POSCAR 画成可编辑的原生晶胞和原子点阵，从 [1 0 1] 晶向看向原点。` 观察者位于直接晶格向量 `u a + v b + w c` 的有符号一侧。
- `把 CIF 画成可编辑的原生晶胞和原子点阵，从 (1 0 1) 晶面的正法向看向原点。` 观察者位于倒易晶格法线 `h a* + k b* + l c*` 的正侧；在三斜晶胞中这一般**不是**前例的方向。仅指定法向不添加切面；若需要切面，另说“标出 (010) 晶面”。
- 三指数可用空格/逗号分隔有符号整数；紧凑写法按单个数字拆分。常规六方轴也支持四指数（第三个指数必须为前两个之和的负值）。`[U V T W]` 的三轴系数为 `[U−T,V−T,W]`；`(h k i l)` 法线的三轴倒易系数为 `(h,k,l)`。请勿把方向族或面族直接当成唯一观察方向。

原点是观察朝向，显示时仍按既有原生版面适配；投影显示的是已输入的原子位置，不是电子衍射、实拍结构或可旋转实体。正反观察可用反号指数明确。滚转/自定屏幕上方、同时给定数值角和指数、否定或多视角请求不属于这条命令；单独的数值方位角/仰角及普通 Miller 切面保留原行为。简短执行回执列出指数、直接/倒易类型、换算角和源文件指纹；保存的原生组及场景记录保留绑定。定义见 IUCr 的 [Direction indices](https://dictionary.iucr.org/Direction_indices)、[Bravais–Miller indices](https://dictionary.iucr.org/Bravais-Miller_indices) 与 [Weber indices](https://dictionary.iucr.org/Weber_indices)。

### 只在需要时给碰撞的原子标签加引线

原生周期点阵支持明确的独立指令，例如：

```text
把 POSCAR 画成可编辑的原生晶胞和原子点阵，从 [101] 晶向看向原点，用引线错开重叠的原子标签。
```

该操作只针对**彼此碰撞的普通原子标签**，不是整页自动美化。先检查原生文字框，再按当前真实字型用 FreeType 检查带 1 逻辑像素余量的文字范围；只有空白边距相交时不调整。未要求引线，或没有碰撞，都不改变原有图。受影响文字保留原生独立文本框、位点和周期像身份；不改变晶格、原子中心、前后层次、相机、半径或占位率。

- 两枚或多枚原子位于同一观察线上时，用同一条导线标明该**投影柱**，按离观察者从近至远排列各自的文本框，例如 `[near 1/2]` 和 `[far 2/2]`。这是相机方向的深度排序，不是化学键、成键顺序或两个原子真的重合。各源位点和晶胞平移仍可区分。
- 投影相邻但有不同中心时，标签各用各的引线。若两个真实不同的中心坍缩到同一原生绘图刻度、深度不能区分、源标签为未验证的复杂字形、字号或字体无法测量、预算或布局空间不足，则拒绝此候选，不挪动或删除原子。
- 限定在一个新页面的固定正交点阵内，不支持任意缩放/平移后的局部重排、球棍遮挡标签或保证跨机器字形完全相同。复用晶体墨迹足迹、FreeType 字型测量和有限指南针候选；文字框避开原子、其他标签和晶胞/截面轮廓，引线可穿过记录在案的 X 射线网格，不可穿过其他原子或标签。仅处理至多 64 个显示位点、24 个碰撞标签、16 条导线和 192 个原始图元。优先真实 Arial，其余使用已安装的明确无衬线后备，图内记录实际字型及指纹。
- 简短回执说明移动的标签数、原子未移动和 `live_attachment: false`。导线是可编辑的固定视角原生路径，**不是**会在手动拖动标签后自行重连的连线；改变视角或重新排版请从原结构再次运行并检查最终图。

### 从有坐标的 CIF / POSCAR 指定截面层位

“标注 (002) 晶面，分数层位 0.25”表示 **2·fz=0.25**（fz=0.125），不会把指数约成 (001)。只写“标注 (110) 晶面”则保留原有示意位置。要两条原生边界及位点归属，可说：“标注 (110) 晶体切层，分数层位 0.3 到 0.6，圈出层内原子”。成员条件是 **0.3 ≤ h·f ≤ 0.6**，不是沿法线的 Å/nm 距离。支持明确、可无损编码成所用十进制数的层位（如 1/4）；不作任意 1/3 截断或测量精度推断。非原始指数、负指数和显式超胞平移保留。每个区间须独立绑定 (hkl) 并与超胞有两块可投影的有限面积截面。这里是半透明 X-ray 注释，不删除层外原子、不生成表面终止或新 slab 结构。

对于间隔成员，使用解析后的源分数坐标的十进制表示和整数晶胞平移，不靠扩大容差把紧邻但在界外的位点算进去。两边界和每个位点的归属索引保存在原生形状元数据，多重命中只画一个圈；圈、边界与原子位点可单选。重新定义切层请修改源请求再生成；手工拖动一块边界不会动态重算成员。普通点阵、未指定层位的晶面不另外加圈。相机可能重新适配页面以容纳新的原生标注；源分数/世界坐标不为排版移动。

### 固定视角球棍图：元素配色和保存后的显示原子改色

有真实 CIF/POSCAR 坐标时，可把配色、可选改色要求写成独立分句。例如：

> 请把这份 CIF 画成原生球棍图，Si–O 1.45–1.8 Å，仅晶胞内，使用 Jmol 元素配色，保留按显示编号单独改原子基色。

支持当前工具的 Jmol、CPK 和 VESTA 元素色表。只替换球体基色，不改变原有显示半径、相机、材质、光照、深度裁切、示意连接和距离规则。不指定配色即保留旧默认；不根据元素颜色推断价态。VESTA 指本工具已有配色（含其 C/H/O 显示约定），不是另一个程序的像素复刻。

只有生成时明确保留单原子基色编辑，才会写入可重放的原生球面记录（最多 32 个显示原子，原有记录大小限制仍适用）。把保存的 PPTX 作为唯一输入，另存新副本：
> 只把第1页“distance-contacts”内的第2号原子的基色改为 #704694。

这里的 **2 是显示编号**，不是 CIF 原始行号或源位点编号。场景记录的 `cell_image_map` 用“显示编号 → 展开位点、整数晶胞像平移”区分同位点的多个显示像；只改所选显示像，不批量改等价位点。原子或圆柱已被手工更改、记录不匹配时不强行重放。不包含自由旋转模型或真实化学键推断。

### Literal site identities in editable crystal labels

An imported CIF `_atom_site_label` is an identifier, not a formula. Native crystal
point labels and the optional fixed-view site callouts preserve its printable
ASCII punctuation (for example `M_{ap}` and `V_RHE`); a symmetry-generated image
suffix, when present, retains its existing meaning. User-authored crystal text
outside file-bound site labels still uses its usual scientific formatting.
A named one-run label may receive an explicit display-text replacement on a
saved copy; that does not rename the source site or move its point. Existing
scientifically formatted/multi-run labels are not automatically repaired, and
a fixed-view leader is not a live connector.

**显式数值视角。** 给可编辑的 CIF/POSCAR 图指定 `azimuth 129 degrees, elevation −24 degrees` 或 `方位角（azimuth）129°，仰角（elevation）−24°`，两者都使用当前渲染路径既有的固定视角约定。正负号是有方向的，不用默认的 35° 方位代替已写出的角度。不指定的分量保留原默认值；范围、否定选择或冲突角请先改写成单个明确的度数。这里不指定滚转、屏幕新基准、倒易方向或可交互旋转；不修改源晶格与位点。
