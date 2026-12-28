"""Keep an Inkscape camera apart from drawing geometry and export/page semantics."""
from hashlib import sha256
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svg_import import import_svg


def doc(view='',rootattrs='',art='<g id="layer"><rect id="mark" x="10" y="12" width="25" height="9"/></g>'):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:i="http://www.inkscape.org/namespaces/inkscape" '
            f'xmlns:s="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" width="120" height="90" {rootattrs}>'
            +view+art+'</svg>')


def test_camera_does_not_create_or_renumber_artwork():
    raw=doc('<s:namedview id="camera" pagecolor="#FFFFFF" i:pageopacity="0.0" i:zoom="1.3" '
            'i:current-layer="layer" i:deskcolor="#dddddd"/>',
            's:version="0.32" s:docname="my-figure.svg" s:docbase="/example" i:version="1.4"')
    a,b=import_svg(raw,static_classes=True),import_svg(doc(),static_classes=True)
    assert a['objects']==b['objects'] and a['page']==b['page']
    assert a['metadata']['source_sha256']==sha256(raw.encode()).hexdigest()
    assert 'my-figure.svg' not in str(a) and '/example' not in str(a)


@pytest.mark.parametrize('view',[
    '<s:namedview pagecolor="#ffffff" i:pageopacity="0.6"/>',
    '<s:namedview pagecolor="#ffffff"/>',
    '<s:namedview pagecolor="#ffff00ff" i:pageopacity="0"/>',
    '<s:namedview i:pageopacity="1e-999"/>',
    '<s:namedview><i:page width="50" height="50"/></s:namedview>',
    '<s:namedview i:extra-setting="unused"/>',
    '<s:namedview>printed text?</s:namedview>',
    '<s:namedview id="mark"/>',
    '<s:namedview/><s:namedview/>',
    '<g><s:namedview/><rect width="1" height="2"/></g>',
    '<metadata><desc>Separate attribution</desc></metadata>',
    '<s:namedview/>visible',
])
def test_other_editor_content_or_page_paint_is_not_treated_as_camera(view):
    with pytest.raises(ValueError):import_svg(doc(view))


def test_namedview_consumes_element_and_depth_and_does_not_admit_any_namespaced_attr():
    raw=doc('<s:namedview/>')
    with pytest.raises(ValueError,match='element budget'):import_svg(raw,max_elements=3)
    with pytest.raises(ValueError,match='depth budget'):import_svg(raw,max_depth=1)
    with pytest.raises(ValueError,match='unsupported attribute'):import_svg(doc(rootattrs='i:pageopacity="1"'))
    with pytest.raises(ValueError,match='unsupported attribute'):
        import_svg(doc(art='<rect i:version="1.4" width="5" height="6"/>'))
