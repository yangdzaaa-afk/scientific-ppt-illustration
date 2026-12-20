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
    ambient: float = 0.34
    diffuse: float = 0.90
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
    "vesta": {"radius_scale": .28, "bond_radius": .052, "metallic": .06, "roughness": .30, "specular": .52, "specular_power": 42},
    "jmol": {"radius_scale": .27, "bond_radius": .046, "metallic": .08, "roughness": .27, "specular": .5, "specular_power": 36},
    "cpk": {"radius_scale": .28, "bond_radius": .045, "metallic": .04, "roughness": .32, "specular": .42, "specular_power": 30},
    "chem3d": {"radius_scale": .26, "bond_radius": .055, "metallic": .06, "roughness": .30, "specular": .55, "specular_power": 46},
    "soft_light": {"radius_scale": .27, "bond_radius": .048, "metallic": .08, "roughness": .38, "specular": .38, "specular_power": 24},
}


def _pyvista():
    try:
        import pyvista as pv
    except ImportError as exc:
        raise RuntimeError("Rendered 3D output requires the optional dependency. Install with `python -m pip install -r requirements-3d.txt`.") from exc
    return pv


def _color(style, symbol):
    if style == "vesta":
        from vesta_palette import element_preset
        # The bundled VESTA table is retained as the source preset. Organic
        # carbon and hydrogen receive a readability lift for rendered figures
        # so a VESTA organic molecule does not become a near-black silhouette.
        if symbol == "C":
            return "858585"
        if symbol == "H":
            return "F2F4F5"
        if symbol == "O":
            return "E53935"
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
    pv = _pyvista()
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
        plotter.set_background("#" + options.background, top="#" + options.background)
        renderer = plotter.renderer
        renderer.SetUseDepthPeeling(1)
        atoms = {atom.index: atom for atom in structure.atoms}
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
            if options.model == "licorice":
                radius *= .42
            elif options.model == "spacefill":
                radius = float(preset_radius) * .68
            radii[atom.index] = radius
            mesh = pv.Sphere(radius=radius, center=atom.position,
                             theta_resolution=options.sphere_theta_resolution,
                             phi_resolution=options.sphere_phi_resolution)
            plotter.add_mesh(mesh, color="#" + _color(options.style, atom.element),
                smooth_shading=True, pbr=True, metallic=metallic,
                roughness=roughness, ambient=options.ambient,
                diffuse=options.diffuse, specular=specular,
                specular_power=specular_power, lighting=True,
                name=f"atom-{atom.index}")

        if options.model != "spacefill":
            base_bond_radius = bond_radius or style["bond_radius"]
            for bond in structure.bonds:
                first, second = atoms[bond.a], atoms[bond.b]
                a = tuple(first.position); b = tuple(second.position)
                direction = tuple(b[i] - a[i] for i in range(3))
                length = math.sqrt(sum(x*x for x in direction))
                if length <= 1e-12:
                    raise ValueError(f"bond {bond.index} has coincident coordinates")
                unit = tuple(x / length for x in direction)
                start = tuple(a[i] + unit[i] * min(radii[bond.a] * .76, length * .2) for i in range(3))
                end = tuple(b[i] - unit[i] * min(radii[bond.b] * .76, length * .2) for i in range(3))
                axis = tuple(end[i] - start[i] for i in range(3))
                axis_len = math.sqrt(sum(x*x for x in axis))
                if axis_len <= 1e-12:
                    continue
                axis = tuple(x / axis_len for x in axis)
                ref = (0., 1., 0.) if abs(axis[1]) < .88 else (1., 0., 0.)
                side = (axis[1]*ref[2]-axis[2]*ref[1], axis[2]*ref[0]-axis[0]*ref[2], axis[0]*ref[1]-axis[1]*ref[0])
                side_len = math.sqrt(sum(x*x for x in side)); side = tuple(x / side_len for x in side)
                order = bond.order
                if options.model == "licorice":
                    order = 1
                spacing = base_bond_radius * 2.7
                offsets = (0.,) if order == 1 else tuple((i-(order-1)/2)*spacing for i in range(order))
                for strand, offset in enumerate(offsets):
                    shift = tuple(v * offset for v in side)
                    p1 = tuple(start[i] + shift[i] for i in range(3)); p2 = tuple(end[i] + shift[i] for i in range(3))
                    rod = pv.Cylinder(center=tuple((p1[i]+p2[i])/2 for i in range(3)), direction=axis,
                        radius=base_bond_radius, height=axis_len,
                        resolution=options.cylinder_resolution, capping=True)
                    plotter.add_mesh(rod, color="#" + style_color(options.style), smooth_shading=True,
                        pbr=True, metallic=min(.5, metallic), roughness=roughness,
                        ambient=options.ambient, diffuse=options.diffuse, specular=specular,
                        specular_power=specular_power, name=f"bond-{bond.index}-{strand}")

        points = [atom.position for atom in structure.atoms]
        bounds = tuple(v for pair in zip((min(p[i] for p in points) for i in range(3)),
                                         (max(p[i] for p in points) for i in range(3))) for v in pair)
        center = tuple((bounds[i*2]+bounds[i*2+1]) / 2 for i in range(3))
        diagonal = math.sqrt(sum((bounds[i*2+1]-bounds[i*2])**2 for i in range(3)))
        radius_extent = max(radii.values()) if radii else .5
        distance = max(diagonal * 1.85, radius_extent * 5.0, 1.0) / options.zoom
        az = math.radians(options.camera_azimuth); el = math.radians(options.camera_elevation)
        direction = (math.cos(el)*math.sin(az), math.sin(el), math.cos(el)*math.cos(az))
        if options.auto_orient and len(points) >= 3:
            import numpy as np
            centered = np.asarray(points, dtype=float) - np.asarray(center, dtype=float)
            _, singular, axes = np.linalg.svd(centered, full_matrices=True)
            major = axes[0]
            middle = axes[1]
            normal = axes[2]
            # Face the dominant molecular plane while retaining a small,
            # repeatable oblique component so spheres and rods read in depth.
            viewer = normal * .965 + middle * .262
            viewer = viewer / np.linalg.norm(viewer)
            up = major - float(np.dot(major, viewer)) * viewer
            up = up / np.linalg.norm(up)
            position = tuple(center[i] + float(viewer[i]) * distance for i in range(3))
            camera_up = tuple(float(v) for v in up)
        else:
            position = tuple(center[i] + direction[i] * distance for i in range(3))
        plotter.camera_position = [position, center, camera_up]
        plotter.camera.parallel_projection = True
        plotter.camera.parallel_scale = max(diagonal * .63, radius_extent * 2.4, .5) / options.zoom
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
            "source_sha256": structure.source_sha256, "limits": ["render is a raster preview", "no experimental geometry inferred"]}


def style_color(name):
    return {"vesta": "969A9D", "jmol": "858D93", "cpk": "858585", "chem3d": "858A8E", "soft_light": "93999E"}[name]


def add_rendered_structure(canvas, image_path, *, x, y, width, height, name="Rendered 3D structure"):
    """Insert a rendered structure into a native PPT canvas as a labeled image object."""
    path = Path(image_path).resolve()
    if not path.is_file() or path.suffix.lower() != ".png":
        raise ValueError("rendered structure must be an existing PNG")
    shape = canvas.slide.shapes.add_picture(str(path), round(x*10160), round(y*10160),
                                            round(width*10160), round(height*10160))
    shape.name = name
    return shape
