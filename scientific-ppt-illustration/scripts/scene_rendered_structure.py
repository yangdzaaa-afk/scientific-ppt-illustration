# SPDX-License-Identifier: MIT
"""Scene IR adapter for the optional rendered 3-D molecular backend.

The adapter consumes the same explicit ``StructureData`` used by the native
ball-stick adapter. The molecular image is one PowerPoint picture object. A
scene can therefore combine it with native labels, arrows and panels while
keeping the structural source record in semantic metadata.
"""
from dataclasses import dataclass
from pathlib import Path
import tempfile

from structure_data import StructureData
from structure_chemistry import assert_valid_structure
from rendered_structure import RenderOptions, add_rendered_structure, render_structure_png


@dataclass(frozen=True)
class RenderedStructurePayload:
    image: str
    bounds: tuple
    source: dict
    options: RenderOptions

    def cleanup(self):
        Path(self.image).unlink(missing_ok=True)

    def __del__(self):
        # Prepared scenes can be discarded during layout re-preparation or
        # validation errors before emit. Keep those temporary renders bounded.
        self.cleanup()


def register_rendered_structure_scene(registry, PreparedGeometry, *, kind="rendered_structure"):
    def prepare(geometry, context):
        allowed = {"structure", "x", "y", "width", "height", "style", "model",
                   "chemistry", "background", "transparent", "render_width", "render_height"}
        if type(geometry) is not dict or set(geometry) - allowed:
            raise ValueError("unknown rendered structure geometry fields")
        required = {"structure", "x", "y", "width", "height"}
        if not required <= set(geometry):
            raise ValueError("rendered structure requires structure, x, y, width and height")
        structure = StructureData.from_record(geometry["structure"])
        style = geometry.get("style", "vesta")
        model = geometry.get("model", "ball-stick")
        chemistry = geometry.get("chemistry", "organic")
        if not isinstance(style, str) or not isinstance(model, str):
            raise ValueError("rendered structure style and model must be strings")
        if chemistry not in ("none", "organic", "coordination", "periodic"):
            raise ValueError("chemistry must be none, organic, coordination, or periodic")
        if chemistry != "none":
            assert_valid_structure(structure, mode=chemistry)
        x, y = context.point(geometry["x"], geometry["y"])
        width = context.numeric(geometry["width"]) * context.scale
        height = context.numeric(geometry["height"]) * context.scale
        if width <= 0 or height <= 0:
            raise ValueError("rendered structure bounds must be positive")
        render_width = int(geometry.get("render_width", 900))
        render_height = int(geometry.get("render_height", 700))
        if min(render_width, render_height) < 128 or max(render_width, render_height) > 6000:
            raise ValueError("render dimensions must be between 128 and 6000 pixels")
        background = geometry.get("background", "FFFFFF")
        if not isinstance(background, str):
            raise ValueError("render background must be a six-digit RGB string")
        options = RenderOptions(width=render_width, height=render_height,
                                background=background, transparent=bool(geometry.get("transparent", False)),
                                style=style, model=model)
        ratio = render_width / render_height
        box_ratio = width / height
        if box_ratio >= ratio:
            fitted_width, fitted_height = height * ratio, height
        else:
            fitted_width, fitted_height = width, width / ratio
        bounds = (x + (width - fitted_width) / 2, y + (height - fitted_height) / 2,
                  x + (width + fitted_width) / 2, y + (height + fitted_height) / 2)
        handle = tempfile.NamedTemporaryFile(prefix="spi-scene-", suffix=".png", delete=False)
        handle.close()
        try:
            render_structure_png(structure, handle.name, options=options)
        except BaseException:
            Path(handle.name).unlink(missing_ok=True)
            raise
        return PreparedGeometry(RenderedStructurePayload(handle.name, bounds,
                                                         structure.record(), options),
                               bounds, 0, 1)

    def emit(canvas, identity, payload, style):
        if not isinstance(payload, RenderedStructurePayload):
            raise ValueError("rendered structure payload is invalid")
        x, y, right, bottom = payload.bounds
        try:
            shape = add_rendered_structure(canvas, payload.image, x=x, y=y,
                                           width=right-x, height=bottom-y,
                                           name=identity)
        finally:
            payload.cleanup()
        return shape

    return registry.register(kind, prepare, emit)
