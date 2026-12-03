# SPDX-License-Identifier: MIT
"""Import a strict SVG vector subset and write a native editable PPTX + sidecar."""
import argparse
import json
import os
import tempfile
from pathlib import Path
from svg_import import import_svg,MAX_BYTES
from scene_compiler import SceneCompiler


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--svg',required=True,type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--width',type=float);parser.add_argument('--height',type=float)
    parser.add_argument('--gradient-mode',choices=('strict','native-approximation'),default='strict',
        help='strict rejects gradients; native-approximation accepts uncalibrated PowerPoint interpolation')
    parser.add_argument('--validate-only',action='store_true');args=parser.parse_args(argv)
    if args.svg.stat().st_size>MAX_BYTES:raise ValueError('SVG file exceeds 1 MB input budget')
    if not args.validate_only:
        if args.output is None:parser.error('--output is required unless --validate-only')
        if args.output.suffix.lower()!='.pptx':raise ValueError('output must use .pptx extension')
        sidecar=args.output.with_suffix('.scene.json')
        if args.output.exists() or sidecar.exists():raise FileExistsError('PPTX or scene sidecar exists')
    scene=import_svg(args.svg.read_bytes(),width=args.width,height=args.height,gradient_mode=args.gradient_mode)
    if args.gradient_mode=='native-approximation':
        print('Gradient mode: native-approximation; PowerPoint interpolation is not calibrated to SVG; '
              'rendered error bound is not established.')
    if args.validate_only:
        print('SVG subset valid; source SHA-256 '+scene['metadata']['source_sha256']);return
    compiled=SceneCompiler().compile(scene)
    output_temp=None;sidecar_temp=None;sidecar_installed=False;output_installed=False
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
        os.link(sidecar_temp,sidecar);sidecar_installed=True
        sidecar_temp.unlink();sidecar_temp=None
        os.link(output_temp,args.output);output_installed=True
        output_temp.unlink();output_temp=None
    except Exception:
        if output_installed:
            try:args.output.unlink()
            except FileNotFoundError:pass
        if sidecar_installed:
            try:sidecar.unlink()
            except FileNotFoundError:pass
        raise
    finally:
        for temporary in (output_temp,sidecar_temp):
            if temporary is not None:
                try:temporary.unlink()
                except FileNotFoundError:pass
    print(f'{len(compiled.objects)} native scene objects -> {args.output}')


if __name__=='__main__':main()
