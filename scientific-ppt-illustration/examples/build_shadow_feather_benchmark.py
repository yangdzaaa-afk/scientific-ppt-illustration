# SPDX-License-Identifier: MIT
"""Same-source native hard/softEdge probes and opt-in shadow benchmarks."""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'examples')]
from advanced_drawingml import set_effects
from build_planar_shadow_benchmark import (package, write, native_shapes, saved_oracle,
                                         inside_ring, boundary_distance, ink, independent_project)
from path_regions import prepare_native
from planar_geometry import PolygonRegion
from planar_shadow_cases import cases, occluders
from planar_shadows import ShadowLight, prepare_planar_shadows, emit_planar_shadows
from pptx_primitives import Canvas
from spatial_geometry import MeshLayer, prepare_mesh_scene, emit_mesh_scene
from shadow_feather import ShadowFeatherOptions, prepare_shadow_feather, emit_shadow_feather


def draw_source(canvas, case, camera, name, radius=0, *, guarded=False):
    screen = []
    for shell, holes in case['domain'].polygons:
        def project(ring):
            return tuple(camera.project(case['receiver'].world(p))[:2] for p in ring)
        screen.append((project(shell), tuple(project(h) for h in holes)))
    native = prepare_native(PolygonRegion.from_polygons(screen))
    canvas.path(name + ' / Receiver', native.commands, case['receiver_rgb'], None)
    light = case['light'] if guarded else ShadowLight((case['light'].directions[1],))
    plan = prepare_planar_shadows(case['receiver'], case['domain'], occluders(case), camera,
                                 light=light, style=case['style'])
    wrapped = prepare_shadow_feather(plan, options=ShadowFeatherOptions(radius)) if guarded else None
    group = (emit_shadow_feather(canvas, name + ' / Shadow', wrapped) if guarded
             else emit_planar_shadows(canvas, name + ' / Shadow', plan))
    if radius and not guarded:
        for shape in group.shapes:
            set_effects(shape, soft_edge=radius * .8)
    mesh = prepare_mesh_scene(tuple(MeshLayer(n, m, rgb) for n, m, rgb in case['objects']),
                              camera, light=light.directions[0], seam_width=0)
    emit_mesh_scene(canvas, name + ' / Components', mesh)
    return plan


def _saved_equivalence(path, first='A', second='B', shift=580, radius=1.2):
    """Read saved XML; normalize only the declared page comparison translation."""
    from copy import deepcopy
    from lxml import etree
    from zipfile import ZipFile
    from build_planar_shadow_benchmark import NS
    with ZipFile(path) as archive:
        root = etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    def group(name):
        return root.xpath('//p:grpSp[p:nvGrpSpPr/p:cNvPr/@name=$name]', namespaces=NS, name=name)[0]
    shadow_a, shadow_b = native_shapes(path, first + ' / Shadow'), native_shapes(path, second + ' / Shadow')
    if len(shadow_a) != len(shadow_b):
        raise AssertionError('A/B shadow component count changed')
    residual = 0
    for a, b in zip(shadow_a, shadow_b):
        if (a['rgb'], a['alpha'], a['count']) != (b['rgb'], b['alpha'], b['count']):
            raise AssertionError('A/B shadow fill changed')
        if tuple(map(len, a['rings'])) != tuple(map(len, b['rings'])):
            raise AssertionError('A/B shadow topology changed')
        for ra, rb in zip(a['rings'], b['rings']):
            for pa, pb in zip(ra, rb):
                residual = max(residual, abs(pb[0] - pa[0] - shift), abs(pb[1] - pa[1]))
    if residual > 1e-9:
        raise AssertionError('A/B shadow source path differs')
    sb = group(second + ' / Shadow')
    effects = sb.findall('.//a:softEdge', NS)
    if len(effects) != len(shadow_b) or any(int(e.get('rad')) != round(radius * 10160) for e in effects):
        raise AssertionError('saved native softEdge cost/radius mismatch')
    if group(first + ' / Shadow').findall('.//a:softEdge', NS):
        raise AssertionError('hard reference unexpectedly feathered')
    # Compare all opaque material/path XML, including each source frame.
    for suffix in (' / Components',):
        aa, bb = group(first + suffix), group(second + suffix)
        leaves_a, leaves_b = aa.findall('.//p:sp/p:spPr', NS), bb.findall('.//p:sp/p:spPr', NS)
        if len(leaves_a) != len(leaves_b):
            raise AssertionError('source component count changed')
        for a, b in zip(leaves_a, leaves_b):
            a, b = deepcopy(a), deepcopy(b)
            # Canvas group keeps child frames in absolute page coordinates.
            off = b.find('a:xfrm/a:off', NS)
            off.set('x', str(int(off.get('x')) - round(shift * 10160)))
            if etree.tostring(a) != etree.tostring(b):
                raise AssertionError('same-source opaque XML changed')
    return {'saved_path_max_translation_residual_px':residual, 'shadow_path_rgb_alpha':'same after declared x translation',
            'opaque_component_spPr':'byte equal after declared x translation', 'effect_count':len(effects),
            'radius_page_px':radius, 'radius_emu':round(radius * 10160),
            'shapes_including_root':1 + len(shadow_b),
            'path_commands':sum(len(p) for p in sb.findall('.//a:custGeom/a:pathLst/a:path', NS))}


def build(out_dir):
    from shadow_feather_cases import cases as feather_cases
    out_dir = Path(out_dir)
    if out_dir.exists() or out_dir.is_symlink():
        raise FileExistsError(out_dir)
    source_cases = feather_cases()
    # All six cases must pass both original geometry and effect admission before
    # creating output; no runtime fallback or silently omitted component.
    for case in source_cases:
        p = prepare_planar_shadows(case['receiver'], case['domain'], occluders(case), case['camera'],
                                   light=case['light'], style=case['style'])
        prepare_shadow_feather(p, options=ShadowFeatherOptions(case['radius_page_px']))
    out_dir.mkdir(parents=True)
    artifacts = []
    for case in source_cases:
        canvas = Canvas(1200, 675)
        canvas.rect('Background', 0, 0, 1200, 675, case['background'])
        canvas.text('Title', case['title'], 48, 25, 1100, 45, 26, '283F50')
        canvas.text('Parameters', case['subtitle'], 50, 80, 1090, 32, 15, '526976')
        plans = []
        for column, radius in enumerate((0, case['radius_page_px'])):
            name = 'A' if column == 0 else 'B'
            camera = replace(case['camera'], origin=(case['camera'].origin[0] + column * 580, case['camera'].origin[1]))
            p = draw_source(canvas, case, camera, name, radius, guarded=True)
            wrapped = prepare_shadow_feather(p, options=ShadowFeatherOptions(radius))
            plans.append(wrapped)
            # Complete scientific relation: labeled same world components plus
            # transfer arrow. Neither labels nor anchors move to hide an effect.
            anchor = camera.project(case['label_world'])[:2]
            tx = 70 + column * 580
            canvas.text(name + ' / Label', case['label'], tx, 154, 450, 30, 16, '344E60')
            canvas.path(name + ' / Label leader', (('M', tx + 245, 184), ('L', *anchor)), None, '7C919D', 1.1)
            canvas.path(name + ' / Transfer arrow', (('M', tx + 50, 490), ('L', tx + 250, 490)), None, '6B8797', 2)
            canvas.path(name + ' / Transfer arrowhead', (('M', tx + 250, 490), ('L', tx + 239, 485),
                                                        ('L', tx + 239, 495), ('Z',)), '6B8797')
            canvas.text(name + ' / Transfer label', 'Conceptual transfer', tx + 65, 500, 300, 28, 13, '6B8797')
            canvas.text(name + ' / Comparison', 'A  /  Original hard shadow' if not radius else 'B  /  Explicit native softEdge 1.2 px',
                        tx, 550, 490, 36, 18, '2C4756')
        canvas.text('Scope', 'One direction; 1.2 px page-space artistic edge. Not an area emitter or ambient occlusion.',
                    50, 618, 1100, 27, 13, '526976')
        path = out_dir / (case['id'] + '.pptx')
        entry = package(canvas, path)
        evidence = _saved_equivalence(path)
        if (evidence['shapes_including_root'], evidence['path_commands'], evidence['effect_count']) != (
                plans[1].shape_count, plans[1].path_commands, plans[1].effect_count):
            raise AssertionError('saved output differs from original geometry/effect budget')
        adjusted = dict(case); adjusted['camera'] = plans[1].baseline.camera
        # This oracle checks encoded hard geometry, not effect-rendered alpha.
        geometric_oracle = saved_oracle(path, adjusted, plans[1].baseline, group_name='B / Shadow')
        parameters = {'receiver':asdict(case['receiver']), 'domain':case['domain'].polygons,
                      'objects':[{'name':n, 'mesh':asdict(m), 'rgb':rgb} for n, m, rgb in case['objects']],
                      'camera_A':asdict(plans[0].baseline.camera), 'camera_B':asdict(plans[1].baseline.camera),
                      'light':asdict(case['light']), 'style':asdict(case['style']), 'background':case['background'],
                      'only_difference':'native softEdge and declared comparison x translation'}
        write(out_dir / (case['id'] + '-parameters.json'), parameters)
        write(out_dir / (case['id'] + '-feather-plan.json'), plans[1].record())
        entry.update({'id':case['id'], 'saved_source_effect_oracle':evidence,
                      'hard_geometry_ray_oracle':geometric_oracle,
                      'core_diagnostics':[asdict(c) for c in plans[1].components],
                      'PowerPoint_targets':{'root':'B / Shadow', 'leaf':'B / Shadow / coverage 1 of 1 / island 1',
                                            'move_root_px':[10, -6], 'recolor_leaf_rgb':'E3A964',
                                            'save_reopen':'new copy; effect is editable; no live source reprojection'}})
        artifacts.append(entry)
    source_names = ('scripts/shadow_feather.py', 'scripts/scene_shadow_feather.py', 'tests/test_shadow_feather.py',
                    'examples/shadow_feather_cases.py', 'examples/build_shadow_feather_benchmark.py', 'references/shadow-feather.md')
    dependencies = ('planar_shadows.py', 'scene_planar_shadows.py', 'advanced_drawingml.py', 'pptx_primitives.py',
                    'planar_geometry.py', 'path_regions.py', 'scene_compiler.py', 'spatial_geometry.py')
    manifest = {'schema':1, 'mode':'six same-source hard/effect A-B complete scientific figures',
                'recommendation':'explicit 1.2 page px, per-component >=50% erosion core; exact zero remains default',
                'artifacts':artifacts, 'PowerPoint':'final six files not run',
                'source_sha256':{p:sha256((ROOT / p).read_bytes()).hexdigest() for p in source_names if (ROOT / p).exists()},
                'read_only_dependency_sha256':{p:sha256((ROOT / 'scripts' / p).read_bytes()).hexdigest() for p in dependencies},
                'artifact_sha256':{p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(out_dir.iterdir()) if p.is_file()}}
    write(out_dir / 'benchmark-manifest.json', manifest)
    return manifest


def measure_actual_probes(png_root):
    """Finite actual-PNG samples; no source polygon => rendered alpha inference.

    The source outlines select locations only. RGB is read from the actual
    render, with identical integer raster translations when available. Samples
    on opaque foregrounds are excluded by hard-reference RGB checks.
    """
    from PIL import Image
    from statistics import median
    png_root = Path(png_root)
    records = []
    for case in [c for c in cases() if c['id'] in ('perforated-receiver-2', 'suspended-bridge-2')]:
        png = png_root / case['id'] / 'slide-1.png'
        image = Image.open(png).convert('RGB')
        sx, sy = image.width / 1800, image.height / 675
        if sx != sy or abs(580 * sx - round(580 * sx)) > 1e-9:
            raise ValueError('pixel sampler requires same-scale integer comparison translations')
        scale = sx; shift = round(580 * scale)
        background = image.getpixel((0, 0))
        def project(ring):
            return tuple(independent_project(case['camera'], case['receiver'].world(p)) for p in ring)
        domain = tuple((project(shell), tuple(project(h) for h in holes)) for shell, holes in case['domain'].polygons)
        boundaries = tuple(r for shell, holes in domain for r in (shell, *holes))
        holes = tuple(h for _, hs in domain for h in hs)
        samples = [{key:[] for key in ('hole_0_1', 'hole_1_2', 'hole_2_4', 'hole_ge4',
                                       'outside_0_1', 'outside_1_2', 'outside_2_4', 'outside_ge4')} for _ in range(2)]
        # The panel's source receiver and vicinity only, excluding text rows.
        for py in range(round(240 * scale), round(475 * scale)):
            for px in range(round(100 * scale), round(520 * scale)):
                point = ((px + .5) / scale, (py + .5) / scale)
                inside = any(inside_ring(point, shell) and not any(inside_ring(point, h) for h in hs)
                             for shell, hs in domain)
                in_hole = any(inside_ring(point, h) for h in holes)
                if inside:
                    continue
                distance = boundary_distance(point, holes if in_hole else boundaries)
                if not in_hole and distance > 6:
                    continue
                ref = image.getpixel((px, py))
                # Exclude source solids and hard-reference AA ink; this limits
                # the inference to points actually blank in the hard render.
                if max(abs(a - b) for a, b in zip(ref, background)) > 1:
                    continue
                band = '0_1' if distance < 1 else '1_2' if distance < 2 else '2_4' if distance < 4 else 'ge4'
                key = ('hole_' if in_hole else 'outside_') + band
                for column in (1, 2):
                    actual = image.getpixel((px + column * shift, py))
                    samples[column - 1][key].append(max(0, max(a - b for a, b in zip(ref, actual))))
        attenuation = [[], []]
        # Actual same-source thin-shadow contrast relative to its local receiver.
        p = prepare_planar_shadows(case['receiver'], case['domain'], occluders(case), case['camera'],
                                   light=ShadowLight((case['light'].directions[1],)), style=case['style'])
        minimum = min(p.layers, key=lambda layer:layer.native_area)
        rings = tuple(r for shell, hs in minimum.quantized_polygons for r in (shell, *hs))
        receiver = tuple(int(case['receiver_rgb'][i:i+2], 16) for i in (0, 2, 4))
        rgb = tuple(int(case['style'].rgb[i:i+2], 16) for i in (0, 2, 4))
        expected = tuple(round((1 - minimum.native_alpha / 100000) * r + minimum.native_alpha / 100000 * c)
                         for r, c in zip(receiver, rgb))
        for py in range(round(240 * scale), round(475 * scale)):
            for px in range(round(100 * scale), round(520 * scale)):
                point = ((px + .5) / scale, (py + .5) / scale)
                if not ink(point, rings) or boundary_distance(point, rings) < .75:
                    continue
                ref = image.getpixel((px, py))
                if max(abs(a - b) for a, b in zip(ref, expected)) > 2:
                    continue
                contrast = sum(a - b for a, b in zip(receiver, ref)) / 3
                if contrast < 10:
                    continue
                for column in (1, 2):
                    actual = image.getpixel((px + column * shift, py))
                    attenuation[column - 1].append(sum(a - b for a, b in zip(receiver, actual)) / 3 / contrast)
        panels = []
        for i, radius in enumerate((1.2, 2.4)):
            bands = {key:{'samples':len(values), 'max_channel_darkening_255':max(values, default=None),
                          'median_channel_darkening_255':median(values) if values else None,
                          'count_over_2_levels':sum(v > 2 for v in values)} for key, values in samples[i].items()}
            values = attenuation[i]
            panels.append({'radius_page_px':radius, 'blank_hard_reference_bands':bands,
                           'smallest_component_native_area_px2':minimum.native_area,
                           'thin_component_contrast_samples':len(values),
                           'thin_component_median_contrast_fraction':median(values) if values else None,
                           'thin_component_min_contrast_fraction':min(values, default=None)})
        records.append({'file':str(png.resolve()), 'sha256':sha256(png.read_bytes()).hexdigest(),
                        'raster_size':image.size, 'raster_px_per_logical_px':scale,
                        'exact_panel_translation_raster_px':shift, 'panels':panels})
    return {'schema':1, 'scope':'finite actual PowerPoint PNG locations; not global clipping/alpha or a physical softness certificate',
            'reference_blank_threshold_255':1, 'reported_darkening_threshold_255':2,
            'AA_boundary_bands_logical_px':[0, 1, 2, 4], 'thin_shadow_boundary_exclusion_logical_px':.75,
            'thin_reference_RGB_tolerance_255':2, 'records':records}


def build_probes(out_dir):
    out_dir = Path(out_dir)
    if out_dir.exists() or out_dir.is_symlink():
        raise FileExistsError(out_dir)
    selected = [c for c in cases() if c['id'] in ('suspended-bridge-2', 'perforated-receiver-2')]
    # Preflight optional geometry before claiming an output directory.
    for case in selected:
        prepare_planar_shadows(case['receiver'], case['domain'], occluders(case), case['camera'],
                               light=ShadowLight((case['light'].directions[1],)), style=case['style'])
    out_dir.mkdir(parents=True)
    artifacts = []
    for case in selected:
        canvas = Canvas(1800, 675)
        canvas.rect('Background', 0, 0, 1800, 675, case['background'])
        canvas.text('Title', 'Single-direction native shadow: effect radius probe', 48, 25, 1700, 45, 26, '283F50')
        canvas.text('Contract', 'Same world source / receiver / camera scale / light / path / fill alpha; only softEdge differs.',
                    50, 82, 1690, 30, 15, '526976')
        entries = []
        for column, radius in enumerate((0, 1.2, 2.4)):
            name = ('Hard', 'Soft 1.2px', 'Soft 2.4px')[column]
            camera = replace(case['camera'], origin=(case['camera'].origin[0] + column * 580, case['camera'].origin[1]))
            plan = draw_source(canvas, case, camera, name, radius)
            canvas.text(name + ' / Heading', name, 75 + column * 580, 155, 480, 35, 20, '283F50')
            canvas.text(name + ' / Radius', f'softEdge {radius:g} logical px = {radius * .8:g} pt; {round(radius * 10160)} EMU',
                        65 + column * 580, 535, 500, 30, 13, '526976')
            entries.append({'root':name + ' / Shadow', 'source':plan.record(), 'radius_page_px':radius,
                            'radius_pt':radius * .8, 'radius_emu':round(radius * 10160)})
        canvas.text('Scope', 'ARTISTIC EDGE APPROXIMATION; not physical area-light transport. Inspect narrow strips, receiver holes and islands.',
                    50, 612, 1700, 28, 14, '526976')
        artifact = package(canvas, out_dir / (case['id'] + '.pptx'))
        artifact['panels'] = entries
        artifacts.append(artifact)
    manifest = {'schema':1, 'mode':'unqualified effect-only native probes', 'artifacts':artifacts,
                'PowerPoint':'not run', 'source_sha256':sha256(Path(__file__).read_bytes()).hexdigest()}
    write(out_dir / 'probe-manifest.json', manifest)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--probes-only', action='store_true')
    parser.add_argument('--measure-probe-png-root')
    args = parser.parse_args()
    result = build_probes(args.out_dir) if args.probes_only else build(args.out_dir)
    if args.measure_probe_png_root:
        write(Path(args.out_dir) / 'actual-powerpoint-probe-pixels.json', measure_actual_probes(args.measure_probe_png_root))
        # The late actual-render report is explicitly bound in a separate
        # completion record; the immutable build manifest is not rewritten.
        report = Path(args.out_dir) / 'actual-powerpoint-probe-pixels.json'
        write(Path(args.out_dir) / 'actual-probe-evidence-link.json',
              {'report':report.name, 'sha256':sha256(report.read_bytes()).hexdigest(),
               'benchmark_manifest_sha256':sha256((Path(args.out_dir) / ('probe-manifest.json' if args.probes_only else 'benchmark-manifest.json')).read_bytes()).hexdigest()})
    print(json.dumps({'artifacts':len(result['artifacts']), 'out_dir':args.out_dir}))
