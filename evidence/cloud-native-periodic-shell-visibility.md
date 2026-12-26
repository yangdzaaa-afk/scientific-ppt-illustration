# Default-view periodic shell: native geometry check

Cloud Linux, baseline bbfd26f196eda021f86aab5dc367ab957274af04. Synthetic shifted rocksalt,
not a measured structure. Na and Cl occupy (.30,.30,.30) and (.80,.80,.80) in
the primitive lattice (0,a,a), (a,0,a), (a,a,0), a=2.82 Å. Source SHA-256
a4c259fcf5fc54e2fb05a6ab6d615e4cb8beab43fccd5f9c0dd9004a248205c3.
Request: 把 POSCAR 画成原生球棍图，Na–Cl 2.80–2.82 Å，包含跨晶胞近邻.
The unified CLI received the POSCAR with execute and a fresh output directory.
No camera override. These distance-selected rods do not establish bond order.

The baseline constructed the full set of periodic contacts but rejected export
with a non-area visibility result. For strand 1, repeated overlay left a
GeometryCollection containing three visible polygons (56.562, 59.538 and
128.806 square display units) and a zero-area line 3.607 units long. Where
the overlap is *one connected polygon* and front depth is resolved, clipping
the visible back subset directly by the front footprint avoids intersecting
the same edge a second time. Multi-component overlaps keep their per-component
depth decisions. Mixed-dimensional input and native island-loss checks stay strict.

After just the clipping change the independent world-ray check already matched
all 15,648 checked samples, but the existing 8-unit RGB model-error target did
not pass (8.366). Additional native colour stations are now used only in
under-resolved transverse shading intervals. Stop budgets and the acceptance
target did not change. On this case the saved cylinders gained four stops.

| Camera (azimuth, elevation) | Native rods / displayed atoms | Ray samples / wrong | Boundary-excluded | Worst RGB residual |
|---|---:|---:|---:|---:|
| Default (35°, 25°) | 12 / 14 | 15,648 / 0 | 304 | 6.777 |
| Explicit (20°, 15°) | 12 / 14 | 6,047 / 0 | 261 | 6.948 |

Oracle: independent source-world rays versus decoded OOXML paths at 2 display-unit
steps, excluding the established 0.09-unit boundary band. Zero source-geometry
residual. The explicit-view control retained identical native shape transforms,
geometry and paint XML compared with bbfd26f. This is finite sampling, not
an all-view proof. No source-coordinate or camera changes, no embedded media.
A named atom recolour through the unified entry changed only the target group
in slide1.xml; original and edited decks reopened with python-pptx and their
slide XML survived a save round trip. LibreOffice PDF/raster export was auxiliary
only; no native Windows or macOS PowerPoint session was used.

94 targeted tests across cylinder bonds, periodic contacts, ball-and-stick,
periodic solids, periodic structures and raster crystal routes, including
130 passing subtests. Controls include a U-shaped multi-component occlusion,
an unrepresentable thin island, and previous depth/unsupported-geometry cases.

Independent parent integration checks: applied this exact patch to 083b5bb after the separately released journal work. Reran both saved native XML ray/colour oracles (15,648 and 6,047 checked, zero wrong), and the same 94 tests / 130 subtests passed. No real Office host, no source-coordinate or camera changes.
