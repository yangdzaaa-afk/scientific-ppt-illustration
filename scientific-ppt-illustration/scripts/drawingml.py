# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Shared DrawingML 3D enums; used by generation and structural audit.

Sources: Microsoft Open XML SDK Drawing namespace, PresetCameraValues,
PresetMaterialTypeValues, LightRigValues and LightRigDirectionValues.
https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing
This is a focused value check, not a complete ECMA-376 schema validator.
"""
from math import isfinite
from numbers import Real


EMU_PER_LOGICAL_PX = 10160  # 90 px/in
EMU_PER_PT = 12700

CAMERA_PRESETS = frozenset("""
legacyObliqueTopLeft legacyObliqueTop legacyObliqueTopRight legacyObliqueLeft
legacyObliqueFront legacyObliqueRight legacyObliqueBottomLeft legacyObliqueBottom
legacyObliqueBottomRight legacyPerspectiveTopLeft legacyPerspectiveTop
legacyPerspectiveTopRight legacyPerspectiveLeft legacyPerspectiveFront
legacyPerspectiveRight legacyPerspectiveBottomLeft legacyPerspectiveBottom
legacyPerspectiveBottomRight orthographicFront isometricTopUp isometricTopDown
isometricBottomUp isometricBottomDown isometricLeftUp isometricLeftDown
isometricRightUp isometricRightDown isometricOffAxis1Left isometricOffAxis1Right
isometricOffAxis1Top isometricOffAxis2Left isometricOffAxis2Right isometricOffAxis2Top
isometricOffAxis3Left isometricOffAxis3Right isometricOffAxis3Bottom
isometricOffAxis4Left isometricOffAxis4Right isometricOffAxis4Bottom obliqueTopLeft
obliqueTop obliqueTopRight obliqueLeft obliqueRight obliqueBottomLeft obliqueBottom
obliqueBottomRight perspectiveFront perspectiveLeft perspectiveRight
perspectiveAbove perspectiveBelow perspectiveAboveLeftFacing
perspectiveAboveRightFacing perspectiveContrastingLeftFacing
perspectiveContrastingRightFacing perspectiveHeroicLeftFacing
perspectiveHeroicRightFacing perspectiveHeroicExtremeLeftFacing
perspectiveHeroicExtremeRightFacing perspectiveRelaxed perspectiveRelaxedModerately
""".split())
MATERIAL_PRESETS = frozenset("""
legacyMatte legacyPlastic legacyMetal legacyWireframe matte plastic metal
warmMatte translucentPowder powder dkEdge softEdge clear flat softmetal
""".split())
LIGHT_RIGS = frozenset("""
legacyFlat1 legacyFlat2 legacyFlat3 legacyFlat4 legacyNormal1 legacyNormal2
legacyNormal3 legacyNormal4 legacyHarsh1 legacyHarsh2 legacyHarsh3 legacyHarsh4
threePt balanced soft harsh flood contrasting morning sunrise sunset chilly
freezing flat twoPt glow brightRoom
""".split())
LIGHT_DIRECTIONS = frozenset("tl t tr l r bl b br".split())
BEVEL_PRESETS = frozenset("""
relaxedInset circle slope cross angle softRound convex coolSlant divot
riblet hardEdge artDeco
""".split())
SCHEME_COLORS = frozenset('bg1 tx1 bg2 tx2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink dk1 lt1 dk2 lt2 phClr'.split())


def finite_numbers(values, label):
    """Reject invalid numeric input before adding or changing shapes."""
    for value in values:
        if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
            raise ValueError(f'{label} 必须为有限数值')


def validate_rotation(rotation, label='rotation'):
    if rotation is not None:
        try:
            values=tuple(rotation)
        except TypeError as error:
            raise ValueError(f'{label} 必须为三个角度') from error
        if len(values) != 3:
            raise ValueError(f'{label} 必须为 (lat, lon, rev) 三个角度')
        finite_numbers(values, label)
        return values


def validate_bevel(bevel, preset='circle'):
    if not isinstance(preset,str) or preset not in BEVEL_PRESETS:
        raise ValueError(f'不支持的 bevel preset: {preset!r}')
    try:
        values=tuple(bevel)
    except TypeError as error:
        raise ValueError('bevel 必须包含宽度和高度两个数值') from error
    if len(values) != 2:
        raise ValueError('bevel 必须包含宽度和高度两个数值')
    finite_numbers(values, '倒角')
    if min(values) < 0:
        raise ValueError('倒角不得为负')
    return values


def validate_camera_fov(camera_fov_deg):
    """Explicit field of view in degrees, including the zero-value control."""
    if camera_fov_deg is not None:
        finite_numbers((camera_fov_deg,),'camera_fov_deg')
        if not 0<=camera_fov_deg<180 or round(camera_fov_deg*60000)>=10800000:
            raise ValueError('camera_fov_deg 必须在 [0, 180) 度内')
    return camera_fov_deg


def validate_native_color(value, label='3D color'):
    """RGB or a theme slot with optional luminance multiplier/offset percent.

    Theme colors stay theme-relative. This intentionally supports only the
    luminance transforms used by native PowerPoint DrawingML.
    """
    if isinstance(value,str):
        rgb=value.lstrip('#')
        if len(rgb)!=6 or any(c not in '0123456789abcdefABCDEF' for c in rgb):
            raise ValueError(label+' 必须为六位 RGB')
        return {'rgb':rgb.upper()}
    if not isinstance(value,dict) or set(value)-{'scheme','lum_mod','lum_off'}:
        raise ValueError(label+' 必须为 RGB 或含 scheme/lum_mod/lum_off 的主题颜色')
    if not isinstance(value.get('scheme'),str) or value['scheme'] not in SCHEME_COLORS:
        raise ValueError(label+' 的 scheme 颜色无效')
    for key in ('lum_mod','lum_off'):
        if key in value:
            finite_numbers((value[key],),label+'.'+key)
            if not 0<=value[key]<=100:
                raise ValueError(label+'.'+key+' 必须在 0–100 百分比内')
    return dict(value)


def validate_scene(camera, light, direction, rotation=None, light_rotation=None):
    for label, value, allowed in (
        ('camera', camera, CAMERA_PRESETS),
        ('light', light, LIGHT_RIGS), ('direction', direction, LIGHT_DIRECTIONS),
    ):
        if not isinstance(value,str) or value not in allowed:
            raise ValueError(f'不支持的 {label}: {value!r}')
    return (validate_rotation(rotation),
            validate_rotation(light_rotation, 'light_rotation'))


def validate_native3d(depth, bevel, material, camera, light, direction, rotation):
    """Backward-compatible validation used by the original native3d API."""
    validate_scene(camera,light,direction,rotation)
    if not isinstance(material,str) or material not in MATERIAL_PRESETS:
        raise ValueError(f'不支持的 material: {material!r}')
    validate_bevel(bevel)
    finite_numbers((depth,), '深度')
    if depth < 0:
        raise ValueError('深度不得为负')
