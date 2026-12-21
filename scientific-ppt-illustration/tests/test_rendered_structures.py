import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from periodic_structure import parse_poscar
from rendered_structures import (
    render_adsorption_png,
    render_coordination_polyhedra_png,
    render_periodic_png,
)
from scene_compiler import SceneCompiler


def periodic():
    return parse_poscar("""SiO2 test
1.0
3 0 0
0 3 0
0 0 3
Si O
1 2
Direct
0 0 0
0.5 0.5 0.5
0.25 0.25 0.25
""", source_name="fixture-poscar")


def test_periodic_renderer_keeps_explicit_replicas_and_cell(tmp_path):
    result = render_periodic_png(periodic(), tmp_path / "periodic.png", counts=(2, 1, 1))
    assert result["kind"] == "periodic"
    assert result["site_replicas"] == 6
    assert result["show_cell"] is True
    assert Path(result["path"]).is_file()


def test_periodic_renderer_supports_explicit_bonds_axes_and_labels(tmp_path):
    result = render_periodic_png(
        periodic(), tmp_path / "periodic-annotated.png", counts=(1, 1, 1),
        bonds=[["Si1", "O2"], {"a": "Si1", "b": {"site": "O3", "shift": [0, 0, 0]}, "order": 2}],
        labels=True, show_axes=True,
    )
    assert result["bonds"] == 2
    assert result["labels"] == 3
    assert result["show_axes"] is True


def test_coordination_renderer_requires_declared_faces(tmp_path):
    poly = {"vertices": [[0, 0, 1], [1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0], [0, 0, -1]],
            "faces": [[0, 1, 2], [0, 2, 3], [0, 3, 4], [0, 4, 1],
                      [5, 2, 1], [5, 3, 2], [5, 4, 3], [5, 1, 4]]}
    result = render_coordination_polyhedra_png([poly], tmp_path / "poly.png")
    assert result["polyhedra"] == 1
    with pytest.raises(ValueError, match="faces"):
        render_coordination_polyhedra_png([{"vertices": poly["vertices"]}], tmp_path / "bad.png")


def test_adsorption_renderer_preserves_contact_semantics(tmp_path):
    atoms = [{"key": "Ag", "xyz": [0, 0, 0], "radius": .5, "role": "support"},
             {"key": "site", "xyz": [0, 0, .7], "radius": .3, "role": "site"},
             {"key": "CO", "xyz": [0, 0, 1.4], "radius": .25, "role": "adsorbate"}]
    result = render_adsorption_png(atoms, [["Ag", "site", "contact"], ["site", "CO", "bond"]],
                                   tmp_path / "adsorption.png")
    assert result["connections"] == 2
    assert result["limits"][0] == "explicit roles and contacts"


def test_adsorption_renderer_exposes_differentiated_connection_kinds(tmp_path):
    atoms = [
        {"key": "support", "xyz": [0, 0, 0], "radius": .5, "role": "support"},
        {"key": "site", "xyz": [0, 0, .7], "radius": .3, "role": "site"},
        {"key": "ads", "xyz": [0, 0, 1.4], "radius": .25, "role": "adsorbate"},
        {"key": "probe", "xyz": [.7, 0, 1.4], "radius": .20, "role": "adsorbate"},
    ]
    result = render_adsorption_png(
        atoms,
        [["support", "site", "surface_bond"], ["site", "ads", "coordination"],
         ["ads", "probe", "weak_contact"]],
        tmp_path / "typed-adsorption.png",
    )
    assert result["connection_kinds"] == {"coordination": 1, "surface_bond": 1, "weak_contact": 1}


def test_scene_ir_registers_all_three_rendered_structure_adapters():
    compiler = SceneCompiler()
    assert {"rendered_periodic_structure", "rendered_coordination_polyhedra", "rendered_adsorption"} <= set(compiler.registry.kinds)


def test_scene_ir_compiles_periodic_polyhedron_and_adsorption_images():
    poly = {"vertices": [[0, 0, 1], [1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0], [0, 0, -1]],
            "faces": [[0, 1, 2], [0, 2, 3], [0, 3, 4], [0, 4, 1],
                      [5, 2, 1], [5, 3, 2], [5, 4, 3], [5, 1, 4]]}
    atoms = [{"key": "support", "xyz": [0, 0, 0], "radius": .5, "role": "support"},
             {"key": "adsorbate", "xyz": [0, 0, 1], "radius": .2, "role": "adsorbate"}]
    common = {"x": 10, "y": 10, "width": 300, "height": 240, "render_width": 320, "render_height": 240}
    scene = {"schema_version": 1, "page": {"width": 900, "height": 700}, "objects": [
        {"id": "periodic", "type": "rendered_periodic_structure", "geometry": {
            **common, "structure": periodic().record(), "counts": [1, 1, 1]}},
        {"id": "poly", "type": "rendered_coordination_polyhedra", "geometry": {
            **common, "x": 320, "polyhedra": [poly]}},
        {"id": "ads", "type": "rendered_adsorption", "geometry": {
            **common, "x": 630, "atoms": atoms, "connections": [["support", "adsorbate", "contact"]]}},
    ]}
    compiled = SceneCompiler().compile(scene)
    assert tuple(compiled.objects) == ("periodic", "poly", "ads")
    assert all(obj._element.tag.endswith("pic") for obj in compiled.objects.values())
