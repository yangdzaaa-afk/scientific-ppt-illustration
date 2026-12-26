# SPDX-License-Identifier: MIT
"""One standalone fixed-view material swatch, not a template for an entire drawing."""
import re
import unicodedata

HELP = "单独的原生材质样块需要一种材质（金属/陶瓷/哑光聚合物）、一种画框（平板/球/圆柱侧面）和基色 #RRGGBB 或约定样色。其他物体和效果须另作方案。"
BOUNDARY = "One editable, fixed-view material illustration. No actual 3-D solid, composition, measured texture, physical reflectance, or reconstruction of an attached image."
MATERIAL={"金属":"metal","陶瓷":"ceramic","哑光聚合物":"matte-polymer"}
SHAPE={"平板":"plane","平面":"plane","球形":"sphere","球体":"sphere","球":"sphere","圆柱侧面":"cylinder_side"}
COLOR={"铜色":"B87333","银灰色":"A8AFB6","瓷白色":"E8E4DA","灰蓝色":"7894A8"}
LIGHT={"左上光照":[-.5,-.6,1],"右上光照":[.5,-.6,1],"左下光照":[-.5,.6,1],"右下光照":[.5,.6,1]}


def requested(text):
    s=re.sub(r"\s+","",unicodedata.normalize("NFKC",text)).strip("。.!！").lower()
    if len(s)>480 or not re.search(r"材质样块|材质样片",s):return None
    clauses=re.split(r"[,，;；。]",s)
    m=re.fullmatch(r"(?:请)?(?:帮我)?(?:用pptx?)?(?:画|画出|做|做出|生成|绘制|制作)(?:一[块张个份])?(?:原生可编辑的?|可编辑的?原生|可编辑的?)?(.{1,36}?)(?:材质样块|材质样片)",clauses[0])
    if not m:return None
    desc=m[1].replace("的","")
    colors=[c for c in COLOR if c in desc]
    if len(colors)>1:return {"issue":HELP}
    if colors: desc=desc.replace(colors[0],"",1)
    pairs=[(m,k)for m in MATERIAL for k in SHAPE if desc in (m+k,k+m)]
    if len(pairs)!=1:return {"issue":HELP}
    mat,frame=pairs[0];rgb=COLOR[colors[0]] if colors else None;light=None;texture=None
    for clause in clauses[1:]:
        if clause in ("输出ppt","输出pptx","保留原生可编辑形状","做成原生ppt","原生可编辑","输出可编辑ppt"):continue
        if c:=re.fullmatch(r"(?:基色|底色|颜色)(?:为|用)?(?:#([0-9a-f]{6})|(铜色|银灰色|瓷白色|灰蓝色))",clause):
            v=c[1].upper() if c[1] else COLOR[c[2]]
            if rgb is not None and rgb!=v:return {"issue":"基色声明冲突；请给出一个 RGB。"}
            rgb=v;continue
        if clause in LIGHT:
            if light is not None:return {"issue":"请给出唯一光照方向。"}
            light=clause;continue
        if t:=re.fullmatch(r"纹理强度(?:为)?(0(?:\.\d{1,4})?)",clause):
            if texture is not None or float(t[1])>.25:return {"issue":"可编辑示意纹理强度为 0–0.25；请给出一个值。"}
            texture=float(t[1]);continue
        return {"issue":HELP}
    if rgb is None:return {"issue":HELP}
    return {"shape":SHAPE[frame],"material":MATERIAL[mat],"base_rgb":rgb,"light_from":light or "左上光照",
            "light_direction":LIGHT[light or "左上光照"],"texture_strength":texture or 0.0,
            "light_source":"declared" if light else "display default","color_basis":"illustrative swatch"}


def scene(swatch):
    size={"sphere":[204,204],"cylinder_side":[198,225],"plane":[340,156]}[swatch["shape"]]
    return {"schema_version":1,"page":{"width":640,"height":400},"metadata":{"scope":BOUNDARY},
            "objects":[{"id":"material-swatch","type":"material","geometry":{
                "frame":{"kind":swatch["shape"],"center":[320,200],"size":size},
                "material":{"material":swatch["material"],"base_rgb":swatch["base_rgb"],
                            "light_direction":swatch["light_direction"],"texture_strength":swatch["texture_strength"],
                            "contact_strength":0,"seed":0}}}]}
