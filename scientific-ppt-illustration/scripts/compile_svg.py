# SPDX-License-Identifier: MIT
"""Import a strict SVG vector subset and write a native editable PPTX + sidecar."""
import argparse
from hashlib import sha256
import json
import os
import stat
import tempfile
from pathlib import Path
from svg_import import import_svg,MAX_BYTES
from svg_clip import ClipOptions
from scene_compiler import SceneCompiler


def _file_identity(path):
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode):raise ValueError('published SVG output must remain a regular file')
    digest=sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    # Reading the digest may update atime. Identity/content mutation indicators
    # still compare at nanosecond precision, excluding that read-side effect.
    after=path.lstat()
    fields=('st_dev','st_ino','st_mode','st_nlink','st_size','st_mtime_ns','st_ctime_ns')
    if any(getattr(after,key)!=getattr(info,key) for key in fields):
        raise ValueError('SVG output changed during publication check')
    return info.st_dev,info.st_ino,digest.hexdigest()


def _matches_identity(path,identity):
    try:return _file_identity(path)==identity
    except (OSError,ValueError):return False


def _rollback_link(path,identity):
    # A user may replace the link or edit the same inode while another link
    # fails to publish. Only remove bytes still owned by this transaction.
    if _matches_identity(path,identity):
        try:path.unlink()
        except FileNotFoundError:pass


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--svg',required=True,type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--palette-bindings', type=Path,
        help='JSON binding explicit SVG object IDs to semantic palette entities')
    parser.add_argument('--width',type=float);parser.add_argument('--height',type=float)
    parser.add_argument('--affine-strokes',choices=('strict','outline'),default='strict',
        help='explicitly expand non-similarity strokes into editable fill contours, not live native line widths')
    parser.add_argument('--gradient-mode',choices=('strict','native-approximation'),default='strict',
        help='strict rejects gradients; native-approximation accepts uncalibrated PowerPoint interpolation')
    parser.add_argument('--clip-tolerance',type=float,default=.05,
        help='adaptive curve contour tolerance in final page pixels (not a topology guarantee)')
    parser.add_argument('--clip-min-feature',type=float,default=.001,
        help='minimum native sampled-region clearance in page pixels')
    parser.add_argument('--clip-max-points',type=int,default=100000)
    parser.add_argument('--clip-max-instances',type=int,default=2000)
    parser.add_argument('--clip-max-output-commands',type=int,default=20000)
    parser.add_argument('--stroke-round-tolerance',type=float,default=.05,
        help='round cap/join sagitta tolerance after affine amplification, before Boolean/native quantization')
    parser.add_argument('--clip-max-round-vertices',type=int,default=100000)
    parser.add_argument('--clip-max-transformed-vertices',type=int,default=100000)
    parser.add_argument('--clip-max-paint-entities',type=int,default=2000)
    parser.add_argument('--validate-only',action='store_true');args=parser.parse_args(argv)
    if args.svg.stat().st_size>MAX_BYTES:raise ValueError('SVG file exceeds 1 MB input budget')
    if not args.validate_only:
        if args.output is None:parser.error('--output is required unless --validate-only')
        if args.output.suffix.lower()!='.pptx':raise ValueError('output must use .pptx extension')
        sidecar=args.output.with_suffix('.scene.json')
        if args.output.exists() or sidecar.exists():raise FileExistsError('PPTX or scene sidecar exists')
    source = args.svg.read_bytes()
    if args.palette_bindings:
        from vector_palette import recolor

        source, palette = recolor(source, args.palette_bindings, "svg", compile_svg=True)
    scene=import_svg(source,width=args.width,height=args.height,gradient_mode=args.gradient_mode,affine_strokes=args.affine_strokes,
        clip_options=ClipOptions(tolerance=args.clip_tolerance,min_feature=args.clip_min_feature,
            max_points=args.clip_max_points,max_instances=args.clip_max_instances,
            max_output_commands=args.clip_max_output_commands,stroke_round_tolerance=args.stroke_round_tolerance,
            max_round_vertices=args.clip_max_round_vertices,
            max_transformed_vertices=args.clip_max_transformed_vertices,max_paint_entities=args.clip_max_paint_entities))
    if args.palette_bindings:
        scene['metadata']['palette_revision'] = palette
        scene['metadata']['source_sha256'] = palette['source_sha256']
    if args.gradient_mode=='native-approximation':
        print('Gradient mode: native-approximation; PowerPoint interpolation is not calibrated to SVG; '
              'rendered error bound is not established.')
    if args.validate_only:
        print('SVG subset valid; source SHA-256 '+scene['metadata']['source_sha256']);return
    compiled=SceneCompiler().compile(scene)
    output_temp=None;sidecar_temp=None;sidecar_installed=False;output_installed=False
    output_identity=None;sidecar_identity=None
    try:
        with tempfile.NamedTemporaryFile(prefix='.'+args.output.stem+'-',suffix='.pptx',
                dir=args.output.parent,delete=False) as stream:
            output_temp=Path(stream.name)
        compiled.canvas.save(output_temp,overwrite=True)
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',prefix='.'+sidecar.stem+'-',
                suffix='.json',dir=sidecar.parent,delete=False) as stream:
            sidecar_temp=Path(stream.name)
            json.dump(compiled.record(),stream,ensure_ascii=False,indent=2)
            stream.write('\n')
        if args.output.exists() or sidecar.exists():
            raise FileExistsError('PPTX or scene sidecar was created during compilation')
        output_identity=_file_identity(output_temp);sidecar_identity=_file_identity(sidecar_temp)
        os.link(sidecar_temp,sidecar);sidecar_installed=True
        os.link(output_temp,args.output);output_installed=True
        if not (_matches_identity(sidecar,sidecar_identity) and _matches_identity(args.output,output_identity)):
            raise ValueError('SVG output changed during publication')
        sidecar_temp.unlink();sidecar_temp=None
        output_temp.unlink();output_temp=None
    except Exception:
        if output_installed:_rollback_link(args.output,output_identity)
        if sidecar_installed:_rollback_link(sidecar,sidecar_identity)
        raise
    finally:
        for temporary in (output_temp,sidecar_temp):
            if temporary is not None:
                try:temporary.unlink()
                except FileNotFoundError:pass
    print(f'{len(compiled.objects)} native scene objects -> {args.output}')


if __name__=='__main__':main()
