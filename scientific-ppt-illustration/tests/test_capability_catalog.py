# SPDX-License-Identifier: MIT
"""Catalog references and evidence status must remain honest and queryable."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from query_capabilities import read_catalog,query,native_enumerations


class CatalogTests(unittest.TestCase):
    def test_every_entry_has_unique_identity_and_real_package_references(self):
        records=read_catalog()
        self.assertEqual(len({row['id'] for row in records}),len(records))
        self.assertTrue(records)
        for row in records:
            if row['implementation_status']=='planned':
                self.assertNotEqual(row['validation'],'powerpoint-case-passed')
        for row in json.loads((ROOT/'assets/techniques.json').read_text())['techniques']:
            self.assertTrue((ROOT/row['entry'].split(':',1)[0]).is_file())
            self.assertTrue((ROOT/row['example']).is_file())

    def test_filters_and_verified_scope_do_not_promote_workflows_or_plans(self):
        records=read_catalog()
        self.assertEqual([r['id'] for r in query(records,identity='c021')],['C021'])
        self.assertTrue(all(r['category']=='editing' for r in query(records,category='editing')))
        self.assertTrue(all(r['validation']=='powerpoint-case-passed' for r in query(records,verified=True)))
        self.assertEqual(query(records,identity='unknown'),[])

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


if __name__=='__main__':unittest.main()
