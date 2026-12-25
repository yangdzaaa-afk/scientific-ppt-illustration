# SPDX-License-Identifier: MIT
"""Prepare SI plate plans without starting a renderer or loading VASP models."""

import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import vesta_plan as v


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def test_auto_groups_poscar_folders_matches_zip_names_only(tmp_path, monkeypatch):
    source = tmp_path / "input"
    members = [
        "Cu/I10/POSCAR",
        "Cu/I1/POSCAR",
        "Cu/I2/CONTCAR",
        "Ag/NO.vasp",
        "Ag/NO2.vasp",
        "__MACOSX/NO.vasp",
        "Ag/._NO.vasp",
        "Cu/I1/POSCAR.bak",
        "README.txt",
        "Cu/I3/POSCAR.exe",
    ]
    archive = tmp_path / "input.zip"
    with ZipFile(archive, "w") as z:
        for name in members:
            f = source / name
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_text("name only")
            z.write(f, name)

    def forbid(*args):
        raise AssertionError("planning unexpectedly read an archive member")

    monkeypatch.setattr(ZipFile, "read", forbid)
    jobs = []
    for src in [archive, source]:
        target = tmp_path / (src.name + ".json")
        report = v.plan(src, target, start="S031")
        job = read(target)
        assert report["matched"] == 5 and report["needs_vesta_path"]
        assert report["figures"] == {"S031": 2, "S032": 3}
        assert job["source"] == src.name
        assert [[p["label"] for p in page["panels"]] for page in job["pages"]] == [
            ["NO", "NO2"],
            ["I1", "I2", "I10"],
        ]
        jobs.append(job["pages"])
    assert jobs[0] == jobs[1]
    assert v.inventory(archive, "contcar") == ["Cu/I2/CONTCAR"]
    assert v.inventory(archive, "poscar") == ["Cu/I1/POSCAR", "Cu/I10/POSCAR"]
    assert v.inventory(archive, "vasp") == ["Ag/NO.vasp", "Ag/NO2.vasp"]


def test_mixed_poscar_contcar_never_silently_selects_or_drops_one(tmp_path):
    archive = tmp_path / "files.zip"
    with ZipFile(archive, "w") as z:
        for name in ["Cu/NO/POSCAR", "Cu/NO/CONTCAR", "Cu/NO.vesta"]:
            z.writestr(name, "")
    job = tmp_path / "pick.json"
    assert v.plan(archive, job)["models"] == 3
    assert {p["label"] for p in read(job)["pages"][0]["panels"]} == {
        "NO/POSCAR",
        "NO/CONTCAR",
        "NO.vesta",
    }
    assert v.inventory(archive, "vesta") == ["Cu/NO.vesta"]
    original = job.read_bytes()
    with pytest.raises(FileExistsError):
        v.plan(archive, job, kind="poscar")
    assert job.read_bytes() == original


def test_balanced_counts_and_26_models(tmp_path):
    for cols in range(1, 5):
        for limit in range(1, 27):
            for n in range(1, 101):
                counts = v._counts(n, limit, cols)
                assert sum(counts) == n and min(counts) > 0 and max(counts) <= limit
                assert counts == sorted(counts, reverse=True)
                assert max(counts) - min(counts) <= cols
                if limit % cols == 0:
                    assert sum(c % cols != 0 for c in counts) <= 1
    for i in range(26):
        (tmp_path / f"model-{i}.vesta").touch()
    report = v.plan(tmp_path, tmp_path / "all.json", start=31)
    assert report["figures"] == {"31": 8, "32": 6, "33": 6, "34": 6}


def test_order_csv_filters_preserves_groups_captions_and_chemistry(tmp_path):
    files = [f"\u6784\u578b-{i}.vesta" for i in range(28)]
    for name in files:
        (tmp_path / name).touch()
    order = tmp_path / "order.csv"
    groups = [8, 8, 5, 5]
    with order.open("w", encoding="utf-8-sig", newline="") as f:
        f.write("file,label,group,caption\n")
        cursor = 0
        for i, count in enumerate(groups):
            for j in range(count):
                caption = f'"Group {i}, NO_{{3}}*"' if not j else ""
                f.write(f"{files[25 - cursor]},I{j},G{i},{caption}\n")
                cursor += 1
    path = tmp_path / "job.json"
    report = v.plan(tmp_path, path, order=order, start="S31", align="bottom")
    pages = read(path)["pages"]
    assert report["unselected"] == 2 and list(report["figures"].values()) == groups
    assert [page["caption"] for page in pages] == [
        f"Group {i}, NO_{{3}}*" for i in range(4)
    ]
    assert [x["file"] for p in pages for x in p["panels"]] == files[:26][::-1]
    assert pages[1]["panels"][2]["label"] == "I2"


@pytest.mark.parametrize(
    "rows",
    [
        "file,label\n",
        "foo,label\nCu.vesta,Cu",
        "file,label\nCu.vesta,",
        "file,label\nAg.vesta,Ag",
        "file,label\nCu.vesta,Cu\nCu.vesta,Cu",
        "file,label\nCu.vesta,Cu,Ag",
        "file,label,caption\nCu.vesta,Cu,A\nB.vesta,B,B",
    ],
)
def test_ambiguous_order_rejected_before_writing(tmp_path, rows):
    (tmp_path / "Cu.vesta").touch()
    (tmp_path / "B.vesta").touch()
    csv = tmp_path / "data.csv"
    csv.write_text(rows)
    dest = tmp_path / "job.json"
    with pytest.raises(ValueError):
        v.plan(tmp_path, dest, order=csv)
    assert not dest.exists()


@pytest.mark.parametrize(
    "name",
    [
        "../A.vasp",
        "base/../A.vesta",
        "/v/POSCAR",
        "C:/test/CONTCAR",
        "dir\\A.vesta",
        "dir//A.vesta",
    ],
)
def test_unsafe_zip_member(tmp_path, name):
    with ZipFile(tmp_path / "test.zip", "w") as z:
        z.writestr(name, "data")
    if "\\" in name:
        # Windows canonicalizes separators on write. Read a foreign ZIP literally.
        p = tmp_path / "test.zip"
        p.write_bytes(p.read_bytes().replace(b"dir/A.", b"dir\\A."))
    with pytest.raises(ValueError, match="relative"):
        v.inventory(tmp_path / "test.zip")


def test_duplicate_members_explicit_filter_and_new_output(tmp_path):
    with ZipFile(tmp_path / "test.zip", "w") as z:
        z.writestr("A.vasp", "old")
        with pytest.warns(UserWarning, match="Duplicate"):
            z.writestr("A.vasp", "new")
    with pytest.raises(ValueError, match="Duplicate"):
        v.inventory(tmp_path / "test.zip")
    with pytest.raises(ValueError, match="No matching"):
        v.inventory(tmp_path / "test.zip", "vesta")
    (tmp_path / "A.vasp").touch()
    for options in (
        {"start": "S0"},
        {"start": "S"},
        {"columns": False},
        {"per_page": 27},
        {"scale": 0},
        {"width_angstrom": float("nan")},
        {"vesta": tmp_path / "A.vasp"},
    ):
        with pytest.raises(ValueError):
            v.plan(tmp_path, tmp_path / "bad.json", **options)
        assert not (tmp_path / "bad.json").exists()


def test_one_command_passes_all_drawing_options(tmp_path, monkeypatch, capsys):
    import vesta_si

    source = tmp_path / "input"
    source.mkdir()
    (source / "Cu.vesta").touch()
    (tmp_path / "VESTA.exe").touch()
    job = tmp_path / "job.json"
    seen = []

    def draw(path, output, **options):
        seen.append((path, output, options))
        assert read(path)["vesta"] == (tmp_path / "VESTA.exe").resolve().as_posix()
        return {"models": 1}

    monkeypatch.setattr(vesta_si, "build", draw)
    v.main(
        [
            str(source),
            str(job),
            "--vesta",
            str(tmp_path / "VESTA.exe"),
            "--render",
            str(tmp_path / "final"),
            "--reuse",
            str(tmp_path / "previous"),
            "--width-px",
            "1600",
            "--renderer",
            "powerpoint",
        ]
    )
    assert json.loads(capsys.readouterr().out)["drawing"] == {"models": 1}
    assert seen == [
        (
            job,
            tmp_path / "final",
            {
                "reuse": tmp_path / "previous",
                "width_px": 1600,
                "renderer": "powerpoint",
            },
        )
    ]


def test_vesta_palette_plan_and_conflicting_colors(tmp_path):
    from vesta_native import bound_colors

    src = tmp_path / "input"
    src.mkdir()
    (src / "POSCAR").write_text("placeholder")
    palette = tmp_path / "palette.json"
    palette.write_text(json.dumps({
        "schema": "scientific-ppt-semantic-palette-v1", "colors": {"Copper": "#C77E29"}
    }))
    job = tmp_path / "sub" / "job.json"
    v.plan(src, job, semantic_palette=palette, palette_element=["Cu=Copper"])
    cfg = read(job)
    assert bound_colors(cfg, job.parent) == {"Cu": "#C77E29"}
    with pytest.raises(ValueError, match="Conflicting"):
        bound_colors(dict(cfg, element_colors={"Cu": "#AABBCC"}), job.parent)
    with pytest.raises(ValueError, match="Unknown palette"):
        v.plan(src, tmp_path / "bad.json", semantic_palette=palette, palette_element=["Cu=Silver"])
    assert not (tmp_path / "bad.json").exists()


def test_missing_palette_binding_produces_no_new_output_directory(tmp_path):
    src = tmp_path / "input"
    src.mkdir()
    (src / "POSCAR").write_text("placeholder")
    palette = tmp_path / "palette.json"
    palette.write_text(json.dumps({
        "schema": "scientific-ppt-semantic-palette-v1", "colors": {"Copper": "#C77E29"}
    }))
    with pytest.raises(ValueError, match="Unknown palette"):
        v.plan(src, tmp_path / "new" / "job.json", semantic_palette=palette, palette_element=["Cu=Silver"])
    assert not (tmp_path / "new").exists()
