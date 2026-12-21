# SPDX-License-Identifier: MIT
"""Ordering, affine geometry, source fidelity and bounded scalar Cube input."""
import hashlib
from itertools import product
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from cube_data import BOHR_ANGSTROM,parse_cube,read_cube


def analytic(x,y,z):
    return 2*x-3*y+4*z+7


def fixture(*, counts=(4,3,2),origin=(1,2,3),vectors=((.5,0,0),(0,1.5,0),(0,0,2)),
            signed=1,nval=None,atom_count=1,loop='OUTER LOOP: X, MIDDLE LOOP: Y, INNER LOOP: Z'):
    header=['Analytic parser fixture, not a research calculation',loop,
            f'{atom_count} '+' '.join(map(str,origin))+(f' {nval}' if nval is not None else '')]
    for count,vector in zip(counts,vectors):
        header.append(str(count*signed)+' '+' '.join(map(str,vector)))
    if atom_count:
        header.extend(['8 6.0 1.1 2.2 3.3']*abs(atom_count))
    if atom_count<0:
        header.append('1 7')
    values=[]
    for indices in product(*map(range,counts)):
        xyz=tuple(origin[axis]+sum(indices[i]*vectors[i][axis] for i in range(3)) for axis in range(3))
        values.append(analytic(*xyz))
    return '\n'.join(header)+'\n'+'\n'.join(' '.join(f'{v:.12e}' for v in values[start:start+6])
                                                 for start in range(0,len(values),6))+'\n'


class CubeDataTests(unittest.TestCase):
    def assert_coordinates(self,actual,expected,places=10):
        for a,b in zip(actual,expected):
            self.assertAlmostEqual(a,b,places=places)

    def test_4x3x2_anisotropic_order_and_scalar_values_remain_unchanged(self):
        cube=parse_cube(fixture(),length_unit='angstrom',scalar_unit='fixture arbitrary units')
        self.assertEqual(cube.counts,(4,3,2))
        self.assertEqual(len(cube.values),24)
        self.assertEqual(cube.values[1],analytic(1,2,5))
        self.assertEqual(cube.values[2],analytic(1,3.5,3))
        self.assertEqual(cube.values[6],analytic(1.5,2,3))
        self.assertEqual(cube.value(3,2,1),analytic(2.5,5,5))
        self.assertEqual(cube.metadata['scalar_conversion'],'none')
        self.assertEqual(cube.metadata['scalar_unit'],'fixture arbitrary units')

    def test_affine_inverse_and_trilinear_interpolation_on_nonorthogonal_grid(self):
        vectors=((.5,.1,0),(.3,1.5,.2),(.1,.2,2))
        cube=parse_cube(fixture(vectors=vectors),length_unit='angstrom')
        for indices in ((0,0,0),(3,2,1),(1.25,.75,.4)):
            point=tuple((1,2,3)[axis]+sum(indices[i]*vectors[i][axis] for i in range(3))
                        for axis in range(3))
            self.assert_coordinates(cube.index_to_world(indices),point)
            self.assert_coordinates(cube.world_to_index(point),indices)
            self.assertAlmostEqual(cube.interpolate_world(point),analytic(*point),places=10)
        with self.assertRaisesRegex(ValueError,'outside'):
            cube.interpolate_world(cube.index_to_world((3.1,0,0)))
        with self.assertRaisesRegex(ValueError,'outside'):
            cube.value(4,0,0)

    def test_window_wraps_only_declared_axis_and_keeps_affine_origin(self):
        cube=parse_cube(fixture(vectors=((.5,.1,0),(.3,1.5,.2),(.1,.2,2))))
        start=(1,1,1)
        cropped=cube.window(start,(2,2,2),periodic_axes=(2,))
        self.assert_coordinates(cropped.origin,cube.index_to_world(start))
        self.assertEqual(cropped.value(0,0,0),cube.value(1,1,1))
        self.assertEqual(cropped.value(0,0,1),cube.value(1,1,0))
        self.assertEqual(cropped.value(1,1,1),cube.value(2,2,0))
        self.assertEqual(cropped.source_sha256,cube.source_sha256)
        self.assertEqual(cropped.metadata['windows'][0]['periodic_axes'],(2,))
        with self.assertRaisesRegex(ValueError,'nonperiodic'):
            cube.window(start,(2,2,2))

    def test_slice_uses_world_frame_and_local_distance_axes_without_fake_xy(self):
        cube=parse_cube(fixture(),length_unit='angstrom')
        section=cube.axis_slice('z',1)
        self.assertEqual(section.u,(0,.5,1,1.5))
        self.assertEqual(section.v,(0,1.5,3))
        self.assertEqual(section.values[2][3],cube.value(3,2,1))
        self.assertEqual(section.rectilinear_data(),(section.u,section.v,section.values))
        self.assert_coordinates(section.world(.5,1.5),(1.5,3.5,5))
        skew=parse_cube(fixture(vectors=((1,0,0),(.5,1,0),(0,0,1))),length_unit='angstrom').axis_slice(2,0)
        self.assertFalse(skew.orthogonal)
        self.assertEqual(skew.coordinate_frame,'local-physical-axes')
        self.assert_coordinates(skew.world(skew.u[1],skew.v[1]),(2.5,3,3))
        with self.assertRaisesRegex(ValueError,'Nonorthogonal'):
            skew.rectilinear_data()

    def test_bohr_conversion_is_only_for_geometry_and_overrides_are_explicit(self):
        text=fixture()
        standard=parse_cube(text)
        explicit=parse_cube(text,length_unit='angstrom')
        self.assertEqual(standard.values,explicit.values)
        self.assert_coordinates(standard.origin,tuple(value*BOHR_ANGSTROM for value in (1,2,3)))
        self.assert_coordinates(standard.atoms[0].position,tuple(value*BOHR_ANGSTROM for value in (1.1,2.2,3.3)))
        self.assertEqual(standard.atoms[0].nuclear_charge,6)
        self.assertEqual(standard.atoms[0].atomic_number,8)
        self.assertEqual(standard.source_units,'bohr')
        self.assertIn('override',explicit.unit_interpretation)
        self.assert_coordinates(standard.world_to_index(standard.index_to_world((2.2,.4,.3))),(2.2,.4,.3))
        negative=fixture(signed=-1)
        with self.assertRaisesRegex(ValueError,'ambiguous'):
            parse_cube(negative)
        self.assertEqual(parse_cube(negative,length_unit='angstrom').origin,(1,2,3))
        self.assert_coordinates(parse_cube(negative,length_unit='bohr').origin,standard.origin)

    def test_raw_hash_headers_atoms_and_metadata_are_source_faithful(self):
        text=fixture(nval=1).replace('\n','\r\n')
        raw=b'\xef\xbb\xbf'+text.encode('utf-8')
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'analytic.cube';source.write_bytes(raw)
            cube=read_cube(source)
            self.assertEqual(cube.source_sha256,hashlib.sha256(raw).hexdigest())
            self.assertEqual(cube.source_name,str(source))
            self.assertEqual(cube.comments[0],'Analytic parser fixture, not a research calculation')
            self.assertEqual(cube.raw_headers[-1],'8 6.0 1.1 2.2 3.3')
            self.assertEqual(cube.metadata['source_grid_vectors'],((.5,0,0),(0,1.5,0),(0,0,2)))
            self.assertEqual(cube.metadata['atoms'][0]['source_position'],(1.1,2.2,3.3))
            self.assertEqual(source.read_bytes(),raw)
        self.assertEqual(parse_cube(fixture()).source_sha256,hashlib.sha256(fixture().encode()).hexdigest())

    def test_dataset_variants_order_and_inconsistent_signs_are_explicitly_rejected(self):
        variants=[fixture(atom_count=-1).replace('\n1 7\n','\n2 7 8\n'),fixture(nval=2),fixture(nval=0),
                  fixture(loop='OUTER LOOP: Z, MIDDLE LOOP: Y, INNER LOOP: X'),
                  fixture().replace('3 0 1.5 0','-3 0 1.5 0')]
        for text in variants:
            with self.subTest(header=text.splitlines()[2:6]),self.assertRaises(ValueError):
                parse_cube(text,length_unit='angstrom')

    def test_single_orbital_cube_preserves_dataset_identity_and_bohr_units(self):
        cube=parse_cube(fixture(atom_count=-1))
        self.assertEqual(cube.dataset_ids,(7,))
        self.assertEqual(cube.metadata['dataset_ids'],(7,))
        self.assertEqual(len(cube.atoms),1)
        self.assertEqual(cube.source_units,'bohr')
        self.assertAlmostEqual(cube.atoms[0].position[0],1.1*BOHR_ANGSTROM)

    def test_exact_count_nonfinite_values_header_geometry_and_budgets(self):
        text=fixture()
        nonfinite=text.splitlines()
        data=nonfinite[7].split();data[0]='NaN';nonfinite[7]=' '.join(data)
        invalid=[text+' 0.0\n',text.rsplit(' ',1)[0],'\n'.join(nonfinite)+'\n',
                 text.replace('4 0.5 0 0','0 0.5 0 0'),
                 fixture(vectors=((1,0,0),(2,0,0),(0,0,1)))]
        # Independent mutation guarantees a non-finite numeric token is present.
        invalid.append(text.rsplit('\n',2)[0]+'\nNaN\n')
        for content in invalid:
            with self.subTest(ending=content[-40:]),self.assertRaises(ValueError):
                parse_cube(content,length_unit='angstrom')
        for settings in ({'max_voxels':23},{'max_atoms':0},{'max_bytes':20},
                         {'length_unit':'nm'},{'scalar_unit':''}):
            with self.subTest(settings=settings),self.assertRaises(ValueError):
                parse_cube(text,**settings)
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'large.cube';source.write_text(text)
            with self.assertRaisesRegex(ValueError,'max_bytes'):
                read_cube(source,max_bytes=20)

    def test_singleton_axes_fortran_exponents_and_zero_atom_extension_are_bounded(self):
        text=fixture(counts=(1,3,2),atom_count=0).replace('e+','D+')
        cube=parse_cube(text,length_unit='angstrom')
        point=cube.index_to_world((0,.5,.25))
        self.assertAlmostEqual(cube.interpolate_world(point),analytic(*point))
        self.assertEqual(cube.atoms,())
        self.assertEqual(len(cube.axis_slice(1,1).values),2)
        with self.assertRaises(ValueError):
            cube.axis_slice(2,2)

    def test_finite_world_coordinates_must_resolve_adjacent_samples_at_every_corner(self):
        cases=[dict(origin=(1e9,0,0),vectors=((1e-8,0,0),(0,1,0),(0,0,1))),
               dict(origin=(1e16,0,0),vectors=((1,0,0),(0,1,0),(0,0,1))),
               # The origin itself is safe; an oblique second axis makes the
               # first-axis step disappear at the far corners instead.
               dict(origin=(0,0,0),vectors=((1,0,0),(1e16,1e16,0),(0,0,1)))]
        for settings in cases:
            with self.subTest(settings=settings),self.assertRaisesRegex(ValueError,'resolvable|collapse'):
                parse_cube(fixture(counts=(2,2,2),**settings),length_unit='angstrom')


if __name__=='__main__':unittest.main()
