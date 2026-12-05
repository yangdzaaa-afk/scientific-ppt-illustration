# SPDX-License-Identifier: MIT
"""Source-owned 2D regions, one selection, and bounded native multi-view plans.

Contours exposed to other planners use the actual native path-grid/EMU map.
No registry hooks, 3D projection, UV unwrap or inferred scientific geometry.
"""
from dataclasses import asdict, dataclass, fields
from hashlib import sha256
from itertools import islice
import json
from math import cos, hypot, isfinite, pi, sin
import re

from planar_geometry import PolygonRegion
from path_regions import PathRegion, RegionBudget, prepare_native

MODEL = 'source-region-views-v1'
_CAPS = dict(max_views=8, max_features=64, max_input_vertices=4096,
             max_output_vertices=20000, max_shapes=600, max_commands=20000,
             max_work=2000000)


def _text(value, label, maximum=256):
    if type(value) is not str or not value.strip() or len(value) > maximum:
        raise ValueError(label+' must be bounded nonempty text')
    return value


def _id(value):
    if type(value) is not str or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}', value):
        raise ValueError('IDs require 1..64 letters/digits/_.:-')
    return value


def _number(value):
    if type(value) not in (int, float):
        raise ValueError('finite non-bool numbers required')
    try:
        result=float(value)
    except (OverflowError,ValueError) as error:
        raise ValueError('finite numeric range exceeded') from error
    if not isfinite(result):
        raise ValueError('finite non-bool numbers required')
    return result


def _seq(value, maximum):
    if isinstance(value,(str,bytes)):
        raise ValueError('nontext bounded sequence required')
    try:
        result = tuple(islice(iter(value), maximum+1))
    except TypeError as error:
        raise ValueError('bounded sequence required') from error
    if len(result) > maximum:
        raise ValueError('sequence exceeds finite cap')
    return result


def _point(value):
    value = _seq(value, 2)
    if len(value) != 2:
        raise ValueError('point requires exactly two coordinates')
    return tuple(_number(x) for x in value)


def _kind(value):
    if value not in ('planar', 'parameter'):
        raise ValueError('coordinate_kind must be planar or parameter')
    return value


def _region(value):
    if type(value) not in (PolygonRegion, PathRegion):
        raise ValueError('validated PolygonRegion or PathRegion required')
    # A fresh snapshot validates topology and avoids sharing an exposed GEOS object.
    return PolygonRegion.from_polygons(value.polygons, max_vertices=20000)


def _region_record(value):
    record = dict(kind=type(value).__name__, polygons=value.polygons)
    if type(value) is PathRegion:
        record['history'] = tuple(asdict(r) for r in value.records)
    return record


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def _digest(value):
    return sha256(_json(value).encode()).hexdigest()


@dataclass(frozen=True)
class SourceFeature:
    feature_id: str
    point: tuple

    def __post_init__(self):
        _id(self.feature_id)
        object.__setattr__(self, 'point', _point(self.point))


@dataclass(frozen=True)
class SourceRegion:
    source_id: str
    geometry: object
    coordinate_kind: str
    units: str
    features: tuple = ()
    provenance: tuple = ()

    def __post_init__(self):
        _id(self.source_id); _kind(self.coordinate_kind); _text(self.units, 'units', 80)
        if type(self.geometry) not in (PolygonRegion, PathRegion):
            raise ValueError('source requires PolygonRegion or PathRegion')
        features = _seq(self.features, 64)
        if any(type(f) is not SourceFeature for f in features) or len({f.feature_id for f in features}) != len(features):
            raise ValueError('unique source feature IDs required')
        object.__setattr__(self, 'features', features)
        object.__setattr__(self, 'provenance', tuple(_text(v, 'provenance') for v in _seq(self.provenance, 16)))


@dataclass(frozen=True)
class Selection:
    selection_id: str
    source_id: str
    geometry: object
    coordinate_kind: str
    units: str

    def __post_init__(self):
        _id(self.selection_id); _id(self.source_id); _kind(self.coordinate_kind)
        _text(self.units, 'units', 80)
        if type(self.geometry) not in (PolygonRegion, PathRegion):
            raise ValueError('selection requires PolygonRegion or PathRegion')


@dataclass(frozen=True)
class View:
    view_id: str
    source_id: str
    selection_id: str
    view_kind: str
    transform: tuple
    display_scale_note: str

    def __post_init__(self):
        _id(self.view_id); _id(self.source_id); _id(self.selection_id)
        if self.view_kind not in ('overview', 'geometric-planar', 'parameter-chart'):
            raise ValueError('unsupported view kind')
        _text(self.display_scale_note, 'display_scale_note')
        values = _seq(self.transform, 6)
        if len(values) != 6:
            raise ValueError('affine requires a,b,c,d,e,f')
        values = tuple(_number(x) for x in values)
        if max(map(abs, values)) > 1000000:
            raise ValueError('affine coefficient/translation cap exceeded')
        a,b,c,d,_,_ = values
        n1,n2 = hypot(a,b),hypot(c,d)
        if min(n1,n2) < 1e-6 or max(n1,n2) > 1e6 or abs((a/n1)*(d/n2)-(b/n1)*(c/n2)) < 1e-10:
            raise ValueError('affine is singular, near singular or out of scale range')
        object.__setattr__(self, 'transform', values)


@dataclass(frozen=True)
class RegionViewStyle:
    body_rgb: str = '708D9B'
    selection_rgb: str = 'A9CDCA'
    feature_rgb: str = 'BD673E'
    feature_radius_px: float = 3.0

    def __post_init__(self):
        for name in ('body_rgb', 'selection_rgb', 'feature_rgb'):
            value = getattr(self,name)
            if type(value) is not str or not re.fullmatch(r'[0-9a-fA-F]{6}',value):
                raise ValueError('explicit six-digit RGB required')
            object.__setattr__(self,name,value.upper())
        radius = _number(self.feature_radius_px)
        if not 0 <= radius <= 12:
            raise ValueError('feature display radius must be in [0,12] page px')
        object.__setattr__(self,'feature_radius_px',radius)


@dataclass(frozen=True)
class RegionViewBudget:
    max_views: int = 8
    max_features: int = 64
    max_input_vertices: int = 4096
    max_output_vertices: int = 20000
    max_shapes: int = 600
    max_commands: int = 20000
    max_work: int = 2000000

    def __post_init__(self):
        for name,cap in _CAPS.items():
            value = getattr(self,name)
            if type(value) is not int or not 0 <= value <= cap:
                raise ValueError(name+' must only lower finite cap')


@dataclass(frozen=True)
class ViewAnchor:
    feature_id: str
    source_point: tuple
    page_point: tuple
    in_view: bool
    in_selection: bool


@dataclass(frozen=True)
class RegionViewCost:
    shapes: int
    commands: int
    vertices: int
    work: int


@dataclass(frozen=True)
class RegionViewLayer:
    role: str
    commands: tuple
    fill_rgb: str
    page_contour: PolygonRegion
    feature_id: str = ''
    max_native_displacement_px: float = 0.0

    def record(self):
        return dict(role=self.role,commands=self.commands,fill_rgb=self.fill_rgb,
                    page_contour=self.page_contour.polygons,feature_id=self.feature_id,
                    max_native_displacement_px=self.max_native_displacement_px)


@dataclass(frozen=True)
class PreparedView:
    view_id: str
    source_id: str
    selection_id: str
    coordinate_kind: str
    units: str
    view_kind: str
    transform: tuple
    display_scale_note: str
    source_bounds: tuple
    selection_bounds: tuple
    page_contour: PolygonRegion
    selection_contour: PolygonRegion
    ink_contour: PolygonRegion
    anchors: tuple
    selection_frame_anchors: tuple
    layers: tuple

    def record(self):
        return {**{f.name:getattr(self,f.name) for f in fields(self)
                   if f.name not in ('page_contour','selection_contour','ink_contour','anchors','layers')},
                'page_contour':self.page_contour.polygons,
                'selection_contour':self.selection_contour.polygons,
                'ink_contour':self.ink_contour.polygons,
                'anchors':tuple(asdict(a) for a in self.anchors),
                'layers':tuple(layer.record() for layer in self.layers)}


def _source_record(source):
    return dict(source_id=source.source_id, geometry=_region_record(source.geometry),
                coordinate_kind=source.coordinate_kind,units=source.units,
                features=tuple(asdict(f) for f in source.features),provenance=source.provenance)


def _selection_record(selection):
    return dict(selection_id=selection.selection_id,source_id=selection.source_id,
                geometry=_region_record(selection.geometry),coordinate_kind=selection.coordinate_kind,
                units=selection.units)


@dataclass(frozen=True)
class PreparedRegionViews:
    source: SourceRegion
    selection: Selection
    requests: tuple
    style: RegionViewStyle
    budget: RegionViewBudget
    min_feature: float
    source_bounds: tuple
    selection_bounds: tuple
    selected_region: PolygonRegion
    views: tuple
    cost: RegionViewCost
    source_sha256: str

    def view(self, view_id):
        matches = tuple(v for v in self.views if v.view_id == view_id)
        if len(matches) != 1:
            raise ValueError('unknown/ambiguous view ID')
        return matches[0]

    def record(self):
        return dict(model=MODEL,source=_source_record(self.source),selection=_selection_record(self.selection),
                    requests=tuple(asdict(v) for v in self.requests),style=asdict(self.style),
                    budget=asdict(self.budget),min_feature=self.min_feature,
                    source_bounds=self.source_bounds,selection_bounds=self.selection_bounds,
                    selected_region=self.selected_region.polygons,views=tuple(v.record() for v in self.views),
                    cost=asdict(self.cost),source_sha256=self.source_sha256,
                    metric_claim='similarity display of a sampled planar source' if self.source.coordinate_kind=='planar'
                    else 'affine parameter chart; no length/area preservation or 3D zoom claim')

    @property
    def sha256(self):
        return _digest(self.record())


def _map(point,matrix):
    a,b,c,d,e,f = matrix; x,y = point
    result = (a*x+c*y+e,b*x+d*y+f)
    if not all(isfinite(v) for v in result):
        raise ValueError('nonfinite transformed coordinates')
    return result


def _mapped(region,matrix):
    return PolygonRegion.from_polygons(tuple((tuple(_map(p,matrix) for p in shell),
        tuple(tuple(_map(p,matrix) for p in hole) for hole in holes))
        for shell,holes in region.polygons),max_vertices=20000)


def prepare_region_views(source, selection, views, *, style=RegionViewStyle(),
                         budget=RegionViewBudget(), min_feature=.001):
    """Derive every native body and selected detail from one shared intersection."""
    if type(source) is not SourceRegion or type(selection) is not Selection:
        raise ValueError('SourceRegion and Selection required')
    if type(style) is not RegionViewStyle or type(budget) is not RegionViewBudget:
        raise ValueError('known immutable style/budget required')
    SourceRegion(source.source_id,source.geometry,source.coordinate_kind,source.units,
                 source.features,source.provenance)
    Selection(selection.selection_id,selection.source_id,selection.geometry,
              selection.coordinate_kind,selection.units)
    for feature in source.features:
        SourceFeature(feature.feature_id,feature.point)
    # Revalidate all declared limits even for dataclasses.replace/forged payloads.
    RegionViewBudget(**asdict(budget)); RegionViewStyle(**asdict(style))
    views = _seq(views,8)
    if not views or len(views)>budget.max_views or any(type(v) is not View for v in views):
        raise ValueError('bounded nonempty View sequence required')
    if len({v.view_id for v in views})!=len(views):
        raise ValueError('unique view IDs required')
    if (source.source_id,source.coordinate_kind,source.units)!=(selection.source_id,selection.coordinate_kind,selection.units):
        raise ValueError('selection source/coordinate kind/units mismatch')
    if len(source.features)>budget.max_features:
        raise ValueError('feature budget exceeded')
    min_feature=_number(min_feature)
    if not .0001<=min_feature<=1:
        raise ValueError('native minimum feature must be in [.0001,1] page px')
    for v in views:
        if (v.source_id,v.selection_id)!=(source.source_id,selection.selection_id):
            raise ValueError('view has foreign source/selection identity')
        View(**asdict(v))
        a,b,c,d,_,_=v.transform; n1,n2=hypot(a,b),hypot(c,d)
        if source.coordinate_kind=='planar':
            if v.view_kind not in ('overview','geometric-planar') or abs(n1-n2)>1e-12*max(n1,n2) or abs((a/n1)*(c/n2)+(b/n1)*(d/n2))>1e-12:
                raise ValueError('planar geometric views require an invertible similarity')
        elif v.view_kind not in ('overview','parameter-chart'):
            raise ValueError('parameter source cannot be geometric-planar zoom')
    count=source.geometry.vertex_count+selection.geometry.vertex_count
    if count>budget.max_input_vertices:
        raise ValueError('input vertex budget exceeded')
    work=source.geometry.vertex_count*selection.geometry.vertex_count+len(source.features)*count
    if work>budget.max_work:
        raise ValueError('region intersection work capacity exceeded')
    s=_region(source.geometry); clip=_region(selection.geometry)
    if s.is_empty or clip.is_empty:
        raise ValueError('empty source or selection')
    sg=s.to_geometry(); selected=PolygonRegion.from_geometry(sg.intersection(clip.to_geometry()),max_vertices=20000)
    if selected.is_empty:
        raise ValueError('selection has no filled intersection')
    from shapely.geometry import Point
    from shapely.ops import unary_union
    selected_geometry=selected.to_geometry()
    for feature in source.features:
        if not sg.covers(Point(feature.point)):
            raise ValueError('feature is outside the filled source (or in a hole)')
    source_bounds=tuple(sg.bounds); selection_bounds=tuple(selected_geometry.bounds)
    source_sha=_digest(_source_record(source)); prepared=[]; command_count=0; vertex_count=0
    region_budget=RegionBudget(max_vertices=20000)
    for request in views:
        layers=[]
        def layer(role,region,fill,feature_id=''):
            nonlocal command_count,vertex_count,work
            work+=region.vertex_count*3
            if work>budget.max_work:
                raise ValueError('view preparation work budget exceeded')
            native=prepare_native(region,min_feature=min_feature,max_path_commands=20000,budget=region_budget)
            command_count+=len(native.commands); vertex_count+=native.vertex_count
            if command_count>budget.max_commands or vertex_count>budget.max_output_vertices:
                raise ValueError('aggregate native command/vertex budget exceeded')
            value=RegionViewLayer(role,native.commands,fill,
                PolygonRegion.from_polygons(native.quantized_polygons,max_vertices=20000),
                feature_id,native.max_vertex_displacement)
            layers.append(value); return value.page_contour
        is_overview=request.view_kind=='overview'
        page_contour=layer('body',_mapped(s if is_overview else selected,request.transform),
                           style.body_rgb if is_overview else style.selection_rgb)
        selection_page=_mapped(selected,request.transform)
        selection_contour=(layer('selected',selection_page,style.selection_rgb) if is_overview
                           else page_contour)
        anchors=[]
        for feature in source.features:
            inside=bool(selected_geometry.covers(Point(feature.point)))
            anchor=ViewAnchor(feature.feature_id,feature.point,_map(feature.point,request.transform),
                              is_overview or inside,inside)
            anchors.append(anchor)
            if anchor.in_view and style.feature_radius_px:
                x,y=anchor.page_point; r=style.feature_radius_px
                marker=PolygonRegion(tuple((x+r*cos(2*pi*j/16),y+r*sin(2*pi*j/16)) for j in range(16)))
                layer('feature:'+feature.feature_id,marker,style.feature_rgb,feature.feature_id)
        ink=PolygonRegion.from_geometry(unary_union(tuple(v.page_contour.to_geometry() for v in layers)),max_vertices=20000)
        x0,y0,x1,y1=selection_bounds
        frames=tuple((name,_map(point,request.transform)) for name,point in (
            ('top_left',(x0,y0)),('top_right',(x1,y0)),('bottom_right',(x1,y1)),
            ('bottom_left',(x0,y1)),('center',((x0+x1)/2,(y0+y1)/2))))
        prepared.append(PreparedView(request.view_id,source.source_id,selection.selection_id,
            source.coordinate_kind,source.units,request.view_kind,request.transform,
            request.display_scale_note,source_bounds,selection_bounds,page_contour,
            selection_contour,ink,tuple(anchors),frames,tuple(layers)))
    cost=RegionViewCost(1+len(prepared)+sum(len(v.layers) for v in prepared),command_count,vertex_count,work)
    if cost.shapes>budget.max_shapes:
        raise ValueError('aggregate native shape budget exceeded')
    plan=PreparedRegionViews(source,selection,views,style,budget,min_feature,source_bounds,
                             selection_bounds,selected,tuple(prepared),cost,source_sha)
    if len(_json(plan.record()).encode())>8000000:
        raise ValueError('finite prepared record exceeds 8MB')
    return plan


def emit_region_views(canvas,name,prepared):
    """Replay the bounded plan, append one root, preserve old slide node handles."""
    from lxml import etree
    from pptx_primitives import Canvas
    if type(prepared) is not PreparedRegionViews or type(prepared.views) is not tuple:
        raise ValueError('known frozen multi-view plan required')
    replay=prepare_region_views(prepared.source,prepared.selection,prepared.requests,
        style=prepared.style,budget=prepared.budget,min_feature=prepared.min_feature)
    if _json(replay.record())!=_json(prepared.record()):
        raise ValueError('prepared region views differ from deterministic replay')
    _text(name,'root name',100)
    if not isinstance(canvas,Canvas) or any(s.name==name for s in canvas.slide.shapes):
        raise ValueError('Canvas and unique root name required')
    digest=prepared.sha256
    slide=canvas.slide._element; tree=canvas.slide.shapes._spTree
    def snapshot(node):
        return (node,node.tag,dict(node.attrib),etree._Element.text.__get__(node),
                etree._Element.tail.__get__(node),tuple(snapshot(c) for c in node))
    state=snapshot(slide)
    def restore(s):
        node,tag,attrs,text,tail,children=s
        node.tag=tag;node.attrib.clear();node.attrib.update(attrs)
        etree._Element.text.__set__(node,text);etree._Element.tail.__set__(node,tail)
        for child in tuple(node):node.remove(child)
        for child in children:restore(child);node.append(child[0])
    def same(s,new):
        node,tag,attrs,text,tail,children=s
        expected=tuple(c[0] for c in children)+((new,) if node is tree else ())
        return (node.tag==tag and dict(node.attrib)==attrs and etree._Element.text.__get__(node)==text
                and etree._Element.tail.__get__(node)==tail and tuple(node)==expected
                and all(same(child,new) for child in children))
    def describe(shape,value,group=False):
        path='./p:nvGrpSpPr/p:cNvPr' if group else './p:nvSpPr/p:cNvPr'
        shape._element.xpath(path)[0].set('descr',_json(value))
    try:
        groups=[]
        for view in prepared.views:
            leaves=[]
            for layer in view.layers:
                leaf=canvas.path(f'{name} / {view.view_id} / {layer.role}',layer.commands,layer.fill_rgb)
                describe(leaf,dict(kind='source_region_view_layer',source_id=view.source_id,
                    selection_id=view.selection_id,view_id=view.view_id,role=layer.role,
                    feature_id=layer.feature_id,source_sha256=prepared.source_sha256,
                    plan_sha256=digest))
                leaves.append(leaf)
            group=canvas.group(f'{name} / {view.view_id}',leaves)
            describe(group,dict(kind='source_region_view',source_id=view.source_id,
                selection_id=view.selection_id,view_id=view.view_id,view_kind=view.view_kind,
                coordinate_kind=view.coordinate_kind,units=view.units,transform=view.transform,
                display_scale_note=view.display_scale_note,source_bounds=view.source_bounds,
                selection_bounds=view.selection_bounds,source_sha256=prepared.source_sha256,
                plan_sha256=digest),True)
            groups.append(group)
        root=canvas.group(name,groups)
        describe(root,dict(kind=MODEL,source_id=prepared.source.source_id,
            selection_id=prepared.selection.selection_id,source_sha256=prepared.source_sha256,
            plan_sha256=digest,cost=asdict(prepared.cost)),True)
        if not same(state,root._element):
            raise ValueError('region emission modified existing slide content or topology')
        return root
    except BaseException:
        restore(state)
        raise
