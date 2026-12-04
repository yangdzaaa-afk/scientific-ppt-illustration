# SPDX-License-Identifier: MIT
"""Original nonplanar conceptual sources; fixed inputs for same-source A/B."""
from spatial_sweep_surface import SpatialSweep,SweepAppearance
from spatial_geometry import Camera


def cases():
    sources=(
        ('feed','Spatial tapered feed line',
         (((-4,0,0),(-1.3,.6,.2),(1.3,-.3,.9),(4,0,.6)),),
         ((.45,.55,.4,.5),),'82A7BA',((25,-15),(35,-25))),
        ('lead','Variable-section electrode lead',
         (((-4,-.2,0),(-2.7,.2,.1),(-1.3,.4,.5),(0,.2,.6)),
          ((0,.2,.6),(1.3,0,.7),(2.7,-.4,.3),(4,0,-.1))),
         ((.4,.4,.48,.48),(.48,.48,.36,.36)),'B69870',((25,-15),(35,-25))))
    rows=[]
    for identity,title,cs,rs,rgb,poses in sources:
        source=SpatialSweep(cs,rs)
        for j,(az,el) in enumerate(poses,1):
            rows.append({'id':f'{identity}-{j}','title':title,'source':source,
                'camera':Camera(azimuth=az,elevation=el,origin=(820,285),scale=43),
                'appearance':SweepAppearance(rgb,(-.4,.7,1),.5),
                'background':'FFFFFF' if j==1 else 'E8F0F4',
                'scientific_scope':'Original schematic spatial centerline and circular radius; no measured flow, conductivity, strain or wall thickness.'})
    return tuple(rows)
