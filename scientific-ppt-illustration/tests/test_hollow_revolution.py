# SPDX-License-Identifier: MIT
"""Independent source, ray/coverage, replay, and prior-content probes.

No helper below calls a production mesh/projection/visibility/native decoder.
The saved DrawingML checks exercise editable integer paths; they do not claim
PowerPoint display or calibration, which belongs to the serial main review.
"""
from collections import Counter
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from functools import lru_cache
import importlib.util
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]

from pptx_primitives import Canvas
from spatial_geometry import Camera
from hollow_revolution import (
    HollowProfile, HollowMaterial, HollowOptions, HollowBudget,
    HollowError, HollowBudgetError, build_hollow_mesh, prepare_hollow, emit_hollow,
)
from scene_compiler import (GeneratorRegistry, PreparationContext, PreparedGeometry,
                            Parameters, SceneCompiler, default_registry)
from scene_hollow_revolution import register_hollow_revolution

HAS_SHAPELY = importlib.util.find_spec("shapely") is not None
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
META = "{urn:scientific-ppt-illustration:semantic}metadata"
EMU_PER_PX = 10160


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def source_point(source, height, radius, turn):
    """The public source equation, independently expanded."""
    angle = 2 * math.pi * turn
    return (source.center[0] + radius * math.cos(angle),
            source.center[1] + height,
            source.center[2] + radius * math.sin(angle))


def projected(camera, point):
    az, el = map(math.radians, (camera.azimuth, camera.elevation))
    x, y, z = point
    return (camera.origin[0] + camera.scale * (x * math.cos(az) - z * math.sin(az)),
            camera.origin[1] + camera.scale * (x * math.sin(az) * math.sin(el)
                + z * math.cos(az) * math.sin(el) - y * math.cos(el)))


def page_ray(camera, page):
    """Orthographic page sample -> world origin plus viewer depth direction."""
    az, el = map(math.radians, (camera.azimuth, camera.elevation))
    right = (math.cos(az), 0., -math.sin(az))
    down = (math.sin(az) * math.sin(el), -math.cos(el),
            math.cos(az) * math.sin(el))
    view = (math.sin(az) * math.cos(el), math.sin(el),
            math.cos(az) * math.cos(el))
    u = (page[0] - camera.origin[0]) / camera.scale
    v = (page[1] - camera.origin[1]) / camera.scale
    return tuple(u * x + v * y for x, y in zip(right, down)), view


def triangle_ray_depth(origin, direction, triangle):
    """Möller-Trumbore barycentrics on a complete line, not a forward ray."""
    a, b, c = triangle
    edge1, edge2 = sub(b, a), sub(c, a)
    p = cross(direction, edge2)
    determinant = dot(edge1, p)
    if abs(determinant) < 1e-12:
        return None
    delta = sub(origin, a)
    u = dot(delta, p) / determinant
    q = cross(delta, edge1)
    v = dot(direction, q) / determinant
    if min(u, v, 1 - u - v) < -1e-10:
        return None
    return dot(edge2, q) / determinant


@lru_cache(maxsize=32)
def source_faces(source, segments):
    """Independent angular-sector boundary directly from source equations.

    Vertices here are deliberately not deduplicated and are unrelated to the
    production Mesh index layout. Winding is irrelevant to the depth oracle.
    """
    result = []
    stations = source.stations
    def ring(y, r):
        return tuple(source_point(source, y, r, k / segments) for k in range(segments))
    def wall(a, b, role):
        for k in range(segments):
            result.append((role, (a[k], a[(k + 1) % segments],
                                  b[(k + 1) % segments], b[k])))
    def annulus(y, ro, ri, role):
        outer, inner = ring(y, ro), ring(y, ri)
        for k in range(segments):
            result.append((role, (outer[k], outer[(k + 1) % segments],
                                  inner[(k + 1) % segments], inner[k])))
    for low, high in zip(stations, stations[1:]):
        wall(ring(low[0], low[1]), ring(high[0], high[1]), "outer")
    for low, high in zip(stations[source.floor_index:], stations[source.floor_index + 1:]):
        wall(ring(low[0], low[2]), ring(high[0], high[2]), "inner")
    annulus(*stations[-1], "top_rim")
    if source.floor_index == 0:
        annulus(*stations[0], "bottom_rim")
    else:
        y, _, radius = stations[source.floor_index]
        result.append(("floor", ring(y, radius)))
        y, radius, _ = stations[0]
        result.append(("bottom", ring(y, radius)))
    return tuple(result)


def source_hits(source, segments, camera, page):
    origin, direction = page_ray(camera, page)
    hits = []
    for role, polygon in source_faces(source, segments):
        for index in range(1, len(polygon) - 1):
            depth = triangle_ray_depth(origin, direction,
                (polygon[0], polygon[index], polygon[index + 1]))
            if depth is not None:
                hits.append((depth, role))
    hits.sort(reverse=True)
    return tuple(hits)


def expected_polyhedral_volume(source, segments):
    """Exact volume of regular angular sectors and linear radial profiles."""
    outer = inner = 0.
    for index, (a, b) in enumerate(zip(source.stations, source.stations[1:])):
        height = b[0] - a[0]
        outer += height * (a[1] ** 2 + a[1] * b[1] + b[1] ** 2) / 3
        if index >= source.floor_index:
            inner += height * (a[2] ** 2 + a[2] * b[2] + b[2] ** 2) / 3
    return segments * math.sin(2 * math.pi / segments) / 2 * (outer - inner)


def mesh_signed_volume(mesh):
    return sum(dot(mesh.vertices[face[0]], cross(mesh.vertices[face[i]],
                   mesh.vertices[face[i + 1]])) / 6
               for face in mesh.faces for i in range(1, len(face) - 1))


def distance_to_segment(point, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    norm = dx * dx + dy * dy
    if not norm:
        return math.dist(point, a)
    t = max(0., min(1., ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / norm))
    return math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dy)


def winding(point, ring):
    result = 0
    x, y = point
    for a, b in zip(ring, ring[1:] + ring[:1]):
        side = (b[0] - a[0]) * (y - a[1]) - (x - a[0]) * (b[1] - a[1])
        if a[1] <= y < b[1] and side > 0:
            result += 1
        elif b[1] <= y < a[1] and side < 0:
            result -= 1
    return result


def decode_saved_paths(path):
    """Read actual saved integer paths, composing group coordinate systems."""
    with ZipFile(path) as archive:
        root = etree.fromstring(archive.read("ppt/slides/slide1.xml"))
        assert not any(name.startswith("ppt/media/") for name in archive.namelist())
    result = []
    def walk(parent, sx=1., sy=1., tx=0., ty=0.):
        for node in parent:
            if node.tag == P + "grpSp":
                transform = node.find(P + "grpSpPr/" + A + "xfrm")
                if transform is None:
                    walk(node, sx, sy, tx, ty)
                    continue
                assert not any(transform.get(k) for k in ("rot", "flipH", "flipV"))
                off, ext = transform.find(A + "off"), transform.find(A + "ext")
                child_off, child_ext = transform.find(A + "chOff"), transform.find(A + "chExt")
                fx, fy = int(ext.get("cx")) / int(child_ext.get("cx")), int(ext.get("cy")) / int(child_ext.get("cy"))
                walk(node, sx * fx, sy * fy,
                     tx + sx * (int(off.get("x")) - fx * int(child_off.get("x"))),
                     ty + sy * (int(off.get("y")) - fy * int(child_off.get("y"))))
            elif node.tag == P + "sp":
                properties = node.find(P + "spPr")
                native_path = properties.find(A + "custGeom/" + A + "pathLst/" + A + "path")
                if native_path is None:
                    continue
                assert properties.find(A + "blipFill") is None
                transform = properties.find(A + "xfrm")
                assert not any(transform.get(k) for k in ("rot", "flipH", "flipV"))
                off, ext = transform.find(A + "off"), transform.find(A + "ext")
                width, height = int(native_path.get("w")), int(native_path.get("h"))
                rings, active = [], None
                for command in native_path:
                    if command.tag in (A + "moveTo", A + "lnTo"):
                        assert len(command) == 1
                        point = command[0]
                        decoded = ((tx + sx * (int(off.get("x")) + int(point.get("x")) * int(ext.get("cx")) / width)) / EMU_PER_PX,
                                   (ty + sy * (int(off.get("y")) + int(point.get("y")) * int(ext.get("cy")) / height)) / EMU_PER_PX)
                        if command.tag == A + "moveTo":
                            assert active is None
                            active = [decoded]
                        else:
                            assert active is not None
                            active.append(decoded)
                    else:
                        assert command.tag == A + "close" and active is not None
                        rings.append(tuple(active)); active = None
                assert active is None
                name = node.find(P + "nvSpPr/" + P + "cNvPr").get("name")
                result.append({"name": name, "rings": tuple(rings),
                               "metadata": tuple(json.loads(m.text) for m in node.iter(META)),
                               "node": node})
    walk(root.find(P + "cSld/" + P + "spTree"))
    return tuple(result)


def saved_role_at(paths, point):
    """Painter order is checked, including any accidental overlapping roles."""
    result = []
    for path in paths:
        if sum(winding(point, ring) for ring in path["rings"]):
            result.append(path)
    return result


def native_boundary_distance(paths, point):
    return min((distance_to_segment(point, a, b)
        for path in paths for ring in path["rings"]
        for a, b in zip(ring, ring[1:] + ring[:1])), default=math.inf)


def structure_sources():
    """Three generic families, two independent shape variants each."""
    return (
        HollowProfile(((0, 1.1, .7), (2.7, 1.1, .7)), source_id="concept:conduit-a"),
        HollowProfile(((0, .8, .49), (1.3, .9, .55), (3.0, .78, .43)), source_id="concept:conduit-b"),
        HollowProfile(((0, 1.2, .85), (2.2, .75, .4)), source_id="concept:sleeve-a"),
        HollowProfile(((0, .8, .5), (1., 1.1, .8), (2.4, .9, .57)), source_id="concept:sleeve-b"),
        HollowProfile(((0, .95, 0), (.3, 1., .65), (2.5, 1.15, .8)), floor_index=1,
                      source_id="concept:cavity-a"),
        HollowProfile(((0, 1.2, 0), (.25, 1.15, 0), (.6, 1.05, .72),
                       (1.8, .85, .5), (2.8, 1., .65)), floor_index=2,
                      source_id="concept:cavity-b"),
    )


class HollowSourceTests(unittest.TestCase):
    def test_strict_source_normalizes_sequences_and_rejects_bad_boundaries(self):
        rows = [[0, 1.1, .7], [3, 1., .6]]
        source = HollowProfile(rows, center=[.2, -.3, .4], unit="mm-concept")
        rows[0][1] = 9
        self.assertEqual(source.stations[0][1], 1.1)
        with self.assertRaises(FrozenInstanceError):
            source.unit = "edited"
        invalid = (
            {"stations": iter(source.stations)}, {"stations": ((0, 1, .7),)},
            {"stations": ((0, 1, .7), (0, 1, .7))},
            {"stations": ((0, 1, .7), (3, .7, .7))},
            {"stations": ((0, 1, float("nan")), (3, 1, .7))},
            {"stations": ((0, True, .7), (3, 1, .7))},
            {"stations": ((0, 1, .2), (1, 1, .7), (3, 1, .7)), "floor_index": 1},
            {"floor_index": True}, {"floor_index": 1},
            {"center": (0, float("inf"), 0)}, {"source_id": "bad\x00id"},
        )
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(HollowError):
                replace(source, **values)
        self.assertAlmostEqual(source.radial_thickness, .4)
        self.assertEqual(source.bottom_thickness, 0)
        bottomed = structure_sources()[-1]
        self.assertEqual(bottomed.bottom_thickness, .6)
        self.assertAlmostEqual(bottomed.radial_thickness, .33)

    def test_mesh_is_closed_oriented_and_has_independent_exact_volume(self):
        for number, base in enumerate(structure_sources()):
            source = replace(base, center=(.23, -.42, .61))
            segments = (12, 28)[number % 2]
            with self.subTest(source=source.source_id, segments=segments):
                geometry = build_hollow_mesh(source, segments)
                mesh = geometry.mesh
                directed = Counter((a, b) for face in mesh.faces
                    for a, b in zip(face, face[1:] + face[:1]))
                self.assertTrue(all(count == 1 and directed[(b, a)] == 1
                    for (a, b), count in directed.items()))
                edges = {tuple(sorted(edge)) for edge in directed}
                # Through annular solids have genus one; bottomed cavities
                # remain genus zero. This catches accidental aperture caps.
                self.assertEqual(len(mesh.vertices) - len(edges) + len(mesh.faces),
                                 0 if source.floor_index == 0 else 2)
                self.assertAlmostEqual(mesh_signed_volume(mesh),
                    expected_polyhedral_volume(source, segments), delta=1e-10)
                self.assertEqual(len(mesh.faces), len(geometry.face_roles))
                self.assertEqual(len(mesh.faces), len(geometry.face_normals))
                for face, role, reported in zip(mesh.faces, geometry.face_roles, geometry.face_normals):
                    points = tuple(mesh.vertices[i] for i in face)
                    normal = cross(sub(points[1], points[0]), sub(points[2], points[0]))
                    length = math.sqrt(dot(normal, normal))
                    unit = tuple(v / length for v in normal)
                    self.assertLess(math.dist(unit, reported), 1e-12)
                    center = tuple(sum(p[k] for p in points) / len(points) for k in range(3))
                    radial = (center[0] - source.center[0], 0., center[2] - source.center[2])
                    if role in ("outer", "inner"):
                        self.assertGreater(dot(unit, radial) * (1 if role == "outer" else -1), 0)
                        index = next(k for k, (a, b) in enumerate(zip(source.stations, source.stations[1:]))
                            if a[0] < center[1] - source.center[1] < b[0])
                        a, b = source.stations[index:index + 2]
                        column = 1 if role == "outer" else 2
                        slope = (b[column] - a[column]) / (b[0] - a[0])
                        # A polygonal frustum's exact axial normal uses the
                        # circumferential apothem rather than the radius.
                        radial_length = math.hypot(unit[0], unit[2])
                        expected_ratio = -slope * math.cos(math.pi / segments)
                        if role == "inner":
                            expected_ratio *= -1
                        self.assertAlmostEqual(unit[1] / radial_length, expected_ratio, delta=1e-12)
                    else:
                        self.assertAlmostEqual(unit[1], 1 if role in ("top_rim", "floor") else -1)

    def test_source_equation_and_radial_separation_are_retained_in_shadow_mesh(self):
        source = replace(structure_sources()[-1], center=(.2, -.5, .7))
        geometry = build_hollow_mesh(source, 20)
        expected = {source_point(source, y, radius, k / 20)
            for index, (y, outer, inner) in enumerate(source.stations)
            for radius in ((outer, inner) if index >= source.floor_index else (outer,))
            for k in range(20)}
        self.assertEqual(len(geometry.mesh.vertices), len(expected))
        self.assertLess(max(min(math.dist(actual, point) for point in expected)
                            for actual in geometry.mesh.vertices), 2e-14)
        self.assertEqual(geometry.source, source)
        self.assertTrue(all(math.isfinite(v) for p in geometry.mesh.vertices for v in p))

    def test_explicit_bounds_and_budget_fail_before_native_output(self):
        source = structure_sources()[0]
        for value in (True, 1, 13, 100, float("inf")):
            with self.subTest(segments=value), self.assertRaises(HollowBudgetError):
                build_hollow_mesh(source, value)
        for values in ({"max_shapes": True}, {"max_faces": 1025}, {"max_vertices": 0}):
            with self.subTest(values=values), self.assertRaises(HollowBudgetError):
                HollowBudget(**values)
        for budget in (HollowBudget(max_faces=1), HollowBudget(max_vertices=1)):
            with self.assertRaises(HollowBudgetError):
                build_hollow_mesh(source, 12, budget=budget)
        for values in ({"sagitta_px": 0}, {"min_feature_px": True}, {"quantization_px": .003}):
            with self.subTest(values=values), self.assertRaises(HollowError):
                HollowOptions(**values)
        for values in ({"light": (0, 0, 0)}, {"ambient": float("nan")}, {"inner": "bad"}):
            with self.subTest(values=values), self.assertRaises(HollowError):
                HollowMaterial(**values)
        for camera in (Camera("perspective"), Camera(elevation=0), Camera(scale=.01)):
            with self.assertRaises(HollowError):
                prepare_hollow(source, camera)

    @unittest.skipIf(HAS_SHAPELY, "optional backend refusal is Office-specific")
    def test_import_and_source_mesh_work_without_optional_geometry(self):
        source = structure_sources()[0]
        self.assertTrue(build_hollow_mesh(source, 12).mesh.faces)
        with self.assertRaisesRegex(HollowError, "Shapely|geometry runtime"):
            prepare_hollow(source, Camera(elevation=30, scale=40))

    def test_scene_adapter_is_opt_in_and_rejects_bad_schema_without_backend(self):
        self.assertNotIn("hollow_revolution", default_registry().kinds)
        registry = GeneratorRegistry()
        self.assertIs(register_hollow_revolution(registry, PreparedGeometry), registry)
        adapter = registry.get("hollow_revolution")
        context = PreparationContext(Parameters({}), (0, 0), 1.)
        base = {"profile": {"stations": [[0, 1, .7], [3, 1, .7]]},
                "camera": {"azimuth": 27, "elevation": 37, "scale": 50}}
        invalid = []
        for field in ("profile", "camera", "material", "options", "budget"):
            item = deepcopy(base)
            item.setdefault(field, {})["unsupported"] = 1
            invalid.append(item)
        for field, value in (("floor_index", True), ("floor_index", .5),
                             ("stations", [[0, True, .7], [3, 1, .7]])):
            item = deepcopy(base); item["profile"][field] = value; invalid.append(item)
        invalid.extend(({}, {**base, "callback": "not-code"},
                        {**base, "budget": {"max_shapes": 2.5}},
                        {**base, "material": {"ambient": True}},
                        {**base, "camera": {"projection": "perspective"}}))
        for item in invalid:
            with self.subTest(item=item), self.assertRaises(ValueError):
                adapter.prepare(item, context)


@unittest.skipUnless(HAS_SHAPELY, "optional Shapely geometry runtime")
class HollowNativeTests(unittest.TestCase):
    def setUp(self):
        self.source = structure_sources()[0]
        self.camera = Camera(azimuth=27, elevation=37, origin=(300, 325), scale=55)

    def plan(self, **kwargs):
        return prepare_hollow(self.source, self.camera, **kwargs)

    def assert_saved_oracle(self, source, plan, paths, grid=23):
        left, top, right, bottom = plan.bounds
        roles = {p["metadata"][0]["role"] for p in paths}
        self.assertTrue(roles <= {"outer", "inner", "top_rim", "bottom_rim", "floor", "bottom"})
        checked = covered = 0
        projected_edges = tuple((projected(plan.camera, a), projected(plan.camera, b))
            for _, polygon in source_faces(source, plan.geometry.segments)
            for a, b in zip(polygon, polygon[1:] + polygon[:1]))
        for row in range(grid):
            y = top - .8 + (row + .413) * (bottom - top + 1.6) / grid
            for column in range(grid):
                x = left - .8 + (column + .317) * (right - left + 1.6) / grid
                point = (x, y)
                # Exclusions use source boundaries too, so missing native
                # paths cannot conceal arbitrary coverage errors.
                if min(distance_to_segment(point, a, b) for a, b in projected_edges) < .008:
                    continue
                hits = source_hits(source, plan.geometry.segments, plan.camera, point)
                expected = hits[0][1] if hits else None
                actual = saved_role_at(paths, point)
                self.assertEqual(len(actual), 0 if expected is None else 1,
                    (source.source_id, point, expected, [p["name"] for p in actual]))
                if expected:
                    self.assertEqual(actual[0]["metadata"][0]["role"], expected,
                                     (source.source_id, point))
                    covered += 1
                checked += 1
        self.assertGreater(checked, grid * grid * .9)
        self.assertGreater(covered, grid * grid * .15)
        return checked

    def test_six_structure_variants_match_independent_source_to_saved_xml_oracle(self):
        checked = 0
        with tempfile.TemporaryDirectory() as directory:
            for index, source in enumerate(structure_sources()):
                camera = Camera(azimuth=27 if index % 2 == 0 else -38,
                    elevation=37 if index == 5 else 36 if index % 2 == 0 else -31,
                    origin=(290, 330), scale=48 if index != 5 else 24)
                plan = prepare_hollow(source, camera, material=HollowMaterial(ambient=1))
                canvas = Canvas(600, 500)
                emit_hollow(canvas, "Native hollow " + str(index), plan)
                path = Path(directory) / (str(index) + ".pptx")
                canvas.save(path)
                paths = decode_saved_paths(path)
                checked += self.assert_saved_oracle(source, plan, paths)
                self.assertEqual(plan.record()["powerpoint"], "not run")
                self.assertTrue(all(p["metadata"][0]["source_id"] == source.source_id for p in paths))
        self.assertGreater(checked, 2500)

    def test_true_through_aperture_and_real_floor_survive_integer_serialization(self):
        through = HollowProfile(((0, 1, .65), (2, 1, .65)), source_id="concept:true-through")
        bottomed = HollowProfile(((0, 1, 0), (.3, 1, .65), (2, 1, .65)),
            floor_index=1, source_id="concept:true-floor")
        with tempfile.TemporaryDirectory() as directory:
            for source in (through, bottomed):
                for elevation, role in ((90, "floor"), (-90, "bottom")):
                    camera = Camera(azimuth=17, elevation=elevation, origin=(250, 250), scale=60)
                    plan = prepare_hollow(source, camera, material=HollowMaterial(ambient=1))
                    canvas = Canvas(500, 500)
                    emit_hollow(canvas, "Aperture probe", plan)
                    path = Path(directory) / (source.source_id.split(":")[-1] + str(elevation) + ".pptx")
                    canvas.save(path)
                    paths = decode_saved_paths(path)
                    for radial in ((0, 0), (.2, .1), (-.2, .15)):
                        point = (250 + radial[0] * 60, 250 + radial[1] * 60)
                        actual = saved_role_at(paths, point)
                        if source.floor_index == 0:
                            self.assertEqual(actual, [], "through bore must expose any object drawn behind")
                        else:
                            self.assertEqual([p["metadata"][0]["role"] for p in actual], [role])
                    self.assert_saved_oracle(source, plan, paths, grid=17)

    def test_source_faces_costs_anchors_and_sagitta_are_independently_accounted(self):
        source = structure_sources()[-1]
        plan = prepare_hollow(source, self.camera)
        for piece in plan.pieces:
            self.assertTrue(piece.source_faces)
            self.assertTrue(all(plan.geometry.face_roles[i] == piece.role for i in piece.source_faces))
        bound = self.camera.scale * max(row[1] for row in source.stations) * (1 - math.cos(math.pi / plan.geometry.segments))
        self.assertAlmostEqual(dict(plan.evidence)["circumference_sagitta_bound_px"], bound, places=12)
        self.assertLessEqual(bound, plan.options.sagitta_px)
        for name, (world, screen) in plan.anchors:
            self.assertLess(math.dist(projected(plan.camera, world), screen), 1e-10)
            expected_x = source.center[0]
            if name == "inner_upper_rim": expected_x += source.stations[-1][2]
            elif name == "outer_upper_rim": expected_x += source.stations[-1][1]
            self.assertEqual(world[0], expected_x)
            self.assertEqual(world[2], source.center[2])
        canvas = Canvas()
        group = emit_hollow(canvas, "Costed", plan)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "costs.pptx"
            canvas.save(path)
            paths = decode_saved_paths(path)
        costs = dict(plan.costs)
        self.assertEqual(costs["shapes"], len(paths) + 1)
        self.assertEqual(costs["path_commands"], sum(sum(len(ring) + 1 for ring in p["rings"]) for p in paths))
        self.assertEqual(costs["native_vertices"], sum(sum(len(ring) for ring in p["rings"]) for p in paths))
        self.assertEqual(len(group.shapes), len(paths))
        self.assertEqual(costs["gradient_stops"], 0)
        self.assert_saved_oracle(source, plan, paths)
        for piece, saved in zip(plan.pieces, paths):
            metadata = saved["metadata"][0]
            self.assertEqual(metadata["role"], piece.role)
            self.assertEqual(metadata["face_sources"], list(piece.source_faces))
            self.assertEqual(metadata["source_sha256"], plan.source_sha256)
            self.assertEqual(metadata["edit_cost_shapes"], 1)

    def test_fixed_publication_view_refuses_unrepresentable_final_native_topology(self):
        # This source is usable at the explicit +37 degree view in the six
        # positive cases. Its -31 degree, half-size view creates an unresolved
        # final region at the native path grid. No camera/error fallback or
        # sliver repair is allowed merely to make emission succeed.
        source = structure_sources()[-1]
        camera = Camera(azimuth=-38, elevation=-31, origin=(290, 330), scale=24)
        with self.assertRaisesRegex(ValueError, "topology collapses|native precision"):
            prepare_hollow(source, camera, material=HollowMaterial(ambient=1))

    def test_saved_oracle_rejects_tampered_native_vertices(self):
        plan = self.plan(material=HollowMaterial(ambient=1))
        canvas = Canvas()
        group = emit_hollow(canvas, "Tamper probe", plan)
        shape = group.shapes[0]
        for point in shape._element.findall(".//" + A + "pt"):
            point.set("x", str(int(point.get("x")) + 60000))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tampered.pptx"
            canvas.save(path)
            with self.assertRaises(AssertionError):
                self.assert_saved_oracle(self.source, plan, decode_saved_paths(path))

    def test_budget_limits_and_frozen_replay_refuse_before_mutating_canvas(self):
        plan = self.plan(material=HollowMaterial(ambient=1))
        costs = dict(plan.costs)
        for budget in (HollowBudget(max_segments=12), HollowBudget(max_shapes=1),
                       HollowBudget(max_path_commands=2), HollowBudget(max_pair_tests=1)):
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                self.plan(budget=budget)
        exact = replace(plan.budget, max_shapes=costs["shapes"], max_path_commands=costs["path_commands"])
        # Existing visibility work may require more transient commands than
        # merged output; a total output cap is not a transient allocation cap.
        self.assertEqual(self.plan(material=HollowMaterial(ambient=1),
            budget=replace(exact, max_path_commands=12000)).pieces, plan.pieces)
        canvas = Canvas()
        prior = canvas.rect("User-owned", 10, 10, 30, 40, "123456")
        before = etree.tostring(canvas.slide._element)
        for changed in (replace(plan, source_sha256="0" * 64),
                        replace(plan, pieces=plan.pieces[:-1]),
                        replace(plan, costs=tuple((key, value + 1 if key == "shapes" else value) for key, value in plan.costs)),
                        replace(plan, geometry=replace(plan.geometry, segments=12))):
            with self.subTest(field=changed), self.assertRaises(HollowError):
                emit_hollow(canvas, "Forged plan", changed)
            self.assertEqual(etree.tostring(canvas.slide._element), before)
            self.assertIs(canvas.slide.shapes[0]._element, prior._element)

    def test_emit_restores_existing_node_identity_and_nested_topology_on_all_failures(self):
        plan = self.plan(material=HollowMaterial(ambient=1))
        for mode in ("raise", "success-mutation", "group-failure"):
            with self.subTest(mode=mode):
                canvas = Canvas()
                prior = canvas.rect("Prior rectangle", 10, 10, 20, 20, "123456")
                first = canvas.rect("Nested one", 40, 10, 20, 20, "654321")
                second = canvas.rect("Nested two", 65, 10, 20, 20, "ABCDEF")
                inner = canvas.group("Nested group", (first, second))
                text = canvas.text("Prior text", "Original", 10, 60, 150, 30)
                text_node = text._element.find(".//" + A + "t")
                nodes = tuple(canvas.slide._element.iter())
                topology = tuple((node, tuple(node)) for node in nodes)
                before = etree.tostring(canvas.slide._element)
                real_path, real_group = canvas.path, canvas.group
                calls = 0
                def mutate(*args, **kwargs):
                    nonlocal calls
                    output = real_path(*args, **kwargs)
                    calls += 1
                    if calls == 1 and mode != "group-failure":
                        prior.name = "Unexpected rename"
                        first._element.spPr.set("unexpected", "changed")
                        first._element.append(etree.Element("injected-child"))
                        text_node.text = "Changed"
                        text_node.tail = "Changed tail"
                        inner._element.remove(second._element)
                        canvas.slide.shapes._spTree.append(first._element)
                        canvas.slide.shapes._spTree.remove(prior._element)
                        if mode == "raise":
                            raise RuntimeError("injected after prior XML mutation")
                    return output
                def fail_group(*args, **kwargs):
                    real_group(*args, **kwargs)
                    raise RuntimeError("injected after native grouping")
                with patch.object(canvas, "path", side_effect=mutate):
                    if mode == "group-failure":
                        with patch.object(canvas, "group", side_effect=fail_group), self.assertRaises(RuntimeError):
                            emit_hollow(canvas, "Protected", plan)
                    else:
                        with self.assertRaises(RuntimeError if mode == "raise" else ValueError):
                            emit_hollow(canvas, "Protected", plan)
                self.assertEqual(etree.tostring(canvas.slide._element), before)
                self.assertEqual(tuple(canvas.slide._element.iter()), nodes)
                for node, children in topology:
                    self.assertEqual(tuple(node), children)
                self.assertIs(first._element.getparent(), inner._element)
                self.assertIs(second._element.getparent(), inner._element)
                self.assertIs(text._element.find(".//" + A + "t"), text_node)
                first.name = "Edited retained handle"
                self.assertEqual(inner.shapes[0].name, first.name)

    def test_returning_emitter_rejects_prior_scalar_mutation_and_success_only_appends(self):
        plan = self.plan(material=HollowMaterial(ambient=1))
        canvas = Canvas()
        first = canvas.rect("User-owned", 10, 10, 30, 30, "123456")
        nested = canvas.group("User group", (first,))
        text = canvas.text("User text", "Original", 10, 60, 120, 25)
        original_nodes = tuple(canvas.slide._element.iter())
        before = etree.tostring(canvas.slide._element)
        real_path = canvas.path
        def mutate_scalar(*args, **kwargs):
            result = real_path(*args, **kwargs)
            first.name = "Unexpected rename"
            text._element.find(".//" + A + "t").text = "Unexpected text"
            return result
        with patch.object(canvas, "path", side_effect=mutate_scalar), self.assertRaises(HollowError):
            emit_hollow(canvas, "Changed old content", plan)
        self.assertEqual(etree.tostring(canvas.slide._element), before)
        self.assertEqual(tuple(canvas.slide._element.iter()), original_nodes)
        old_order = tuple(canvas.slide.shapes._spTree)
        old_nested = tuple(nested._element.iter())
        output = emit_hollow(canvas, "Successful append", plan)
        self.assertEqual(tuple(canvas.slide.shapes._spTree), old_order + (output._element,))
        self.assertEqual(tuple(nested._element.iter()), old_nested)
        self.assertIs(first._element.getparent(), nested._element)

    def test_scene_context_transform_and_anchor_reprepare_use_same_world_source_once(self):
        registry = default_registry()
        register_hollow_revolution(registry, PreparedGeometry)
        raw = {"profile": {"stations": [[0, 1.1, .7], [2.7, 1.1, .7]],
                           "center": [.2, -.3, .4], "source_id": "concept:scene-hollow"},
               "camera": {"azimuth": 27, "elevation": 37, "origin": [130, 170], "scale": 35},
               "material": {"ambient": 1}}
        context = PreparationContext(Parameters({}), (23, 31), 1.5)
        adapter = registry.get("hollow_revolution")
        result = adapter.prepare(raw, context)
        plan = result.payload
        self.assertEqual(plan.source.center, (.2, -.3, .4))
        self.assertEqual(plan.camera.origin, (218, 286))
        self.assertEqual(plan.camera.scale, 52.5)
        direct = prepare_hollow(plan.source, plan.camera, material=plan.material)
        self.assertEqual(plan, direct)
        self.assertEqual(result.shape_count, dict(plan.costs)["shapes"])
        self.assertEqual(result.path_commands, dict(plan.costs)["path_commands"])
        changed = deepcopy(raw)
        changed["profile"]["stations"][-1][0] = 3.2
        updated = adapter.prepare(changed, context).payload
        self.assertNotEqual(dict(updated.anchors)["upper_axis"], dict(plan.anchors)["upper_axis"])
        self.assertEqual(dict(updated.anchors)["lower_axis"], dict(plan.anchors)["lower_axis"])
        self.assertNotEqual(updated.source_sha256, plan.source_sha256)
        for name, (world, screen) in updated.anchors:
            self.assertLess(math.dist(projected(updated.camera, world), screen), 1e-10)
        scene = {"schema_version": 1, "page": {"width": 600, "height": 500},
            "objects": [{"id": "assembly", "type": "group",
                "transform": {"translate": [23, 31], "scale": 1.5},
                "children": [{"id": "hollow", "type": "hollow_revolution", "geometry": raw}]}]}
        compiled = SceneCompiler(registry=registry).compile(scene)
        self.assertEqual(compiled.objects["hollow"].name, "hollow")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scene-hollow.pptx"
            compiled.canvas.save(path)
            self.assert_saved_oracle(plan.source, plan, decode_saved_paths(path))
        with self.assertRaises(ValueError):
            adapter.prepare(raw, replace(context, max_shapes=1))


if __name__ == "__main__":
    unittest.main()
