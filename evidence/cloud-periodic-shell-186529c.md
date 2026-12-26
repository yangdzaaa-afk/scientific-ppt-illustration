# Inclusive periodic display-contact shells — cloud reproduction
Base `186529c6458cf55a00ac7933c5badbcf96bc5e1d`. Staged Git tree (two files only, prior to release checksum regeneration): `95a759c9b2a90624ace70daecd60672ac0a256cc`. Patch SHA256: `e4dd11cd49565ac6a00db0ac513c883b580f692d0c0314182ad4817f9edbe0f5`. No push; no workstation/cluster, no remote CI. Synthetic, not experimental.

## Frozen input and exact oracle
POSCAR: primitive NaCl lattice vectors (0,a,a), (a,0,a), (a,a,0), a=2.82 Å; Na and Cl at (.30,.30,.30), (.80,.80,.80). Fractional shift of .30 relative to the equivalent origin convention (.0,.0,.0) and (.5,.5,.5). Exact decimal rational calculation on a finite [-2,2] image cube sufficient for this cutoff returns six cross-species neighbours for **each central site**, distance exactly 2.82 Å. The displayed, finite two-centre model has 14 atoms including image sites, 12 rods; these are explicitly requested distance contacts, not inferred bonds or oxidation states.

Actual CLI against frozen and patched trees, identical source and camera:
```
python scientific-ppt-illustration/scripts/scientific_ppt.py --request '把 POSCAR 画成 VESTA 风格原生球棍图，Na–Cl 2.80–2.82 Å，包含跨晶胞近邻，方位角20，仰角15' --source POSCAR --execute --output <new directory>
```
Baseline returned success but produced only 9 native rods and 11 atoms; Na had six contacts, Cl only three. After patch, still the same camera: 12 native rods, 14 atoms, exact indexed pairs matched the independent oracle. Both files have 0 picture/media parts. Native edit through unified entry changes only the requested atom 1; separate candidate reopens through python-pptx. Original POSCAR and PPTX remain unchanged. See verification.json. At both lower and upper closed boundaries two origins now give identical neighbour sets; cutoffs tightened 1e-11 Å exclude the shell. Calculation uses relative displacements, compensated sums, and an explicitly disclosed eight-local-ULP boundary comparison (at 2.82 Å about 3.55e-15 Å); this is a numerical policy, not measurement uncertainty. Does not quantize or clamp the reported lengths, alter source coordinates or choose a camera.

## Negative controls and limits
The unrelated default camera 35°/25° has a pre-existing `non-area visibility result` when the complete shell is drawn. The baseline with wide 2.80–2.84 Å and patch with nominal 2.80–2.82 Å both reject native output at that angle. Before the fix the narrow default case **looks** successful by omitting three real contacts. Do not silently remove these contacts, reorient the camera, or disable native visibility/feature preservation guards. A general renderer fix is independent follow-up work.

Square-planar control: explicit idealized Pt(II) / Br2Cl2^2− ordered schema, expected adjacent vs opposite Br and native 2− superscript, both delivered as editable groups. Changing adjacent isomer's declared tag to trans with unchanged positions is rejected without a file. No conformer or isomer inferred from the label. CLI request: 绘制 cis/trans 配位化合物，按给定配体顺序保留原生可编辑投影. Scope verifies those authored positions, charge and refusal, not arbitrary metal stereochemistry.

Four regression files (periodic display contacts, periodic structure, raster crystal route, organic biomolecules): 63 tests passed, 27 pytest subtests passed, one environment deprecation warning. This is host-free structural verification, **not** PowerPoint/Origin native application testing. No claim of rendered appearance.

## Contents
Run verify.py with python-pptx, lxml installed for portable structural verification. The saved full CLI JSONs contain the controlled input/result paths and authorization traces. Only shareable synthetic test materials included. No executable project code other than the small verifier and reviewable patch.

Independent parent verification: the packaged verifier and the same 63 tests / 27 subtests were rerun successfully on the cloud computer. The source fixture and exact indexed contact set matched. The two-code-file patch predates this evidence file and generated checksum manifest.
