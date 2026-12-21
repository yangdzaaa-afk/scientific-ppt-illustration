# 周期晶体、配位多面体与吸附构型的 VTK 渲染

`scripts/rendered_structures.py` 是三类三维结构的统一可选后端。它复用 PyVista/VTK 的球面、圆柱、glyph、深度缓冲和离屏 PNG 输出，不改变现有 Native PPT 后端。

## 周期晶体

`render_periodic_png(periodic, output, counts=(1, 1, 1), start=(0, 0, 0), style="vesta")` 使用 `PeriodicStructure` 中明确的晶格和分数坐标生成指定超胞。每个复制位点保留源位点身份、占位率和源指纹。可选晶胞边框、`show_axes`、`axis_labels`、`labels` 和 `bonds` 用于 VESTA 风格的显示标注。`bonds` 只接受显式位点端点和可选键级，不根据距离、元素或周期性自动推断。

## 配位多面体

`render_coordination_polyhedra_png(polyhedra, output, atoms=())` 要求每个多面体同时提供 `vertices` 和 `faces`。面片、颜色和透明度来自调用者。`atoms` 可用于显示中心金属或配体球体。没有显式面片时会拒绝输出，避免把任意点集误称为配位几何。

## 吸附构型

`render_adsorption_png(atoms, connections, output)` 要求每个原子声明 `key`、`xyz`、`radius` 和 `role`。角色可为 `support`、`site` 或 `adsorbate`。连接必须显式声明为 `bond`、`surface_bond`、`coordination`、`contact`、`weak_contact` 或 `interaction`。实体连接使用圆柱束，弱接触和相互作用使用不同的虚线模式与颜色。程序不会把距离自动解释成化学键或吸附位点。

## Scene IR

Scene IR 提供三个图片适配器。它们都接受 `x`、`y`、`width`、`height`、`render_width` 和 `render_height`，会在指定区域内保持图片宽高比。结构主体在 PPT 中是单个图片对象，文字、箭头、图例和面板仍可保持原生编辑。

三维几何的可编辑边界应在交付时明确。需要逐原子编辑时继续使用 Native 球棍或晶体场景，不能把 VTK 图片描述成逐对象可编辑。

## 混合结构与场

`render_scientific_3d_png(layers, output)` 可以在同一 VTK 场景中组合 `atoms`、`connections`、`isosurface`、`scalar_field` 和 `orbital` 层。场层使用 `cube_text` 或已解析的 `CubeData` 与显式 `levels`。第二场通过 `scalar_cube_text` 着色，差分通过 `difference_text` 指定。所有场名称和物理解释都必须由调用者提供，输出元数据会保留 `field_role`、源指纹和“未解释标量”边界。

## Native 与作品库

Native 周期结构继续使用 `scene_periodic_structure` 的原生晶胞、原子、标签、Miller 面和截面对象。Native 吸附图保留独立原生球、路径和类型元数据。VTK 结构主体在 PPT 中是一个图片对象，外围文字、箭头和图例仍然可编辑。代表性成品见 [`docs/gallery/3d-structures`](../../docs/gallery/3d-structures/README.md)。
