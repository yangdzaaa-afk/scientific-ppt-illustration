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
