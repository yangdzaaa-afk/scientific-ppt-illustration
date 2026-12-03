# SPDX-License-Identifier: MIT
"""Plane material and bounded vector passes sharing one explicit PathRegion.

Only the domain's own bbox defines the paint frame. No arbitrary gradient clip,
texture warp, PBR or live PowerPoint reflow is implied. Shapely is loaded lazily
by the existing region/texture kernels, not by import or registration.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
from math import isfinite
import re

from material_compiler import GeometryFrame, MaterialBudget, MaterialSpec, prepare_material
from path_regions import PathRegion, RegionBudget, RegionRecord, prepare_native
from planar_geometry import PolygonRegion
from procedural_texture import TextureBudget, TextureSpec, prepare_texture, emit_texture
from grain_texture import GrainBudget, GrainSpec, prepare_grain, emit_grain


class VisualError(ValueError):
    """Invalid input, unsupported layer or native paint-frame mismatch."""


class VisualBudgetError(VisualError):
    """A per-object composition budget is exhausted before emission."""


@dataclass(frozen=True)
class VisualBudget:
    max_region_vertices: int = 4096
    max_texture_passes: int = 2
    max_material_layers: int = 4
    max_shapes: int = 1024
    max_path_commands: int = 20000
    max_gradient_stops: int = 9
    max_output_vertices: int = 100000
    max_clip_work_vertices: int = 1000000
    max_grain_sites: int = 320
    max_grain_pairs: int = 25440
    max_grain_bisector_checks: int = 4019520

    def __post_init__(self):
        for key, value in vars(self).items():
            if type(value) is not int or not 0 <= value <= getattr(type(self), key):
                raise VisualBudgetError(f"{key} must be an integer in [0,{getattr(type(self), key)}]")


@dataclass(frozen=True)
class VisualTexture:
    identity: str
    spec: object

    def __post_init__(self):
        if type(self.identity) is not str or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:-]{0,63}", self.identity):
            raise VisualError("texture id must be a bounded local identity")
        if type(self.spec) not in (TextureSpec, GrainSpec):
            raise VisualError("texture requires an exact TextureSpec or GrainSpec")
        type(self.spec)(**asdict(self.spec))


@dataclass(frozen=True)
class VisualCost:
    material_layers: int
    texture_passes: int
    shapes: int
    path_commands: int
    gradient_stops: int
    output_vertices: int
    clip_work_vertices: int
    grain_sites: int
    grain_pairs: int
    grain_bisector_checks: int


@dataclass(frozen=True)
class VisualPass:
    request: VisualTexture
    plan: object


@dataclass(frozen=True)
class PreparedVisualRegion:
    region: PathRegion
    material: MaterialSpec
    textures: tuple
    stroke: object
    line_width: float
    budget: VisualBudget
    domain: object
    material_plan: object
    passes: tuple
    paint_frame: tuple
    cost: VisualCost
    source_digest: str

    @property
    def bounds(self):
        return self.domain.bounds


def _number(value, label, low=0., high=1e9):
    try:
        valid = type(value) in (int, float) and isfinite(value) and low <= value <= high
    except OverflowError:
        valid = False
    if not valid:
        raise VisualError(f"{label} must be finite in [{low},{high}]")
    return float(value)


def solid_paint(value, label="paint", *, optional=False):
    """Canonical opaque/alpha solid; gradients are deliberately not base colors."""
    if value is None and optional:
        return None
    if type(value) is str:
        rgb, alpha = value, 100.
    elif type(value) in (tuple, list) and len(value) == 2:
        rgb, alpha = value
    else:
        raise VisualError(label + " requires an RGB solid or [RGB,alpha]")
    if type(rgb) is not str or not re.fullmatch(r"#?[0-9a-fA-F]{6}", rgb):
        raise VisualError(label + " requires six-digit RGB")
    return rgb.lstrip("#").upper(), _number(alpha, label + " alpha", 0., 100.)


def _frame(commands):
    """Exact Canvas.path off/ext and path viewport encoding, without a Canvas."""
    points = tuple((row[i], row[i+1]) for row in commands for i in range(1,len(row),2))
    left, top = min(p[0] for p in points), min(p[1] for p in points)
    w = max(max(p[0] for p in points)-left, .1)
    h = max(max(p[1] for p in points)-top, .1)
    return round(left*10160), round(top*10160), round(w*10160), round(h*10160), round(w*1000), round(h*1000)


def _actual_frame(shape):
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    xfrm = shape._element.spPr.find(ns+"xfrm")
    off, ext = xfrm.find(ns+"off"), xfrm.find(ns+"ext")
    path = shape._element.spPr.find(".//"+ns+"path")
    return tuple(int(node.get(key)) for node,key in ((off,"x"),(off,"y"),(ext,"cx"),(ext,"cy"),(path,"w"),(path,"h")))


def _check_cost(cost, budget):
    for key, value in vars(cost).items():
        if value > getattr(budget, "max_"+key):
            raise VisualBudgetError("aggregate visual "+key+" budget exceeded")


def _source(region, budget):
    if type(region) not in (PathRegion, PolygonRegion) or not region.polygons:
        raise VisualError("visual region must be a nonempty explicit PolygonRegion or PathRegion")
    if region.vertex_count > budget.max_region_vertices:
        raise VisualBudgetError("region vertex budget exceeded")
    records = region.records if type(region) is PathRegion else (
        RegionRecord("polygon_operand", sha256(repr(region.polygons).encode()).hexdigest()),)
    return PathRegion(region.polygons, records, max(3,budget.max_region_vertices))


def prepare_visual_region(region, material, textures=(), *, stroke=None, line_width=1., budget=None):
    """Pure finite composition in final page units. No second geometry/frame input."""
    budget = VisualBudget() if budget is None else budget
    if type(budget) is not VisualBudget or type(material) is not MaterialSpec:
        raise VisualError("exact VisualBudget and MaterialSpec required")
    VisualBudget(**asdict(budget))
    material = MaterialSpec(**asdict(material))
    if material.contact_strength != 0 or material.texture_strength != 0:
        raise VisualError("visual_region supports contact_strength=0 and texture_strength=0 only")
    if type(textures) not in (tuple,list) or len(textures) > budget.max_texture_passes:
        raise VisualBudgetError("texture passes must be a finite collection within the pass budget")
    if any(type(request) is not VisualTexture for request in textures):
        raise VisualError("exact VisualTexture requests required")
    requests = tuple(VisualTexture(r.identity,r.spec) for r in textures)
    if len({r.identity for r in requests}) != len(requests):
        raise VisualError("duplicate texture pass id")
    stroke = solid_paint(stroke, "outline", optional=True)
    line_width = _number(line_width,"outline width",0.,100.)
    if stroke is not None and line_width == 0:
        raise VisualError("visible outline requires positive line_width")
    source = _source(region,budget)
    if budget.max_path_commands < 1 or budget.max_output_vertices < source.vertex_count:
        raise VisualBudgetError("native region output budget exceeded")
    try:
        native = prepare_native(source, max_path_commands=budget.max_path_commands,
                                budget=RegionBudget(max_vertices=max(3,budget.max_region_vertices)))
        left,top,right,bottom = native.bounds
        frame = GeometryFrame("plane",((left+right)/2,(top+bottom)/2),(right-left,bottom-top))
        material_plan = prepare_material(frame,material,budget=MaterialBudget(4,5,20,9,0))
        paint_frame = _frame(native.commands)
        silhouette = material_plan.layers[0].commands
        if tuple(row[0] for row in silhouette) != ("M","L","L","L","Z"):
            raise VisualError("plane source silhouette must be a rectangle")
        for layer in material_plan.layers:
            if layer.role not in ("base","diffuse","specular","rim") or layer.fill.kind not in ("solid","linear"):
                raise VisualError("unsupported material layer or fill in bounded plane composition")
            if _frame(layer.commands) != paint_frame:
                raise VisualError("material source and clipped domain have different native paint frames")
            if layer.commands != silhouette:
                raise VisualError("plane material layers must share the identical rectangular silhouette")
        k = len(material_plan.layers)
        outline = int(stroke is not None)
        sums = dict(material_layers=k,texture_passes=len(requests),shapes=1+k+outline,
                    path_commands=(k+outline)*len(native.commands),
                    gradient_stops=material_plan.cost.gradient_stops,
                    output_vertices=(k+outline)*native.vertex_count,
                    clip_work_vertices=0,grain_sites=0,grain_pairs=0,grain_bisector_checks=0)
        _check_cost(VisualCost(**sums),budget)
        passes = []
        for request in requests:
            # Tighten the kernel's own preflight caps to the remaining aggregate
            # object quota; context budgets never mean scene-wide remaining work.
            remaining = {key:getattr(budget,"max_"+key)-sums[key] for key in sums}
            if (remaining["shapes"] < 2 or remaining["path_commands"] < 1 or
                    remaining["output_vertices"] < 4 or remaining["clip_work_vertices"] < 8):
                raise VisualBudgetError("insufficient remaining native/clip budget for texture pass")
            if type(request.spec) is GrainSpec:
                if min(remaining["grain_sites"],remaining["grain_pairs"],remaining["grain_bisector_checks"]) < 1:
                    raise VisualBudgetError("insufficient remaining grain combination budget")
                limits = GrainBudget(max_sites=min(160,remaining["grain_sites"]),
                    max_pairs=min(12720,remaining["grain_pairs"]),
                    max_bisector_checks=min(2009760,remaining["grain_bisector_checks"]),
                    max_source_vertices=min(4096,budget.max_region_vertices),
                    max_clip_work_vertices=min(500000,remaining["clip_work_vertices"]),
                    max_output_vertices=min(50000,remaining["output_vertices"]),
                    max_shapes=min(513,remaining["shapes"]),max_commands=min(15000,remaining["path_commands"]))
                plan = prepare_grain(source,request.spec,budget=limits)
                sums["grain_sites"] += len(plan.sites)
                sums["grain_pairs"] += plan.pair_candidates
                sums["grain_bisector_checks"] += plan.bisector_check_reservation
                work = plan.clip_work_vertex_reservation
            else:
                limits = TextureBudget(max_shapes=min(224,remaining["shapes"]),
                    max_commands=min(12000,remaining["path_commands"]),
                    max_vertices=min(50000,remaining["output_vertices"]),
                    max_work_vertices=min(250000,remaining["clip_work_vertices"]))
                plan = prepare_texture(source,request.spec,budget=limits)
                work = plan.candidate_segments*(source.vertex_count+4)
            sums["shapes"] += plan.shape_count
            sums["path_commands"] += plan.path_commands
            sums["output_vertices"] += sum(sum(row[0] != "Z" for row in p.commands) for p in plan.pieces)
            sums["clip_work_vertices"] += work
            _check_cost(VisualCost(**sums),budget)
            passes.append(VisualPass(request,plan))
    except ImportError as error:
        raise VisualError("visual_region requires the optional Shapely/GEOS backend") from error
    except ValueError as error:
        if isinstance(error,VisualError):
            raise
        cls = VisualBudgetError if "budget" in str(error).lower() else VisualError
        raise cls("visual preparation rejected: "+str(error)) from error
    digest = sha256(repr((source.polygons,source.records,material,requests,stroke,line_width)).encode()).hexdigest()
    return PreparedVisualRegion(source,material,requests,stroke,line_width,budget,native,
                                material_plan,tuple(passes),paint_frame,VisualCost(**sums),digest)


def emit_visual_region(canvas, name, plan):
    """Bounded deterministic replay precedes the first mutation; retain old nodes."""
    if type(name) is not str or not name.strip() or len(name)>128:
        raise VisualError("visual name must be nonempty bounded text")
    if type(plan) is not PreparedVisualRegion or type(plan.passes) is not tuple or type(plan.textures) is not tuple:
        raise VisualError("exact immutable PreparedVisualRegion required")
    if len(plan.passes)>2 or len(plan.textures)>2:
        raise VisualBudgetError("prepared pass collection cap exceeded")
    expected = prepare_visual_region(plan.region,plan.material,plan.textures,stroke=plan.stroke,
                                    line_width=plan.line_width,budget=plan.budget)
    if expected != plan:
        raise VisualError("visual plan differs from deterministic source replay")
    from edit_native import set_semantic_metadata
    tree = getattr(getattr(getattr(canvas,"slide",None),"shapes",None),"_spTree",None)
    if tree is None:
        raise VisualError("Canvas native shape tree required")
    original = tuple(tree)
    original_set = set(original)
    try:
        shapes = []
        def metadata(shape,local_id,role,**extra):
            set_semantic_metadata(shape,dict(kind="visual_region_leaf",owner=name,local_id=local_id,
                role=role,source_digest=plan.source_digest,**extra))
        for layer in plan.material_plan.layers:
            local_id = "material/"+layer.role
            shape = canvas.path(name+" / "+local_id,plan.domain.commands,layer.fill.native())
            if _actual_frame(shape) != plan.paint_frame:
                raise VisualError("emitted native material paint frame differs from prepared source")
            metadata(shape,local_id,layer.role,material=plan.material.material,recipe_sha256=plan.material_plan.recipe_sha256)
            shapes.append(shape)
        for item in plan.passes:
            pass_id = "texture/"+item.request.identity
            emitter = emit_grain if type(item.request.spec) is GrainSpec else emit_texture
            group = emitter(canvas,name+" / "+pass_id,item.plan)
            for shape,piece in zip(group.shapes,item.plan.pieces):
                source_id = ("boundary/%03d-%03d" % piece.site_pair if type(item.request.spec) is GrainSpec
                             else "strand/%03d" % (piece.source_index+1))
                shape.name = name+" / "+pass_id+"/"+source_id
                metadata(shape,pass_id+"/"+source_id,"texture",pass_id=item.request.identity,
                         source_pair=list(piece.site_pair) if type(item.request.spec) is GrainSpec else None,
                         source_index=piece.edge_index if type(item.request.spec) is GrainSpec else piece.source_index)
            set_semantic_metadata(group,dict(kind="visual_region_pass",owner=name,local_id=pass_id,
                                            source_digest=plan.source_digest))
            shapes.append(group)
        if plan.stroke is not None:
            shape = canvas.path(name+" / outline",plan.domain.commands,None,plan.stroke,plan.line_width)
            metadata(shape,"outline","outline")
            shapes.append(shape)
        group = canvas.group(name,shapes)
        count = len(group._element.xpath('.//p:sp | .//p:grpSp'))+1
        commands = len(group._element.xpath('.//a:path/*'))
        stops = len(group._element.xpath('.//a:gradFill/a:gsLst/a:gs'))
        vertices = len(group._element.xpath('.//a:path/*/a:pt'))
        if (count,commands,stops,vertices) != (plan.cost.shapes,plan.cost.path_commands,
                                              plan.cost.gradient_stops,plan.cost.output_vertices):
            raise VisualError("actual native visual cost differs from prepared declaration")
        set_semantic_metadata(group,dict(kind="visual_region",source_digest=plan.source_digest,cost=asdict(plan.cost)))
        return group
    except Exception:
        for node in tuple(tree):
            if node not in original_set:
                tree.remove(node)
        for index,node in enumerate(original):
            if node.getparent() is not tree:
                tree.insert(index,node)
            elif tree.index(node)!=index:
                tree.remove(node)
                tree.insert(index,node)
        raise
