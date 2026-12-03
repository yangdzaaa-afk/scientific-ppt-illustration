# SPDX-License-Identifier: MIT
"""Native data plots from analytic fixtures; no simulated/experimental claims."""
import argparse
import hashlib
import json
from math import exp
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from pptx_primitives import Canvas
from scalar_fields import ScalarGrid2D,ColorScale,draw_heatmap,draw_contours,contour_paths,draw_axes
from cube_data import read_cube
from audit_pptx import audit


def page(c,title,note):
    if len(c.slide.shapes):c.slide=c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
    c.text('Title',title,48,25,1110,55,size=25)
    c.text('Scope',note,50,90,1100,65,size=13)


def write_cube_fixture(path):
    nx,ny,nz=25,19,3
    rows=['Analytic scalar fixture: f = x + 2*y + 3*z',
          'Validation only; not a DFT calculation, electron density or experiment',
          '0 -2.4 -1.8 -0.4','25 0.2 0 0','19 0 0.2 0','3 0 0 0.4']
    values=[.2*(i-12)+.4*(j-9)+1.2*(k-1) for i in range(nx) for j in range(ny) for k in range(nz)]
    rows.extend(' '.join(f'{v:.12g}' for v in values[start:start+6]) for start in range(0,len(values),6))
    path.write_text('\n'.join(rows)+'\n')


def build(cube_path):
    c=Canvas();metrics={}
    page(c,'Native scalar heatmap and contour overlay','Analytic fixture only: two Gaussian lobes; no electronic-structure or experimental interpretation')
    x=tuple(-2+4*i/30 for i in range(31));y=tuple(-1.5+3*j/24 for j in range(25))
    values=tuple(tuple(exp(-((u-.7)**2+v*v)*2)-exp(-((u+.7)**2+v*v)*2) for u in x) for v in y)
    grid=ScalarGrid2D(x,y,values,units='arb.')
    origin,size=(130,515),(680,290)
    draw_heatmap(c,'Analytic field',grid,origin=origin,size=size,color_scale=ColorScale(-1,1),max_shapes=1200)
    levels=(-.6,-.3,0,.3,.6)
    draw_contours(c,'Analytic isolines',grid,levels,origin=origin,size=size,color='354D60',width=.8)
    draw_axes(c,'Analytic axes',grid,origin=origin,size=size,ticks=(5,5))
    c.text('Analytic source','Source: analytic test function; coordinates and scalar values in arbitrary units',100,625,1050,30,size=11)
    metrics['analytic_field']={'shape':[25,31],'minimum':grid.minimum,'maximum':grid.maximum,
                               'color_range':[-1,1],'levels':levels,'source':'analytic fixture'}

    page(c,'Contour topology on sampled data','Left: nonuniform saddle coordinates. Right: closed isolines of x squared plus y squared')
    axis=(-2,-1,-.2,.4,1.2,2)
    saddle=ScalarGrid2D(axis,axis,tuple(tuple(u*v for u in axis) for v in axis))
    draw_heatmap(c,'Saddle samples',saddle,origin=(140,560),size=(330,330),mode='node',show_colorbar=False)
    draw_contours(c,'Saddle isolines',saddle,(-1,0,1),origin=(140,560),size=(330,330),color='2A4053',width=1.1)
    draw_axes(c,'Saddle axes',saddle,origin=(140,560),size=(330,330),ticks=(5,5))
    circle_axis=tuple(-2+4*i/40 for i in range(41))
    radial=ScalarGrid2D(circle_axis,circle_axis,tuple(tuple(u*u+v*v for u in circle_axis) for v in circle_axis))
    draw_contours(c,'Closed isolines',radial,(.25,1,2.25),origin=(750,560),size=(330,330),width=1.5)
    draw_axes(c,'Radial axes',radial,origin=(750,560),size=(330,330),ticks=(5,5))
    c.text('Saddle caption','Levels -1, 0, +1 on nonuniform axes',65,635,530,30,size=12)
    c.text('Loop caption','Levels 0.25, 1.00, 2.25; three closed paths',650,635,520,30,size=12)
    metrics['contour_topology']={'saddle_paths':len(contour_paths(saddle,(-1,0,1))),
                                  'closed_paths':sum(line.closed for line in contour_paths(radial,(.25,1,2.25)))}

    page(c,'Read a Cube file, then draw its physical slice','Analytic Cube fixture f = x + 2*y + 3*z; explicit angstrom override and scalar units retained')
    cube=read_cube(cube_path,length_unit='angstrom',scalar_unit='arb.')
    section=cube.axis_slice('z',1);sx,sy,sv=section.rectilinear_data()
    sampled=ScalarGrid2D(sx,sy,sv,units=cube.scalar_unit)
    draw_heatmap(c,'Cube slice',sampled,origin=origin,size=size,mode='node',color_scale=ColorScale(-6,6),max_shapes=1000)
    draw_contours(c,'Cube slice isolines',sampled,(-4,-2,0,2,4),origin=origin,size=size,width=1)
    draw_axes(c,'Cube physical axes',sampled,origin=origin,size=size,ticks=(5,5),labels=('u','v'),units=('Å','Å'))
    c.text('Cube source','Local physical u/v axes; source: analytic .cube fixture; SHA-256 '+cube.source_sha256[:12],100,625,1050,30,size=11)
    point=cube.index_to_world((6.5,5.5,1))
    metadata=cube.metadata;metadata['source_name']=cube_path.name
    metrics['cube']={'metadata':metadata,'slice_origin':section.origin,'basis_u':section.basis_u,'basis_v':section.basis_v,
                     'interpolation_index':[6.5,5.5,1],'interpolation_world':point,
                     'interpolated_value':cube.interpolate_world(point),
                     'expected_value':point[0]+2*point[1]+3*point[2],
                     'scalar_values_changed':False,'coordinate_plot':'orthogonal local physical axes, not relabelled world X/Y'}
    return c,metrics


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    args=parser.parse_args();out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    fixture=out/'analytic-fixture.cube';write_cube_fixture(fixture)
    c,metrics=build(fixture);target=out/'scientific-data-benchmark.pptx';c.save(target)
    report=audit(target,require_native=True)
    (out/'structure-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    manifest={'schema_version':1,'generator':'examples/build_scientific_data_benchmark.py',
              'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'runtime_source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                                       for p in sorted((ROOT/'scripts').glob('*.py'))},
              'pptx_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'slides':3,'metrics':metrics,
              'render':'pending','visual_inspection':'pending',
              'scope':'Analytic validation fixtures, no real simulation or experimental data supplied.'}
    (out/'benchmark-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    if report['errors']:raise RuntimeError(report['errors'])
    print(f'Three native data pages -> {target}')


if __name__=='__main__':main()
