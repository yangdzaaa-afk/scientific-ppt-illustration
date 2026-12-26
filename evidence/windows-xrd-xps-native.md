# Windows XRD and XPS verification

Development base a5878f3d7fd4ddf6eb44dd389d8900876b5e937e. Local public and synthetic fixtures only.
Frozen truth.json SHA-256 52dd0b69c566ccacbaa2c890a4aabd6aef81c3bcbceeddf60a03ce80a9c3292c.
All source hashes matched after the run. The following requests used scientific_ppt.py
with --request, --source, --execute, --allow-host and separate new .opju outputs.
These are CLI runs, not implicit Desktop selection tests.

## Synthetic powder control

> 从 XRD 原始数据自动寻峰，按内置参考卡片标注候选晶面，候选物相为 Ag，使用 Cu Kα 双线，生成 Origin 工程

Independent Bragg construction for fcc Ag, a = 4.086 Å. For each hkl use
2 asin(λ sqrt(h²+k²+l²)/(2a)) in degrees, λ = 1.54056 and 1.54439 Å.
Gaussian σ = 0.022°, amplitudes 1000/410/240/270 for 111/200/220/311,
second line at half amplitude. Grid 32–80° inclusive by 0.01°.
Add 100 + 0.3(x−start) and NumPy default_rng(81023) normal noise σ = 0.5,
round to five decimals. The 222 pair lies above the scan.

The pre-existing screening correctly counted independent reflections. The original
Origin output drew eight labels. The revised output marks four stronger peaks
and records four radiation siblings. COD-9008459 is a candidate, not confirmation.
The full CLI report and compact replay both give eight matches and four independent reflections.
Direct identify_scan controls with the same radiation and candidate follow.

| Included families | Range ° | Matches | Independent | Result |
|---|---|---:|---:|---|
| all four | 32–80 | 8 | 4 | supported |
| 111 | 32–80 | 2 | 1 | insufficient_evidence |
| all except 111 | 32–80 | 6 | 3 | tentative, strongest absent |
| all except 111 | 42–80 | 6 | 3 | supported, 111 outside |

## Public C 1s data

[Jörg Radnik, BAM, Zenodo 4986068](https://zenodo.org/records/4986068), 2021,
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). JRCNM62001a.
Provider MD5 verified for jrc620001-xps.vms (b94690976d611db573ff163d7bc07421)
and jrc620001-c1s.dat (c437b6a720e6b4eea15207b02f30e5d2).
Manually reviewed mapping, extracted and relabelled E/MS/SC as Binding Energy (eV), MS, SC.
All 251 MS values equal the intensity channel in C 1s/6, excluding transmission.
The reported residual agrees with (SC−MS)/sqrt(MS) to the table precision.
Reported E plus raw kinetic energy is 1490.09 eV throughout. Preserve the source calibration,
without deriving binding energy solely from the excitation energy.
CSV SHA-256 8acb50453cd652d635f2ba1b2d7bad5f6f573c656bc9543485c8c4527a34c5e7.

> 核查 XPS C 1s，第一列为结合能（eV），MS 为实测计数，SC 为来源拟合包络，来源基准 285.0 eV，报告实测最高点，用 Origin 原生分组叠绘，不重新分峰。

Previously routed to generic analysis. Now a grouped plot with measured maximum
2219 counts at 285.0 eV (zero-based index 159, raw kinetic energy 1205.09 eV).
No independent calibration, refit or chemical state attribution. A kinetic-energy header
with the original kinetic axis returned needs_input without an OPJU. Final parser changes
were checked against the saved live result for identical table and XPS fields.

## Native readback

Reopened disposable copies in OriginPro. Compared worksheet values elementwise with the CSVs.
Ag 4801 × 2, XPS 251 × 3, maximum absolute differences both zero.
Ag has one ungrouped line. XPS PanelData_B/C have group positions 1/2,
linked legend entries and reversed Binding Energy (eV) axis, 300.9 to 275.9 eV.
Inspected both exports. A separate Word stage used these exported images with editable
captions and text. Native Word reopened two inline images and exported a two-page PDF,
both pages visually checked. Editable curves reside in the OPJUs. No Word OLE writeback,
automatic VAMAS mapping or unattended manuscript generation is claimed.
