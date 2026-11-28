# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Native DrawingML shape formatting and group scene/2D transforms.

Lengths in native3d are drawing points (pt); group_transform uses the Canvas
logical-pixel system (90 px/in). Neither API constructs a global 3D assembly.
"""
from copy import deepcopy

from pptx.oxml.xmlchemy import OxmlElement

from drawingml import (MATERIAL_PRESETS, finite_numbers, validate_bevel,
                       validate_scene,validate_camera_fov,validate_native_color)

A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
EMU_PER_PT = 12700
EMU_PER_PX = 10160


def _el(tag, **attrs):
    node=OxmlElement('a:'+tag)
    for key,value in attrs.items():
        node.set(key,str(value))
    return node


def _properties(target):
    element=target._element
    if element.tag == '{'+P+'}grpSp':
        return element.find('{'+P+'}grpSpPr')
    properties=element.find('{'+P+'}spPr')
    if properties is None:
        raise ValueError('目标必须是带 spPr 的原生形状或组合')
    return properties


def _rotation(values):
    return _el('rot', **dict(zip(('lat','lon','rev'),
        (round(value%360*60000) for value in values))))


def _scene(camera, rotation, light, direction, light_rotation, camera_fov_deg=None):
    rotation,light_rotation=validate_scene(camera,light,direction,rotation,light_rotation)
    validate_camera_fov(camera_fov_deg)
    result=_el('scene3d')
    cam=_el('camera',prst=camera)
    if camera_fov_deg is not None:
        cam.set('fov',str(round(camera_fov_deg*60000)))
    if rotation is not None:
        cam.append(_rotation(rotation))
    rig=_el('lightRig',rig=light,dir=direction)
    if light_rotation is not None:
        rig.append(_rotation(light_rotation))
    result.extend((cam,rig))
    return result


def _color_container(tag,value):
    settings=validate_native_color(value,tag)
    container=_el(tag)
    if 'rgb' in settings:
        container.append(_el('srgbClr',val=settings['rgb']))
    else:
        color=_el('schemeClr',val=settings['scheme'])
        for key,child in (('lum_mod','lumMod'),('lum_off','lumOff')):
            if key in settings:
                color.append(_el(child,val=round(settings[key]*1000)))
        container.append(color)
    return container


def _replace(properties, tag, node):
    for old in properties.findall('{'+A+'}'+tag):
        properties.remove(old)
    # sp3d follows scene3d, both precede extLst.
    successors=('sp3d','extLst') if tag=='scene3d' else ('extLst',)
    index=next((i for i,item in enumerate(properties)
                if item.tag.rsplit('}',1)[-1] in successors),len(properties))
    properties.insert(index,node)


def native_scene(target, camera='orthographicFront', rotation=None,
                 light='threePt', direction='t', light_rotation=None,
                 *, clear_child_scenes=False,camera_fov_deg=None):
    """Set a shape/group scene without changing geometry or child transforms.

    A child-local scene may override the group scene. Opt in to removing all
    descendant scene3d nodes with clear_child_scenes=True; their sp3d stays.
    No sp3d is written into grpSpPr, where it is not a legal shape property.
    """
    if not isinstance(clear_child_scenes,bool):
        raise ValueError('clear_child_scenes 必须为 bool')
    properties=_properties(target)
    scene=_scene(camera,rotation,light,direction,light_rotation,camera_fov_deg)
    descendants=[]
    if clear_child_scenes:
        for node in target._element.iter('{'+A+'}scene3d'):
            if node.getparent() is not properties:
                descendants.append(node)
    _replace(properties,'scene3d',scene)
    for node in descendants:
        node.getparent().remove(node)
    return target


def native3d(shape, depth=10, bevel=(1,1), material='metal',
             camera='isometricOffAxis2Right', light='threePt', direction='t',
             rotation=None, extrusion_color=None, *, bevel_top=None,
             bevel_bottom=None, bevel_type='circle', bottom_bevel_type=None,
             light_rotation=None, z=0, scene=True,contour_width=None,
             contour_color=None,camera_fov_deg=None):
    """Set shape extrusion, independent bevels, material and optional scene.

    depth/z and both bevel tuples are pt; rotations are (lat,lon,rev) degrees.
    Legacy bevel supplies either unspecified bevel tuple. scene=False removes
    a local scene so a parent group can own camera/light; inspect in PowerPoint.
    A zero-depth shape may still have visible volume from its bevel. Material
    presets are appearance controls: clear does not set fill opacity.
    contour_width is pt, distinct from the 2D line width. 3D colors accept RGB
    or {'scheme': 'accent6', 'lum_mod': 40, 'lum_off': 60} percentages.
    camera_fov_deg changes perspective field of view; it is not magnification.
    """
    if shape._element.tag == '{'+P+'}grpSp':
        raise ValueError('组合使用 native_scene；sp3d 仅用于形状')
    if not isinstance(scene,bool):
        raise ValueError('scene 必须为 bool')
    properties=_properties(shape)
    bevel=(validate_bevel(bevel)
           if bevel_top is None or bevel_bottom is None else None)
    top=bevel if bevel_top is None else bevel_top
    bottom=bevel if bevel_bottom is None else bevel_bottom
    bottom_type=bevel_type if bottom_bevel_type is None else bottom_bevel_type
    top=validate_bevel(top,bevel_type)
    bottom=validate_bevel(bottom,bottom_type)
    finite_numbers((depth,z),'厚度和深度位置')
    if depth < 0:
        raise ValueError('厚度不得为负')
    if contour_width is not None:
        finite_numbers((contour_width,),'3D 轮廓宽度')
        if contour_width<0:
            raise ValueError('3D 轮廓宽度不得为负')
    if not isinstance(material,str) or material not in MATERIAL_PRESETS:
        raise ValueError(f'不支持的 material: {material!r}')
    # Build and validate every replacement before mutating existing properties.
    scene_node=_scene(camera,rotation,light,direction,light_rotation,camera_fov_deg)
    shape3d=_el('sp3d',extrusionH=round(depth*EMU_PER_PT),
                prstMaterial=material,z=round(z*EMU_PER_PT))
    if contour_width is not None:
        shape3d.set('contourW',str(round(contour_width*EMU_PER_PT)))
    for tag,values,preset in (('bevelT',top,bevel_type),
                              ('bevelB',bottom,bottom_type)):
        shape3d.append(_el(tag,w=round(values[0]*EMU_PER_PT),
                          h=round(values[1]*EMU_PER_PT),prst=preset))
    if extrusion_color is not None:
        shape3d.append(_color_container('extrusionClr',extrusion_color))
    if contour_color is not None:
        shape3d.append(_color_container('contourClr',contour_color))
    if scene:
        _replace(properties,'scene3d',scene_node)
    else:
        for old in properties.findall('{'+A+'}scene3d'):
            properties.remove(old)
    _replace(properties,'sp3d',shape3d)
    return shape


def group_transform(group, *, offset=None, extent=None, child_offset=None,
                    child_extent=None, rotation=None, flip_h=None, flip_v=None):
    """Change a group's 2D mapping while preserving all child XML.

    offset/ext are parent-space coordinates; child_offset/child_extent define
    its local coordinate rectangle. All lengths use Canvas logical px. Omitted
    values preserve the existing mapping; rotation/flip act about the group.
    """
    if group._element.tag != '{'+P+'}grpSp':
        raise ValueError('group_transform 需要组合')
    properties=_properties(group)
    existing=properties.find('{'+A+'}xfrm')
    transform=deepcopy(existing) if existing is not None else _el('xfrm')
    for label,pair,tag,keys,positive in (
        ('offset',offset,'off',('x','y'),False),
        ('extent',extent,'ext',('cx','cy'),True),
        ('child_offset',child_offset,'chOff',('x','y'),False),
        ('child_extent',child_extent,'chExt',('cx','cy'),True)):
        if pair is None:
            continue
        try:
            values=tuple(pair)
        except TypeError as error:
            raise ValueError(label+' 必须为两个数值') from error
        if len(values)!=2:
            raise ValueError(label+' 必须为两个数值')
        finite_numbers(values,label)
        if positive and min(values)<=0:
            raise ValueError(label+' 必须为正')
        node=transform.find('{'+A+'}'+tag)
        if node is None:
            node=_el(tag)
            transform.append(node)
        for key,value in zip(keys,values):
            node.set(key,str(round(value*EMU_PER_PX)))
    if rotation is not None:
        finite_numbers((rotation,),'组合旋转角')
        transform.set('rot',str(round(rotation%360*60000)))
    for key,value in (('flipH',flip_h),('flipV',flip_v)):
        if value is not None:
            if not isinstance(value,bool):
                raise ValueError(key+' 必须为 bool')
            transform.set(key,'1' if value else '0')
    # Maintain schema order even when adding a previously absent node.
    order={'off':0,'ext':1,'chOff':2,'chExt':3}
    transform[:]=sorted(transform,key=lambda node:order.get(node.tag.rsplit('}',1)[-1],4))
    if existing is not None:
        properties.remove(existing)
    properties.insert(0,transform)
    return group
