# 周期晶体、配位多面体与吸附构型的 VTK 渲染

`scripts/rendered_structures.py` 是三类三维结构的统一可选后端。它复用 PyVista/VTK 的球面、圆柱、glyph、深度缓冲和离屏 PNG 输出，不改变现有 Native PPT 后端。

## 周期晶体

`render_periodic_png(periodic, output, counts=(1, 1, 1), start=(0, 0, 0), style="vesta")` 使用 `PeriodicStructure` 中明确的晶格和分数坐标生成指定超胞。每个复制位点保留源位点身份、占位率和源指纹。可选晶胞边框只表示显示范围。程序不补充对称操作、不推断化学键，也不把占位率转成新的物种。

## 配位多面体

`render_coordination_polyhedra_png(polyhedra, output, atoms=())` 要求每个多面体同时提供 `vertices` 和 `faces`。面片、颜色和透明度来自调用者。`atoms` 可用于显示中心金属或配体球体。没有显式面片时会拒绝输出，避免把任意点集误称为配位几何。

## 吸附构型

`render_adsorption_png(atoms, connections, output)` 要求每个原子声明 `key`、`xyz`、`radius` 和 `role`。角色可为 `support`、`site` 或 `adsorbate`。连接必须显式声明为 `bond` 或 `contact`。`contact` 使用虚线圆柱作为几何接触标记，程序不会把距离自动解释成化学键或吸附位点。

## Scene IR

Scene IR 提供三个图片适配器。它们都接受 `x`、`y`、`width`、`height`、`render_width` 和 `render_height`，会在指定区域内保持图片宽高比。结构主体在 PPT 中是单个图片对象，文字、箭头、图例和面板仍可保持原生编辑。

三维几何的可编辑边界应在交付时明确。需要逐原子编辑时继续使用 Native 球棍或晶体场景，不能把 VTK 图片描述成逐对象可编辑。
