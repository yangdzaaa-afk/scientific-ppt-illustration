# Editable glass and liquid layer plans

`scripts/optical_layers.py` prepares a frozen static layer plan from an explicit outer/inner section, liquid height, optical illustration parameters, light direction and view frame. It supports two geometries with the same glass recipe: an open cylindrical vessel and a flat observation window with a true frame aperture. Layers become ordinary native PowerPoint paths, gradients and semantic groups. The caller composes scientific annotations and relation arrows using existing text/path tools.

This is a visual approximation for a declared fixed view. Fresnel/grazing reflection, absorption/depth color and meniscus are bounded external drawing rules; they are not measured material properties, physical ray tracing, refraction or a PowerPoint shader. Native gradient interpolation is uncalibrated. XML alpha and stop agreement do not establish rendered-pixel/color agreement.

## Input and reuse

```python
from optical_layers import Section, Glass, Liquid, View, Light, Insert
from optical_layers import prepare_optical, emit_optical, rectangle
from scene_optical import plan_node
from scene_compiler import SceneCompiler

section = Section('cylinder', outer=(0, 0, 160, 240),
                  inner=(8, 0, 152, 228), depth_ratio=.22)
electrode = Insert('working', rectangle((60, -30, 70, 190)),
                   fill='8A9DA5', stroke='536F7C', width=.8,
                   slot='interior', above_mouth=True)
plan = prepare_optical(section,
    glass=Glass(tint='A7D3DF', edge='507786'),
    liquid=Liquid(level=.60, color='55B7C1', opacity=.28,
                  optical_depth=.7, meniscus=.025),
    view=View(origin=(100, 160), scale=1),
    light=Light(direction=(-.6, -.8)), inserts=(electrode,))

# Either emit into an existing Canvas:
component = emit_optical(canvas, 'Cell', plan)
anchors = dict(component.anchors)

# Or compose standard Scene nodes, without registering a new core adapter:
node = plan_node(plan, 'Cell')
scene = {'schema_version': 1, 'page': {'width': 800, 'height': 700},
         'objects': [node]}
compiled = SceneCompiler().compile(scene)
```

The explicit boxes are `(left, top, right, bottom)` in local Canvas pixels. A cylinder requires concentric side walls, an aligned open top and a positive bottom gap. `depth_ratio` is the projected ellipse's vertical-radius/horizontal-radius ratio, .04–.35. It stays constant when liquid height changes. It is a fixed front view, not an arbitrary camera. A window uses `depth_ratio=0`, an inner aperture strictly inside all four outer sides and no geometric perspective/extrusion claim; its section represents the projected flat frame. Asymmetric apertures are accepted and their anchors use the cavity center.

Both section rectangles must have width 12–2000 and height 20–2500. Side/bottom thickness must be at least .5 local px; the window top frame also needs .5 px. Cylinder cap projection cannot exceed .65 of body height. These are finite drawing bounds, not equipment dimensions or wall-strength rules. Section coordinates and view origin are finite within ±100000; scale is .1–5. Final prepared coordinates stay within ±100000. Tiny filled-layer bounds below Canvas's .1 px viewport refuse instead of being silently enlarged. Stroked horizontal/vertical lines remain supported.

Every input is a frozen dataclass; nested geometry/commands use tuples. Unknown geometry kinds, mutable coordinate lists, booleans used as numbers, nonfinite or out-of-range values reject. `Glass` constrains rear/front alpha to 0–.25, edge alpha to 0–.85, highlight alpha to 0–.8 and index_proxy to 1–2.5. `Liquid` constrains level to 0–1, opacity to 0–.75, dimensionless optical_depth to 0–3 and meniscus sag to 0–.05 of cavity width. The light's nonzero projected direction is normalized; its input length is .01–2. There is no unsupported-CSS/property fallback or arbitrary transparent-mesh interpretation.

The existing `scientific_components.transparent_vessel` supplies a useful layer-order baseline and already keeps its liquid ellipse ratio independent of fill height. Its current recipe has a fixed five-pixel liquid inset, fixed rear/front alpha and one narrow highlight; it does not express caller-supplied inner/outer sections or a flat frame. The new planner reuses its shared cubic ellipse geometry and existing Canvas/native paths/gradients/grouping, without changing the helper or its callers. No old helper defect or PowerPoint appearance failure is claimed here; its limited parameterization motivated the extension.

## Layer protocol and opaque inserts

For a nonempty cylinder the optical roles are contact shadow, rear wall, rear rim, liquid bulk, liquid surface, front liquid tint, front wall, left/right/bottom thickness, mouth ring, front rim, light highlight, edge reflection, front meniscus and surface glint. An empty cylinder omits the liquid/surface roles. A window uses the same glass/liquid protocol, a compound frame ring instead of cylindrical rims, a flat liquid body and a bounded curved meniscus; it has no fictitious elliptical surface.

The stable order is:

1. Contact shadow and rear glass; optional `behind_liquid` inserts.
2. Liquid bulk and (for cylinders) surface; optional `interior` inserts.
3. Low-alpha front liquid tint, front glass, thickness, reflection and meniscus.
4. Optional `in_front` inserts.

This lets an electrode cross the mouth while remaining behind the front pane and tint. It is a caller-selected static occlusion protocol. It does not split an interpenetrating 3D object, infer optical depth from object centers, or solve exact transparent visibility. A tube/electrode behind the liquid body receives different attenuation from one in the interior slot by design. The choice belongs to the scientific diagram's author.

Inserts carry bounded names, opaque RGB fill/stroke, width 0–10 and a slot. Opaque filled inserts are one explicitly closed strictly convex polygon; open/curved paths may be used as opaque strokes. Self-crossing/star/degenerate fill inserts refuse. Behind/interior insert geometry plus half the stroke width must fit within the cavity's horizontal and lower limits. `above_mouth=True` permits its upper end up to one body height above the cavity. This is a conservative projected bounding check, not a volume-intersection solver or automatic crop. `in_front` is an explicit exterior slot and does not assert cavity containment.

Anchors include mouth, bottom, left/right port, liquid-left/right contact, surface-axis center and interior center, all in final page coordinates. Window meniscus contact points sit exactly on the waterline and inner wall; its visual sag extends inward below that axis. Cylinder side/surface/meniscus endpoints share the same centerline/radius parameters. Liquid axis height is `level * inner_height`; no volume fraction or calibrated meniscus/contact angle is inferred.

## Geometry and optical proxy details

The projected cylindrical body consists of its rectangular axial section plus a rear upper and front lower half ellipse. A liquid slab uses the inner radius, unchanged cap ratio, original inner bottom and the declared liquid-axis height. This keeps it inside the same inner silhouette, including at low positive levels. A vanishingly thin projected disk still has nonzero projected surface area; level exactly zero omits liquid roles. A window liquid is an inner rectangle below the axis. Its frame is one compound path with oppositely wound aperture; the cylinder mouth ring likewise has a real hole, while the transparent rear/front layers behind the hole remain separate shapes.

Ellipses use the existing four-cubic circle approximation. This is not an analytic ellipse or a screen-space error certificate. Tests compare independent analytic area/ellipse conditions at sampled decoded points with stated case tolerances, including grid/EMU rounding. Fixed simple sections avoid arbitrary polygon Boolean/topology promises. The planner does not claim a universal source-curve error bound or native-safe arbitrary topology conversion.

The normal-incidence scalar `F0=((index_proxy-1)/(index_proxy+1))²` and a fixed grazing proxy `F0+(1-F0)*.68⁵` modulate bounded edge alpha. These are explanatory visual proxies; they do not evaluate actual surface normals or refracted rays. Projected light controls the lit side consistently across geometry and changes the gradient direction/highlight intensity. Changing liquid height leaves that lighting direction unchanged.

Liquid opacity uses a depth-color proxy: `bottom_alpha = 1 - (1-opacity)*exp(-optical_depth*level)`. The bulk native linear gradient has top, intermediate and bottom stops; a separate low-alpha front-liquid layer tints interior inserts. Vertical liquid depth is a drawing proxy for the impression of absorption, not the true view-ray path length or a calibrated Beer–Lambert concentration law. A deeper stop also mixes the source hue toward a muted dark color. Front liquid tint is capped at .25, and glass highlights stay narrow and bounded. No displaced/refracted background paths are generated because this limited geometry does not justify such a mapping.

`opacity_stack` implements independent source-over opacity `1-Π(1-alpha)`. It is a numerical compositing reference, not an emulator of PowerPoint gradient interpolation. [Microsoft's GradientFill documentation](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.gradientfill?view=openxml-3.0.1) describes gradient stops, linear/path fill styles and rotation behavior. [Alpha documentation](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.alpha?view=openxml-3.0.1) describes an opacity transform on a color; neither description turns these editable fills into an optical shader. Native rendering and alpha interactions must be checked independently in PowerPoint.

## Costs, emission and editing

Preparation is pure and dependency-free apart from the repository's existing Office/path utilities; it never creates a Canvas, opens a file or loads an optional geometry backend. `Budget` defaults to 64 layers, 2000 path commands and 32 inserts; validated hard caps are 256, 20000 and 128. Every generated role and insert counts. The plan records exact layer count, shapes including its outer group, command count and gradient-stop count. Inputs/parameters and the derived plan have separate SHA-256 digests. The plan is immutable; emission verifies its integrity before creating shapes.

`emit_optical` draws contiguous new shapes and groups them once; on an exception it removes only shapes created by that call and preserves prior slide objects. Tests inject a failure after a path is created, compare prior object XML and verify no partial component survives. `scene_optical.plan_node` instead returns a normal Scene group of existing path nodes with role metadata and costs, requiring no changes to a shared registry/compiler. SceneCompiler adds its normal node/shape/command checks before output.

The native group and role paths can be moved or recolored independently. Editing one native path does not regenerate optical relationships, recompute a meniscus or retune lighting; parameter changes should regenerate the plan. The caller must keep role order when regrouping, moving internal inserts across front/back layers or composing two components. No arbitrary multi-body transparency depth sort is provided.

## Three complete scientific figures and evidence

```bash
"$GEOMETRY_PYTHON" -B examples/build_optical_benchmark.py --out-dir <new-directory>
"$GEOMETRY_PYTHON" -m unittest discover -s tests -p test_optical_layers.py -q
"$OFFICE_PYTHON" -m unittest discover -s tests -p test_optical_layers.py -q
```

The benchmark builds complete, labeled figures with arrows and conceptual scientific relationships:

| Figure | Variant A | Variant B |
| --- | --- | --- |
| Transparent reaction interface | Thinner cylindrical wall, lower liquid, feed tube and catalyst zone | Thicker wall, higher liquid; same glass/liquid/light recipe |
| Electrochemical observation window | Flat frame aperture, working/counter electrodes and flow paths on white | Thicker frame and higher liquid on a blue-gray background |
| Coupled compartments | Two independently prepared cylinders, probes and bridge; donor-to-receiver arrow | Reversed transfer state and different liquid/wall parameters |

All dimensions, colors, levels and material proxies are original conceptual choices, not measured apparatus specifications, calibrated capacities, electrochemical predictions or conservation-time data. The bridge is ordinary composed geometry and does not create an H-cell-specific generator. Backgrounds include white and multiple color panels so glass does not rely on white-page camouflage.

Outputs include a three-page `optical-science.pptx`, individual figure PPTX and Scene sidecars, three source-plan diagnostic PNGs and a manifest. The manifest records per-plan parameters/hashes, exact layer/command/shape/stop counts, selected native names, independently decoded grid/EMU displacement, winding/area, gradient colors/alphas/order, source hashes and generation time. Saved packages reopen and reproduce those native checks; native-only audit requires zero pictures, blips, picture fills and media.

The diagnostic PNGs use Pillow to inspect source composition and approximate alpha/gradients. They are explicitly labeled **not PowerPoint** and are not evidence of native displayed colors. The final three-page figure was rendered, visually inspected, saved and reopened in PowerPoint 16.115.2; a vessel root group and a solid wall-thickness role were moved in disposable copies, and the solid role was recolored before save/reopen. The [acceptance record](../assets/validation/round6-optical-layers-macos-20261203.json) includes hashes and native audits. A separate gradient compatibility probe found that PowerPoint's generic ForeColor edit changed the first liquid stop's RGB but removed its explicit alpha; this is a negative opacity-preservation result, while the solid wall edit passed. The check does not imply physical optics, native pixel equivalence, UI dragging or recalculation after editing.

Remaining work includes additional explicitly defined vessel profiles with proven liquid/inner-wall relations, generic opaque geometry clipping at internal slots, and quantitative PowerPoint gradient/color/alpha calibration across backgrounds. The current figures were visually inspected on white and colored panels, but that is not a numeric rendering calibration. Arbitrary transparent meshes, optical refraction/background displacement, Fresnel fields from true normals and physically correct multi-body transparency remain outside this slice.

## Recolour liquid in an existing editable vessel, without regenerating the diagram

Use the **latest saved PPTX** and identify the actual slide and vessel group. For example, `把第1页“WindowA”里的电解液改成 #2878B4，保留玻璃透明度和电极不变` now uses the local edit route. The quoted name or semantic ID must identify one authored optical cylinder/window, not a similar-looking object. This is a change in displayed colour only. It recolours the existing bulk, front, cylinder surface (where present), and meniscus while preserving separate highlight/depth colours, original stop positions and alpha, draw order, glass, electrode geometry and other vessels. An electrode can look slightly different through the newly coloured liquid; its underlying shape stays unchanged. The saved PPTX is never regenerated from the old recipe. Use a **new** destination.

A missing/ambiguous group, absent or mixed optical metadata, unknown/manual liquid colours or a fully opaque stop where the recipe expects translucency prevents the operation. Nothing silently infers lost alpha from the display. Explicit single-stop `gradient_stops[index,rgb]` edits of a reviewed native object also retain alpha; neither route is a guarantee about PowerPoint's generic UI ForeColor call after saving. The original recipe records remain authoring provenance, not a live two-way link or a change to scientific concentration, chemistry or physical properties. Ordinary glassware without these roles still requires a separately reviewed, target-specific local edit.

### 已有光学参数 → 原生 PPT → 只改液体

无需手抄每个玻璃、液体和探头的路径。将显式参数放入普通 Scene IR 的一个对象（以下为单对象示例），说“按这份场景方案原样生成可编辑的 PPT”；标准增强注册表中的类型是 **optical_vessel**。不持有这些几何或插入关系时，不会从图片猜内部结构、液量或光学性质。

~~~json
{"id":"CellA","type":"optical_vessel","geometry":{
  "section":{"kind":"window","outer":[0,0,200,170],"inner":[12,14,188,158],"depth_ratio":0},
  "view":{"origin":[70,60],"scale":1},
  "liquid":{"level":0.60,"color":"4B9FAD","opacity":0.30},
  "inserts":[{"name":"WE","slot":"interior","fill":"A46452","commands":[["M",65,30],["L",75,30],["L",75,135],["L",65,135],["Z"]]}]}}
~~~

位置单位为页面逻辑像素；level 是**内腔轴向高度分数**（0 空、1 满），不是体积分数。圆柱还要求显式投影深度比；平窗默认 0，不产生虚构椭圆顶面。view 与父组的正比例/平移只合成一次。glass、liquid、light 按前文原配方；原生渐变只是未校准的固定视图，不是透射率测量/折射模拟。三插槽必须明确写为 behind_liquid / interior / in_front；实体填充插入物是最多 64 个顶点的单一闭合严格凸多边形，曲线可作为可控描边，不自动裁剪或猜前后。一组默认最多 32 个插入物、64 个原生层和 2000 条输出命令，另受整个场景预算限制；可在 budget 中降低界限。不给普通二维图增加玻璃或高光。

打开保存好的 PPTX 可说：只把第1页“CellA”里的电解液改为 #A15E4A，保持玻璃透明度和电极顺序不变。保留全部原生层/图元身份，只改已验证液体色站与弯月面的颜色；空池、同名歧义、缺失证据或不符合配方的手工改色不会猜测。新生成的 Python emit_optical 路径也保存这一角色依据。**旧版直接发射、只剩外观和图层名、没有凭证的 PPTX** 仍需人工定位，或从原始参数重新生成；不会在旧件上事后伪造身份。

### 平涂观察窗与“改可见色”，不额外生成光学效果

前视平面窗的显示固色、液面和插入顺序有来源时，可以继续用同一个 `optical_vessel`，即使仪器外壳本身有微弱明暗。在节点加 `metadata:{"reference_look":"flat"}`。示例：`geometry.flat_window={"backing":"E8E6DC","frame":"5E6871"}` 配合已有 `section.kind:"window"` 和 `liquid:{"level":0.51,"color":"29879A","opacity":0.39}`。这里的基底和液体颜料是为该绘图选择的**显示**参数，不代表测出了材料或体积分数。此分支不画高光、投影、反射、渐变或虚构的圆顶；保留已审过的 `behind_liquid / interior / in_front` 插入顺序。只有确有独立依据时才在 flat_window 加整窗 `pane_rgb` + `pane_opacity` 或仅覆盖液区的 `front_liquid_opacity`；这些 alpha 为 0–0.75。若底色已包含不可分辨的玻璃色调，不要再叠一次或把它报告为恢复了原始玻璃材质。

曲线孔口可显式给 `flat_window.aperture`（一条已审的闭合 M/L/Q/C/Z 轮廓，范围须对应 inner），此时设置 `frame:null`：真实壳体/窗缘另用普通原生对象，以免矩形盖错圆孔。可选 `waterline` 是从 inner 左到右、接近所报液位的单条 M/L/Q/C 开放曲线；普通平液面可省略。复用现有几何模块将液体和孔内不透明填充部件截到真正可见的孔。孔内描边、无法核对的曲面或空间深度不自动猜；使用已审可见部件或真实模型。这里不是曲面玻璃折射或任意视点三维重建。

对需要原色稿及另存改色版，先用同一来源和审过的计划把原色稿保存到新目录，再以其中的 PPTX 为源保存第二稿。把**原生液体颜料**改为目标色，仍用上节命令。要求例如“只把第1页‘Window’里的无遮挡液体的可见色从 #9CC5BC 改为 #B8A6C6”时，用中文双引号：`只把第1页“Window”里的无遮挡液体的可见色从 #9CC5BC 改为 #B8A6C6。` 这会从已保存的受控平涂组读取底色、现有色和 alpha，用均匀 source-over 合成求显示近似所需的原生 RGB，只改液体受控色，不改玻璃、探头或前景。原色与已有合成冲突、保留 alpha 时目标越界、为空、层次重排、透明度丢失或已手调为不一致的液体颜色会拒绝写稿。不同宿主的插值/取整仍可能有差异；核查真实渲染的无遮挡液区、湿探头、干探头和前景卡扣，别把原生 HEX 等同最终显示。单张 PNG 不能唯一解算原始光学参数；没有前后独立依据时不作科学推断。
