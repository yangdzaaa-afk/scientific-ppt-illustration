# SPDX-License-Identifier: MIT
"""Three paired, editable geometric integration fixtures for path_regions."""
from path_regions import (PathRegion, fill_path, region_boolean, stroke_path,
                          transform_region)
from planar_geometry import PolygonRegion, union


def rectangle(x, y, w, h):
    return PolygonRegion(((x,y),(x+w,y),(x+w,y+h),(x,y+h)))


def circle(cx, cy, radius, *, reverse=False):
    k=.5522847498307936*radius
    forward=[('M',cx+radius,cy),
        ('C',cx+radius,cy+k,cx+k,cy+radius,cx,cy+radius),
        ('C',cx-k,cy+radius,cx-radius,cy+k,cx-radius,cy),
        ('C',cx-radius,cy-k,cx-k,cy-radius,cx,cy-radius),
        ('C',cx+k,cy-radius,cx+radius,cy-k,cx+radius,cy),('Z',)]
    if not reverse:
        return tuple(forward)
    segments=forward[1:-1]
    rows=[('M',*forward[0][1:])]
    for index in reversed(range(len(segments))):
        row=segments[index]
        start=forward[0][1:] if index==0 else segments[index-1][-2:]
        rows.append(('C',*row[3:5],*row[1:3],*start))
    rows.append(('Z',))
    return tuple(rows)


def build_cases():
    channel_center=(('M',20,105),
        ('C',80,20,145,184,220,93),
        ('C',285,12,355,180,440,82))
    channel_specs=[]
    for width in (18,28):
        stroke=stroke_path(channel_center,width,tolerance=.22,round_tolerance=.08,
                           cap='butt',join='round')
        slab=rectangle(0,0,460,200)
        plate=region_boolean('difference',slab,stroke)
        channel_specs.append({'label':f'{width} px channel', 'result':plate,
            'display_layers':((plate,'B6D2D8'),),
            'source_paths':((channel_center,'E9A45C',2.1,'centerline'),),
            'reference_geometry':{'kind':'channel','commands':channel_center,'width':width,
                                  'bounds':(0,0,460,200)},
            'summary':{'input_path_count':1,'input_command_count':len(channel_center),
                       'sampled_points':stroke.records[0].sampled_points,
                       'curve_error_bound':stroke.records[0].curve_error_bound,
                       'round_error_bound':stroke.records[0].round_error_bound,
                       'area_before':slab.area+stroke.area,'operation_input_area':slab.area,
                       'area_after':plate.area,'area_delta':plate.area-slab.area}})

    film_outline=(('M',35,100),('C',35,45,110,25,220,34),
        ('C',320,20,405,40,405,100),('C',405,160,320,175,220,166),
        ('C',110,180,35,155,35,100),('Z',))
    film_specs=[]
    for hole_radius,outer_radius,inner_radius in ((52,44,32),(58,50,38)):
        hole=circle(226,95,hole_radius,reverse=True)
        outer_electrode=circle(226,95,outer_radius)
        inner_electrode=circle(226,95,inner_radius,reverse=True)
        film=fill_path((*film_outline,*hole),tolerance=.16,fill_rule='nonzero')
        electrode=fill_path((*outer_electrode,*inner_electrode),tolerance=.08,fill_rule='nonzero')
        combined=region_boolean('union',film,electrode)
        film_specs.append({'label':f'aperture {hole_radius} / ring {outer_radius}:{inner_radius}',
            'result':combined,'display_layers':((film,'B6CFCA'),(electrode,'D69B5D')),
            'source_paths':((film_outline,'52747A',1.6,'film boundary'),
                            (hole,'52747A',1.3,'film aperture boundary'),
                            (outer_electrode,'C57844',1.2,'electrode outer'),
                            (inner_electrode,'C57844',1.2,'electrode inner')),
            'reference_geometry':{'kind':'membrane_electrode','film_commands':film_outline,
                'hole_radius':hole_radius,'center':(226,95),
                'hole_commands':hole,'electrode_outer_commands':outer_electrode,
                'electrode_inner_commands':inner_electrode,
                'electrode_outer_radius':outer_radius,'electrode_inner_radius':inner_radius},
            'summary':{'input_path_count':4,'input_command_count':len(film_outline)+len(hole)+len(outer_electrode)+len(inner_electrode),
                'sampled_points':film.records[0].sampled_points+electrode.records[0].sampled_points,
                'curve_error_bound':max(film.records[0].curve_error_bound,electrode.records[0].curve_error_bound),
                'round_error_bound':0,'area_before':film.area+electrode.area,
                'operation_input_area':film.area+electrode.area,'area_after':combined.area,
                'area_delta':combined.area-film.area-electrode.area}})

    mask_commands=(('M',0,66),('C',95,13,190,101,300,59),('C',359,37,405,22,450,34),
        ('L',450,169),('C',346,205,256,125,150,169),('C',99,191,40,192,0,180),('Z',))
    slot_a=(('M',-12,91),('C',99,51,251,120,462,75))
    slot_b=(('M',-12,139),('C',126,113,278,176,462,125))
    composite_specs=[]
    islands=union(rectangle(15,18,112,154),rectangle(164,3,126,184),rectangle(317,23,118,147))
    for mask_depth,slot_width in ((0,9),(18,15)):
        if mask_depth:
            mask=(( 'M',0,66-mask_depth),('C',95,13-mask_depth,190,101+mask_depth,300,59),
                  ('C',359,37+mask_depth,405,22-mask_depth,450,34-mask_depth),('L',450,169+mask_depth),
                  ('C',346,205+mask_depth,256,125-mask_depth,150,169+mask_depth),
                  ('C',99,191,40,192,0,180+mask_depth),('Z',))
        else:
            mask=mask_commands
        mask_region=fill_path(mask,tolerance=.18,fill_rule='evenodd')
        clipped=region_boolean('intersection',islands,mask_region)
        first=stroke_path(slot_a,slot_width,tolerance=.2,round_tolerance=.08,
                          cap='round',join='round')
        second=stroke_path(slot_b,slot_width,tolerance=.2,round_tolerance=.08,
                           cap='round',join='round')
        cutters=region_boolean('union',first,second)
        final=region_boolean('difference',clipped,cutters)
        composite_specs.append({'label':f'mask variation {mask_depth} / slots {slot_width} px',
            'result':final,'display_layers':((final,'AFC7CD'),),
            'source_paths':((mask,'637D93',1.7,'clip mask'),
                            (slot_a,'E19D52',1.6,'slot A centerline'),
                            (slot_b,'CE7C52',1.6,'slot B centerline')),
            'reference_geometry':{'kind':'multi_clip','island_rectangles':((15,18,112,154),(164,3,126,184),(317,23,118,147)),
                'mask_commands':mask,'slot_paths':(slot_a,slot_b),'slot_width':slot_width},
            'summary':{'input_path_count':3,'input_command_count':len(mask)+len(slot_a)+len(slot_b),
                'sampled_points':mask_region.records[0].sampled_points+first.records[0].sampled_points+second.records[0].sampled_points,
                'curve_error_bound':max(mask_region.records[0].curve_error_bound,first.records[0].curve_error_bound,second.records[0].curve_error_bound),
                'round_error_bound':max(first.records[0].round_error_bound,second.records[0].round_error_bound),
                'area_before':clipped.area,'operation_input_area':clipped.area,
                'area_after':final.area,'area_delta':final.area-clipped.area}})
    return (
        {'name':'Curved microchannel subtraction','variants':tuple(channel_specs),
         'backdrop':(0,0,460,200,'536973')},
        {'name':'Curved membrane and aperture electrode','variants':tuple(film_specs),
         'backdrop':(0,0,450,200,'52666C')},
        {'name':'Multiple-island clip and curved slots','variants':tuple(composite_specs),
         'backdrop':(0,0,450,200,'53656C')})
