# SPDX-License-Identifier: MIT
import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx import Presentation
from pptx_primitives import Canvas,U
from advanced_drawingml import adjustable_frame
from native_connections import connection_sites,connect_shapes,refresh_connections


class NativeConnectionTests(unittest.TestCase):
    def test_native_references_and_endpoints_survive_save_and_reopen(self):
        c=Canvas();a=c.rect('A',100,100,80,50,'99AABB');b=c.rect('B',400,220,90,60,'AABBCC')
        line=connect_shapes(c,'Attached line',a,b)
        self.assertEqual((line.begin_x,line.begin_y),(180*U,125*U))
        self.assertEqual((line.end_x,line.end_y),(400*U,250*U))
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'native.pptx';c.save(path)
            saved=Presentation(path);line=saved.slides[0].shapes[2]
            self.assertEqual(line._element.xpath('.//a:stCxn')[0].get('id'),str(a.shape_id))
            self.assertEqual(line._element.xpath('.//a:endCxn')[0].get('idx'),'1')

    def test_rotation_custom_site_order_and_refresh_use_actual_geometry(self):
        c=Canvas();a=adjustable_frame(c,'Custom',80,90,200,100)
        # Custom frame uses right, bottom, left, top, unlike preset cardinal order.
        self.assertEqual(connection_sites(a)[0],(280*U,140*U))
        a.rotation=90
        self.assertAlmostEqual(connection_sites(a)[0][0],180*U,delta=1)
        self.assertAlmostEqual(connection_sites(a)[0][1],240*U,delta=1)
        b=c.ellipse('B',500,200,60,60,'AABBCC')
        line=connect_shapes(c,'Edge',a,b,source_site=0)
        b.left+=30*U;b.top-=20*U
        self.assertEqual(refresh_connections(c),1)
        self.assertEqual((line.end_x,line.end_y),connection_sites(b)[1])
        self.assertEqual((line.begin_x,line.begin_y),connection_sites(a)[0])

    def test_ellipse_has_eight_native_sites_with_cardinals_at_even_indices(self):
        c=Canvas();ellipse=c.ellipse('Ellipse',100,200,180,120,'AABBCC')
        sites=connection_sites(ellipse)
        self.assertEqual(len(sites),8)
        self.assertEqual(sites[0],(190*U,200*U))
        self.assertEqual(sites[2],(100*U,260*U))
        self.assertEqual(sites[4],(190*U,320*U))
        self.assertEqual(sites[6],(280*U,260*U))
        self.assertAlmostEqual((sites[1][0]/U-190)/90,-1/math.sqrt(2),places=6)
        self.assertAlmostEqual((sites[1][1]/U-260)/60,-1/math.sqrt(2),places=6)

    def test_unsupported_targets_and_bad_sites_leave_no_connector(self):
        c=Canvas();a=c.rect('A',0,0,50,50,'AAAAAA');b=c.rect('B',200,0,50,50,'BBBBBB')
        other=Canvas().rect('Foreign',10,10,50,50,'DDDDDD')
        for kwargs in ({'source_site':4},{'target_site':True},{'kind':'unknown'},{'width':float('nan')}):
            with self.assertRaises(ValueError):connect_shapes(c,'Bad',a,b,**kwargs)
        with self.assertRaises(ValueError):connect_shapes(c,'Foreign',a,other)
        self.assertEqual(len(c.slide.shapes),2)
        group=c.group('Grouped',[a])
        with self.assertRaises(ValueError):connect_shapes(c,'Nested',a,b)

    def test_refresh_validates_every_reference_before_any_motion(self):
        c=Canvas();a=c.rect('A',20,20,60,40,'AAAAAA');b=c.rect('B',300,100,60,40,'BBBBBB')
        first=connect_shapes(c,'First',a,b)
        second=connect_shapes(c,'Second',a,b)
        before=(first.end_x,first.end_y)
        b.left+=40*U
        second._element.xpath('.//a:endCxn')[0].set('id','999')
        with self.assertRaisesRegex(ValueError,'Dangling'):refresh_connections(c)
        self.assertEqual((first.end_x,first.end_y),before)

    def test_three_dimensional_targets_and_unqualified_connector_geometry_are_refused(self):
        from pptx_primitives import el
        for unsupported in ('rotation','curve','3d'):
            c=Canvas();a=c.rect('A',20,20,60,40,'AAAAAA');b=c.rect('B',300,100,60,40,'BBBBBB')
            line=connect_shapes(c,'Edge',a,b)
            if unsupported=='rotation':line.rotation=90
            elif unsupported=='curve':line._element.spPr.prstGeom.set('prst','curvedConnector3')
            else:line._element.spPr.append(el('sp3d'))
            before=(line.begin_x,line.end_x,line.begin_y,line.end_y)
            b.left+=30*U
            with self.assertRaisesRegex(ValueError,'unrotated 2D'):refresh_connections(c)
            self.assertEqual((line.begin_x,line.end_x,line.begin_y,line.end_y),before)
        a._element.spPr.append(el('sp3d'))
        with self.assertRaisesRegex(ValueError,'native 3D'):connection_sites(a)

    def test_duplicate_identity_and_missing_custom_site_position_are_refused(self):
        from pptx_primitives import el
        c=Canvas();a=adjustable_frame(c,'Frame',30,30,100,60)
        b=c.rect('B',300,100,60,40,'BBBBBB')
        connect_shapes(c,'Edge',a,b,source_site=0)
        b._element.xpath('.//p:cNvPr')[0].set('id',str(a.shape_id))
        with self.assertRaisesRegex(ValueError,'Duplicate'):refresh_connections(c)
        with self.assertRaisesRegex(ValueError,'Duplicate'):connect_shapes(c,'Ambiguous',a,b,source_site=0)
        cxn=a._element.xpath('.//a:cxnLst')[0]
        cxn.insert(0,el('cxn',ang=0))
        with self.assertRaisesRegex(ValueError,'exactly one position'):connection_sites(a)


if __name__=='__main__':unittest.main()
