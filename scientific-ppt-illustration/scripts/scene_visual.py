# SPDX-License-Identifier: MIT
"""Explicit opt-in Scene IR adapter: one region supplies every visual layer."""
from dataclasses import asdict
from hashlib import sha256
import json

from material_compiler import MaterialSpec
from path_regions import PathRegion, RegionBudget, RegionRecord, transform_region
from procedural_texture import TextureSpec
from grain_texture import GrainSpec
from visual_region import (VisualBudget,VisualError,VisualTexture,SurfaceFinish,solid_paint,
                           prepare_visual_region,emit_visual_region)
import scene_regions


def _keys(value,allowed,required,label):
    if type(value) is not dict or set(value)-set(allowed) or set(required)-set(value):
        raise VisualError(label+" has unknown or missing fields")


def register_visual_scene(registry, PreparedGeometry, *, kind="visual_region", budget=None):
    """Caller-owned registry only. Numeric fields use the host bounded evaluator.

    style.fill supplies base RGB/per-layer alpha; style.stroke/line_width supply
    the optional last outline. Material has no second base color or opacity.
    All texture lengths scale once; seed/angle/color and light do not scale.
    """
    budget = VisualBudget() if budget is None else budget
    if type(budget) is not VisualBudget:
        raise VisualError("exact VisualBudget required")
    VisualBudget(**asdict(budget))

    def prepare(geometry,context):
        _keys(geometry,("region","material","textures","finish"),("region","material"),"visual geometry")
        raw_finish=geometry.get("finish",{})
        _keys(raw_finish,tuple(SurfaceFinish.__dataclass_fields__),(),"surface finish")
        finish_values={key:(value if key=="coordinated" else context.numeric(value)*(
            context.scale if key=="edge_width" else 1)) for key,value in raw_finish.items()}
        finish=SurfaceFinish(**finish_values)
        raw_material = geometry["material"]
        controls = ("specular_strength","highlight_width","edge_darkening","roughness",
                    "contact_strength","texture_strength")
        _keys(raw_material,("recipe","light_direction",*controls),("recipe",),"visual material")
        base,alpha = solid_paint(context.style["fill"],"style.fill")
        values = {key:context.numeric(raw_material[key]) for key in controls if key in raw_material and raw_material[key] is not None}
        values.setdefault("contact_strength",0)
        values.setdefault("texture_strength",0)
        if values["contact_strength"] != 0 or values["texture_strength"] != 0:
            raise VisualError("contact_strength and texture_strength must be zero; use explicit visual passes")
        if "light_direction" in raw_material:
            direction = raw_material["light_direction"]
            if type(direction) not in (list,tuple) or len(direction)!=3:
                raise VisualError("light_direction requires three numeric expressions")
            values["light_direction"] = tuple(context.numeric(v) for v in direction)
        material = MaterialSpec(material=raw_material["recipe"],base_rgb=base,opacity=alpha,**values)
        raw_passes = geometry.get("textures",[])
        if type(raw_passes) is not list or len(raw_passes)>budget.max_texture_passes:
            raise VisualError("textures must be a bounded list of 0-2 passes")
        requests = []
        for raw in raw_passes:
            if type(raw) is not dict:
                raise VisualError("texture pass must be an object")
            kind = raw.get("kind")
            common = ("id","kind","color","seed","spacing","width","angle_degrees")
            extra = ("fiber_length","fiber_gap","jitter") if kind=="fibers" else ("jitter",) if kind=="brushed" else ()
            _keys(raw,(*common,*extra),("id","kind","color","seed","spacing","width"),"visual texture")
            if kind not in ("brushed","fibers","grain"):
                raise VisualError("visual texture kind must be brushed, fibers or grain")
            lengths = {"spacing","width","fiber_length","fiber_gap","jitter"}
            values = {key:context.numeric(value)*(context.scale if key in lengths else 1)
                      for key,value in raw.items() if key in lengths or key=="angle_degrees"}
            values.setdefault("angle_degrees",0.)
            if kind=="fibers":
                values.setdefault("fiber_length",12.*context.scale)
                values.setdefault("fiber_gap",3.*context.scale)
            spec = (GrainSpec(color=raw["color"],seed=raw["seed"],**values) if kind=="grain" else
                    TextureSpec(kind=kind,color=raw["color"],seed=raw["seed"],**values))
            requests.append(VisualTexture(raw["id"],spec))
        if len({r.identity for r in requests}) != len(requests):
            raise VisualError("duplicate texture pass id")
        # Deliberately reuse and bind the existing private expression contract;
        # it validates the entire tree before _evaluate invokes Shapely.
        expression = scene_regions._expression(geometry["region"],context)
        expression_sha = sha256(json.dumps(expression,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        try:
            polygon = scene_regions._evaluate(expression)
            if polygon.vertex_count > budget.max_region_vertices:
                raise VisualError("evaluated region exceeds visual source vertex budget")
            local = PathRegion(polygon.polygons,(RegionRecord("scene_region_expression",expression_sha),),
                               max(3,budget.max_region_vertices))
            tx,ty = context.translation
            page = transform_region(local,(context.scale,0.,0.,context.scale,tx,ty),
                budget=RegionBudget(max_vertices=max(3,budget.max_region_vertices)))
        except ImportError as error:
            raise VisualError("visual_region requires the optional Shapely/GEOS backend") from error
        effective = VisualBudget(**{**asdict(budget),"max_shapes":min(budget.max_shapes,context.max_shapes),
                                    "max_path_commands":min(budget.max_path_commands,context.max_path_commands)})
        plan = prepare_visual_region(page,material,tuple(requests),stroke=context.style["stroke"],
                                     line_width=context.style["line_width"],budget=effective,finish=finish)
        return PreparedGeometry(plan,plan.bounds,plan.cost.path_commands,plan.cost.shapes)

    registry.register(kind,prepare,lambda canvas,identity,payload,style:emit_visual_region(canvas,identity,payload))
    return registry
