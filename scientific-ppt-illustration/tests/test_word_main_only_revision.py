# SPDX-License-Identifier: MIT
"""Explicit main/SI disposition selects one existing native Word redline, independent of attachment order."""
from pathlib import Path
import sys
from hashlib import sha256
from zipfile import ZipFile
from docx import Document
from lxml import etree as E
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from word_literal_revision import intent
from native_scripts import W
STEM='主文中用修订模式把“200 mV”改为“0.200 V”'
Q='只在'+STEM+'，SI 不动。'

def pair(tmp_path):
    files=[]
    for name,who in [('Manuscript','A'),('Supporting information','B')]:
        path=tmp_path/(name+'.docx');d=Document();d.add_paragraph(who+' reported 200 mV.');d.save(path);files.append(path)
    return files

@pytest.mark.parametrize('swap',[False,True])
def test_only_main_has_native_revision_and_companion_hash(tmp_path,swap):
    main,si=pair(tmp_path);a,b=[p.read_bytes() for p in (main,si)]
    dst=tmp_path/'new.docx';r=run_request(Q,sources=[si,main] if swap else [main,si],destination=dst)
    assert r['status']=='succeeded'
    report=r['artifacts']['result_1']['metadata']['report']
    assert report['source_sha256']==sha256(a).hexdigest()
    assert report['unchanged_companion']=={'file':si.name,'sha256':sha256(b).hexdigest()}
    with ZipFile(dst) as z:
        root=E.fromstring(z.read('word/document.xml'))
    assert ''.join(n.text for n in next(root.iter(W+'ins')).iter(W+'t'))=='0.200 V'
    assert ''.join(n.text for n in next(root.iter(W+'del')).iter(W+'delText'))=='200 mV'
    assert a==main.read_bytes() and b==si.read_bytes()


def test_do_not_select_si_or_infer_role_from_exclusion(tmp_path):
    main,si=pair(tmp_path);other=tmp_path/'unknown.docx';other.write_bytes(main.read_bytes())
    assert intent('在Word中用修订模式把“x”改为“y”，SI不动').get('issue')
    assert intent('在主文中用修订模式把“x”改为“word，SI不动”')['new']=='word，SI不动'
    for i,(q,files) in enumerate([(Q,[si]),(Q,[main,si,main]),(Q,[other,si]),(Q+'再接受全部修订',[main,si]),
                                  (Q.replace('只在主文','只在SI'),[main,si]),('在'+STEM,[main,si])]):
        dst=tmp_path/f'bad{i}.docx';r=run_request(q,sources=files,destination=dst)
        assert r['status']!='succeeded' and not dst.exists()
