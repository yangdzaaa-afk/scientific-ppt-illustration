# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import vesta_si
from vesta_native import project

MODEL = b"""#VESTA_FORMAT_VERSION 3.5.4
MOLECULE
TITLE
Sample
STRUC
 1 Cu Cu1 1.0 1 2 3 1 -
 0.0 0.0 0.0 0.00
 2 Cu Cu2 1.0 3 2 3 1 -
 0.0 0.0 0.0 0.00
 0 0 0
SITET
 1 Cu1 1.2800 34 71 220 34 71 220 204 0
 2 Cu2 1.2800 34 71 220 34 71 220 204 0
 0 0 0 0
ATOMT
 1 Cu 1.2800 34 71 220 34 71 220 204
 0 0 0 0 0 0
SCENE
 1 0 0
BKGRC
 255 255 255
""".replace(b"\n", b"\r\n")


def test_exact_edit():
    assert project(MODEL) == (MODEL, {"Cu"})
    one, _ = project(MODEL, sites={"Cu1": "#FF9B00"})
    assert one == MODEL.replace(b"34 71 220 34 71 220", b"255 155 0 255 155 0", 1)
    both, _ = project(MODEL, {"Cu": "#010203"}, {"Cu2": "#F20001"})
    assert both.count(b"1 2 3 1 2 3 204") == 2
    assert b"2 Cu2 1.2800 242 0 1 242 0 1 204 0" in both
    assert project(both, {"Cu": "#010203"}, {"Cu2": "#F20001"})[0] == both


@pytest.mark.parametrize(
    "data,sites",
    [
        (MODEL, {"Cu": "#112233"}),
        (MODEL, {"Cu1": "pink"}),
        (MODEL.replace(b"Cu2", b"Cu1"), {"Cu1": "#112233"}),
        (MODEL.replace(b"2 Cu2", b"1 Cu2"), {}),
        (MODEL.replace(b"2 Cu2", b"2 Cu3"), {}),
        (MODEL.replace(b"255 255 255", b"200 200 200"), {}),
        (MODEL + b"IMPORT STRUCTURE\r\nx.cif", {}),
        (MODEL + MODEL, {}),
        (MODEL.replace(b"ATOMT", b"FOO"), {}),
        (MODEL.replace(b"0 0 0 0 0 0", b""), {}),
    ],
)
def test_unsupported(data, sites):
    with pytest.raises(ValueError):
        project(data, sites=sites)


def test_native_reuse_and_raw_styling(tmp_path, monkeypatch):
    (tmp_path / "VESTA.exe").touch()
    source = tmp_path / "inputs.zip"
    with ZipFile(source, "w") as z:
        z.writestr("one.vesta", MODEL)
        z.writestr("two.VESTA", MODEL.replace(b"Sample", b"Second"))
        z.writestr(
            "POSCAR",
            b"test\n1\n10 0 0\n0 10 0\n0 0 20\nCu\n2\nDirect\n.98 .2 .3\n.02 .2 .5\n",
        )
    job = tmp_path / "job.json"
    panels = [{"file": s, "label": s} for s in ("one.vesta", "two.VESTA", "POSCAR")]
    cfg = {
        "vesta": "VESTA.exe",
        "source": "inputs.zip",
        "width_angstrom": 34,
        "pages": [{"figure": "S1", "caption": "First", "panels": panels}],
    }
    calls = []

    def host(exe, folder, commands, last):
        opened = [Path(commands[i + 1]) for i, c in enumerate(commands) if c == "-open"]
        calls.append([p.name for p in opened])
        assert (
            commands.count("-save")
            == commands.count("-rotate_x")
            == sum(p.suffix == ".xyz" for p in opened)
        )
        for p in opened:
            if p.suffix == ".xyz":
                p.with_suffix(".vesta").write_bytes(MODEL)
            first = int(
                p.with_suffix(".vesta").read_bytes().split(b"1.2800 ")[1].split()[0]
            )
            im = Image.new("RGB", (100, 100), "white")
            im.paste((first, int(p.stem[-1]), 0), (15, 15, 70, 60))
            im.save(p.with_suffix(".png"))

    monkeypatch.setattr(vesta_si, "_host", host)

    def run(name, reuse=None):
        job.write_text(json.dumps(cfg))
        return vesta_si.build(
            job,
            tmp_path / name,
            reuse=tmp_path / reuse if reuse else None,
            renderer="direct",
            width_px=700,
        )

    original = source.read_bytes()
    run("first")
    assert calls == [["vsi_001.vesta", "vsi_002.vesta", "vsi_003.xyz"]]
    panels[0]["site_colors"] = {"Cu1": "#FF9B00"}
    result = run("second", "first")
    assert result["reused_models"] == 2
    assert calls[-1] == ["vsi_001.vesta"]
    with (
        ZipFile(tmp_path / "second/SI_Figures.pptx") as z1,
        ZipFile(tmp_path / "first/SI_Figures.pptx") as z2,
    ):
        assert [
            n
            for n in z1.namelist()
            if z1.read(n) != z2.read(n) and n.startswith("ppt/")
        ] == ["ppt/media/image1.png"]
    cfg["element_colors"] = {"Cu": "#123456"}
    run("all", "second")
    assert calls[-1] == ["vsi_003.vesta"]
    assert b"18 52 86 18 52 86" in (tmp_path / "all/vsi_003.vesta").read_bytes()
    assert run("same", "all")["reused_models"] == 3
    assert source.read_bytes() == original
    cfg["element_colors"] = {"Ag": "#123456"}
    with pytest.raises(ValueError, match="No matching"):
        run("invalid")
    assert not (tmp_path / "invalid").exists()
    cfg["rotate_zx"] = [0, 90]
    with pytest.raises(ValueError, match="orientation"):
        run("invalid")


def test_axis_pointed_at_viewer(tmp_path):
    path = tmp_path / "test.png"
    im = Image.new("RGB", (400, 300), "white")
    im.paste("gold", (100, 30, 310, 180))
    im.paste((235, 0, 0), (35, 255, 52, 257))
    im.paste((0, 235, 0), (33, 240, 35, 255))
    im.paste((0, 0, 140), (33, 255, 35, 257))
    im.save(path)
    with pytest.raises(ValueError, match="axis key"):
        vesta_si._trim(path, True)
    im.paste("black", (55, 255, 58, 260))
    im.save(path)
    assert vesta_si._trim(path, True)[1] == (100, 30, 310, 180)
