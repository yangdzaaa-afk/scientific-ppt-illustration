# SPDX-License-Identifier: MIT
"""Scene IR adapters for the unified optional VTK structure renderers."""
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RenderedScientificPayload:
    image: str
    bounds: tuple
    kind: str
    source: dict

    def cleanup(self):
        Path(self.image).unlink(missing_ok=True)

    def __del__(self):
        self.cleanup()


def _bounds(context, geometry, render_width, render_height):
    x, y = context.point(geometry["x"], geometry["y"])
    width = context.numeric(geometry["width"]) * context.scale
    height = context.numeric(geometry["height"]) * context.scale
    if width <= 0 or height <= 0:
        raise ValueError("rendered structure bounds must be positive")
    ratio = render_width / render_height
    box_ratio = width / height
    fitted_width, fitted_height = ((height * ratio, height) if box_ratio >= ratio
                                   else (width, width / ratio))
    return (x + (width - fitted_width) / 2, y + (height - fitted_height) / 2,
            x + (width + fitted_width) / 2, y + (height + fitted_height) / 2)


def _render(geometry, context, kind, function, source, PreparedGeometry):
    render_width = int(geometry.get("render_width", 1200)); render_height = int(geometry.get("render_height", 900))
    if min(render_width, render_height) < 128 or max(render_width, render_height) > 6000:
        raise ValueError("render dimensions must be between 128 and 6000 pixels")
    bounds = _bounds(context, geometry, render_width, render_height)
    with tempfile.NamedTemporaryFile(prefix="spi-scientific-", suffix=".png", delete=False) as handle:
        image = handle.name
    try:
        function(image, render_width, render_height)
    except BaseException:
        Path(image).unlink(missing_ok=True)
        raise
    return PreparedGeometry(RenderedScientificPayload(image, bounds, kind, source), bounds, 0, 1)


def register_rendered_scientific_scenes(registry, PreparedGeometry):
    def register(kind, allowed, required, prepare_image):
        def prepare(geometry, context):
            if type(geometry) is not dict or set(geometry) - allowed or not required <= set(geometry):
                raise ValueError(f"unknown or missing {kind} geometry fields")
            return prepare_image(geometry, context)

        def emit(canvas, identity, payload, style):
            if not isinstance(payload, RenderedScientificPayload) or payload.kind != kind:
                raise ValueError(f"{kind} payload is invalid")
            from rendered_structure import add_rendered_structure

            x, y, right, bottom = payload.bounds
            try:
                return add_rendered_structure(canvas, payload.image, x=x, y=y,
                                              width=right - x, height=bottom - y,
                                              name=identity)
            finally:
                payload.cleanup()
        registry.register(kind, prepare, emit)

    common = {"x", "y", "width", "height", "background", "transparent", "render_width", "render_height"}

    def periodic(geometry, context):
        from periodic_structure import PeriodicStructure
        from rendered_structures import render_periodic_png

        structure = PeriodicStructure.from_record(geometry["structure"])
        counts = tuple(int(context.numeric(v)) for v in geometry.get("counts", (1, 1, 1)))
        start = tuple(int(context.numeric(v)) for v in geometry.get("start", (0, 0, 0)))
        if any(context.numeric(v) != int(context.numeric(v)) for v in (*geometry.get("counts", (1, 1, 1)), *geometry.get("start", (0, 0, 0)))):
            raise ValueError("periodic counts and start must be integers")
        def render(path, width, height):
            render_periodic_png(structure, path, counts=counts, start=start,
                style=geometry.get("style", "vesta"), width=width, height=height,
                background=geometry.get("background", "FFFFFF"),
                transparent=bool(geometry.get("transparent", False)),
                show_cell=bool(geometry.get("show_cell", True)),
                bonds=geometry.get("bonds", ()), labels=geometry.get("labels", ()),
                show_axes=bool(geometry.get("show_axes", False)),
                axis_labels=geometry.get("axis_labels", ("a", "b", "c")),
                axis_color=geometry.get("axis_color", "D79B42"))
        source = structure.record()
        return _render(geometry, context, "rendered_periodic_structure", render, source, PreparedGeometry)

    def coordination(geometry, context):
        from rendered_structures import render_coordination_polyhedra_png

        polyhedra = geometry["polyhedra"]; atoms = geometry.get("atoms", ())
        def render(path, width, height):
            render_coordination_polyhedra_png(polyhedra, path, atoms=atoms, width=width,
                height=height, background=geometry.get("background", "FFFFFF"),
                transparent=bool(geometry.get("transparent", False)))
        return _render(geometry, context, "rendered_coordination_polyhedra", render, {"polyhedra": polyhedra, "atoms": atoms}, PreparedGeometry)

    def adsorption(geometry, context):
        from rendered_structures import render_adsorption_png

        atoms = geometry["atoms"]; connections = geometry.get("connections", ())
        def render(path, width, height):
            render_adsorption_png(atoms, connections, path, width=width, height=height,
                background=geometry.get("background", "FFFFFF"),
                transparent=bool(geometry.get("transparent", False)))
        return _render(geometry, context, "rendered_adsorption", render, {"atoms": atoms, "connections": connections}, PreparedGeometry)

    def scientific_3d(geometry, context):
        from rendered_scientific_3d import render_scientific_3d_png

        layers = geometry["layers"]
        if not isinstance(layers, (list, tuple)) or not layers:
            raise ValueError("rendered_scientific_3d layers must be nonempty")
        def render(path, width, height):
            report = render_scientific_3d_png(layers, path, width=width, height=height,
                background=geometry.get("background", "FFFFFF"),
                transparent=bool(geometry.get("transparent", False)), camera=geometry.get("camera"),
                lighting=geometry.get("lighting"))
            source["lighting"] = report["lighting"]
        source = {"layers": layers, "camera": geometry.get("camera")}
        return _render(geometry, context, "rendered_scientific_3d", render,
                       source, PreparedGeometry)

    register("rendered_periodic_structure", common | {"structure", "counts", "start", "style", "show_cell", "bonds", "labels", "show_axes", "axis_labels", "axis_color"}, {"structure", "x", "y", "width", "height"}, periodic)
    register("rendered_coordination_polyhedra", common | {"polyhedra", "atoms"}, {"polyhedra", "x", "y", "width", "height"}, coordination)
    register("rendered_adsorption", common | {"atoms", "connections"}, {"atoms", "x", "y", "width", "height"}, adsorption)
    register("rendered_scientific_3d", common | {"layers", "camera", "lighting"}, {"layers", "x", "y", "width", "height"}, scientific_3d)
