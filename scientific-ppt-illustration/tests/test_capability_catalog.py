# SPDX-License-Identifier: MIT
"""Catalog references and evidence status must remain honest and queryable."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from query_capabilities import read_catalog,query,suggest,native_enumerations
import query_capabilities as catalog


class CatalogTests(unittest.TestCase):
    def test_query_uses_deterministic_relevance_before_limit(self):
        rows = [
            {'id':'C002','name':'General import','category':'import',
             'implementation_status':'implemented','validation':'not-qualified',
             'implementation':[],'examples':[],'description':'POSCAR helper'},
            {'id':'C001','name':'POSCAR import','category':'import',
             'implementation_status':'partial','validation':'powerpoint-case-passed',
             'implementation':['scripts/periodic_structure.py'],'examples':[],
             'description':'Read POSCAR with periodic coordinates'},
        ]
        self.assertEqual(query(rows, text='POSCAR')[0]['id'], 'C001')

    def test_exact_match_beats_verified_substring_and_cli_limits_after_ranking(self):
        rows = [
            dict(id='C001', name='晶体图', implementation_status='implemented',
                 validation='powerpoint-case-passed'),
            dict(id='C002', name='晶体', implementation_status='partial',
                 implementation=['scripts/periodic_structure.py','references/periodic-structures.md'],
                 examples=['examples/build_periodic_structure_benchmark.py']),
        ]
        with mock.patch.object(catalog, 'read_catalog', return_value=rows), \
                mock.patch('builtins.print') as show:
            catalog.main(['--query','晶体','--limit','1'])
            result = json.loads(show.call_args.args[0])
            self.assertEqual([r['id'] for r in result], ['C002'])
            for field in ('doc', 'example'):
                self.assertTrue((ROOT / result[0][field]).is_file())
            catalog.main(['--query','晶体','--limit','1','--full'])
            self.assertEqual(json.loads(show.call_args.args[0]), rows[::-1])

    def test_technique_entry_beats_limitations_and_verified_breaks_ties(self):
        base = dict(name='Import', entry='scripts/periodic_structure.py:parse_poscar',
                    example='examples/build_periodic_structure_benchmark.py')
        rows = [dict(base, id='a', entry='scripts/helper.py', limitations='POSCAR'),
                dict(base, id='b'), dict(base, id='c', validation='powerpoint-case-passed')]
        with mock.patch.object(catalog, 'read_techniques', return_value=rows), \
                mock.patch('builtins.print') as show:
            catalog.main(['--techniques','--query','POSCAR','--limit','2'])
            result = json.loads(show.call_args.args[0])
            self.assertEqual([r['id'] for r in result], ['c','b'])
            self.assertEqual(result[0]['doc'], 'references/periodic-structures.md')

    def test_bounded_subcapability_is_searchable_without_promoting_parent(self):
        row={'id':'C018','name':'Import','category':'import','implementation_status':'partial',
             'validation':'not-qualified','implementation':[],'examples':[],
             'subcapabilities':[{'id':'C018.periodic','status':'partial',
                'scope':'Positions-only POSCAR preserving occupancy and PBC'}]}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'assets').mkdir()
            (root/'assets/capabilities.json').write_text(json.dumps({'capabilities':[row]}))
            records=read_catalog(root)
            self.assertEqual(query(records,text='POSCAR')[0]['id'],'C018')
            self.assertEqual(query(records,text='POSCAR',verified=True),[])
            self.assertEqual(records[0]['implementation_status'],'partial')

    def test_verified_parent_cannot_lend_its_evidence_to_unqualified_subcapability(self):
        passed={'render':'pass','visual_inspection':'pass','save_reopen':'pass'}
        row={'id':'C018','name':'Import','category':'import','implementation_status':'partial',
             'validation':'powerpoint-case-passed','implementation':[],'examples':[],
             'description':'Legacy SVG import',
             'evidence':{'path':'assets/proof.json','cases':['legacy']},
             'subcapabilities':[
                {'id':'C018.future','status':'planned','scope':'Future POSCAR feature'},
                {'id':'C018.pending','status':'partial','scope':'Uncalibrated symmetry'},
                {'id':'C018.bounded','status':'partial','scope':'Verified occupancy',
                 'evidence':{'path':'assets/proof.json','cases':['bounded']}}]}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'assets').mkdir()
            proof=root/'assets/proof.json'
            proof.write_text(json.dumps({'cases':{'legacy':passed,'bounded':passed}}))
            path=root/'assets/capabilities.json'
            path.write_text(json.dumps({'capabilities':[row]}))
            records=read_catalog(root)
            self.assertEqual(query(records,text='Legacy SVG',verified=True),records)
            self.assertEqual(query(records,text='Import occupancy',verified=True),records)
            for text in ('POSCAR','Import POSCAR','Uncalibrated symmetry','POSCAR occupancy'):
                with self.subTest(text=text):
                    self.assertEqual(query(records,text=text),records)
                    self.assertEqual(query(records,text=text,verified=True),[])
            row['validation']='not-qualified'
            path.write_text(json.dumps({'capabilities':[row]}))
            records=read_catalog(root)
            self.assertEqual(query(records,text='occupancy',verified=True),[])
            self.assertEqual(records[0]['implementation_status'],'partial')

    def test_subcapability_evidence_requires_exact_case_and_all_stages(self):
        passed={'render':'pass','visual_inspection':'pass','save_reopen':'pass'}
        part={'id':'C018.periodic','status':'partial','scope':'Bounded imported source',
              'evidence':{'path':'assets/proof.json','cases':['bounded']}}
        row={'id':'C018','implementation_status':'partial','validation':'not-qualified',
             'implementation':[],'examples':[],'subcapabilities':[part]}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'assets').mkdir()
            def check(parts,stages=passed):
                row['subcapabilities']=parts
                (root/'assets/capabilities.json').write_text(json.dumps({'capabilities':[row]}))
                (root/'assets/proof.json').write_text(json.dumps({'cases':{'bounded':stages}}))
                return read_catalog(root)
            self.assertEqual(check([part]),[row])
            for stages in ({**passed,'visual_inspection':'pending'}, {**passed,'save_reopen':'fail'}):
                with self.subTest(stages=stages),self.assertRaisesRegex(ValueError,'evidence'):
                    check([part],stages)
            for parts in ([part,part],[{**part,'id':'C019.foreign'}],
                          [{**part,'status':'planned'}],[{**part,'evidence':{'path':'assets/proof.json','cases':['other']}}]):
                with self.subTest(parts=parts),self.assertRaises(ValueError):check(parts)

    def test_every_entry_has_unique_identity_and_real_package_references(self):
        records=read_catalog()
        self.assertEqual(len({row['id'] for row in records}),len(records))
        self.assertTrue(records)
        for row in records:
            if row['implementation_status']=='planned':
                self.assertNotEqual(row['validation'],'powerpoint-case-passed')
        for row in json.loads((ROOT/'assets/techniques.json').read_text(encoding='utf-8'))['techniques']:
            self.assertTrue((ROOT/row['entry'].split(':',1)[0]).is_file())
            self.assertTrue((ROOT/row['example']).is_file())

    def test_filters_and_verified_scope_do_not_promote_workflows_or_plans(self):
        records=read_catalog()
        self.assertEqual([r['id'] for r in query(records,identity='c021')],['C021'])
        self.assertTrue(all(r['category']=='editing' for r in query(records,category='editing')))
        self.assertTrue(all(r['validation']=='powerpoint-case-passed' for r in query(records,verified=True)))
        self.assertEqual(query(records,identity='unknown'),[])

    def test_natural_language_suggestions_route_cross_document_and_analysis_tasks(self):
        records = read_catalog()
        linked = suggest(records, '修改指定 Origin 曲线，同时同步更新论文图稿')
        assert any(row['id'] == 'C118' for row in linked)
        xps = suggest(records, '对 XPS 进行分峰拟合')
        assert any(row['id'] == 'C017' for row in xps)
        reflow = suggest(records, '重新排列第三页 Figure')
        assert any(row['id'] == 'C117' for row in reflow)

    def test_reconstruction_and_fill_model_aliases_are_discoverable(self):
        records = read_catalog()
        reconstruction = query(records, text='参考附件 PPT 重绘文章图稿')
        # C128 is the executable reconstruction pipeline. The attachment
        # guide remains discoverable, but it cannot execute a reconstruction.
        assert [item['id'] for item in reconstruction[:2]] == ['C128', 'C041']
        assert reconstruction[0]['top_level_route'] == 'reference_figure_reconstruction'
        assert 'reference_reconstruction.py build' in reconstruction[0]['command']
        recolor = query(records, text='按填充模型修改分子颜色')
        assert recolor and recolor[0]['id'] == 'C117'

    def test_duplicate_and_unqualified_evidence_are_rejected(self):
        minimal={'id':'C001','implementation_status':'planned','validation':'not-qualified',
                 'implementation':[],'examples':[]}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'assets').mkdir()
            path=root/'assets/capabilities.json'
            path.write_text(json.dumps({'capabilities':[minimal,minimal]}))
            with self.assertRaisesRegex(ValueError,'Duplicate'):
                read_catalog(root)
            minimal['validation']='powerpoint-case-passed'
            path.write_text(json.dumps({'capabilities':[minimal]}))
            with self.assertRaisesRegex(ValueError,'Planned'):
                read_catalog(root)

    def test_enumeration_reports_library_scope_separately_from_rendering(self):
        data=native_enumerations()
        self.assertIn('not exhaustive',data['scope'])
        self.assertIn('metal',data['materials'])
        self.assertTrue(any(row['name']=='RECTANGLE' for row in data['shapes']))

    def test_powerpoint_pass_requires_a_nonempty_evidence_mapping(self):
        record={'id':'C001','implementation_status':'partial','validation':'powerpoint-case-passed',
                'implementation':[],'examples':[]}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'assets').mkdir()
            catalog=root/'assets/capabilities.json'
            invalid=[None,{}, {'path':'proof.json','cases':[]},
                     {'path':'proof.json','cases':['']}, {'path':'proof.json','cases':'probe'}]
            for evidence in invalid:
                with self.subTest(evidence=evidence):
                    record['evidence']=evidence
                    catalog.write_text(json.dumps({'capabilities':[record]}))
                    with self.assertRaisesRegex(ValueError,'evidence'):
                        read_catalog(root)

    def test_powerpoint_evidence_must_resolve_to_an_in_package_json_case(self):
        passed={'render':'pass','visual_inspection':'pass','save_reopen':'pass'}
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);root=base/'skill';(root/'assets').mkdir(parents=True)
            proof=root/'assets/proof.json'
            proof.write_text(json.dumps({'cases':{'bounded-probe':passed}}))
            outside=base/'outside.json';outside.write_text(proof.read_text())
            record={'id':'C001','implementation_status':'partial','validation':'powerpoint-case-passed',
                    'implementation':[],'examples':[]}
            invalid=[('../outside.json',['bounded-probe']),
                     (str(proof),['bounded-probe']),
                     ('assets/missing.json',['bounded-probe']),
                     ('assets/proof.json',['unknown-probe'])]
            for path,cases in invalid:
                with self.subTest(path=path,cases=cases):
                    record['evidence']={'path':path,'cases':cases}
                    (root/'assets/capabilities.json').write_text(json.dumps({'capabilities':[record]}))
                    with self.assertRaisesRegex(ValueError,'evidence'):
                        read_catalog(root)

    def test_powerpoint_evidence_checks_only_selected_bounded_cases_and_all_required_stages(self):
        passed={'render':'pass','visual_inspection':'pass','save_reopen':'pass'}
        record={'id':'C001','implementation_status':'partial','validation':'powerpoint-case-passed',
                'implementation':[],'examples':[],
                'evidence':{'path':'assets/proof.json','cases':['bounded-probe']}}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'assets').mkdir()
            (root/'assets/capabilities.json').write_text(json.dumps({'capabilities':[record]}))
            proof=root/'assets/proof.json'
            proof.write_text(json.dumps({'cases':{'bounded-probe':passed,
                                                   'unrelated-probe':{'render':'fail'}}}))
            self.assertEqual(read_catalog(root),[record])
            for stage in passed:
                for status in ('fail','not verified',None):
                    with self.subTest(stage=stage,status=status):
                        changed=dict(passed)
                        if status is None:
                            changed.pop(stage)
                        else:
                            changed[stage]=status
                        proof.write_text(json.dumps({'cases':{'bounded-probe':changed}}))
                        with self.assertRaisesRegex(ValueError,'evidence'):
                            read_catalog(root)

    def test_additional_evidence_checks_package_path_case_and_required_stages(self):
        passed={'render':'pass','visual_inspection':'pass','save_reopen':'pass'}
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);root=base/'skill';(root/'assets').mkdir(parents=True)
            proof=root/'assets/proof.json'
            outside=base/'outside.json'
            record={'id':'C001','implementation_status':'partial','validation':'powerpoint-case-passed',
                    'implementation':[],'examples':[],
                    'evidence':{'path':'assets/proof.json','cases':['primary']}}
            def check(evidence,case=passed):
                proof.write_text(json.dumps({'cases':{'primary':passed,'additional':case}}))
                outside.write_text(proof.read_text())
                record['additional_evidence']=[evidence]
                (root/'assets/capabilities.json').write_text(json.dumps({'capabilities':[record]}))
                return read_catalog(root)
            valid={'path':'assets/proof.json','cases':['additional'],'scope':'A separate bounded slice'}
            self.assertEqual(check(valid),[record])
            for relative,cases in (('../outside.json',['additional']),
                                   (str(outside),['additional']),
                                   ('assets/missing.json',['additional']),
                                   ('assets/proof.json',['missing-case'])):
                with self.subTest(path=relative,cases=cases):
                    with self.assertRaisesRegex(ValueError,'evidence'):
                        check({'path':relative,'cases':cases})
            for stage in passed:
                for status in ('fail','pending',None):
                    changed=dict(passed)
                    if status is None:changed.pop(stage)
                    else:changed[stage]=status
                    with self.subTest(stage=stage,status=status):
                        with self.assertRaisesRegex(ValueError,'evidence'):
                            check(valid,changed)

    def test_absent_or_empty_additional_evidence_remains_compatible_but_malformed_is_rejected(self):
        record={'id':'C001','implementation_status':'partial','validation':'not-qualified',
                'implementation':[],'examples':[]}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'assets').mkdir()
            path=root/'assets/capabilities.json'
            path.write_text(json.dumps({'capabilities':[record]}))
            self.assertEqual(read_catalog(root),[record])
            record['additional_evidence']=[]
            path.write_text(json.dumps({'capabilities':[record]}))
            self.assertEqual(read_catalog(root),[record])
            for invalid in (None,{},'proof.json',[None],[{}]):
                with self.subTest(additional=invalid):
                    record['additional_evidence']=invalid
                    path.write_text(json.dumps({'capabilities':[record]}))
                    with self.assertRaisesRegex(ValueError,'evidence'):
                        read_catalog(root)

    def test_passed_technique_checks_package_path_case_and_required_stages(self):
        passed={'render':'pass','visual_inspection':'pass','save_reopen':'pass'}
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);root=base/'skill';(root/'assets').mkdir(parents=True)
            proof=root/'assets/proof.json';outside=base/'outside.json'
            technique={'id':'bounded-technique','validation':'powerpoint-case-passed',
                       'entry':'scripts/helper.py:draw','example':'examples/helper.py'}
            def check(evidence,case=passed):
                proof.write_text(json.dumps({'cases':{'bounded':case,'unrelated':{'render':'fail'}}}))
                outside.write_text(proof.read_text())
                technique['evidence']=evidence
                (root/'assets/techniques.json').write_text(json.dumps({'techniques':[technique]}))
                return catalog.read_techniques(root)
            valid={'path':'assets/proof.json','cases':['bounded']}
            self.assertEqual(check(valid),[technique])
            for relative,cases in (('../outside.json',['bounded']),
                                   (str(outside),['bounded']),
                                   ('assets/missing.json',['bounded']),
                                   ('assets/proof.json',['missing-case'])):
                with self.subTest(path=relative,cases=cases):
                    with self.assertRaisesRegex(ValueError,'evidence'):
                        check({'path':relative,'cases':cases})
            for stage in passed:
                changed=dict(passed);changed[stage]='fail'
                with self.subTest(stage=stage):
                    with self.assertRaisesRegex(ValueError,'evidence'):
                        check(valid,changed)
            for evidence in (None,{}, {'path':'assets/proof.json','cases':[]}):
                with self.subTest(evidence=evidence):
                    with self.assertRaisesRegex(ValueError,'evidence'):
                        check(evidence)
            technique['validation']='not-qualified'
            self.assertEqual(check(None),[technique])

    def test_query_and_validate_cli_both_check_qualified_techniques(self):
        for arguments in (['--techniques'],['--validate']):
            with self.subTest(arguments=arguments):
                with mock.patch.object(catalog,'read_catalog',return_value=[]), \
                     mock.patch.object(catalog,'read_techniques',create=True,
                                       side_effect=ValueError('PowerPoint evidence stage is not pass')):
                    with self.assertRaisesRegex(ValueError,'evidence'):
                        catalog.main(arguments)


if __name__=='__main__':unittest.main()
