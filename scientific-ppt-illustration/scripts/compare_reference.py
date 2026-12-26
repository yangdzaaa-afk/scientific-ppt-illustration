# SPDX-License-Identifier: MIT
"""Equal-scale, white-paper reference/preview panels; no interpretation or pass claim."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw


def white_rgb(im):
    rgba = im.convert("RGBA")
    return Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")


def panel(reference, preview):
    """Both inputs are already registered to the same crop. Never align content to hide an offset."""
    if reference.size != preview.size:
        raise ValueError("Comparison panel inputs are not registered")
    w,h = reference.size
    scale = min(3, 820/w, 550/h)
    size = max(1,round(w*scale)), max(1,round(h*scale))
    # Uniform nearest enlargement makes small actual pixels inspectable; only downsample for display.
    method = Image.Resampling.NEAREST if scale >= 1 else Image.Resampling.LANCZOS
    column = max(size[0],110)  # Keep both headers legible even for a tiny selected box.
    canvas = Image.new("RGB",(column*2+30,size[1]+40),"white")
    for i,(im,label) in enumerate(((reference,"Reference"),(preview,"Supplied preview"))):
        x=5+i*(column+20)
        ImageDraw.Draw(canvas).text((x,5),label,fill="#222222")
        canvas.paste(im.resize(size,method),(x,32))
    return canvas


def save_selected(out, names, captures):
    """Publish a new complete panel folder; source region names never become filenames."""
    out=Path(out)
    if out.exists() or out.is_symlink():raise FileExistsError(out)
    if not all(name in captures for name in names):
        raise ValueError("Requested review region has no registered pixels")
    out.parent.mkdir(parents=True,exist_ok=True)
    result=[]
    with TemporaryDirectory(dir=out.parent) as folder:
        stage=Path(folder)/"panels";stage.mkdir()
        for i,name in enumerate(names,1):
            box,im=captures[name]
            filename=f"comparison-{i}.png"
            im.save(stage/filename)
            result.append({"region":name,"box_px":box,"file":str(out/filename)})
        if out.exists() or out.is_symlink():raise FileExistsError(out)
        stage.rename(out)
    return result


def compare(reference,preview,out):
    """Standalone unbound pair: show only the full page. Never assume reaction/surface regions."""
    with Image.open(reference) as src, Image.open(preview) as exp:
        if abs(exp.width/exp.height/(src.width/src.height)-1)>.01:
            raise ValueError("Preview aspect differs from reference")
        a=white_rgb(src);b=white_rgb(exp).resize(a.size,Image.Resampling.LANCZOS)
    target=Path(out);target.mkdir(parents=True,exist_ok=True)
    path=target/"comparison-1.png"
    img=panel(a,b)
    with path.open("xb") as stream:img.save(stream,format="PNG")
    return [str(path)]


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--reference',required=True)
    p.add_argument('--preview',required=True);p.add_argument('--out-dir',required=True)
    args=p.parse_args()
    print('\n'.join(compare(args.reference,args.preview,args.out_dir)))
