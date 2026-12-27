# SPDX-License-Identifier: MIT
"""Visible source tones, not a guessed 3-D light: independent fields, occluders and abstentions."""
from pathlib import Path
import sys

import numpy as np
from PIL import Image
import pytest

K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from reference_face_paint import resolve


def specimen(root,angle=72,detail=None):
    x0,y0,w,h=18,14,170,127
    Y,X=np.mgrid[0:160,0:210];d=np.radians(angle)
    t=((X+.5-x0)*np.cos(d)+(Y+.5-y0)*np.sin(d))
    support=(X>=x0)&(X<=x0+w)&(Y>=y0)&(Y<=y0+h)
    t=(t-t[support].min())/np.ptp(t[support])
    # Channels needn't share affine slopes. Render independently of the fitting algorithm.
    rgb=np.stack([np.interp(t,[0,.55,1],a) for a in ((38,117,220),(58,155,188),(79,130,168))],axis=2)
    if detail=='two_axis':
        rgb[:,:,0]+=38*np.cos((Y-12)/17)
    if detail=='sharp':
        rgb=np.where(t[:,:,None]<.48,np.array([43,62,70]),np.array([147,176,192]))
    if detail=='spot':
        rgb[31,73]=[25,2,240]  # A single visible mark: don't average it away after the sample cap.
    if detail=='weave':
        rgb+=(np.indices(t.shape).sum(axis=0)%2*2-1)[:,:,None]*19
    rgb[~support]=255
    rgb[64:87,99:146]=[86,91,98]
    image=Image.fromarray(np.rint(rgb).clip(0,255).astype(np.uint8))
    if detail=='translucent':
        image=image.convert('RGBA');image.putalpha(254)
    path=root/'surface.png';image.save(path)
    def face(name,x,y,w,h,color):
        pts=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]
        return {'id':name,'type':'path','style':{'fill':color,'stroke':None},'geometry':{'commands':[['M',*pts[0]],*[['L',*p] for p in pts[1:]],['Z']]}}
    scene={'schema_version':1,'page':{'width':210,'height':160},'objects':[
        face('active-face',x0,y0,w,h,'969799'),face('front-contact',99,64,46,22,'565B62')]}
    return path,scene


def run(tmp_path,angle=72,detail=None,look='light_shading'):
    p,s=specimen(tmp_path,angle,detail)
    out,audit=resolve(p,s,[0,0,210,160],{'plain_native_guard':look=='flat','source_look':look})
    first=audit['faces'][0]
    return s,out,first


@pytest.mark.parametrize('angle',[23,72,117,151])
def test_single_oblique_multistop_color_is_measured_in_page_space(tmp_path,angle):
    original,scene,row=run(tmp_path,angle)
    fill=scene['objects'][0]['style']['fill'];audit=row['oblique_tone']
    assert abs((audit['angle_deg_page']-angle+90)%180-90)<1
    assert row['candidate_sample_mae']<1.5 and audit['spatial_holdout_mae']<1.5
    assert fill['stops'][0][1]==fill['stops'][1][1] and fill['stops'][-1][1]==fill['stops'][-2][1]
    assert scene['objects'][1]==original['objects'][1]  # opaque foreground untouched
    scene['objects'][0]['style']['fill']=original['objects'][0]['style']['fill']
    assert scene==original


@pytest.mark.parametrize('detail',['two_axis','sharp','spot','weave','translucent'])
def test_non_smooth_or_unsupported_input_does_not_acquire_a_new_oblique_fit(tmp_path,detail):
    original,out,row=run(tmp_path,detail=detail)
    assert 'oblique_tone' not in row
    assert out['objects'][0]['geometry']==original['objects'][0]['geometry']


@pytest.mark.parametrize('angle',[0,45,90,135])
def test_existing_directions_are_not_replaced(tmp_path,angle):
    _,_,row=run(tmp_path,angle)
    assert 'oblique_tone' not in row


def test_flat_and_unregistered_requests_have_no_oblique_fit(tmp_path):
    _,out,row=run(tmp_path,look='flat')
    assert 'oblique_tone' not in row and isinstance(out['objects'][0]['style']['fill'],str)
