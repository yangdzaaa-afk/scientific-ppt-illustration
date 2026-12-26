# SPDX-License-Identifier: MIT
"""Screen-space disk candidates. No chemical identities or hidden 3D structure."""
from hashlib import sha256
import json
from pathlib import Path
from graphlib import TopologicalSorter, CycleError

from reference_visible_polygons import _capture


def _hex(rgb):
    return bytes(int(max(0, min(255, round(v)))) for v in rgb).hex().upper()


def _paint(rgb, u, v, flat):
    import numpy as np

    base = np.median(rgb, axis=0)
    error = np.abs(rgb - base).mean()
    if flat or error < 3:
        return _hex(base), error
    # Infer a smooth lighting direction from visible pixels only. No extra
    # gloss, bevel or hidden surfaces; compare to a constant paint baseline.
    plane = np.column_stack((u, v, np.ones_like(u)))
    dx, dy, _ = np.linalg.lstsq(plane, rgb.mean(axis=1), rcond=None)[0]
    norm = np.hypot(dx, dy)
    if norm < 6:
        return _hex(base), error
    axis = (dx*u + dy*v) / norm
    positions = np.linspace(-1, 1, 9)
    paints = []
    for t in positions:
        samples = rgb[np.abs(axis-t) < .16]
        if len(samples) < 6:
            continue
        paints.append((t, np.median(samples, axis=0)))
    if len(paints) < 6:
        return _hex(base), error
    x, colors = zip(*paints)
    pred = np.column_stack([np.interp(axis, x, channel) for channel in zip(*colors)])
    residual = np.abs(pred-rgb).mean()
    if residual >= .8*error:
        return _hex(base), error
    stops = [[round((t+1)*50, 3), _hex(c), 100] for t,c in paints]
    stops[0][0], stops[-1][0] = 0, 100
    return {"angle": float(np.degrees(np.arctan2(dy,dx)) % 360), "stops": stops}, residual


def _measure(image, *, circles_only=False):
    import numpy as np
    from PIL import Image
    from skimage.feature import canny
    from skimage.transform import hough_circle, hough_circle_peaks

    small = image.copy()
    small.thumbnail((480,480), Image.Resampling.LANCZOS)
    w,h = small.size
    scale = image.width/w
    rgb = np.asarray(small, dtype=float)
    edges = np.logical_or.reduce([canny(c/255, sigma=1, low_threshold=.05, high_threshold=.13)
                                  for c in np.moveaxis(rgb,2,0)])
    if edges.mean() > .16:
        raise ValueError("Busy texture; review the image manually")
    radii = np.arange(10, min(84, min(w,h)//3), 1)
    votes = hough_circle(edges, radii)
    _, xs, ys, rs = hough_circle_peaks(votes, radii, total_num_peaks=96, threshold=.26)
    angles = np.linspace(0, 2*np.pi, 360, endpoint=False)
    dx,dy = np.cos(angles),np.sin(angles)
    ey,ex = np.nonzero(edges)
    disks = []
    for x,y,r in zip(xs,ys,rs):
        if any(np.hypot(x-a,y-b)<.6*max(c,r) for a,b,c in disks):
            continue
        # Improve subpixel placement using only edge samples near the voted rim.
        for tol in (2.5,1.6,1.2,1.1):
            near = np.abs(np.hypot(ex-x,ey-y)-r)<tol
            if near.sum()<32:
                break
            a,b = ex[near],ey[near]
            x,y,k = np.linalg.lstsq(np.column_stack((2*a,2*b,np.ones_like(a))),a*a+b*b,rcond=None)[0]
            r = np.sqrt(max(0,k+x*x+y*y))
        if r<9 or not (r+2<x<w-r-3 and r+2<y<h-r-3):
            continue
        # At a junction several large contours can vote for a phantom
        # circle. Require some independent edge pixels after removing the
        # fitted rims, without discarding real small features inside a disk.
        independent = np.abs(np.hypot(ex-x, ey-y)-r) < 1.2
        for a,b,c in disks:
            independent &= np.abs(np.hypot(ex-a, ey-b)-c) > 2
        if independent.sum() < 8:
            continue
        def rim(offset):
            return rgb[np.rint(y+dy*(r+offset)).astype(int),np.rint(x+dx*(r+offset)).astype(int)]
        support = np.max(abs(rim(-1.6)-rim(1.6)),axis=1)>32
        # Evaluate coverage on exposed arcs when a previously supported disk
        # obscures part of the perimeter. Require substantial absolute support.
        visible = np.ones_like(support)
        for a,b,c in disks:
            crossing = np.hypot(x+r*dx-a,y+r*dy-b)<c-2
            # Only discount a covered arc if the contour actually stops.
            if crossing.any() and support[crossing].mean()<.25:
                visible &= ~crossing
        if support.mean()>=.56 or (visible.mean()>=.35 and support[visible].mean()>=.90):
            disks.append((x,y,r))
        if len(disks)>48:
            raise ValueError("Too many disks for a reviewed layer plan")
    if not disks:
        raise ValueError("No supported disk contours")
    circles=[((x+.5)*scale,(y+.5)*scale,r*scale) for x,y,r in disks]
    if circles_only:return circles
    # Where two outlines intersect, the front outline continues through the
    # overlap. Never resolve a tie by radius, discovery order or pigment.
    def continuity(a,b):
        x,y,r = a
        i,j,s = b
        depth = r+s-np.hypot(x-i,y-j)
        offset = min(2.2, .4*depth)
        inside = np.hypot(x+r*dx-i,y+r*dy-j)<s-offset-.3
        if inside.sum()<8:
            return None
        def sample(d):
            return rgb[np.rint(y+dy[inside]*(r+d)).astype(int),np.rint(x+dx[inside]*(r+d)).astype(int)]
        return float((np.max(abs(sample(-offset)-sample(offset)),axis=1)>32).mean())
    order = TopologicalSorter()
    relationships = []
    contacts = []
    for i,a in enumerate(disks):
        order.add(i)
        for j,b in enumerate(disks[:i]):
            if np.hypot(a[0]-b[0],a[1]-b[1])>=a[2]+b[2]-1:
                continue
            if a[2]+b[2]-np.hypot(a[0]-b[0],a[1]-b[1])<=2:
                contacts.append([i,j])
                continue
            u,v = continuity(a,b),continuity(b,a)
            if u is None or v is None or max(u,v)<.70 or min(u,v)>.30:
                raise ValueError("Ambiguous overlap; provide reviewed layer order")
            front,back = (i,j) if u>v else (j,i)
            order.add(front,back)
            relationships.append([back,front])
    try:
        sequence = list(order.static_order())
    except CycleError as exc:
        raise ValueError("Conflicting overlap directions") from exc
    return circles, sequence, relationships, contacts


def propose(source, output, *, visible_only=False):
    import numpy as np
    from reference_style import source_style

    source,output = Path(source),Path(output)
    if output.suffix.lower() != ".json" or output.exists():
        raise ValueError("Use a new candidate JSON")
    image, codes, digest, source_alpha = _capture(source,include_source_alpha=True)
    if source_alpha is not None:source_alpha=np.asarray(source_alpha)
    w,h = image.size
    border = np.concatenate((codes[0],codes[-1],codes[:,0],codes[:,-1]))
    if not np.all(border==0xffffff):
        raise ValueError("Requires a white page border")
    if visible_only:
        from reference_visible_disks import visible_order
        disks=_measure(image,circles_only=True)
        sequence,relations,exclusive_paint,pair_checks=visible_order(image,disks)
        contacts=[]
    else:disks, sequence, relations, contacts = _measure(image)
    flat = source_style(source)["plain_native_guard"]
    rgb = np.asarray(image)
    yy,xx = np.ogrid[:h,:w]
    occupied = np.zeros((h,w),bool)
    rows, objects = [], []
    paint_occluders=np.zeros((h,w),bool)
    for i in reversed(sequence):
        x,y,r = disks[i]
        u,v = (xx+.5-x)/r,(yy+.5-y)/r
        d = u*u+v*v
        core = (d<.85) & ~occupied
        if core.sum()<max(100,1.1*r*r) or np.mean(codes[core]==0xffffff)>.02:
            raise ValueError("Hollow or insufficient visible surface")
        py,px = np.nonzero(core)
        fill,error = _paint(rgb[core],u[0,px],v[py,0],flat)
        measured=None
        if (not visible_only and not flat) or source_alpha is not None:
            available=(d<max(0,1-2.2/r)**2)&~paint_occluders
        if source_alpha is not None and np.any(source_alpha[available]!=255):
            raise ValueError("Nonopaque source pixels inside a visible disk: review transparency explicitly instead of fitting opaque paint on white")
        if visible_only:
            fill=exclusive_paint[i]
            error=float(np.abs(rgb[core].astype(float)-list(bytes.fromhex(fill))).mean())
        elif not flat:
            from reference_radial_tone import fit,predict
            ry,rx=np.nonzero(available);xy=np.column_stack((rx+.5,ry+.5));box=(x-r,y-r,x+r,y+r)
            radial=fit(xy,rgb[available],box,(fill,))
            if radial is not None:
                candidate,measured=radial
                # Keep the existing absolute acceptance check on the very same visible core.
                ce=float(np.abs(predict(candidate,np.column_stack((px+.5,py+.5)),box)-rgb[core]).mean())
                if ce+1<error:fill,error=candidate,ce
                else:measured=None
        paint_occluders|=d<=(1+2.2/r)**2
        if error>18:
            raise ValueError("Surface texture exceeds native paint fit")
        occupied |= d<=1
        name = f"Disk{i+1}"
        rows.append(dict(id=name,visible_fit_mae=round(float(error),3),samples=len(px),**({'radial_tone':measured} if measured else {})))
        objects.append(dict(id=name,type="ellipse",geometry=dict(x=x-r,y=y-r,width=2*r,height=2*r),
                            style=dict(fill=fill,stroke=None)))
    ink = np.min(rgb,axis=2)<240
    iou = float(np.sum(ink & occupied)/np.sum(ink | occupied))
    from scipy.ndimage import binary_dilation
    if (ink & ~binary_dilation(occupied, iterations=max(3,round(max(w,h)/120)))).sum()>8:
        raise ValueError("Other visible ink requires a mixed scene plan")
    if iou<.94:
        raise ValueError("Coverage insufficient for a disk-only scene")
    metadata = dict(review_required=True, silhouette_iou=iou, measurements=rows,
                    unresolved_contact_pairs=[[f"Disk{a+1}",f"Disk{b+1}"] for a,b in contacts],
                    behind_front=[[f"Disk{a+1}",f"Disk{b+1}"] for a,b in relations],
                    scope="Inferred 2D circles and overlap only. Hidden arcs are hypotheses. No physical identity.")
    objects=objects[::-1]
    if visible_only:
        from reference_visible_disks import clip_visible
        objects,scope=clip_visible(image,source_alpha,objects)
        metadata.update(visible_only={**scope,'overlap_pigment_checks':pair_checks},scope=scope['boundary'])
    plan = dict(source=str(source.resolve()),sha256=digest,delivery_mode="Native",visual_review=False,
                style_policy=dict(mode="preserve",source_look="flat" if flat else "unreviewed"),
                scene_ir=dict(schema_version=1,page=dict(width=w,height=h),objects=objects,metadata=metadata))
    if sha256(source.read_bytes()).hexdigest() != digest:
        raise ValueError("Source changed during disk fitting")
    with output.open("x",encoding="utf-8") as stream:
        json.dump(plan,stream,ensure_ascii=False,indent=2)
    return dict(status="review_required",disks=len(disks),overlaps=len(relations),
                silhouette_iou=iou,plan=str(output),pptx_written=False,
                **({'visible_only_clipped_disks':len(metadata['visible_only']['clipped'])} if visible_only else {}),
                **({'measured_radial_disks':sum('radial_tone' in row for row in rows)} if any('radial_tone' in row for row in rows) else {}))
