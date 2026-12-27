# SPDX-License-Identifier: MIT
"""Native attached connectors with explicit, bounded connection-site evaluation.

Sites are native indices, not generic named compass positions. Built-in rect
and roundRect have four sites; ellipse has eight. Custom geometry follows its
actual cxnLst order and supports the built-in coordinate tokens only.
"""
from math import cos, sin, radians, sqrt

from pptx.enum.shapes import MSO_CONNECTOR
from drawingml import finite_numbers
from advanced_drawingml import set_stroke, _checked_fill, ENDS
from pptx_primitives import A, el

P='http://schemas.openxmlformats.org/presentationml/2006/main'


def preset_connection_sites(preset,width,height):
    """Local sites in native zero-based DrawingML order, in caller units."""
    finite_numbers((width,height),'connection target size')
    if min(width,height)<=0:raise ValueError('connection target size must be positive')
    w,h=width,height
    if preset in ('rect','roundRect'):
        return ((w/2,0),(0,h/2),(w/2,h),(w,h/2))
    if preset=='ellipse':
        a,b=(1-1/sqrt(2))/2,(1+1/sqrt(2))/2
        return ((w/2,0),(w*a,h*a),(0,h/2),(w*a,h*b),
                (w/2,h),(w*b,h*b),(w,h/2),(w*b,h*a))
    raise ValueError('Preset connection sites are not qualified for this shape')


def connection_sites(shape, *, parent_local=False):
    """Return site coordinates in EMU, including the shape's rotation and flip.

Top-level native shapes use slide coordinates. With parent_local, direct
group children use their immediate group's coordinate system.
"""
    node=shape._element
    parents = {'{'+P+'}spTree'}
    if parent_local:
        parents.add('{'+P+'}grpSp')
    if node.tag!='{'+P+'}sp' or node.getparent() is None or node.getparent().tag not in parents:
        raise ValueError('Connection sites require native shapes in a supported parent')
    if any(node.find('{'+P+'}spPr/{'+A+'}'+tag) is not None for tag in ('scene3d','sp3d')):
        raise ValueError('Connection sites for native 3D targets need a qualified projection')
    w,h=shape.width,shape.height
    if min(w,h)<=0:
        raise ValueError('Connection target must have positive dimensions')
    geom=node.find('{'+P+'}spPr/{'+A+'}prstGeom')
    if geom is not None:
        local=preset_connection_sites(geom.get('prst'),w,h)
    else:
        geometry=node.find('{'+P+'}spPr/{'+A+'}custGeom')
        connections=[] if geometry is None else geometry.findall('{'+A+'}cxnLst/{'+A+'}cxn')
        if not connections:
            raise ValueError('Custom geometry has no explicit connection sites')
        positions=[]
        for connection in connections:
            sites=connection.findall('{'+A+'}pos')
            if len(sites)!=1:
                raise ValueError('Every custom connection site must contain exactly one position')
            positions.append(sites[0])
        tokens={'l':0,'t':0,'r':w,'b':h,'w':w,'h':h,'hc':w/2,'vc':h/2}
        # Fractions of the target shape's transform extent, never its path grid.
        fractions={'wd2':w/2,'wd4':w/4,'hd2':h/2,'hd4':h/4}
        declared={g.get('name') for table in ('avLst','gdLst')
                  for g in geometry.findall('{'+A+'}'+table+'/{'+A+'}gd')}
        def coordinate(token):
            if token in fractions:
                if token in declared:
                    raise ValueError('Locally declared connection guide requires a qualified evaluator: '+token)
                return fractions[token]
            if token in tokens: return tokens[token]
            try: value=float(token)
            except (TypeError,ValueError):
                raise ValueError('Connection guide needs a qualified evaluator: '+str(token)) from None
            finite_numbers((value,),'connection coordinate')
            return value
        local=tuple((coordinate(p.get('x')),coordinate(p.get('y'))) for p in positions)
    transform=node.find('{'+P+'}spPr/{'+A+'}xfrm')
    flip_h=transform.get('flipH') in {'1','true'} if transform is not None else False
    flip_v=transform.get('flipV') in {'1','true'} if transform is not None else False
    angle=radians(shape.rotation)
    result=[]
    for x,y in local:
        if not 0<=x<=w or not 0<=y<=h:
            raise ValueError('Connection site lies outside the shape bounds')
        dx,dy=(w-x if flip_h else x)-w/2,(h-y if flip_v else y)-h/2
        result.append((round(shape.left+w/2+dx*cos(angle)-dy*sin(angle)),
                       round(shape.top+h/2+dx*sin(angle)+dy*cos(angle))))
    return tuple(result)


def _site(shape,index,*,parent_local=False):
    sites=connection_sites(shape,parent_local=parent_local)
    if isinstance(index,bool) or not isinstance(index,int) or not 0<=index<len(sites):
        raise ValueError('Connection site index is outside the actual site list')
    return sites[index]


def _unique_shapes(canvas):
    shapes=list(canvas.slide.shapes)
    ids=[shape.shape_id for shape in shapes]
    if len(set(ids))!=len(ids):
        raise ValueError('Duplicate native shape IDs make connection targets ambiguous')
    return shapes


def connect_shapes(canvas,name,source,target,*,source_site=3,target_site=1,
                   kind='straight',color='526976',width=1.2,tail='triangle',head='none'):
    """Create a real attached connector on canvas.slide, with style in points.

No automatic obstacle avoidance is promised. The endpoint references are native
stCxn/endCxn; changes through PowerPoint can follow its routing behavior. For
Python-side target motion call refresh_connections before saving.
"""
    if not isinstance(name,str) or not name.strip():
        raise ValueError('Connector name must be nonempty text')
    kinds={'straight':MSO_CONNECTOR.STRAIGHT,'elbow':MSO_CONNECTOR.ELBOW}
    if kind not in kinds: raise ValueError('kind must be straight or elbow')
    finite_numbers((width,),'connector width')
    if not 0<width<=100 or not all(isinstance(m,str) and m in ENDS for m in (head,tail)):
        raise ValueError('Invalid connector stroke or end marker')
    _checked_fill(color)
    _unique_shapes(canvas)
    tree=canvas.slide.shapes._spTree
    if source._element.getparent() is not tree or target._element.getparent() is not tree:
        raise ValueError('Both endpoints must belong to the current slide, outside groups')
    begin,end=_site(source,source_site),_site(target,target_site)
    if begin==end: raise ValueError('Connector endpoints coincide')
    connector=canvas.slide.shapes.add_connector(kinds[kind],*begin,*end)
    connector.name=name
    props=connector._element.nvCxnSpPr.cNvCxnSpPr
    props.get_or_add_stCxn().set('id',str(source.shape_id))
    props.stCxn.set('idx',str(source_site))
    props.get_or_add_endCxn().set('id',str(target.shape_id))
    props.endCxn.set('idx',str(target_site))
    set_stroke(connector,color,width=width,head=head,tail=tail)
    connector._element.spPr.append(el('effectLst'))
    for effect in connector._element.xpath('p:style/a:effectRef'):effect.set('idx','0')
    return connector


def refresh_connections(canvas):
    """Refresh qualified native connector endpoints after Python-side moves.

All relationships are validated first. This changes endpoint geometry only,
leaving custom route adjustments and styles alone. It does not solve obstacle
avoidance, move labels or reconcile arbitrary imported Office connectors.
"""
    shapes=_unique_shapes(canvas)
    by_id={shape.shape_id:shape for shape in shapes}
    pending=[]
    for shape in shapes:
        if shape._element.tag!='{'+P+'}cxnSp':continue
        properties=shape._element.spPr
        geometry=properties.find('{'+A+'}prstGeom')
        if (shape.rotation!=0 or geometry is None or
                geometry.get('prst') not in {'line','straightConnector1','bentConnector3'} or
                any(properties.find('{'+A+'}'+tag) is not None for tag in ('scene3d','sp3d'))):
            raise ValueError('Refresh only supports unrotated 2D straight or elbow connectors')
        sites=[]
        for tag in ('stCxn','endCxn'):
            item=shape._element.find('{'+P+'}nvCxnSpPr/{'+P+'}cNvCxnSpPr/{'+A+'}'+tag)
            if item is None: raise ValueError('Refresh requires both endpoints attached')
            try:target=by_id[int(item.get('id'))];index=int(item.get('idx'))
            except (KeyError,TypeError,ValueError):raise ValueError('Dangling connector reference') from None
            sites.append(_site(target,index))
        if sites[0]==sites[1]:raise ValueError('Refreshed connector endpoints coincide')
        pending.append((shape,*sites))
    for connector,begin,end in pending:
        connector.begin_x,connector.begin_y=begin
        connector.end_x,connector.end_y=end
    return len(pending)
