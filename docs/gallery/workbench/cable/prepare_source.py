#!/usr/bin/env python3
"""Optional recipe for ONE reviewed public source only (Inkscape 1.4 and lxml).
Does not change the installed Skill, original SVG, or other drawings.
Copyright: this recipe is offered under CC0 1.0. The bundled source retains
its authors' Wikimedia Commons public-domain dedication. No Inkscape code is bundled.
"""
from pathlib import Path
from lxml import etree as E
from copy import deepcopy
import argparse,hashlib,os,subprocess,tempfile
s=lambda k:'{http://www.w3.org/2000/svg}'+k
style=lambda e:dict(x.strip().split(':',1) for x in e.get('style','').split(';') if ':' in x)
def clean():
 root=E.Element(s('svg'),nsmap={None:'http://www.w3.org/2000/svg'});[root.set(k,r.get(k)) for k in ('width','height','viewBox')]
 defs=E.SubElement(root,s('defs')); byid={e.get('id'):e for e in r.iter() if e.get('id')}; uses={style(e).get('fill') for e in r if isinstance(e.tag,str) and style(e).get('fill','').startswith('url(#')}
 for fill in sorted(uses):
  id=fill[5:-1];e=byid[id];grad=E.SubElement(defs,s('linearGradient'));[grad.set(k,v) for k,v in e.attrib.items() if k in ('id','x1','x2','y1','y2','gradientTransform','gradientUnits')]; t=byid[e.get('{http://www.w3.org/1999/xlink}href')[1:]]
  assert set(t.attrib)=={'id'} and len(t)>1
  for n in t:
   st=E.SubElement(grad,s('stop')); st.set('offset',n.get('offset'))
   for k,v in style(n).items():st.set(k,v)
 for c in r.iter(s('clipPath')):
  assert len(c)==1 and c[0].tag==s('path') and set(c.attrib)=={'id'} and set(c[0].attrib)=={'d','style','id'}
  cp=E.SubElement(defs,s('clipPath'),id=c.get('id')); E.SubElement(cp,s('path'),d=c[0].get('d'))
 for e in r:
  if e.tag==s('path'):
   p=E.SubElement(root,s('path'));[p.set(k,v) for k,v in e.attrib.items() if k in ('id','d','transform','clip-path')]
   for k,v in style(e).items():p.set(k,v)
  elif e.tag==s('text'):
   assert len(e)==1 and e[0].tag==s('tspan') and not (e.text or '').strip() and not (e[0].tail or '').strip() and e[0].text in '12345678'
   p=E.SubElement(root,s('text'),id=e.get('id'),x=e[0].get('x'),y=e[0].get('y')); sty=style(e)|style(e[0])
   for k in ('font-size','font-family','fill'):p.set(k,sty[k])
   p.text=e[0].text
 return root
def write(r,p):p.write_bytes(E.tostring(r,xml_declaration=True,encoding='UTF-8'))
def simple_path(r,pid,d,**attrs):
 return E.SubElement(r,s('path'),attrib={'id':pid,'d':d,**attrs})
def call(r,stem,actions):
 src=W/(stem+'-in.svg');out=W/(stem+'-out.svg');write(r,src)
 a=actions+';select-clear;export-plain-svg;export-filename:'+str(out)+';export-do'
 res=subprocess.run(['inkscape',str(src),'--batch-process','--actions='+a],capture_output=True,text=True,timeout=90); assert res.returncode==0 and out.is_file(),res.stderr[-200:]
 return E.parse(str(out)).getroot()
def dummy():return E.Element(s('svg'),nsmap={None:'http://www.w3.org/2000/svg'},width='900',height='690',viewBox='0 0 500 420')
def geom_byid(r,i):
 el=r.xpath('//*[@id=$k]',k=i);assert len(el)==1,(i,len(el));n=el[0];assert n.tag==s('path') and not n.get('transform'),(n.tag,n.attrib);return n.get('d')
def stroke_shapes(root,subjects):
 tmp=dummy();actions=[]
 for p in subjects:
  i=p.get('id');o=simple_path(tmp,'str_'+i,p.get('d'),fill='none',stroke='#000000')
  for k in ('stroke-width','stroke-linecap','stroke-linejoin','stroke-miterlimit'):
   if k in p.attrib:o.set(k,p.get(k))
  actions+=['select-clear','select-by-id:str_'+i,'object-stroke-to-path']
 o=call(tmp,'outlines',';'.join(actions))
 return {p.get('id'):geom_byid(o,'str_'+p.get('id')) for p in subjects}
def split_alpha(root):
 subjects=[p for p in root if p.tag==s('path') and p.get('opacity') and p.get('fill','black')!='none']
 stroke=stroke_shapes(root,subjects); tmp=dummy();actions=[]
 for p in subjects:
  i=p.get('id');assert p.get('fill').startswith('#') and p.get('stroke')=='#000000' and p.get('stroke-opacity','1')=='1' and p.get('fill-opacity','1')=='1'
  simple_path(tmp,'base_'+i,p.get('d'),fill='#000000');simple_path(tmp,'cut_'+i,stroke[i],fill='#000000');actions+=['select-clear','select-by-id:base_'+i+',cut_'+i,'path-difference']
 o=call(tmp,'difference',';'.join(actions))
 for p in list(root):
  if p.tag!=s('path') or not p.get('opacity'):continue
  i=p.get('id')
  if p.get('fill')=='none':
   p.set('stroke-opacity',p.attrib.pop('opacity'));continue
  group=E.Element(s('g'),id=i)
  if p.get('transform'):group.set('transform',p.get('transform'))
  simple_path(group,'ink_'+i,geom_byid(o,'base_'+i),fill=p.get('fill'),**{'fill-opacity':p.get('opacity'),'stroke':'none'})
  simple_path(group,'rim_'+i,stroke[i],fill=p.get('stroke'),**{'fill-opacity':p.get('opacity'),'stroke':'none'})
  root.replace(p,group)
 return root
def remove_clip(root):
 subs=[p for p in root.xpath('//*[@clip-path]') if p.get('id') in {'path5177','path5163'}]; byid={e.get('id'):e for e in root.iter() if e.get('id')}
 assert len(subs)==2;stroke=stroke_shapes(root,subs);tmp=dummy();actions=[]
 for p in subs:
  i=p.get('id');cp=byid[p.get('clip-path')[5:-1]];assert cp.tag==s('clipPath') and len(cp)==1 and cp[0].tag==s('path') and set(cp[0].attrib)=={'d'} and not cp.get('clipPathUnits')
  for layer,d in [('fill',p.get('d')),('rim',stroke[i])]:
   sid=layer+'_'+i
   simple_path(tmp,sid,d,fill='#000000')
   simple_path(tmp,'clip_'+sid,cp[0].get('d'),fill='#000000')
   actions+=['select-clear','select-by-id:'+sid+',clip_'+sid,'path-intersection']
 out=call(tmp,'intersect',';'.join(actions))
 for p in subs:
  i=p.get('id');g=E.Element(s('g'),id=i)
  if p.get('transform'):g.set('transform',p.get('transform'))
  for layer,paint in [('fill',p.get('fill')),('rim',p.get('stroke'))]:
   sid=layer+'_'+i;ds=out.xpath('//*[@id=$i]',i=sid)
   if not ds:continue
   d=geom_byid(out,sid);simple_path(g,sid,d,fill=paint,stroke='none')
  assert len(g)>0;root.replace(p,g)
 for p in subs:
  cp=byid[p.get('clip-path')[5:-1]]
  cp.getparent().remove(cp)
 return root

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('source',type=Path);parser.add_argument('new_output',type=Path);args=parser.parse_args()
 if args.new_output.exists():raise SystemExit('Choose a new output; existing files are not overwritten.')
 if hashlib.sha256(args.source.read_bytes()).hexdigest()!='888e3100f15028b792b1d3c9ca8a491680e95ece5d914e3dfbff9b4f9352c337':raise SystemExit('This audited recipe expects the supplied, pinned vector source.')
 r=E.parse(str(args.source),E.XMLParser(load_dtd=False,resolve_entities=False,no_network=True)).getroot()
 with tempfile.TemporaryDirectory(prefix='sea-cable-vector-') as tmp:
  W=Path(tmp);os.environ.update(XDG_CONFIG_HOME=str(W/'settings'),XDG_CACHE_HOME=str(W/'cache'),INKSCAPE_PROFILE_DIR=str(W/'inkscape'));[Path(os.environ[k]).mkdir(exist_ok=True) for k in ('XDG_CONFIG_HOME','XDG_CACHE_HOME','INKSCAPE_PROFILE_DIR')]
  result=remove_clip(split_alpha(clean()));assert len(result.xpath('//*[@clip-path]'))==23
  args.new_output.parent.mkdir(exist_ok=True,parents=True)
  with args.new_output.open('xb') as fh:fh.write(E.tostring(result,xml_declaration=True,encoding='UTF-8'))
