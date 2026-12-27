# SPDX-License-Identifier: MIT
"""Editable packed rows from reviewed screen-space landmarks, never crystal inference."""
from math import hypot
import re

from edit_native import _identity, _metadata, set_semantic_metadata
from projected_illustration import _new_shapes_transaction
from scene_sphere_material import _projected_plan, _emit_projected
from sphere_material import SphereBudget, SphereFrame, _keys


def flat_site_mode(geometry):
    """Only an explicit unlit site declaration can opt out of optical paint."""
    app=geometry.get('appearance') if isinstance(geometry,dict) else None
    if not isinstance(app,dict) or 'mode' not in app:return False
    if (app['mode']!='flat' or set(app)-{'mode','gloss'} or
            app.get('gloss',False) is not False or 'material' in geometry):
        raise ValueError('Flat projected sites accept only an opaque palette and no material, highlights or lighting')
    return True


def register_projected_surface_scene(registry, PreparedGeometry, *, kind='projected_surface'):
    def prepare(g, ctx):
        _keys(g,('corners','radii','rows','palette','material','appearance'),('rows','palette','radii'),'projected surface')
        rows,palette=g['rows'],g['palette']
        if not isinstance(rows,list) or not 1<=len(rows)<=128:
            raise ValueError('A projected surface needs 1..128 ordered rows')
        if (not isinstance(palette,dict) or not 1<=len(palette)<=128 or
                any(not isinstance(k,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',k) or
                    not isinstance(v,str) or not re.fullmatch(r'[0-9A-Fa-f]{6}',v) for k,v in palette.items())):
            raise ValueError('Specify a bounded palette of semantic keys and six-digit RGB values')
        def vec(v,label):
            if not isinstance(v,(list,tuple)) or len(v)!=2:raise ValueError('Expected a 2D '+label)
            return tuple(ctx.numeric(t) for t in v)
        radii=vec(g['radii'],'radius pair')
        if min(radii)<=0:raise ValueError('Surface projected radii must be positive')
        corners=g.get('corners')
        if corners is not None:
            if not isinstance(corners,list) or len(corners)!=4 or len(rows)<2:
                raise ValueError('Supply four perimeter corners and at least two rows')
            corners=[vec(q,'corner') for q in corners]
            def cross(a,b,c):return (b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0])
            turns=[cross(corners[i-1],corners[i],corners[(i+1)%4]) for i in range(4)]
            if not (min(turns)>0 or max(turns)<0):raise ValueError('Use a convex screen-space quadrilateral')
        flat=flat_site_mode(g)
        if not flat:
            mat=g.get('material',{'material':'ceramic'})
            _keys(mat,('material','opacity','roughness','specular_strength','edge_darkening'),('material',),'surface material')
            values={k:(v if k=='material' else ctx.numeric(v)) for k,v in mat.items()}
            app=g.get('appearance',{})
            _keys(app,('light_from','gloss','rim_fraction','rim_light_from','rim_light_opacity'),(),'surface appearance')
            app={'kind':'projected_gloss','gloss':False,**app}
        def lerp(a,b,w):return tuple(x*(1-w)+y*w for x,y in zip(a,b))
        nsites=0;count=1+len(rows);commands=0
        output=[];bounds=[]
        for i,row in enumerate(rows):
            _keys(row,('sites','start','end','radii','offsets','reverse','span','v'),('sites',),'surface row')
            sites=row['sites']
            if (not isinstance(sites,list) or not 2<=len(sites)<=256 or
                    any(not isinstance(k,str) or k not in palette for k in sites)):
                raise ValueError('Each row needs 2..256 sites from the declared palette')
            nsites+=len(sites)
            if nsites>1400:raise ValueError('Projected surface site budget exceeded')
            if corners is None:
                if 'start' not in row or 'end' not in row or ('span' in row or 'v' in row):
                    raise ValueError('Measured rows require start/end; use corners for normalized spans')
                start,end=vec(row['start'],'row start'),vec(row['end'],'row end')
            else:
                if 'start' in row or 'end' in row:raise ValueError('Do not mix quadrilateral and explicit row endpoints')
                v=ctx.numeric(row.get('v',i/(len(rows)-1)));u0,u1=vec(row.get('span',[0,1]),'row span')
                if not 0<=v<=1 or not -1<=u0<u1<=2:raise ValueError('Invalid quadrilateral row span')
                l,r=lerp(corners[0],corners[3],v),lerp(corners[1],corners[2],v)
                start,end=lerp(l,r,u0),lerp(l,r,u1)
            if hypot(end[0]-start[0],end[1]-start[1])<=1e-8:raise ValueError('Collapsed projected surface row')
            rx,ry=vec(row['radii'],'row radii') if 'radii' in row else radii
            if min(rx,ry)<=0:raise ValueError('Surface projected radii must be positive')
            offsets=row.get('offsets',{})
            valid_columns={str(c) for c in range(len(sites))}
            if not isinstance(offsets,dict) or not set(offsets)<=valid_columns:
                raise ValueError('Site offsets must use existing zero-based column keys')
            reverse=row.get('reverse',False)
            if type(reverse) is not bool:raise ValueError('Row reverse must be boolean')
            data=[]
            for j in (reversed(range(len(sites))) if reverse else range(len(sites))):
                px,py=lerp(start,end,j/(len(sites)-1));dx,dy=vec(offsets[str(j)],'site offset') if str(j) in offsets else (0,0)
                frame={'center':ctx.point(px+dx,py+dy),'radius':rx*ctx.scale};key=sites[j]
                if flat:
                    # Use the same reviewed centers, radii, transform and paint order as
                    # the material path; only the native representation of the site differs.
                    f=SphereFrame.from_record(frame)
                    if not .1<=ry/rx<=4:raise ValueError('Projected site aspect must be 0.1..4')
                    x,y=f.center;r=f.radius;h=ry*ctx.scale
                    box=(x-r,y-h,x+r,y+h)
                    bead=PreparedGeometry({'flat_site':(x-r,y-h,2*r,2*h,palette[key])},box,0,2)
                else:
                    bead=_projected_plan({**app,'aspect_y':ry/rx},frame,{**values,'base_rgb':palette[key]},
                                         ctx,SphereBudget(),PreparedGeometry)
                data.append((j,key,bead.payload));bounds.append(bead.bounds)
                count+=bead.shape_count;commands+=bead.path_commands
                if count>ctx.max_shapes or commands>ctx.max_path_commands:
                    raise ValueError('Projected surface native geometry budget exceeded')
            output.append(data)
        box=(min(b[0] for b in bounds),min(b[1] for b in bounds),max(b[2] for b in bounds),max(b[3] for b in bounds))
        return PreparedGeometry(output,box,commands,count)

    def emit(canvas,identity,rows,style):
        with _new_shapes_transaction(canvas):
            out=[]
            for i,data in enumerate(rows):
                rid=f'{identity}/row-{i+1}';cells=[]
                for j,key,payload in data:
                    sid=f'{rid}/site-{j+1}'
                    if 'flat_site' in payload:
                        body=canvas.ellipse(sid+' / body',*payload['flat_site'])
                        set_semantic_metadata(body,{'kind':'flat_projected_site_layer','role':'body'})
                        site=canvas.group(sid,[body])
                    else:site=_emit_projected(canvas,sid,payload)
                    address={'row':i+1,'column':j+1,'palette_key':key}
                    set_semantic_metadata(site,{'id':sid,'role':'projected_site',**address})
                    # Preserve the material layer role while exposing its
                    # logical row/column/series; editing a colour series must
                    # not recolour the glints or depend on display names.
                    for layer in site.shapes:
                        old=_metadata(_identity(layer._element))
                        set_semantic_metadata(layer,{**old,**address})
                    cells.append(site)
                row=canvas.group(rid,cells)
                set_semantic_metadata(row,{'id':rid,'role':'projected_row','row':i+1})
                out.append(row)
            return canvas.group(identity,out)

    registry.register(kind,prepare,emit)
    return registry
