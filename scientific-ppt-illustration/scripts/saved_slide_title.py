# SPDX-License-Identifier: MIT
"""One exact English saved-title edit. Never infer a slide title from chart text or position."""
import re

Q=r'(?:“[^“”"\r\n]{1,256}”|"[^“”"\r\n]{1,256}")'
PREFIX=r'\s*(?:after saving the original slide\s*,\s*)?(?:please\s+)?'
ACTION=r'(?:change|replace)\s+(?:only\s+)?'
FIELD=r'(?:the\s+)?'
KEEP_ITEM=r'(?:the\s+)?(?:charts?|colou?rs?|embedded data|units?|captions?|formatting)'
LIST=KEEP_ITEM+r'(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+)'+KEEP_ITEM+r'){0,7}'
TAIL=(r'\s*[.]?(?:\s+keep everything else(?:\s*,\s*including\s+'+LIST+r'\s*,)?\s+unchanged\s*[.]?)?'
      r'(?:\s+save (?:a separate|a new) PPTX\s*[.]?)?\s*')
HELP='Specify one slide number and the full quoted old and new title. Edit a single saved PPTX copy; no other actions.'
BOUNDARY='One ordinary top-level native text box named Title or Slide title, with the unique complete old text on that slide. No chart, placeholder, theme, workbook or caption edits; a new PPTX only.'

def requested(text):
    if not isinstance(text,str) or len(text)>4096 or 'title' not in text.lower():return None
    # Ignore quoted words when recognizing intent. Never consume a valid prefix of a combined request.
    masked=re.sub(Q,'~',text)
    sig=PREFIX+r'(?:'+ACTION+FIELD+r'(?:slide\s+(?:[0-9]+\s+)?)?title\s+from\b|on slide\s+[0-9]+\s*,\s*'+ACTION+FIELD+r'title\s+from\b)'
    if not re.match(sig,masked,re.I|re.ASCII):return None
    page=r'([1-9][0-9]{0,3})'
    for pattern in (ACTION+FIELD+r'slide\s+'+page+r'\s+title',r'on slide\s+'+page+r'\s*,\s*'+ACTION+FIELD+r'title'):
        m=re.fullmatch(PREFIX+pattern+r'\s+from\s+('+Q+r')\s+to\s+('+Q+r')'+TAIL,text,re.I|re.ASCII)
        if m:return {'slide':int(m[1]),'text_equals':m[2][1:-1],'text':m[3][1:-1],'named_slide_title':True}
    return {'named_slide_title':True,'issue':HELP}

def check_role(root,node):
    from edit_native import N
    tree=root.find('p:cSld/p:spTree',N)
    if tree is None or tree.xpath('.//mc:AlternateContent',namespaces={'mc':'http://schemas.openxmlformats.org/markup-compatibility/2006'}):
        raise ValueError('Unresolved or alternate slide artwork; cannot certify a unique saved title')
    # Do not substitute a plain named box for a real template title, even if it has different text.
    if tree.xpath('./p:sp/p:nvSpPr/p:nvPr/p:ph[not(@type) or @type="title" or @type="ctrTitle"]',namespaces=N):
        raise ValueError('A title or unresolved template placeholder requires its layout-aware editor')
    declared=[sp for sp in tree.findall('p:sp',N) if
              (sp.find('p:nvSpPr/p:cNvPr',N).get('name') or '').casefold() in ('title','slide title')]
    if len(declared)!=1 or declared[0] is not node:
        raise ValueError('The unique current text must be the ordinary top-level box explicitly named Title or Slide title; no caption/chart/visual guess')
