# SPDX-License-Identifier: MIT
"""Build native reaction, device-flow and network C1 arrow examples."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples"))
from audit_pptx import audit
from curve_arrow_cases import build_cases
from curve_arrows import emit_curve_arrow, prepare_curve_arrow
from pptx_primitives import Canvas, U


def _new_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")


def _native_path(shape):
    rows = shape._element.xpath("./p:spPr/a:custGeom/a:pathLst/a:path")
    xframes = shape._element.xpath("./p:spPr/a:xfrm")
    if len(rows) != 1 or len(xframes) != 1:
        raise ValueError(f"{shape.name} lacks one native custom path/xfrm")
    path = rows[0]
    width, height = float(path.get("w")), float(path.get("h"))
    off = xframes[0].find("{http://schemas.openxmlformats.org/drawingml/2006/main}off")
    ext = xframes[0].find("{http://schemas.openxmlformats.org/drawingml/2006/main}ext")
    if off is None or ext is None or min(width, height) <= 0:
        raise ValueError("native arrow path transform is incomplete")

    def map_point(node):
        return (int(off.get("x")) / U + int(node.get("x")) / width * int(ext.get("cx")) / U,
                int(off.get("y")) / U + int(node.get("y")) / height * int(ext.get("cy")) / U)

    commands = []
    for command in path:
        tag = command.tag.rsplit("}", 1)[-1]
        if tag == "moveTo":
            commands.append(("M", map_point(command[0])))
        elif tag == "lnTo":
            commands.append(("L", map_point(command[0])))
        elif tag == "cubicBezTo":
            commands.append(("C", *(map_point(point) for point in command)))
        elif tag == "close":
            commands.append(("Z",))
        else:
            raise ValueError(f"unsupported emitted arrow path command {tag}")
    line = shape._element.xpath("./p:spPr/a:ln")
    stroke_width = int(line[0].get("w", "0")) / U if line else 0.0
    return tuple(commands), stroke_width


def _independent_probe(path, spec, prepared):
    """Decode actual DrawingML and densely evaluate independent Bernstein paths."""
    from pptx import Presentation
    from shapely.geometry import LineString, Point, Polygon

    presentation = Presentation(str(path))
    if len(presentation.slides) != 1:
        raise ValueError("each concept case must contain one slide")
    named = {shape.name: shape for shape in presentation.slides[0].shapes}
    shaft_name = f"{spec.route.route_id} / shaft"
    head_name = f"{spec.route.route_id} / arrowhead"
    shaft_commands, stroke_width = _native_path(named[shaft_name])
    head_commands, head_stroke_width = _native_path(named[head_name])
    if stroke_width <= 0 or head_stroke_width != 0:
        raise ValueError("native arrow roles have unexpected stroke widths")
    if not shaft_commands or shaft_commands[0][0] != "M" or any(row[0] != "C" for row in shaft_commands[1:]):
        raise ValueError("native shaft is not represented entirely by cubic Bezier segments")

    dense = []
    cubic_rows = []
    for command in shaft_commands[1:]:
        p0 = dense[-1] if dense else shaft_commands[0][1]
        _, p1, p2, p3 = command
        cubic_rows.append((p0, p1, p2, p3))
        for index in range(2001):
            t = index / 2000
            u = 1 - t
            dense.append(tuple(u**3*p0[axis] + 3*u*u*t*p1[axis] +
                               3*u*t*t*p2[axis] + t**3*p3[axis] for axis in (0, 1)))
    if not cubic_rows:
        raise ValueError("native shaft has no cubic commands")
    centerline = LineString(dense)
    if not centerline.is_simple:
        raise ValueError("independently sampled native shaft self-intersects")
    visible_shaft = centerline.buffer(stroke_width / 2, cap_style="round", join_style="round")

    polygon_points = []
    for command in head_commands:
        if command[0] == "M": polygon_points.append(command[1])
        elif command[0] == "L": polygon_points.append(command[1])
        elif command[0] != "Z": raise ValueError("native arrowhead is not a closed linear outline")
    if len(polygon_points) != 4 or polygon_points[0] != polygon_points[-1]:
        raise ValueError("native arrowhead does not have the expected triangular footprint")
    head = Polygon(polygon_points[:-1])
    if head.is_empty or not head.is_valid or head.area <= 0:
        raise ValueError("native arrowhead collapsed during serialization")

    obstacle_results = []
    target_id = spec.target_port.obstacle_id
    for value in spec.obstacles:
        source_id = value.source_id
        obstacle = value.region.to_geometry()
        shaft_distance = visible_shaft.distance(obstacle)
        if shaft_distance + .012 < spec.clearance:
            raise ValueError(f"native DrawingML stroke violates clearance to {source_id}: {shaft_distance}")
        head_distance = head.distance(obstacle)
        if source_id == target_id:
            if not obstacle.covers(Point(prepared.head_tip)) or not head.intersects(obstacle):
                raise ValueError("native arrowhead does not reach the declared target footprint")
        elif head.intersects(obstacle) or head_distance + .012 < spec.clearance:
            raise ValueError(f"native arrowhead collides with {source_id}")
        obstacle_results.append({"id":source_id,"native_stroke_net_clearance":shaft_distance,
                                 "native_head_distance":head_distance,
                                 "target_exemption":source_id == target_id})

    source_tangent = (cubic_rows[0][1][0]-cubic_rows[0][0][0],
                      cubic_rows[0][1][1]-cubic_rows[0][0][1])
    last = cubic_rows[-1]
    end_tangent = (last[3][0]-last[2][0], last[3][1]-last[2][1])
    head_tip = polygon_points[0]
    head_base = ((polygon_points[1][0]+polygon_points[2][0])/2,
                 (polygon_points[1][1]+polygon_points[2][1])/2)
    angle = math.degrees(math.acos(max(-1,min(1,
        ((head_tip[0]-head_base[0])*spec.target_port.direction[0]+
         (head_tip[1]-head_base[1])*spec.target_port.direction[1]) /
        (math.dist(head_tip,head_base)*math.hypot(*spec.target_port.direction))))))
    if angle > spec.endpoint_angle_tolerance_degrees + .02:
        raise ValueError("native serialized arrowhead misses its explicit target direction")
    source_norm = math.hypot(*source_tangent)
    source_angle = math.degrees(math.acos(max(-1,min(1,
        (source_tangent[0]*spec.source_port.direction[0]+source_tangent[1]*spec.source_port.direction[1]) /
        (source_norm*math.hypot(*spec.source_port.direction))))))
    if source_angle > spec.endpoint_angle_tolerance_degrees + .02:
        raise ValueError("native serialized shaft misses its explicit source direction")
    shaft_end_norm = math.hypot(*end_tangent)
    target_norm = math.hypot(*spec.target_port.direction)
    end_angle = math.degrees(math.acos(max(-1,min(1,
        (end_tangent[0]*spec.target_port.direction[0]+end_tangent[1]*spec.target_port.direction[1]) /
        (shaft_end_norm*target_norm)))))
    if end_angle > spec.endpoint_angle_tolerance_degrees + .02:
        raise ValueError("native serialized terminal tangent misses its explicit target direction")
    if math.dist(head_tip,prepared.head_tip) > .002 or math.dist(head_base,prepared.head_base) > .002:
        raise ValueError("native path quantization moved the explicit head join/tip")
    c1_joints=[]
    for a,b in zip(cubic_rows,cubic_rows[1:]):
        derivative_a=(3*(a[3][0]-a[2][0]),3*(a[3][1]-a[2][1]))
        derivative_b=(3*(b[1][0]-b[0][0]),3*(b[1][1]-b[0][1]))
        error=math.dist(derivative_a,derivative_b)
        c1_joints.append(error)
        if error > .01:
            raise ValueError(f"native cubic join is not C1 after quantization: {error}")
    return {"source_tangent":source_tangent,"source_angle_error_degrees":source_angle,
            "shaft_terminal_tangent":end_tangent,"shaft_end_angle_error_degrees":end_angle,
            "arrow_tip":head_tip,"arrow_base_center":head_base,"target_angle_error_degrees":angle,
            "c1_derivative_mismatch_native":c1_joints,"densely_sampled_native_points":len(dense),
            "native_shaft_outline_clearances":obstacle_results,
            "geometry_source":"DrawingML cubic/path coordinates decoded through serialized EMU xfrm; independent Bernstein sampling and Shapely stroke/polygon footprints"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    artifacts = []
    for case in build_cases():
        spec = case["spec"]
        prepared = prepare_curve_arrow(spec)
        canvas = Canvas(190, 210)
        context = case["context"]
        canvas.rect(context["source_name"], *context["source_box"], "E8EEF2", "557080")
        for obstacle in spec.obstacles:
            bounds = obstacle.region.to_geometry().bounds
            x0,y0,x1,y1 = bounds
            fill = "D8D2C4" if obstacle.source_id == context["blocker_name"].lower().replace(" ","-") else "DCE8D9"
            canvas.rect(obstacle.source_id, x0,y0,x1-x0,y1-y0,fill,"7C8279")
        # The route's explicit exemption applies only to the filled target tip.
        shapes = emit_curve_arrow(canvas, prepared, name=spec.route.route_id)
        canvas.text(f"{case['family']} title", case["title"], 12, 10, 166, 12, size=11, hex_color="203744")
        canvas.text(f"{case['family']} caption", case["description"], 12, 27, 166, 10, size=7, hex_color="455762")
        canvas.text(f"{case['family']} source", context["source_name"], 8, 172, 58, 8, size=6, hex_color="3C4850")
        canvas.text(f"{case['family']} target", context["target_name"], 145, 172, 42, 8, size=6, hex_color="3C4850")
        pptx = out / f"{case['family']}.pptx"
        canvas.save(pptx)
        report = audit(pptx, require_native=True)
        if report["errors"] or report["warnings"]:
            raise ValueError(f"strict native audit failed for {pptx.name}: {report['errors']}/{report['warnings']}")
        if report.get("package_image_usage",{}).get("pictures",0) != 0:
            raise ValueError("curve arrow benchmark must remain native and media-free")
        native_probe = _independent_probe(pptx,spec,prepared)
        artifacts.append({"family":case["family"],"title":case["title"],"description":case["description"],
            "pptx":pptx.name,"pptx_sha256":sha256(pptx.read_bytes()).hexdigest(),
            "native_audit":{"errors":0,"warnings":0,"pictures":0,"media_files":len(report["media_files"])},
            "prepared_costs":dict(prepared.costs),"prepared_clearances":prepared.obstacle_clearances,
            "curve_error_bound":prepared.curve_error_bound,
            "native_independent_probe":native_probe,
            "native_shape_names":[shape.name for shape in shapes],
            "source_endpoints":{"source_id":spec.route.source_id,"source_port":spec.source_port.point,
                "source_direction":spec.source_port.direction,"target_id":spec.route.target_id,
                "target_port":spec.target_port.point,"target_direction":spec.target_port.direction,
                "target_obstacle_exemption":spec.target_port.obstacle_id}})
    manifest = {"schema_version":1,"benchmark":"C1 smooth scientific arrows over caller-supplied visibility routes",
        "generator":"examples/build_curve_arrow_benchmark.py",
        "generator_sha256":sha256(Path(__file__).read_bytes()).hexdigest(),
        "cases_sha256":sha256(Path(__file__).with_name("curve_arrow_cases.py").read_bytes()).hexdigest(),
        "runtime_sha256":sha256((ROOT/"scripts/curve_arrows.py").read_bytes()).hexdigest(),
        "outputs":artifacts,"verification_scope":[
            "Native DrawingML C cubic shafts and triangle arrowheads; no raster picture fallback.",
            "C1 control geometry is checked after native quantization; C2 is not claimed.",
            "Dense independent native curve sampling checks stroke and arrowhead footprints against caller-defined PolygonRegion obstacles.",
            "PowerPoint rendering/edit/save-reopen are not performed by this worker."]}
    _new_json(out/"benchmark-manifest.json",manifest)
    print(json.dumps({"out_dir":str(out),"files":[row["pptx"] for row in artifacts],
        "native_audits":"3 outputs: 0 errors / 0 warnings / 0 pictures",
        "independent_oracles":"dense DrawingML cubic, stroke outline, arrowhead, C1 joints, target direction"},indent=2))


if __name__ == "__main__":
    main()
