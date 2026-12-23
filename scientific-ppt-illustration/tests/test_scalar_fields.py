# SPDX-License-Identifier: MIT
"""Quantitative scalar mapping and deterministic contour topology tests."""
from itertools import repeat
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import Canvas,U
from scalar_fields import ColorScale,ScalarGrid2D,_saddle,contour_paths,draw_axes,draw_contours,draw_heatmap,interpolate_color


def endpoints(lines):
    return {frozenset((tuple(round(v,8) for v in line.points[0]),
                       tuple(round(v,8) for v in line.points[-1]))) for line in lines}


class ScalarFieldTests(unittest.TestCase):
    def test_continuous_numeric_domain_and_explicit_clip_policy(self):
        self.assertEqual(interpolate_color(25, (0, 100), ('000000', 'FFFFFF')), '404040')
        self.assertEqual(interpolate_color(75, (0, 100), ('000000', 'FFFFFF')), 'BFBFBF')
        self.assertEqual(interpolate_color(-1, (0, 100), ('000000', 'FFFFFF'), clip=True), '000000')
        with self.assertRaises(ValueError):
            interpolate_color(-1, (0, 100), ('000000', 'FFFFFF'))
        centered = ColorScale(-2, 2, ('0000FF', 'FFFFFF', 'FF0000'))
        self.assertEqual(centered.color(0), 'FFFFFF')
        self.assertNotEqual(centered.color(-1), centered.color(1))
        self.assertNotEqual(ColorScale(0, 1, ('000000', 'FFFFFF'), interpolation_space='rgb').color(.5),
                            ColorScale(0, 1, ('000000', 'FFFFFF'), interpolation_space='oklab').color(.5))
    def test_grid_preserves_axis_spacing_values_metadata_and_bounded_input(self):
        grid=ScalarGrid2D((0,1,4),(2,3),((1,2,3),(4,5,6)),units='V',quantity='Potential',source='Analytic test')
        self.assertEqual(grid.x,(0,1,4));self.assertEqual(grid.values,((1,2,3),(4,5,6)))
        self.assertEqual((grid.minimum,grid.maximum),(1,6));self.assertEqual(grid.source,'Analytic test')
        for kwargs in ({'x':(0,0)},{'y':(1,0)},{'values':((1,2),)},
                       {'values':((1,2),(3,float('nan')))},{'max_nodes':3},
                       {'x':repeat(1),'max_nodes':4}, {'values':repeat((1,2))},
                       {'values':(repeat(1),repeat(2))}):
            arguments=dict(x=(0,1),y=(0,1),values=((1,2),(3,4)));arguments.update(kwargs)
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):ScalarGrid2D(**arguments)

    def test_explicit_color_range_rejects_clipping_and_handles_constant_extreme_values(self):
        scale=ColorScale(-1,1,('000000','FFFFFF'))
        self.assertEqual(scale.color(-1),'000000');self.assertEqual(scale.color(1),'FFFFFF')
        self.assertEqual(scale.color(0),'808080')
        with self.assertRaises(ValueError):scale.color(2)
        self.assertEqual(ColorScale(4,4).color(4),'F7F7F7')
        self.assertEqual(ColorScale(-1e308,1e308,('000000','FFFFFF')).color(0),'808080')
        for color in ('###FFFFFF','+FFFFF','FFFFFG'):
            with self.subTest(color=color),self.assertRaises(ValueError):ColorScale(0,1,(color,'FFFFFF'))
        grid=ScalarGrid2D((0,1),(0,1),((0,1),(2,3)))
        c=Canvas()
        with self.assertRaisesRegex(ValueError,'complete grid'):
            draw_heatmap(c,'Clipped',grid,color_scale=ColorScale(1,2))
        self.assertEqual(len(c.slide.shapes),0)

    def test_cell_mean_and_node_modes_have_different_documented_values(self):
        grid=ScalarGrid2D((0,1,4),(0,2),((0,4,8),(4,8,12)))
        c=Canvas();scale=ColorScale(0,12,('000000','FFFFFF'))
        group=draw_heatmap(c,'Cell mean',grid,origin=(20,200),size=(400,100),
                           color_scale=scale,show_colorbar=False)
        self.assertEqual(len(group.shapes),2)
        self.assertEqual([shape.width for shape in group.shapes],[100*U,300*U])
        self.assertEqual([str(shape.fill.fore_color.rgb) for shape in group.shapes],['555555','AAAAAA'])
        node=draw_heatmap(c,'Nodes',grid,origin=(20,400),size=(400,100),mode='node',
                          color_scale=scale,show_colorbar=False)
        self.assertEqual(len(node.shapes),6)
        self.assertEqual([shape.width for shape in tuple(node.shapes)[:3]],[50*U,200*U,150*U])
        self.assertEqual(str(node.shapes[0].fill.fore_color.rgb),'000000')
        self.assertEqual(str(node.shapes[-1].fill.fore_color.rgb),'FFFFFF')

    def test_planar_field_contour_location_is_quantitative_on_nonuniform_grid(self):
        grid=ScalarGrid2D((0,1,4),(0,2,5),((0,1,4),(0,1,4),(0,1,4)))
        lines=contour_paths(grid,(.5,2))
        self.assertEqual(len(lines),2)
        for line in lines:
            self.assertFalse(line.closed)
            self.assertEqual(len(line.points),3)
            self.assertTrue(all(abs(point[0]-line.level)<1e-12 for point in line.points))
            self.assertEqual({line.points[0][1],line.points[-1][1]},{0,5})

    def test_asymptotic_saddle_decider_and_exact_zero_saddle(self):
        # Corner order is bottom-left, bottom-right, top-right, top-left.
        positive=ScalarGrid2D((0,1),(0,1),((2,-1),(-1,2)))
        negative=ScalarGrid2D((0,1),(0,1),((1,-2),(-2,1)))
        a=contour_paths(positive,(0,));b=contour_paths(negative,(0,))
        one_third,two_thirds=round(1/3,8),round(2/3,8)
        self.assertEqual(endpoints(a),{frozenset(((two_thirds,0),(1,one_third))),frozenset(((one_third,1),(0,two_thirds)))})
        self.assertEqual(endpoints(b),{frozenset(((0,one_third),(one_third,0))),frozenset(((1,two_thirds),(two_thirds,1)))})
        exact=ScalarGrid2D((0,1),(0,1),((1,-1),(-1,1)))
        lines=contour_paths(exact,(0,))
        self.assertEqual(len(lines),4)
        self.assertTrue(all((.5,.5) in line.points for line in lines))
        self.assertEqual(lines,contour_paths(exact,(0,)))

    def test_closed_contour_ties_and_constant_plateau_are_stable(self):
        grid=ScalarGrid2D((-1,0,1),(-1,0,1),((0,0,0),(0,2,0),(0,0,0)))
        lines=contour_paths(grid,(1,))
        self.assertEqual(len(lines),1);self.assertTrue(lines[0].closed)
        self.assertEqual(lines[0].points[0],lines[0].points[-1])
        self.assertEqual(set(lines[0].points),{(-.5,0),(0,-.5),(.5,0),(0,.5)})
        tied=ScalarGrid2D((0,1,2),(0,1,2),((0,1,2),(0,1,2),(0,1,2)))
        tied_lines=contour_paths(tied,(1,))
        self.assertEqual(len(tied_lines),1)
        self.assertTrue(all(x==1 for x,y in tied_lines[0].points))
        constant=ScalarGrid2D((0,1),(0,1),((3,3),(3,3)))
        self.assertEqual(contour_paths(constant,(3,)),())
        self.assertIsNone(draw_contours(Canvas(),'No contour',constant,(3,)))

    def test_small_amplitude_saddle_and_large_offset_do_not_lose_numeric_structure(self):
        tiny=ScalarGrid2D((0,1),(0,1),((2e-300,-1e-300),(-1e-300,2e-300)))
        reference=ScalarGrid2D((0,1),(0,1),((2,-1),(-1,2)))
        self.assertEqual(endpoints(contour_paths(tiny,(0,))),endpoints(contour_paths(reference,(0,))))
        low=1e300;high=low+1e285;level=low+(high-low)/2
        large=ScalarGrid2D((0,1),(0,1),((low,high),(low,high)))
        line=contour_paths(large,(level,))[0]
        expected=(level-low)/(high-low)
        self.assertTrue(all(abs(x-expected)<1e-12 for x,y in line.points))

    def test_saddle_predicate_does_not_treat_underflowed_products_as_an_exact_tie(self):
        # Normalizing by 1e308 loses the other three finite corner values.
        values=(1e308,-1e-100,1e-300,-1e-100)
        self.assertEqual(_saddle(values,0),(1,None))
        grid=ScalarGrid2D((0,1),(0,1),((values[0],values[1]),(values[3],values[2])))
        lines=contour_paths(grid,(0,))
        self.assertEqual(len(lines),2)
        self.assertTrue(all(len(line.points)==2 for line in lines))

    def test_native_heatmap_colorbar_and_contours_survive_reopen_and_audit(self):
        grid=ScalarGrid2D((0,1,2),(0,1,2),((0,1,2),(1,2,3),(2,3,4)),
                          units='a.u.',quantity='Analytic x+y',source='Analytic benchmark, not measured data')
        c=Canvas(800,600)
        heat=draw_heatmap(c,'Field',grid,origin=(150,400),size=(400,300),bar_steps=8)
        contours=draw_contours(c,'Isolines',grid,(1,2,3),origin=(150,400),size=(400,300),label_levels=True)
        draw_axes(c,'Coordinates',grid,origin=(150,400),size=(400,300))
        self.assertIsNotNone(contours)
        self.assertTrue(any(shape.has_text_frame and '4 a.u.' in shape.text for shape in heat.shapes))
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'scalar.pptx';c.save(path)
            restored=Presentation(path)
            self.assertEqual(len(restored.slides[0].shapes),3)
            report=audit(path,require_native=True)
            self.assertEqual(report['errors'],[]);self.assertEqual(report['media_files'],[])

    def test_invalid_contours_and_budgets_leave_canvas_unchanged(self):
        grid=ScalarGrid2D((0,1,2),(0,1,2),((0,1,2),(1,2,3),(2,3,4)))
        for operation in (lambda c:draw_heatmap(c,'Too many',grid,max_shapes=1),
                          lambda c:draw_contours(c,'Too many',grid,(1,2,3),max_shapes=1),
                          lambda c:draw_contours(c,'Too many segments',grid,(1,2,3),max_segments=1),
                          lambda c:draw_contours(c,'Wrong order',grid,(2,1)),
                          lambda c:draw_contours(c,'Out of range',grid,(-1,)),
                          lambda c:draw_contours(c,'Bad color',grid,(1,),color='invalid')):
            c=Canvas()
            with self.assertRaises(ValueError):operation(c)
            self.assertEqual(len(c.slide.shapes),0)

    def test_axes_use_real_numeric_ticks_and_explicit_labels_units(self):
        grid=ScalarGrid2D((0,1,4),(2,3,6),((0,1,4),(0,1,4),(0,1,4)))
        c=Canvas()
        axes=draw_axes(c,'Coordinates',grid,origin=(120,400),size=(400,200),
                       ticks=(3,3),labels=('Distance','Height'),units=('nm','µm'),max_shapes=17)
        named={shape.name:shape for shape in axes.shapes}
        self.assertEqual(len(axes.shapes),16)
        for index,value in enumerate((0,2,4)):
            self.assertEqual(named[f'Coordinates / x value {index}'].text,str(value))
            self.assertEqual(named[f'Coordinates / x tick {index}'].left,(120+value*100)*U)
        for index,value in enumerate((2,4,6)):
            self.assertEqual(named[f'Coordinates / y value {index}'].text,str(value))
            self.assertEqual(named[f'Coordinates / y tick {index}'].top,(400-(value-2)*50)*U)
        self.assertEqual(named['Coordinates / x label'].text,'Distance (nm)')
        self.assertEqual(named['Coordinates / y label'].text,'Height (µm)')

    def test_axes_increase_precision_for_large_offsets_and_reject_invalid_input_atomically(self):
        low=1e10
        grid=ScalarGrid2D((low,low+1),(0,1),((0,1),(0,1)))
        group=draw_axes(Canvas(),'Precise',grid,ticks=(5,2))
        labels=[shape.text for shape in group.shapes if ' / x value ' in shape.name]
        self.assertEqual(len(set(labels)),5)
        self.assertEqual([float(label) for label in labels],[low+i/4 for i in range(5)])
        for kwargs in ({'ticks':(1,5)},{'ticks':(5,12)},{'ticks':(True,3)},
                       {'ticks':repeat(3)},{'labels':('x',)},{'units':('',None)},
                       {'color':'+FFFFF'},{'width':0},{'font_size':0},
                       {'tick_length':float('inf')},{'max_shapes':16,'ticks':(3,3)}):
            c=Canvas()
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):draw_axes(c,'Invalid',grid,**kwargs)
            self.assertEqual(len(c.slide.shapes),0)

    def test_emu_overflow_collapse_and_outer_group_budget_are_preflighted(self):
        grid=ScalarGrid2D((0,1e-310,1),(0,1),((0,1e-310,1),(0,1e-310,1)))
        for operation in (lambda c:draw_heatmap(c,'Overflow',grid,size=(1e308,1),show_colorbar=False),
                          lambda c:draw_contours(c,'Overflow',grid,(5e-311,.5),size=(1e308,1)),
                          lambda c:draw_axes(c,'Overflow',grid,size=(1e308,1)),
                          lambda c:draw_heatmap(c,'Collapse',grid,size=(1e-8,1),show_colorbar=False),
                          lambda c:draw_contours(c,'Collapse',grid,(.25,.75),origin=(1e9,0),size=(1e-8,1))):
            c=Canvas()
            with self.assertRaises(ValueError):operation(c)
            self.assertEqual(len(c.slide.shapes),0)
        simple=ScalarGrid2D((0,1),(0,1),((0,1),(0,1)))
        for operation in (lambda c:draw_heatmap(c,'Budget',simple,show_colorbar=False,max_shapes=1),
                          lambda c:draw_contours(c,'Budget',simple,(.5,),max_shapes=1),
                          lambda c:draw_heatmap(c,'Bar collapse',simple,size=(400,.0001))):
            c=Canvas()
            with self.assertRaises(ValueError):operation(c)
            self.assertEqual(len(c.slide.shapes),0)
        group=draw_heatmap(Canvas(),'Two objects',simple,show_colorbar=False,max_shapes=2)
        self.assertEqual(len(group.shapes),1)
        for operation in (lambda c:draw_heatmap(c,'Bad\x00name',simple,show_colorbar=False),
                          lambda c:draw_contours(c,'Bad\x00name',simple,(.5,)),
                          lambda c:draw_axes(c,'Bad\x00name',simple)):
            c=Canvas()
            with self.assertRaises(ValueError):operation(c)
            self.assertEqual(len(c.slide.shapes),0)


if __name__=='__main__':unittest.main()
