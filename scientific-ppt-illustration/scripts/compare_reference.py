# SPDX-License-Identifier: MIT
"""Make equal-scale reference/render comparison panels without a similarity claim."""
import argparse
from pathlib import Path
from PIL import Image,ImageDraw


def compare(reference,preview,out):
    reference=Image.open(reference).convert('RGB')
    preview=Image.open(preview).convert('RGB')
    aspect_error=abs(preview.width/preview.height/(reference.width/reference.height)-1)
    if aspect_error>.01:
        raise ValueError(f'画幅比例相差 {aspect_error:.1%}；先修复尺寸，不能拉伸成相似')
    preview=preview.resize(reference.size,Image.Resampling.LANCZOS)
    regions=[('Full composition',(0,0,reference.width,reference.height)),
             ('Reaction pathway',(0,0,reference.width,round(reference.height*.41))),
             ('Surface and molecules',(0,round(reference.height*.41),reference.width,reference.height))]
    target=Path(out);target.mkdir(parents=True,exist_ok=True)
    paths=[]
    for index,(title,box) in enumerate(regions):
        a,b=reference.crop(box),preview.crop(box)
        width=min(1100,a.width);height=round(a.height*width/a.width)
        canvas=Image.new('RGB',(width*2+30,height+45),'#FFFFFF')
        draw=ImageDraw.Draw(canvas)
        draw.text((8,8),title+' | Reference',fill='#222222')
        draw.text((width+23,8),'Native editable redraw',fill='#222222')
        canvas.paste(a.resize((width,height),Image.Resampling.LANCZOS),(0,40))
        canvas.paste(b.resize((width,height),Image.Resampling.LANCZOS),(width+30,40))
        path=target/f'comparison-{index+1}.png'
        if path.exists():
            raise FileExistsError(path)
        canvas.save(path);paths.append(str(path))
    return paths


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--reference',required=True)
    p.add_argument('--preview',required=True);p.add_argument('--out-dir',required=True)
    args=p.parse_args()
    print('\n'.join(compare(args.reference,args.preview,args.out_dir)))
