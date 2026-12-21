# SPDX-License-Identifier: MIT
"""Reproduce the published-coordinate figures and a native molecular-motion example."""

import argparse
from collections import Counter
from hashlib import file_digest
from io import StringIO
import json
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import sys
import tarfile
from zipfile import ZipFile

from ase.io import read
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

sys.path.insert(
    0, str(Path(__file__).resolve().parents[3] / "scientific-ppt-illustration/scripts")
)

from adsorption_scene import Atom, draw_adsorption
from cube_data import parse_cube
from edit_native import set_semantic_metadata
from powerpoint_motion import apply as apply_motion
from pptx_primitives import Canvas, U, project
from rendered_scientific_3d import render_scientific_3d_png


INK = "183348"
MUTED = "516A7B"
ACCENT = "1D7983"
FIELD = "56B6AC"
PT = "E8A23B"
RU = "7C9DAF"
ELEMENTS = {
    1: (0.23, "DCE6EB"),
    6: (0.39, "344B5C"),
    8: (0.29, "B65A4D"),
    13: (0.33, "6592BF"),
    14: (0.33, "D7AF79"),
}

SOURCES = {
    "archive": "0915916a0d6e2306070a669d53ed5490118cec96af0f43af094e69fd38ddd1b9",
    "single": "a62c9ebd4c9e55be105b5aad5fd585a83472ceb4a02fae302e6cf809075eb369",
    "island": "1f2bea6763faf59250586d457311d6ea122c47205928c226b2b4ce1ee742f0a3",
}
DENSITY_LEVEL = 0.025
VIEWS = (
    (
        "hbpar1",
        "Hydrophobic face",
        (7, 29, 306),
        (86, 79, 104),
        (24, -28, -20),
        (0, 0, -1),
    ),
    (
        "hlpar1",
        "Hydrophilic face",
        (22, 6, 27),
        (85, 78, 84),
        (-24, -28, 20),
        (0, 0, 1),
    ),
)


def text(canvas, name, label, x, y, w, h, pt, *, color=INK, bold=False, center=False):
    shape = canvas.text(name, label, x, y, w, h, pt, color)
    tf = shape.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = False
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER if center else PP_ALIGN.LEFT
    for run in p.runs:
        run.font.bold = bold
    return shape


def heading(canvas, title, subtitle):
    text(canvas, "Title", title, 43, 20, 1115, 59, 29, bold=True)
    text(canvas, "Subtitle", subtitle, 45, 84, 1110, 32, 15, color=MUTED)
    canvas.rect("Section rule", 45, 129, 1110, 2, "D8E7EA")


def footer(canvas, line):
    canvas.rect("Source rule", 46, 600, 1108, 1, "D8E7EA")
    text(canvas, "Source", line, 46, 614, 1108, 32, 11, color=MUTED)


def hash_file(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _cube_from_archive(zipped, prefix):
    member = zipped.getmember(f"example_12_01/{prefix}_rho.cube")
    if not member.isfile() or member.size > 64_000_000:
        raise ValueError("Expected the named Gaussian Cube file")
    with zipped.extractfile(member) as stream:
        raw = stream.read()
    return parse_cube(
        raw.decode("ascii"),
        source_name=member.name,
        scalar_unit="e bohr^-3",
        max_voxels=5_000_000,
    )


def local_geometry(cube, start, counts):
    """Move only periodic image representatives, keeping the source atom IDs."""
    rows, adsorbate = [], []
    for serial, atom in enumerate(cube.atoms, 1):
        i, j, k = cube.world_to_index(atom.position)
        index = (i, j, k if k >= start[2] else k + cube.counts[2])
        if not all(
            a <= p < a + n for p, a, n in zip(index, start, counts, strict=True)
        ):
            continue
        xyz = cube.index_to_world(index)
        radius, color = ELEMENTS[atom.atomic_number]
        key = f"atom-{serial}"
        rows.append({"key": key, "xyz": xyz, "radius": radius, "color": color})
        # Only the six carbon atoms are present in the adsorbed benzene.
        if atom.atomic_number == 6:
            adsorbate.append((key, xyz))
    if len(adsorbate) != 6:
        raise ValueError("The display window must contain the whole benzene ring")
    pairs = [
        {"a": a, "b": b, "color": "344B5C", "radius": 0.073}
        for i, (a, x) in enumerate(adsorbate)
        for b, y in adsorbate[i + 1 :]
        if 1.30 < dist(x, y) < 1.51
    ]
    if len(pairs) != 6:
        raise ValueError(
            "Published C positions do not give the expected six ring edges"
        )
    return rows, pairs


def density_panels(archive, output):
    canvas = Canvas()
    heading(
        canvas,
        "Benzene adsorption on kaolinite",
        "Published DFT geometries and co-registered SCF electron density",
    )
    rendered = []
    with tarfile.open(archive, "r:xz") as zipped:
        for i, (prefix, title, start, counts, offset, up) in enumerate(VIEWS):
            field = _cube_from_archive(zipped, prefix)
            crop = field.window(start, counts, periodic_axes=(2,))
            atoms, links = local_geometry(field, start, counts)
            center = crop.index_to_world(tuple((n - 1) / 2 for n in counts))
            camera = {
                "position": [a + b for a, b in zip(center, offset, strict=True)],
                "focal_point": center,
                "up": up,
                "parallel_scale": 6.10,
            }
            image = output / f"{prefix}-density.png"
            result = render_scientific_3d_png(
                [
                    {"kind": "atoms", "atoms": atoms},
                    {"kind": "connections", "connections": links},
                    {
                        "kind": "isosurface",
                        "cube": crop,
                        "levels": [DENSITY_LEVEL],
                        "field_role": "total SCF electron (pseudo-)density",
                        "colors": "#" + FIELD,
                        "opacity": 0.29,
                    },
                ],
                image,
                width=1420,
                height=1070,
                camera=camera,
                max_faces=300_000,
            )
            result["path"] = image.name
            rendered.append(result)
            x = 47 + 565 * i
            text(
                canvas,
                f"{prefix} panel",
                f"{chr(97 + i)}   {title}",
                x + 6,
                138,
                540,
                43,
                20,
                bold=True,
            )
            pic = canvas.slide.shapes.add_picture(
                str(image), (x + 8) * U, 179 * U, width=520 * U
            )
            pic.name = f"{prefix} geometry + electronic field"
            del field, crop
    canvas.rect("Panel separator", 596, 173, 1, 377, "DFEBEE")
    for i, (name, col) in enumerate(
        (
            ("C", "344B5C"),
            ("O", "B65A4D"),
            ("Si", "D7AF79"),
            ("Al", "6592BF"),
            ("H", "DCE6EB"),
        )
    ):
        x = 51 + i * 66
        canvas.ellipse(f"{name} legend dot", x, 569, 16, 16, col, "9BB2BB", 0.25)
        text(canvas, f"{name} legend", name, x + 23, 561, 38, 31, 12)
    canvas.ellipse("Density legend dot", 410, 569, 16, 16, FIELD)
    text(
        canvas,
        "Density legend",
        "SCF density isosurface  0.025 e bohr⁻³",
        433,
        561,
        655,
        31,
        12,
    )
    footer(
        canvas,
        "Critic2 example 12.01 · Quantum ESPRESSO pp.x · Local grid windows at a common scale",
    )
    canvas.save(output / "adsorption-density.pptx")
    return rendered


def ru_structure(path):
    """Read the first, explicitly named CIF block without combining intermediates."""
    source = Path(path).read_text(encoding="utf-8-sig")
    sections = re.split(r"(?m)^# CRYSTAL DATA\s*-\s*", source)
    selected = next(
        (s for s in sections[1:] if s.splitlines()[0].strip() == "Bare structure"), None
    )
    if selected is None:
        raise ValueError("Published supplement is missing its Bare structure section")
    start = re.search(r"(?m)^data_\S+", selected)
    if not start:
        raise ValueError("Missing CIF data block")
    # The source marks identity-only symmetry with a redundant crystal-system
    # hint. ASE can use the explicit P1 symbol and its identity operation.
    cif = re.sub(r"(?m)^_symmetry_cell_setting\s+.*\n", "", selected[start.start() :])
    return read(StringIO(cif), format="cif", index=0)


def pt_panels(single, island, output):
    from ase import Atoms

    canvas = Canvas()
    heading(
        canvas,
        "Isolated Pt and a Pt island on Ru",
        "Published slab coordinates for the Ru nanoparticle catalyst study",
    )
    evidence = []
    for i, (path, title, expected) in enumerate(
        ((single, "Isolated Pt on Ru", 1), (island, "Pt island on Ru", 45))
    ):
        model = ru_structure(path)
        elements = Counter(model.get_chemical_symbols())
        if elements["Pt"] != expected or elements["Ru"] != 90:
            raise ValueError("Unexpected metal count in the published slab")
        # Display the metal substructure in the published unit cell. H/O
        # records are retained in the source and omitted in both panels.
        metal = [
            idx
            for idx, el in enumerate(model.get_chemical_symbols())
            if el in {"Pt", "Ru"}
        ]
        atoms = []
        for idx in metal:
            x, y, z = model.positions[idx]
            el = model[idx].symbol
            atoms.append(
                Atom(
                    f"{el}{idx + 1}",
                    (x - 6.75, z - 5.1, 6.40 - y),
                    0.73 if el == "Pt" else 0.66,
                    PT if el == "Pt" else RU,
                    "site" if el == "Pt" else "support",
                )
            )
        center = 320 + 555 * i
        panel = draw_adsorption(
            canvas,
            title,
            atoms,
            [],
            origin=(center, 365),
            scale=20.5,
            source=f"{Path(path).name}: Bare structure",
            azimuth=20,
            elevation=22,
            matte=True,
        )
        positions = [project(a.xyz, 20, 22, (center, 365), 20.5)[:2] for a in atoms]
        if not all(
            57 + 555 * i <= x <= 584 + 555 * i and 192 <= y <= 547 for x, y in positions
        ):
            raise ValueError("A projected atom exceeds the panel bounds")
        text(
            canvas,
            f"Panel {i + 1}",
            f"{chr(97 + i)}   {title}",
            54 + 556 * i,
            139,
            530,
            45,
            21,
            bold=True,
        )
        text(
            canvas,
            f"Count {i + 1}",
            f"{expected} Pt · 90 Ru",
            52 + 555 * i,
            531,
            527,
            36,
            14,
            color=MUTED,
            center=True,
        )
        set_semantic_metadata(
            panel.group,
            {
                "id": f"pt-ru-{expected}",
                "source": hash_file(path),
                "displayed_atoms": len(metal),
            },
        )
        displayed = Atoms(
            symbols=[model[j].symbol for j in metal], positions=model.positions[metal]
        )
        displayed.write(output / f"pt-{expected}-ru-display.xyz")
        evidence.append(
            {
                "source_sha256": hash_file(path),
                "full_composition": dict(elements),
                "displayed_indices_one_based": [j + 1 for j in metal],
                "camera": [20, 22],
                "pixels_per_angstrom": 20.5,
            }
        )
    canvas.rect("Panel separator", 597, 190, 1, 362, "DFEBEE")
    for x, col, name in ((52, PT, "Pt"), (116, RU, "Ru")):
        canvas.ellipse(f"{name} sample", x, 576, 16, 16, col)
        text(canvas, f"{name} legend", name, x + 22, 569, 40, 28, 12)
    text(
        canvas,
        "Display scope",
        "Metal sites shown · H and O omitted in both slab views",
        185,
        567,
        958,
        30,
        12,
        color=MUTED,
    )
    footer(
        canvas,
        "Poerwoprajitno et al. · Nature Catalysis (2022) · Supplementary Data 1 and 2 · 10.1038/s41929-022-00756-9",
    )
    canvas.save(output / "pt-ru-site-comparison.pptx")
    return evidence


def molecular_motion(output):
    canvas = Canvas()
    heading(
        canvas,
        "An adsorbate moving between surface sites",
        "Illustrative CO displacement on a model surface",
    )
    # One editable group for geometry and one for the rigid adsorbate.
    support = []
    for row in range(3):
        for j in range(13):
            x = (j - 6) * 1.02 + 0.51 * (row % 2)
            support.append(
                Atom(f"Ru-{row}-{j}", (x, 0, (row - 1) * 0.84), 0.49, RU, "support")
            )
    draw_adsorption(
        canvas,
        "Model surface",
        support,
        [],
        origin=(596, 409),
        scale=71,
        azimuth=0,
        elevation=31,
        matte=True,
        source="Illustrative lattice",
    )
    for i, x in enumerate((317, 874)):
        canvas.ellipse(
            f"Site {i + 1} marker", x - 9, 415, 18, 18, "FFFFFF", "1D7983", 2.2
        )
        text(
            canvas,
            f"Site {i + 1} label",
            f"Site {chr(65 + i)}",
            x - 88,
            485,
            176,
            38,
            17,
            color=ACCENT,
            bold=True,
            center=True,
        )
    molecule = draw_adsorption(
        canvas,
        "CO molecular group",
        [
            Atom("C", (0, 0, 0), 0.32, "40586A", "adsorbate"),
            Atom("O", (0, 1.06, 0), 0.38, "BD5547", "adsorbate"),
        ],
        [("C", "O", "bond")],
        origin=(317, 353),
        scale=70,
        azimuth=0,
        elevation=16,
        matte=True,
        source="Illustrative rigid group",
    )
    set_semantic_metadata(molecule.group, {"id": "model-co", "role": "adsorbate"})
    footer(canvas, "Model coordinates and playback timing are illustrative.")
    source = output / "molecular-motion-source.pptx"
    canvas.save(source)
    px_mm = U / 36000
    points = [
        [x * px_mm, y * px_mm]
        for x, y in [(0, 0), (110, -42), (230, -64), (340, -64), (465, -39), (557, 0)]
    ]
    request = [
        {
            "slide": 1,
            "semantic_id": "model-co",
            "points_mm": points,
            "seconds": 2.8,
            "delay": 0.65,
            "trigger": "after_previous",
        }
    ]
    (output / "motion-request.json").write_text(
        json.dumps(request, indent=2) + "\n", encoding="utf-8"
    )
    revised = output / "molecular-motion.pptx"
    result = apply_motion(source, request, revised)
    with ZipFile(source) as a, ZipFile(revised) as b:
        actual = sorted(n for n in a.namelist() if a.read(n) != b.read(n))
    if actual != result["changed_parts"]:
        raise ValueError("Motion altered unrelated slide package members")
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--archive", type=Path)
    cli.add_argument("--single", type=Path)
    cli.add_argument("--island", type=Path)
    cli.add_argument(
        "--only",
        choices=("density", "pt", "motion"),
        nargs="+",
        default=("density", "pt", "motion"),
    )
    args = cli.parse_args()
    required = []
    if "density" in args.only:
        required.append("archive")
    if "pt" in args.only:
        required.extend(("single", "island"))
    fingerprints = {}
    for key in required:
        path = getattr(args, key)
        if path is None:
            cli.error(f"--{key} is required for the selected case")
        fingerprints[key] = hash_file(path)
        if fingerprints[key] != SOURCES[key]:
            raise ValueError(
                f"{key} download does not match the published case snapshot"
            )
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError(args.output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result = {"inputs_sha256": fingerprints}
    with TemporaryDirectory(
        dir=args.output.parent, prefix=".structure-study-"
    ) as folder:
        staged = Path(folder) / "result"
        staged.mkdir()
        if "density" in args.only:
            print("Rendering co-registered adsorption windows", flush=True)
            result["adsorption_density"] = density_panels(args.archive, staged)
        if "pt" in args.only:
            print("Preparing the editable Pt/Ru comparison", flush=True)
            result["pt_ru"] = pt_panels(args.single, args.island, staged)
        if "motion" in args.only:
            print("Authoring the PowerPoint motion path", flush=True)
            result["motion"] = molecular_motion(staged)
        (staged / "verification.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8"
        )
        if args.output.exists() or args.output.is_symlink():
            raise FileExistsError(args.output)
        staged.rename(args.output)


if __name__ == "__main__":
    main()
