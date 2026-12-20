# SPDX-License-Identifier: MIT
"""Optional high-quality molecular rendering through PyVista/VTK.

Scientific connectivity and coordinates come only from ``StructureData``.
PyVista is imported lazily so all native PowerPoint workflows remain usable
without the rendering extra. Display radii and bond radii are style controls.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import math
from bond_layout import automatic_view, bond_offsets, bond_order_counts, screen_perpendicular


@dataclass(frozen=True)
class RenderOptions:
    width: int = 1800
    height: int = 1400
    background: str = "FFFFFF"
    transparent: bool = False
    style: str = "vesta"
    model: str = "ball-stick"
    camera_azimuth: float = 30.0
    camera_elevation: float = 20.0
    auto_orient: bool = True
    zoom: float = 1.15
    sphere_theta_resolution: int = 48
    sphere_phi_resolution: int = 48
    cylinder_resolution: int = 32
    ambient: float = 0.31
    diffuse: float = 0.72
    specular: float | None = None
    specular_power: float | None = None
    roughness: float | None = None
    metallic: float | None = None
    ssao: bool = True
    antialiasing: str = "ssaa"

    def __post_init__(self):
        if type(self.width) is not int or type(self.height) is not int or min(self.width, self.height) < 128:
            raise ValueError("render dimensions must be integers >=128")
        if self.style not in ("vesta", "jmol", "cpk", "chem3d", "soft_light"):
            raise ValueError("unsupported rendered structure style")
        if self.model not in ("ball-stick", "licorice", "spacefill"):
            raise ValueError("model must be ball-stick, licorice, or spacefill")
        if len(self.background) != 6 or any(c not in "0123456789abcdefABCDEF" for c in self.background):
            raise ValueError("background must be a six-digit RGB color")
        for name in ("camera_azimuth", "camera_elevation", "zoom", "ambient", "diffuse"):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(name + " must be finite")
        for name in ("specular", "specular_power", "roughness", "metallic"):
            if getattr(self, name) is not None and not math.isfinite(getattr(self, name)):
                raise ValueError(name + " must be finite")
        if not 0 < self.zoom <= 20 or not 0 <= self.camera_elevation <= 89:
            raise ValueError("camera zoom/elevation outside supported range")
        if not 0 <= self.ambient <= 1 or not 0 <= self.diffuse <= 1:
            raise ValueError("lighting values must be between 0 and 1")
        if self.roughness is not None and not 0 <= self.roughness <= 1 or self.metallic is not None and not 0 <= self.metallic <= 1:
            raise ValueError("PBR values must be between 0 and 1")
        if self.specular is not None and not 0 <= self.specular <= 1:
            raise ValueError("specular must be between 0 and 1")
        if self.specular_power is not None and self.specular_power <= 0:
            raise ValueError("specular_power must be positive")
        if any(type(getattr(self, name)) is not bool for name in ("transparent", "ssao", "auto_orient")):
            raise ValueError("transparent, ssao, and auto_orient must be booleans")


_STYLE = {
    "vesta": {"radius_scale": .28, "bond_radius": .052, "metallic": .02, "roughness": .34, "specular": .42, "specular_power": 34},
    "jmol": {"radius_scale": .27, "bond_radius": .046, "metallic": .08, "roughness": .27, "specular": .5, "specular_power": 36},
    "cpk": {"radius_scale": .28, "bond_radius": .045, "metallic": .04, "roughness": .32, "specular": .42, "specular_power": 30},
    "chem3d": {"radius_scale": .26, "bond_radius": .055, "metallic": .02, "roughness": .34, "specular": .45, "specular_power": 36},
    "soft_light": {"radius_scale": .27, "bond_radius": .048, "metallic": .08, "roughness": .38, "specular": .38, "specular_power": 24},
}


def _pyvista():
    try:
        import pyvista as pv
    except ImportError as exc:
        raise RuntimeError("Rendered 3D output requires the optional dependency. Install with `python -m pip install -r requirements-3d.txt`.") from exc
    return pv


def atom_color(style, symbol):
    if style == "vesta":
        from vesta_palette import element_preset
        # The bundled VESTA table is retained as the source preset. Organic
        # carbon and hydrogen receive a readability lift for rendered figures
        # so a VESTA organic molecule does not become a near-black silhouette.
        if symbol == "C":
            return "94A3B2"
        if symbol == "H":
            return "FAFBFC"
        if symbol == "O":
            return "F04444"
        return element_preset(symbol).hex
    if style == "chem3d":
        from molecules import element_style
        colors = element_style("default")
        if symbol in colors:
            return colors[symbol][0]
    if style in ("jmol", "cpk", "soft_light"):
        from structure_styles import _palette
        return _palette(symbol, "jmol" if style in ("jmol", "soft_light") else "cpk")
    from vesta_palette import element_preset
    return element_preset(symbol).hex


def render_structure_png(structure, output, *, options=RenderOptions(), atom_radii=None,
                         bond_radius=None, camera_up=(0, 1, 0)):
    """Render explicit molecular topology to an RGBA PNG with real 3D surfaces.

    ``spacefill`` deliberately permits intersecting atom spheres. Connectivity
    and source coordinates remain untouched in the supplied structure record.
    """
    from structure_data import StructureData
    if type(structure) is not StructureData:
        raise ValueError("a validated StructureData record is required")
    structure.validate()
    counts = bond_order_counts(structure)
    if bond_radius is not None and (not math.isfinite(bond_radius) or bond_radius <= 0):
        raise ValueError("bond_radius must be finite and positive")
    pv = _pyvista()
    # The off-screen renderer has no HDR environment map by default.
    # Use diffuse lighting unless PBR controls are explicitly supplied.
    pbr = options.metallic is not None or options.roughness is not None
    style = _STYLE[options.style]
    metallic = style["metallic"] if options.metallic is None else options.metallic
    roughness = style["roughness"] if options.roughness is None else options.roughness
    specular = style["specular"] if options.specular is None else options.specular
    specular_power = style["specular_power"] if options.specular_power is None else options.specular_power
    atom_radii = dict(atom_radii or {})
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    plotter = pv.Plotter(off_screen=True, window_size=(options.width, options.height), border=False)
    try:
        plotter.set_background("#" + options.background)
        renderer = plotter.renderer
        renderer.SetUseDepthPeeling(1)
        atoms = {atom.index: atom for atom in structure.atoms}
        rods = 0
        warnings = []
        radii = {}
        for atom in structure.atoms:
            preset_radius = atom_radii.get(atom.element)
            if preset_radius is None:
                try:
                    from vesta_palette import element_preset
                    preset_radius = element_preset(atom.element).radius_1
                except ValueError:
                    preset_radius = .75
            radius = float(preset_radius) * style["radius_scale"]
            if options.model == "ball-stick" and atom.element not in atom_radii:
                radius *= 1.35
            elif options.model == "licorice":
                radius *= .42
            elif options.model == "spacefill":
                radius = float(preset_radius) * .68
            if not math.isfinite(radius) or radius <= 0:
                raise ValueError("atom radius must be finite and positive")
            radii[atom.index] = radius
            mesh = pv.Sphere(radius=radius, center=atom.position,
                             theta_resolution=options.sphere_theta_resolution,
                             phi_resolution=options.sphere_phi_resolution)
            plotter.add_mesh(mesh, color="#" + atom_color(options.style, atom.element),
                smooth_shading=True, pbr=pbr, metallic=metallic,
                roughness=roughness, ambient=options.ambient,
                diffuse=options.diffuse, specular=specular,
                specular_power=specular_power, lighting=True,
                name=f"atom-{atom.index}")

        from ball_stick_scene import BallStickCamera
        angles = (automatic_view(structure) if options.auto_orient else
                  (options.camera_azimuth, options.camera_elevation))
        right, up, viewer = BallStickCamera(*angles).basis
        if options.auto_orient:
            camera_up = up
        else:
            right = screen_perpendicular(viewer, camera_up)
            up = screen_perpendicular(right, viewer)
        # Fit the actual projected sphere extents, including portrait canvases.
        def interval(axis):
            coords = [(sum(x*y for x, y in zip(atom.position, axis)), radii[atom.index])
                      for atom in structure.atoms]
            return min(c-r for c, r in coords), max(c+r for c, r in coords)
        axes = (right, up, viewer)
        bounds = [interval(axis) for axis in axes]
        center = tuple(sum((lo+hi)*axis[i]/2 for (lo, hi), axis in zip(bounds, axes))
                       for i in range(3))
        spans = [hi-lo for lo, hi in bounds]
        diagonal = math.hypot(*spans)
        scale = max(spans[0] * options.height / options.width, spans[1]) * .65 / options.zoom
        pixels = options.height / (2 * scale)

        if options.model != "spacefill":
            spacing = 1.6
            default_radius = style["bond_radius"] * (.54 if options.model == "licorice" else 1.)
            for bond in structure.bonds:
                first, second = atoms[bond.a], atoms[bond.b]
                a = tuple(first.position); b = tuple(second.position)
                direction = tuple(b[i] - a[i] for i in range(3))
                length = math.sqrt(sum(x*x for x in direction))
                if length <= 1e-12:
                    raise ValueError(f"bond {bond.index} has coincident coordinates")
                axis = tuple(x / length for x in direction)
                side = screen_perpendicular(axis, viewer)
                endpoint = min(radii[bond.a], radii[bond.b])
                # Slim default rods as a set. Never drop a strand to fit.
                fit = endpoint * .87 / (1 + (bond.order - 1) * spacing)
                radius = min(default_radius, fit) if bond_radius is None else bond_radius
                offsets, _ = bond_offsets(structure, bond, radius, spacing, side,
                                          endpoint_radius=endpoint)
                if bond.order > 1:
                    projected = math.hypot(*(sum(x*y for x, y in zip(direction, v))
                                             for v in (right, up)))
                    if projected <= radii[bond.a] + radii[bond.b]:
                        raise ValueError(f"bond {bond.index} multiple bond obscured by endpoints; change view or atom radii")
                    if 2 * radius * (spacing - 1) * pixels < 1.5:
                        warnings.append(f"bond {bond.index} gap below 1.5 pixels; increase resolution")
                for strand, offset in enumerate(offsets):
                    # End discs lie at the sphere centres along the axis.
                    # Trimming by a fixed fraction exposed the offset caps.
                    midpoint = tuple((a[i]+b[i])/2 + side[i]*offset for i in range(3))
                    rod = pv.Cylinder(center=midpoint, direction=axis,
                        radius=radius, height=length,
                        resolution=options.cylinder_resolution, capping=True)
                    plotter.add_mesh(rod, color="#" + style_color(options.style), smooth_shading=True,
                        pbr=pbr, metallic=min(.5, metallic), roughness=roughness,
                        ambient=options.ambient, diffuse=options.diffuse, specular=specular,
                        specular_power=specular_power, name=f"bond-{bond.index}-{strand}")

                    rods += 1

        distance = max(diagonal * 1.85, 1.0)
        position = tuple(center[i] + float(viewer[i]) * distance for i in range(3))
        plotter.camera_position = [position, center, camera_up]
        plotter.camera.parallel_projection = True
        plotter.camera.parallel_scale = scale
        plotter.enable_lightkit()
        if options.ssao:
            try:
                plotter.enable_ssao(radius=max(diagonal * .035, .08), bias=.01, kernel_size=64)
            except (AttributeError, RuntimeError, TypeError):
                # VTK builds without SSAO still retain proper surface lighting/depth.
                pass
        if options.antialiasing:
            try:
                plotter.enable_anti_aliasing(options.antialiasing)
            except (RuntimeError, ValueError):
                if options.antialiasing != "ssaa":
                    raise
                plotter.enable_anti_aliasing("fxaa")
        plotter.show(auto_close=False, interactive=False)
        plotter.screenshot(str(output), transparent_background=options.transparent,
                           window_size=(options.width, options.height))
    finally:
        plotter.close()
    return {"path": str(output), "width": options.width, "height": options.height,
            "transparent": options.transparent, "style": options.style, "model": options.model,
            "backend": "PyVista/VTK", "atoms": len(structure.atoms), "bonds": len(structure.bonds),
            "source_sha256": structure.source_sha256, "bond_order_counts": counts,
            "rendered_bond_primitives": rods, "warnings": warnings,
            "camera_angles": angles, "shading": "pbr" if pbr else "phong",
            "bond_layout": "none" if options.model == "spacefill" else "explicit-order",
            "limits": ["render is a raster preview", "no experimental geometry inferred"]}


def style_color(name):
    return {"vesta": "A6B2BD", "jmol": "BFC7CC", "cpk": "BFC2C5", "chem3d": "ABB6BF", "soft_light": "D0D5D9"}[name]


def add_rendered_structure(canvas, image_path, *, x, y, width, height, name="Rendered 3D structure"):
    """Insert a rendered structure into a native PPT canvas as a labeled image object."""
    path = Path(image_path).resolve()
    if not path.is_file() or path.suffix.lower() != ".png":
        raise ValueError("rendered structure must be an existing PNG")
    shape = canvas.slide.shapes.add_picture(str(path), round(x*10160), round(y*10160),
                                            round(width*10160), round(height*10160))
    shape.name = name
    return shape
