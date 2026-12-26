# SPDX-License-Identifier: MIT
"""A downstream print job does not change the identity or permissions of a saved-object edit."""
import json
from unittest.mock import patch

import pytest

from test_named_shape_fill import fixture, query, slide, can, N
from scientific_ppt import main, run_request

PRINT = '把第1页按 87 mm 宽导出 PDF 和 300 dpi PNG'
LABEL = '把第1页标签“Caption”的文字改为“然后导出 PDF”'


@pytest.mark.parametrize('author,mode',[(query(),'native_shape_fill'),(LABEL,'native_label_edit')])
def test_cli_discovery_then_verified_edit_then_print_only_retry(tmp_path, capsys, author, mode):
    src = fixture(tmp_path/'source.pptx')
    original = src.read_bytes()
    dest = tmp_path/'edited.pptx'
    q = author + '，然后' + PRINT
    main(['--request',q,'--source',str(src),'--brief'])
    brief = json.loads(capsys.readouterr().out)
    assert brief['source_binding']['mode']==mode and brief['source_binding']['target_count']==1
    options={'width_mm':87.,'slides':[1],'formats':['pdf','png'],'dpi':300}
    assert brief['print_stage']['input']=='edited_pptx' and brief['print_stage']['options']==options
    assert set(tmp_path.iterdir())=={src}
    with patch('figure_print.print_figures', side_effect=RuntimeError('test-only unavailable Windows renderer')) as host:
        pending = run_request(q,sources=src,destination=dest)
        assert pending['status']=='needs_input' and not dest.exists() and not host.called
        first = run_request(q,sources=src,destination=dest,allow_host=True)
        assert [n['status'] for n in first['requested_deliverables']]==['succeeded','failed']
        host.assert_called_once_with(dest,dest.with_suffix('.print'),slides=[1],width_mm=87.,formats=('pdf','png'),dpi=300)
        original_slide, edited = slide(src),slide(dest)
        if mode=='native_shape_fill':
            clr=edited.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name="Sheet"]]/p:spPr/a:solidFill/a:srgbClr',namespaces=N)[0]
            assert clr.get('val')=='A376B8' and clr[0].get('val')=='43750'
            clr.set('val','639EFF')
        else:
            label=edited.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name="Caption"]]//a:t',namespaces=N)[0]
            assert label.text=='然后导出 PDF'
            label.text='manual lab label'
        assert can(edited)==can(original_slide)
        before=dest.read_bytes()
        with patch('edit_native.patch_pptx',side_effect=AssertionError('edited twice')) as edit:
            retry=run_request(q.replace('87 mm','8.3 cm'),sources=src,destination=dest,allow_host=True)
            assert not edit.called and retry['print_continuation']['reused_pptx'] is True
            assert host.call_args.kwargs['width_mm']==83 and host.call_args.args[0]==dest
        assert dest.read_bytes()==before and src.read_bytes()==original


@pytest.mark.parametrize('case',['conflicting','ambiguous','original','refusal','additional','unsupported','alternative','absent-page','stale-options'])
def test_cannot_replace_scoped_target_or_silently_drop_an_instruction(tmp_path,case):
    src=fixture(tmp_path/'original.pptx','duplicate' if case=='ambiguous' else 'solid')
    original=src.read_bytes(); dest=tmp_path/'no.pptx'
    author=query('Sheet')
    suffix={'original':'把附件里的科研图按 87 mm 宽导出 PDF',
            'refusal':'不要导出 PDF',
            'additional':PRINT+'，然后检查 Word 题注',
            'unsupported':'按 87 mm 宽导出 PDF 和 SVG',
            'alternative':'按 87 mm 宽导出 PDF 或 300 dpi PNG',
            'absent-page':'把第2页按 87 mm 宽导出 PDF',
            'stale-options':'按 87 mm 宽导出 PDF，更新论文里的图注'}.get(case,PRINT)
    operations=[{'slide':1,'name':'Neighbor','fill_rgb':'C04030'}] if case=='conflicting' else None
    with patch('figure_print.print_figures') as host:
        state=run_request(author+'，然后'+suffix,sources=src,destination=dest,allow_host=True,operations=operations)
        assert state['status']=='needs_input' and 'result_1' not in state['artifacts']
        assert not host.called and set(tmp_path.iterdir())=={src} and src.read_bytes()==original
    if case=='conflicting': assert 'conflict' in str(state['action_registry']['missing_parameters']).lower()


def test_explicit_candidate_subject_and_unambiguous_metric_units(tmp_path):
    src=fixture(tmp_path/'x.pptx')
    q=query()+'，然后把修改后的图稿按 8.3 cm 宽导出 600 dpi TIFF'
    with patch('figure_print.print_figures',side_effect=RuntimeError('test only')) as host:
        result=run_request(q,sources=src,destination=tmp_path/'new',allow_host=True)
    assert result['requested_deliverables'][0]['status']=='succeeded'
    assert host.call_args.args[0].name=='candidate.pptx'
    assert host.call_args.kwargs=={'slides':None,'width_mm':83.,'formats':('tif',),'dpi':600}


def test_group_translation_keeps_original_binding_across_print_stage(tmp_path):
    from test_named_group_move import diagram, q, assert_only_translation
    src=diagram(tmp_path/'group.pptx');dest=tmp_path/'translated.pptx'
    request=q('Cell','下','3')+'，然后把修改后的图稿第1页按 92 mm 宽导出 PDF'
    with patch('figure_print.print_figures',side_effect=RuntimeError('test only unavailable host')) as host:
        rejected=run_request(request,sources=src,destination=dest,allow_host=False)
        assert rejected['status']=='needs_input' and not dest.exists() and not host.called
        result=run_request(request,sources=src,destination=dest,allow_host=True)
        assert [n['status'] for n in result['requested_deliverables']]==['succeeded','failed']
        assert host.call_args.args[0]==dest and host.call_args.kwargs['slides']==[1]
    assert_only_translation(src,dest,'Cell',(0,108000))
