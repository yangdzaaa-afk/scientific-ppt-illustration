# SPDX-License-Identifier: MIT
"""Mixed future-edit examples stay blocked, but a user who really wants a full redraw can find the next step."""
from pathlib import Path
import sys
from PIL import Image,ImageDraw
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request,run_request

@pytest.mark.parametrize('request_text,expected',[
    ('只有这张图。请按原样用 PowerPoint 重画成能编辑的科研示意图。做好后，希望能只把窄条改成灰色，其他不变。',True),
    ('请按这张参考图原样重绘成可编辑PPT。保存后希望能只改右侧色块填充和标签，其他不变。',True),
    ('不要重绘这张图，只改右侧标签文字。',False),
    ('不要重绘这张图。保存后希望能只改右侧标签。',False),
    ('仅调整标注，其他部分不改，不需要重绘整图。',False),
    ('把这张图的标签“重绘成可编辑的PPT”单独改为“保存后希望能只改”，其他不改。',False)])
def test_discovery_does_not_promote_a_mixed_or_local_request(tmp_path,request_text,expected):
    im=Image.new('RGB',(160,90),'white');ImageDraw.Draw(im).polygon([(21,42),(76,18),(110,55),(87,73)],fill='#786555')
    src=tmp_path/'reference.png';im.save(src);inp=src.read_bytes()
    p=plan_request(request_text,sources=src)
    assert ('请分两步' in str(p.get('source_role_issue',''))) is expected
    assert not p.get('reference_inspection')
    output=tmp_path/'no';run=run_request(request_text,sources=src,destination=output)
    assert run['status']!='succeeded' and not output.exists() and src.read_bytes()==inp
