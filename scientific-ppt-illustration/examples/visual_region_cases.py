# SPDX-License-Identifier: MIT
"""One Scene IR shape contract across three author-declared concept materials."""
def rectangle(x,y,w,h):
    def plus(a,b):
        return a+b if isinstance(a,(int,float)) and isinstance(b,(int,float)) else f"({a}) + ({b})"
    return {"op":"polygon","outer":[[x,y],[plus(x,w),y],[plus(x,w),plus(y,h)],[x,plus(y,h)]]}


def geometry(kind):
    if kind=="alloy":
        domain = {"op":"difference","a":rectangle(0,0,"w","h"),
                  "b":{"op":"polygon","outer":[["hole_x",35],["hole_x + 75",35],["hole_x + 75","h - 30"],["hole_x","h - 30"]]}}
        material = {"recipe":"metal","roughness":.24,"light_direction":[-.6,-.3,1]}
        texture = dict(id="brush",kind="brushed",color="D5E5EF",seed=2207,
                       angle_degrees=9,spacing="pitch",width=1.2,jitter=.25)
        fill,stroke = "6F919E",None
    elif kind=="composite":
        domain = {"op":"union","a":rectangle(0,0,"w * .43","h"),
                  "b":{"op":"difference","a":{"op":"polygon","outer":[["w * .57",0],["w",0],["w","h"],["w * .57","h"]]},
                       "b":{"op":"polygon","outer":[["w * .68",35],["w * .84",35],["w * .84","h - 35"],["w * .68","h - 35"]]}}}
        material = {"recipe":"matte-polymer","roughness":.78,"light_direction":[-.25,-.6,1]}
        texture = dict(id="fibers",kind="fibers",color="CDEBD9",seed=4431,
                       angle_degrees=0,spacing="pitch",width=1.4,fiber_length=27,fiber_gap=13,jitter=.4)
        fill,stroke = "497F74",None
    else:
        domain = {"op":"difference","a":rectangle(0,0,"w","h"),
                  "b":{"op":"polygon","outer":[["w * .76","h * .3"],["w + 5","h * .3"],["w + 5","h * .7"],["w * .76","h * .7"]]}}
        material = {"recipe":"ceramic","roughness":.48,"light_direction":[-.5,-.4,1]}
        texture = dict(id="grains",kind="grain",color="876A45",seed=779,
                       angle_degrees=17,spacing="pitch",width=1.5)
        fill,stroke = "DDCFAC",None
    return dict(region=domain,material=material,textures=[texture]),fill,stroke


def single_scene(kind,variant):
    geom,fill,stroke=geometry(kind)
    parameters={"w":480+variant*50,"h":175+variant*20,"hole_x":185+variant*24,
                "pitch":24+variant*3 if kind!="ceramic" else 82+variant*7,"gap":38+variant*4}
    relation={"alloy":"Charge collection","composite":"Inter-island transport","ceramic":"Support and heat pathway"}[kind]
    return dict(schema_version=1,page=dict(width=1200,height=675),parameters=parameters,
        style=dict(stroke=None),objects=[
            dict(id="title",type="text",geometry=dict(x=45,y=25,width=1110,height=48,
                text=f"One declared region / {kind} / variant {variant+1}"),style=dict(font_size=26,text_color="2D4552")),
            dict(id="body",type="visual_region",geometry=geom,transform=dict(translate=[140,210],scale=1.25),
                 style=dict(fill=fill,stroke=stroke),metadata=dict(role="concept material; single source region")),
            dict(id="readout",type="text",geometry=dict(x=0,y=0,width=290,height=55,text=relation),
                 layout=dict(target="body",self_anchor="left",target_anchor="right",offset=["gap",0]),
                 style=dict(font_size=18,text_color="3C5A68")),
            dict(id="flow",type="path",geometry=dict(commands=[["M",190,505],["L",620,505],["L",606,498],["M",620,505],["L",606,512]]),
                 style=dict(fill=None,stroke="B57538",line_width=2)),
            dict(id="note",type="text",geometry=dict(x=65,y=565,width=1090,height=45,
                text="Concept appearance: one region controls material, true holes and native texture. No measured microstructure."),
                 style=dict(font_size=14,text_color="687C85")),
        ])


def combined_scene():
    objects=[dict(id="title",type="text",geometry=dict(x=40,y=22,width=1110,height=48,
        text="Region → material → texture / one SceneCompiler"),style=dict(font_size=25,text_color="2D4552"))]
    for index,kind in enumerate(("alloy","composite","ceramic")):
        geom,fill,stroke=geometry(kind)
        identity="assembly-"+kind
        objects.append(dict(id=identity,type="visual_region",geometry=geom,
            transform=dict(translate=[90,150+index*148],scale=.60),style=dict(fill=fill,stroke=stroke)))
        objects.append(dict(id=kind+"-label",type="text",geometry=dict(x=0,y=0,width=520,height=40,
            text={"alloy":"Open collector → charge pathway","composite":"Separated membrane islands → transport","ceramic":"Notched support → local boundary network"}[kind]),
            layout=dict(target=identity,self_anchor="left",target_anchor="right",offset=[40,0]),
            style=dict(font_size=18,text_color="3C5A68")))
        y=f"150 + h * .30 + {index*148}"
        x0="90 + w * .60 + 10";x1="90 + w * .60 + 32";head="90 + w * .60 + 26"
        objects.append(dict(id=kind+"-direction",type="path",geometry=dict(commands=[["M",x0,y],["L",x1,y],["L",head,f"({y}) - 4"],["M",x1,y],["L",head,f"({y}) + 4"]]),
                            style=dict(fill=None,stroke="B57538",line_width=1.5)))
    objects.append(dict(id="note",type="text",geometry=dict(x=50,y=620,width=1090,height=25,
        text="Synthetic geometry and art controls; static native layers. Markers and labels update only when recompiling the source."),
        style=dict(font_size=12,text_color="687C85")))
    # All three nodes share parameter names; each domain/material/texture derives
    # from its own sole region declaration, not a repeated frame/clip description.
    return dict(schema_version=1,page=dict(width=1200,height=675),parameters=dict(w=480,h=175,hole_x=185,pitch=65),objects=objects)


def cases():
    return tuple(dict(name=f"{kind}-{variant+1}",scene=single_scene(kind,variant))
                 for kind in ("alloy","composite","ceramic") for variant in (0,1)) + (
                     dict(name="three-material-assembly",scene=combined_scene()),)


def independent_domains(scene):
    """Closed-form GEOS oracle for these cases; never calls scene_regions."""
    from shapely.geometry import box
    from shapely.affinity import scale,translate
    p=scene["parameters"];w,h=p["w"],p["h"]
    domains={"alloy":box(0,0,w,h).difference(box(p["hole_x"],35,p["hole_x"]+75,h-30)),
             "composite":box(0,0,w*.43,h).union(box(w*.57,0,w,h).difference(box(w*.68,35,w*.84,h-35))),
             "ceramic":box(0,0,w,h).difference(box(w*.76,h*.3,w+5,h*.7))}
    result={}
    for node in scene["objects"]:
        if node["type"]!="visual_region":continue
        kind=node["geometry"]["material"]["recipe"]
        kind={"metal":"alloy","matte-polymer":"composite","ceramic":"ceramic"}[kind]
        t=node.get("transform",{});s=t.get("scale",1);x,y=t.get("translate",[0,0])
        result[node["id"]]=translate(scale(domains[kind],xfact=s,yfact=s,origin=(0,0)),xoff=x,yoff=y)
    return result


def native_domain(shape):
    """Decode actual compound path, including islands nested inside holes.

    Finish rings around a source hole introduce an island inside the outer
    band's hole. Assign a hole to the smallest shell covering its *whole ring*,
    rather than assigning every contained representative point to every shell.
    """
    from shapely.geometry import Polygon,MultiPolygon
    from pptx_primitives import U
    ns='{http://schemas.openxmlformats.org/drawingml/2006/main}'
    xfrm=shape._element.spPr.find(ns+'xfrm');off,ext=xfrm.find(ns+'off'),xfrm.find(ns+'ext')
    path=shape._element.spPr.find('.//'+ns+'path');rings=[];active=None
    for command in path:
        op=command.tag.rsplit('}',1)[1]
        if op in ('moveTo','lnTo'):
            pt=command[0]
            p=(int(off.get('x'))/U+int(pt.get('x'))/int(path.get('w'))*int(ext.get('cx'))/U,
               int(off.get('y'))/U+int(pt.get('y'))/int(path.get('h'))*int(ext.get('cy'))/U)
            if op=='moveTo':
                if active is not None:raise AssertionError('open native domain ring')
                active=[p]
            else:active.append(p)
        elif op=='close':rings.append(tuple(active));active=None
        else:raise AssertionError('unexpected non-polygon native command')
    if active is not None:raise AssertionError('open native domain ring')
    def signed(r):return sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(r,r[1:]+r[:1]))/2
    shells=[r for r in rings if signed(r)>0];holes=[r for r in rings if signed(r)<0]
    owners=[[] for s in shells]
    for hole in holes:
        poly=Polygon(hole);candidates=[i for i,s in enumerate(shells) if Polygon(s).covers(poly)]
        if not candidates:raise AssertionError('native hole has no containing shell')
        owner=min(candidates,key=lambda i:Polygon(shells[i]).area);owners[owner].append(hole)
    parts=[Polygon(s,owners[i]) for i,s in enumerate(shells)]
    actual=parts[0] if len(parts)==1 else MultiPolygon(parts)
    if not actual.is_valid or actual.area<=0:raise AssertionError('native domain topology invalid')
    return actual


def assert_native_visual(group,plan,expected_domain):
    """Actual XML geometry/fill/cost vs independent domain and old fill fields."""
    from lxml import etree
    from pptx_primitives import Canvas,U
    from procedural_texture_cases import assert_native_oracle
    from grain_texture_cases import assert_oracle
    ns="{http://schemas.openxmlformats.org/drawingml/2006/main}"
    def frame(shape):
        x=shape._element.spPr.find(ns+"xfrm");off,ext=x.find(ns+"off"),x.find(ns+"ext")
        path=shape._element.spPr.find(".//"+ns+"path")
        return tuple(int(n.get(k)) for n,k in ((off,"x"),(off,"y"),(ext,"cx"),(ext,"cy"),(path,"w"),(path,"h")))
    def paint(shape):
        return tuple(etree.tostring(n) for n in shape._element.spPr if n.tag in (ns+"solidFill",ns+"gradFill"))
    maximum_area=0.;material=[]
    for index,layer in enumerate(plan.material_plan.layers):
        shape=next(s for s in group.shapes if s.name.endswith(' / material/'+layer.role))
        actual=native_domain(shape)
        error=actual.symmetric_difference(expected_domain).area
        threshold=max(.03,expected_domain.length*.0015)
        if error>threshold or actual.difference(expected_domain).area>threshold:
            raise AssertionError("material domain differs from independent case geometry")
        if len(getattr(actual,"geoms",(actual,)))!=plan.region.island_count:
            raise AssertionError("native material island count changed")
        reference=Canvas().path("unclipped reference",layer.commands,layer.fill.native())
        if frame(shape)!=frame(reference) or paint(shape)!=paint(reference):
            raise AssertionError("actual native paint frame/angle/stops/alpha differs from source")
        # Explicitly probe each exact hole representative; a background patch
        # would fail this decoded compound-path containment check.
        for shell,holes in plan.region.polygons:
            from shapely.geometry import Polygon
            if any(actual.contains(Polygon(hole).representative_point()) for hole in holes):
                raise AssertionError("true hole became a fill")
        maximum_area=max(maximum_area,error)
        material.append(dict(role=layer.role,fill=layer.fill.kind,frame=frame(shape),
                             area_error=error,allowance=threshold))
    texture=[]
    for index,item in enumerate(plan.passes):
        child=next(s for s in group.shapes if s.name.endswith(' / texture/'+item.request.identity))
        evidence=(assert_oracle(child,item.plan) if item.request.spec.__class__.__name__=="GrainSpec"
                  else assert_native_oracle(child,item.plan))
        texture.append(dict(id=item.request.identity,oracle=evidence))
    if plan.edge is not None:
        edge=next(s for s in group.shapes if s.name.endswith(' / finish/inner-edge'))
        actual=native_domain(edge)
        expected=expected_domain.difference(expected_domain.buffer(-plan.finish.edge_width,join_style='mitre',mitre_limit=2))
        if actual.symmetric_difference(expected).area>max(.03,expected.length*.0015):
            raise AssertionError('native inner edge differs from independent inset band')
    shapes=len(group._element.xpath('.//p:sp | .//p:grpSp'))+1
    commands=len(group._element.xpath('.//a:path/*'))
    stops=len(group._element.xpath('.//a:gradFill/a:gsLst/a:gs'))
    if (shapes,commands,stops)!=(plan.cost.shapes,plan.cost.path_commands,plan.cost.gradient_stops):
        raise AssertionError("exact XML composition cost differs")
    return dict(maximum_material_area_error=maximum_area,material=material,textures=texture,
                actual_shapes=shapes,actual_commands=commands,actual_gradient_stops=stops,
                islands=plan.region.island_count,holes=plan.region.hole_count)
