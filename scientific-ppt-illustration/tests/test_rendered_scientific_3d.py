import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from rendered_scientific_3d import render_scientific_3d_png
from scene_compiler import SceneCompiler


def cube_text():
    # A bounded 3x3x3 scalar field with a positive central isosurface.
    values = []
    for i in range(3):
        for j in range(3):
            for k in range(3):
                values.append(str((i - 1) ** 2 + (j - 1) ** 2 + (k - 1) ** 2))
    return "\n".join([
        "cube field", "generated regression", "0 0 0 0", "3 1 0 0",
        "3 0 1 0", "3 0 0 1", *values,
    ])


def test_scientific_3d_mixes_atoms_connections_and_isosurface(tmp_path):
    result = render_scientific_3d_png([
        {"kind": "atoms", "atoms": [
            {"key": "A", "xyz": [0, 0, 0], "radius": .25, "color": "7A8790"},
            {"key": "B", "xyz": [1.4, 0, 0], "radius": .20, "color": "D17A3A"},
        ]},
        {"kind": "connections", "connections": [
            {"a": "A", "b": "B", "order": 1, "radius": .05}
        ]},
        {"kind": "orbital", "cube_text": cube_text(), "levels": [1.5],
         "colors": ["#6A9BCB"], "field_role": "caller-declared orbital-like field"},
    ], tmp_path / "mixed.png", width=480, height=360)
    assert result["backend"] == "PyVista/VTK"
    assert [row["kind"] for row in result["layers"]] == ["atoms", "connections", "orbital"]
    assert Path(result["path"]).is_file()


def test_scene_registers_unified_scientific_3d_adapter():
    assert "rendered_scientific_3d" in SceneCompiler().registry.kinds


def test_scene_compiles_unified_scientific_3d_as_one_picture():
    scene = {
        "schema_version": 1,
        "page": {"width": 600, "height": 450},
        "objects": [{
            "id": "mixed", "type": "rendered_scientific_3d",
            "geometry": {"x": 20, "y": 20, "width": 560, "height": 400,
                         "render_width": 360, "render_height": 260,
                         "camera": {"position": [1, -4, 3], "focal_point": [0, 0, 0],
                                    "up": [0, 0, 1], "parallel_scale": 1.3},
                         "layers": [{"kind": "atoms", "atoms": [
                             {"key": "A", "xyz": [0, 0, 0], "radius": .2, "color": "7A8790"}
                         ]}]},
        }],
    }
    compiled = SceneCompiler().compile(scene)
    assert compiled.objects["mixed"]._element.tag.endswith("pic")


def test_pbr_environment_and_front_atom_occlude_back_atom(tmp_path):
    from PIL import Image
    from scientific_lighting import albedo, finish
    import pytest

    assert albedo("#808080") == pytest.approx((.21586,)*3, abs=1e-4)
    assert finish("metal")["metallic"] > finish("ceramic")["metallic"]
    with pytest.raises(ValueError):
        finish({"metallic": -1, "roughness": .3})
    view = dict(position=[0, 0, 5], focal_point=[0, 0, 0], up=[0, 1, 0], parallel_scale=1.15)
    scene = [dict(kind="atoms", material=material, atoms=[dict(xyz=[0, 0, z], radius=r, color=rgb)])
             for z, r, rgb, material in ((.62, .4, "D13D26", "ceramic"), (-.25, .8, "225ED1", "metal"))]
    settings = dict(camera=view, width=256, height=256, lighting={"environment": .8})
    for i, layers in enumerate((scene, list(reversed(scene)))):
        result = render_scientific_3d_png(layers, tmp_path/f"order{i}.png", **settings)
        assert result["lighting"]["ssao"]
        with Image.open(result["path"]) as image:
            red, _, blue = image.getpixel((128, 128))[:3]
            assert red > blue
            red, _, blue = image.getpixel((62, 128))[:3]
            assert blue > red
    scene[0]["atoms"][0]["opacity"] = .4
    report = render_scientific_3d_png(scene, tmp_path/"clear.png", **settings)
    assert report["lighting"]["translucent"] and not report["lighting"]["ssao"]
    assert report["lighting"]["depth_peeling"] or any(
        "peeling" in note for note in report["lighting"]["notes"])
    with Image.open(tmp_path/"order0.png") as a, Image.open(tmp_path/"clear.png") as b:
        assert a.getpixel((128, 128)) != b.getpixel((128, 128))


def test_explicit_connections_and_repeated_contours(tmp_path):
    from rendered_scientific_3d import _connection_rows
    import pytest
    layer = {"kind": "connections", "connections": [{"a": [0, 0, 0], "b": [1, 0, 0]}]}
    assert _connection_rows(layer, [])[0][:2] == ((0., 0., 0.), (1., 0., 0.))
    with pytest.raises(ValueError, match="integer order"):
        _connection_rows({"connections": [dict(layer["connections"][0], order=1.5)]}, [])
    with pytest.raises(ValueError, match="unique"):
        _connection_rows(layer, [dict(key="a", xyz=[0, 0, 0])]*2)
    from PIL import Image
    # The same contour appears at two origins. Both must survive registration.
    cube = cube_text()
    layers = [dict(kind="isosurface", levels=[.6], cube_text=cube.replace("0 0 0 0", origin),
                   opacity=1, colors=[color]) for origin, color in
              [("0 -5 0 0", "#DA403D"), ("0 5 0 0", "#306BDC")]]
    out = tmp_path/"surfaces.png"
    render_scientific_3d_png(layers, out, width=480, height=260, lighting={})
    with Image.open(out) as image:
        pixels = list(image.convert("RGB").getcolors(maxcolors=image.width*image.height))
        assert sum(n for n, (r, _, b) in pixels if r > b+40) > 50
        assert sum(n for n, (r, _, b) in pixels if b > r+40) > 50
