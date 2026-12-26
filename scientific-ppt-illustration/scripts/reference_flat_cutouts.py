# SPDX-License-Identifier: MIT
"""Visible enclosed exclusions in a single flat-paint component; no hidden-surface inference."""

METHOD='visible-flat-enclosed-rings-v2'
BOUNDARY=('Enclosed contours are exclusions in the visible ink, not proof of physical holes, '
          'a rear continuation, depth order or material identity.')


def contains_points(pts,shape,np):
    y,x=np.ogrid[:shape[0],:shape[1]];y=y+.5;x=x+.5;inside=np.zeros(shape,dtype=bool)
    for (ax,ay),(bx,by) in zip(pts,np.roll(pts,-1,axis=0)):
        if abs(by-ay)>1e-9:inside^=((ay>y)!=(by>y))&(x<(bx-ax)*(y-ay)/(by-ay)+ax)
    return inside


def fit_visible(mask,offset,minimum_area,fit_ring,np,ndi,measure):
    """Require a traced envelope AND every interior boundary; never drop an unidentified void."""
    # A diagonal-only gap is not evidence of a closed contour.
    full=ndi.binary_fill_holes(mask)
    if not np.array_equal(full,ndi.binary_fill_holes(mask,structure=np.ones((3,3),dtype=bool))):
        return None,'ambiguous_diagonal_opening'
    labels,count=ndi.label(full & ~mask)
    if not 1<=count<=8:return None,'enclosed_contour_count_outside_budget'
    # Diagonal pixel-center sampling may omit the geometric apex from the occupied-pixel bbox.
    # Give the support-line intersection two real exterior rows for its unchanged pixel/IoU checks.
    def bounded_fit(m):
        fit,why=fit_ring(np.pad(m,2),np,measure)
        return ((fit[0]-2,fit[1]) if fit is not None else None),why
    shell,reason=bounded_fit(full)
    if shell is None:return None,'unsupported_outer_'+reason
    rings=[]
    for i,sl in enumerate(ndi.find_objects(labels),1):
        m=labels[sl]==i
        if m.sum()<minimum_area or min(m.shape)<14 or ndi.distance_transform_edt(np.pad(m,1)).max()<4.5:
            return None,'small_or_unresolved_enclosed_contour'
        # Reject a competing smooth ellipse that explains the displayed component at pixel resolution.
        # Area moments are only a negative model here, never used to emit an inferred 3-D/circular hole.
        mx,my=m.sum(axis=0),m.sum(axis=1);count_px=int(mx.sum())
        xs=np.arange(m.shape[1])+.5;ys=np.arange(m.shape[0])+.5
        dx=xs-xs@mx/count_px;dy=ys-ys@my/count_px
        cross=np.einsum('i,ij,j->',dy,m,dx,optimize=True)/count_px
        cov=np.array([[(dx*dx)@mx/count_px+1/12,cross],[cross,(dy*dy)@my/count_px+1/12]])
        inverse=np.linalg.inv(cov);dx=dx[None,:];dy=dy[:,None]
        smooth=inverse[0,0]*dx*dx+2*inverse[0,1]*dx*dy+inverse[1,1]*dy*dy<=4
        if np.count_nonzero(m&smooth)/np.count_nonzero(m|smooth)>=.985:return None,'inner_boundary_compatible_with_smooth_ellipse'
        fitted,reason=bounded_fit(m)
        if fitted is None:return None,'unsupported_inner_'+reason
        points=fitted[0]
        # Require substantial straight sides, not an n-gon substituted for a small curved boundary.
        if len(points)>8 or min(np.linalg.norm(np.roll(points,-1,axis=0)-points,axis=1))<12:
            return None,'short_or_unresolved_enclosed_edge'
        # A high-IoU rectangle can still invent visibly sharp intersections at rounded corners.
        # Every inferred apex needs an observed contour midpoint within one pixel plus half a pixel diagonal.
        contour=measure.find_contours(np.pad(m,1),.5,fully_connected='low')
        if len(contour)!=1:return None,'unresolved_enclosed_perimeter'
        edge=contour[0][:-1,::-1]-.5
        if any(np.min(np.linalg.norm(edge-v,axis=1))>1+2**-.5 for v in points):
            return None,'enclosed_corner_lacks_observed_boundary'
        rings.append(points+[sl[1].start,sl[0].start])
    # Validate the *published* rounded page coordinates at native path precision, not the unrounded fits.
    try:
        from planar_geometry import PolygonRegion
        from path_regions import prepare_native
        at=lambda r:np.round(r+offset,3).tolist()
        region=PolygonRegion(at(shell[0]),[at(r) for r in rings],max_vertices=110)
        native=prepare_native(region,min_feature=4.5,max_path_commands=120)
    except ImportError:return None,'enclosed_topology_backend_unavailable'
    except ValueError:return None,'unresolved_enclosed_native_topology_or_clearance'
    if len(region.polygons)!=1 or native.path_count!=count+1:return None,'unresolved_enclosed_native_topology'
    exterior,voids=region.polygons[0];native_shell,native_holes=native.quantized_polygons[0]
    predicted=contains_points(np.asarray(native_shell)-offset,mask.shape,np)
    for h in native_holes:predicted&=~contains_points(np.asarray(h)-offset,mask.shape,np)
    iou=np.count_nonzero(mask&predicted)/np.count_nonzero(mask|predicted)
    if iou<.97 or np.any(ndi.distance_transform_edt(~mask)[predicted]>2.25) or np.any(ndi.distance_transform_edt(~predicted)[mask]>2.25):
        return None,'compound_interior_disagrees'
    return {'shell':np.asarray(exterior)-offset,'iou':round(float(iou),6),
            'excluded_polygons_px':[[list(p) for p in ring] for ring in voids],
            'native_clearance_px':round(native.minimum_clearance,4)},None
