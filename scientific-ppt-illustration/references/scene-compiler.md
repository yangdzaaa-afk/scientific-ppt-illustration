# 可执行场景协议 v1

需要从结构化场景组合已有绘图能力时，使用 `scripts/scene_compiler.py`。同一编译器将 JSON 转成新的原生 PPTX，支持矩形、椭圆、M/L/C/Q/Z 路径、文字、嵌套组，以及矩形/椭圆的有限原生三维格式。`region` 适配器接入多边形布尔、孔洞、偏移和描边转轮廓，详见 [scene-regions.md](scene-regions.md)；`mesh_scene` 适配器接入有界的显式顶点、面、层与相机，详见 [scene-mesh.md](scene-mesh.md)。它是现有 Canvas 的适配层，不替换几何、材质和文件引擎。

曲线填充/描边面积与布尔预检使用独立的 [path-regions.md](path-regions.md) 管线；它接到 `PolygonRegion` / `Canvas.path()`，尚未把曲线输入或 SVG clipPath 自动注册为 `region`。 Scene IR 的 `region` 另有 `op: "curve"`（`commands` + `tolerance`）：用 `path_geometry.flatten_path` 把闭合 M/L/C/Q/Z 曲线展平为多边形边界；`path` 节点的 `ribbon`（`width`/`tip_width`/`samples`）与 `smooth`（`tolerance`/`count`）经 `path_algorithms.variable_width_outline`/`simplify_polyline`/`resample_polyline` 生成闭合变宽轮廓。显式网格层可选择 [mesh-processing.md](mesh-processing.md) 的清理、受控减面与共面合并，保留来源和处理报告；省略 `processing` 时使用原输入。

有已核实的定向连接或无向关联时，见[关系回读](scientific-design.md#关系回读)。`scene_review` 只对照已声明的关系与实际保存的连接；装饰箭头和自由线需另看成图。

## 统一入口中的 Scene IR 与晶体结构

`scientific_ppt.py` 的统一入口提供两条直接编译 Scene IR 的声明路由（纯 Python，不启动 Office 宿主）：

- `scene_compile`（主脚本 `scripts/scene_compiler.py`，C077+C109）：source 为含 `schema_version:1`、`page`、`objects` 的 Scene IR JSON，destination 为新的 `.pptx` 或新目录。派发经 `scripts/scene_registry.py` 的 `extended_registry()`，在默认注册表（内置 `rect`/`ellipse`/`path`/`text`/`group` 与默认已含的 `mesh_scene`/`svg_path`/`region`/`rendered_*`/`ball_stick`）之外再注册可选科学适配器，可用 `type` 以本机 `--list-kinds` 为准：`periodic_structure`、`material`、`sphere_material`、[`projected_surface`](projected-surface.md)、`curved_sweep`、`hollow_revolution`、`hollow_surface`、`spatial_sweep`、`planar_shadows`、`shadow_feather`、`cylinder_bonds`、`label_scene`、`curve_arrow_scene`、`variable_arrow_scene`、`visual_region`、`process_graph`；标签/箭头及流程图的通用 sans 别名依序尝试 Arial、Liberation Sans、DejaVu Sans，另在可用时注册 `han`（优先 Noto Sans CJK SC）；需中英混排的测量标签显式给 `font:{"family":"sans","fallbacks":["han"]}`。统一入口回执 registry_fonts 写明实际字族、样式、TTC face index 及是否替代；声明的特定字族不按通用别名处理，未注册的字族不冒充。需要精确字体时在 Scene 的 `metadata.registry_sans_family` / `metadata.registry_han_family` 分别写入完整字族名，解析不到就拒绝，不用替代。这两个字段约束科学适配器对应的别名，不改写另行指定的普通文本样式。`default_registry()` 仍保持最小集合，不加载可选渲染器。
- `crystal_structure`（主脚本 `scripts/crystal_scene.py`，C070）：source 为 `.cif` / `.poscar` / `.vasp` / `POSCAR`；声明的对称操作经 `periodic_symmetry.expand_cif` 显式展开后组装 `periodic_structure` 对象（VESTA 元素配色、晶胞棱与原子点阵、晶轴标号、Miller 截面）。超胞整数计数支持 `2×2×2`、`12×1×1`（沿用晶体预算），带符号的三指数也可写成 `(12 0 -1)`。仅对经晶格度量确认的常规六方轴接受四指数 `(h k i l)`，校验 h+k+i=0，转换为三指数 (h k l) 投影，标签保留原四指数。默认视角按所有原生图元（含标签和位点标记）适配页面；不会改变结构坐标或缺省猜测化学键。
- `scene_workflow` 可读取普通 Scene IR JSON + 有限自然语言编辑，例如“把 dot 的填充改成浅蓝，把 card 右移 12 mm、上移 8 px，把 label 的文字改成‘保存基线’”。坐标采用 Scene 逻辑像素（10160 EMU/px）或明确的毫米；数字省略单位时为逻辑像素。命令或对象不能确定时拒绝执行。带标点的替换文字用中文、英文双引号或中文单引号包围；文字中的命令不执行。
- 如果已有实际手改的同源场景 PPTX，请将原始基线及实际手改副本依次作为 Scene IR 之后的第二、第三个 source。单独 PPTX 没有源 Scene IR 时本路由返回 `needs_input` 而不把二进制当 JSON 读取。也可直接提供带路径的工作流 JSON：
  ```json
  {"scene": "base.scene-ir.json",
   "baseline_pptx": "original.pptx",
   "edited_pptx": "user-edited.pptx",
   "ops": [{"op": "fill", "id": "dot", "rgb": "CC3344"}],
   "resolve": {"actor": "reviewer", "reason": "Use the requested source fill",
               "choices": [{"scene_id": "dot", "property": "fill_rgb", "choice": "take_source"}]},
   "accept": {"actor": "reviewer", "reason": "Accept this resolved candidate"}}
  ```
  没有手改文件时可省略 `baseline_pptx` 并从 Scene IR 编译基线；有手改文件时必须提供真实的原始 `baseline_pptx`（重新编译的包时间戳等内容可能不一致）。未提供手改文件时使用基线的**原样副本**，不模拟人工修改、不制造冲突。所有输入只读，目标必须是新的目录。独立 `resolve` 仅对真正存在且可定位的冲突产生 `resolved.pptx`；未要求解决冲突时，守卫拒绝会使上层失败，不会把报告路径当交付成功。普通编辑写 `updated.pptx` 和 journal；只有明确的独立“保存基线”/“接受基线”指令或 JSON `accept` 才生成 `accepted-1`。在结构化工作流上明确说“只预览”会禁止接受。“只预览，不要保存基线”仍可生成待审候选，不写接受基线。已有手改 PPTX 中不在明确冲突选择范围内的覆盖项，须先读 acceptance.preview.json，再按其中受影响的对象 ID 明确设置 `accept.reviewed_override_ids` 并以该预览的 `workflow_edited_sha256` 绑定 `accept.reviewed_edited_sha256`；程序不会自动将它们写进基线。需要审阅的额外 save tokens 不能由程序自动选定，必要时使用低层 inspect/accept 命令逐项确认。此流程仅在文件层执行，不代替 PowerPoint 原生保存与重开验收。

### 超大结构记录与侧车

`periodic_structure` 的群组元数据携带完整 `PeriodicStructure.record()`，但单个 PowerPoint 对象元数据上限为 16 KiB。高对称 CIF 展开后对称操作别名（`source_details.site_aliases`）可达数十 KB（如 Fm-3m 的 NaCl 约 49 KB）。此时 `scene_periodic_structure.compact_record` 把 `source_details` 换成带 `protocol` 与 `source_details_sha256` 的摘要并重新封签（`from_record` 仍能回读，晶格、位点、源文本与源 SHA 不变），PPTX 与配套 JSON 在临时目录写全，目标路径按独占方式发布（PPTX 最后可见）；遇到既有侧车不覆盖。完整记录写入侧车：单文件输出为同名 `*.sidecar.json`，目录输出为 `scene.sidecar.json`（schema `spi-scene-sidecar-1`）。低对称结构（记录 ≤ 15000 字节）保持原样完整记录，不产生侧车。

场景级 `theme`（如 `{"accent1":"00585B","accent2":"E877A4","lt1":"FFFFFF"}`）调用 `pptx_primitives.Canvas.apply_theme` 写主题 `clrScheme`；填充/描边/渐变 stop 可直接引用主题槽名（`dk1`/`lt1`/`accent1`…`bg2`）生成 `schemeClr`，保持主题相对。渐变可写 `world`（形状局部的归一化 `center` 为 DrawingML 焦点，`radius` 与各向同性 `scale` 的乘积在 (0,1] 内，乘积缩放渐变停点径向分布。非等比伸缩和非整圈旋转明确拒绝；并非跨对象连续的全局场），与 `angle` 线性渐变并存。新增显式页面连续线性场 `{"stops":[[0,"002266",100],[45,"55AAC0",100],[100,"FFFFCC",100]],"page_linear":{"start":[20,0],"end":[220,0]}}`：`start` / `end` 为页面逻辑像素的水平或垂直坐标（允许反向；当前拒绝斜向、径向、非等比旋转），在每个简单原生二维矩形/椭圆的最终页面边界裁取同一场的停止色，保留对象自身的可编辑线性 DrawingML 渐变。场可由组或场景继承，组的平移/等比缩放和最终布局不移动页面场本身；超出区间颜色恒定。stop 必须为严格递增位置和明确 RGB/opacity，不接受主题槽、重复停止点或混合局部渐变参数；不支持的几何或三维材质明确拒绝。该方法不是斜视管体三维参数场，亦未保证所有 Office 宿主的色彩/alpha 内插方式一致。实际 LibreOffice 独立拼接图与整图对照作为渲染回归：三色水平不透明场的两块不等宽原生矩形，内部像素平均绝对差 0.23/255、最大 2/255，重复局部渐变负对照平均差 48.05/255；反向垂直半透明场的组平移/缩放剔除接缝抗锯齿行后平均差 0.82/255、最大 4/255。独立半透明对象边缘可能留亚像素接缝，不宣称 MS PowerPoint 实机像素等价。`sphere_material` 的 `appearance:{"kind":"native_metal"}` 调用 `projected_illustration.native_metal_sphere`（零挤出倒角球 + 独立 `contact_shadow` 接触阴影椭圆，`material.opacity` 写入球体填充透明度，阴影透明度单独设置；不映射的普通球材质参数明确拒绝）。

`SceneCompiler` 在适配器已写语义元数据时做**合并**写入（保留 `periodic_structure` 记录等字段，再追加 `scene_id`/`scene_type`/`source_sha256`），而不是覆盖。

`mesh_scene.geometry.opaque_visibility={"mode":"local_depth"}` 显式调用正交不透明凸面可见性，顺序为各层处理后再求局部深度并发射可见复合面、源边和生成边；省略此字段继续原 centroid 路径。数值选项使用相同参数上下文，模型深度不随页面缩放，线宽随页面缩放。完整来源/处理/深度证据与实际几何/样式分别由 [内置网格差分](scene-diff-mesh.md) 保存；标准 `.scene.json` 侧车格式保持原样，详细可见性证据由显式接口另存。该选项不增加透视/透明合成、一般 CSG、有限宽描边实体遮挡或自动 mesh 更新。

```bash
"$SKILL_PYTHON" -B scripts/scene_compiler.py \
  --scene examples/scenes/microfluidic-splitter.json --validate-only
"$SKILL_PYTHON" -B scripts/scene_compiler.py \
  --scene examples/scenes/microfluidic-splitter.json --output new-figure.pptx
```

`--output` 及同名 `.scene.json` 侧车文件必须不存在。侧车保留输入场景、已求值参数、规范化 JSON 的 SHA-256、对象 ID 与 PPT 形状 ID/名称映射。PPT 内只保存身份与少量对象元数据，不将侧车等同于自动双向同步。

```json
{
  "schema_version": 1,
  "page": {"width": 1200, "height": 675},
  "parameters": {"height": 80, "width": "height * 2"},
  "style": {"fill": "A8BBC6", "stroke": null},
  "objects": [{
    "id": "assembly", "type": "group",
    "transform": {"translate": [200, 150], "scale": 1.5},
    "children": [{
      "id": "body", "type": "rect",
      "geometry": {"x": 0, "y": 0, "width": "width", "height": "height"},
      "metadata": {"role": "conceptual support"}
    }]
  }]
}
```

尺寸与位置采用 Canvas 逻辑 px（90 px/in）；`native3d` 的长度参数采用 pt，与原接口一致。对象 `transform` 只接受局部 `translate:[x,y]` 和正的均匀 `scale`；嵌套变换累计作用于几何、线宽、字号、原生三维深度和倒角。组内对象以求值后的页面坐标构造，再形成真实 `p:grpSp`，PowerPoint 的组合坐标由现有原生分组接口维护。没有非均匀缩放、旋转、斜切或任意三维变换；初步锚点定位见下节。

所有对象必须有唯一非空 `id` 和已注册 `type`。矩形/椭圆几何为 `x/y/width/height`；文字另含 `text`；路径为 `commands` 数组，采用 Canvas 命令。只有 `group` 可以有非空 `children`，组不能携带 `geometry` 或 `native3d`。绘制顺序按数组顺序保留；框外文字是否可读仍需实际看图。

`style` 在场景、父组、子对象间继承，子属性可覆盖。支持 `fill`、`stroke`、`line_width`、`font_size`、`text_color`；RGB 可带一个 `#`，透明纯色为 `["AABBCC",50]`，50 为不透明度。填充渐变采用 `{"stops":[[0,"FFFFFF",100],[100,"336677",100]],"angle":90}`；圆形路径渐变可加 `path:"circle"`、`focus:[.3,.2]`。描边仅纯色或无色。文本采用 Arial 和显式字号，未实现真实字体边界度量。几何样式与科学含义分离，场景不会推断实验参数或图形符号约定。

`native3d` 仅用于 `rect/ellipse`，接受 `depth`、`bevel_top`、`bevel_bottom`、`material`、`camera`、`rotation`、`light`、`direction`、`light_rotation`，调用已有 `native3d()`。局部默认倒角为 `(1,1)` pt、深度 10 pt，也会随累计 scale 调整。它不是与数学 Mesh 相机自动对齐的全局三维场景。

`svg_path` 进一步支持 SVG path d 的全部命令、相对坐标和平滑曲线，并将椭圆弧近似为原生三次贝塞尔。可选六值 matrix 作用于几何，随后应用场景变换；具体语法、预算和样式边界见 [svg-paths.md](svg-paths.md)。这不是完整 SVG 文档导入。

受支持的 SVG 文档可先经 [svg_import](svg-documents.md) 转为本协议。基本几何对象还可显式设置 line_cap=flat/round/square、line_join=miter/round/bevel 和 miter_limit=1–1000；均可继承，miter_limit 可引用参数。未设置时保持原先输出，避免改变既有场景。线宽随场景均匀 scale 改变，miter比例不缩放；这些显式线条样式不适用于文字或未声明支持的扩展生成器。

SVG 导入器的 [描边裁剪适配](svg-stroke-clipping.md) 先在原局部坐标展开纯色描边面积，再应用完整仿射矩阵、clipPath 求交与原生量化预检，随后作为本协议的组和普通填充路径编译。原 svg_N 作为语义源组，存活的 svg_N_fill/svg_N_stroke 按 fill→stroke 顺序分别保留 alpha、来源和角色；原始 bbox 不含描边或裁剪结果。未裁描边保持 similarity 限制；被裁渐变、dash/markers/vector-effect/paint-order/context paint 和零长度点端帽仍拒绝。生成轮廓为静态编辑对象，没有 live clip 或线宽重算；中心线、圆盘、源弧、布尔和量化误差分别记录，不构成通用理想偏移界。[第四轮 `svg-clipped-strokes` 证据](../assets/validation/round4-svg-stroke-macos-20261203.json) 仅覆盖三类各两变体及四个代表性 paint 叶的实机编辑，不改变通用 Scene IR 变换或区域表达式边界。

SVG RGB/RGBA 和渐变模式见 [svg-gradients.md](svg-gradients.md)。原生渐变可保存坐标、stop 与 alpha 等结构，但其实际颜色插值与 SVG sRGB 不保证等价；必须遵循该模式的显式近似选项及拒绝边界，不能将成功编译解释为忠实 SVG gradient 渲染。

数值字段可以直接用数字或参数名/算术表达式字符串（可用 `=` 前缀）。只允许数字、参数名、括号、`+ - * /` 和正负号；禁止属性、调用、索引、乘方、动态导入与 `eval`。依赖按需计算，检测未知参数、循环、除零及非有限结果。最多 256 参数、32 层参数依赖、每表达式 256 字符/64 AST 节点/16 层。协议中未知字段会拒绝，不静默忽略。

API：`SceneCompiler(registry=None, max_nodes=2000, max_depth=16, max_shapes=5000, max_path_commands=20000)`；`prepare(scene)` 验证并求值整个场景，`compile(scene)` 返回 `CompiledScene`，其 `canvas` 为新建独立 Canvas、`objects` 为 ID 到原生对象的只读映射，`record()` 生成可保存的侧车记录。场景文件最多 2 MB，页面每边 90–5040 逻辑 px；坐标和正尺寸检查 DrawingML 范围及 EMU 精度。预算包括嵌套组；扩展生成器的实际输出也递归计数。

扩展通过显式 Python 注册，不允许 JSON 加载模块。`default_registry()` 提供默认适配器，`registry.register(kind, prepare, emit)` 添加新类型；重名、保留类型和非法名称拒绝。`prepare(geometry, context)` 返回 `PreparedGeometry(payload,bounds,path_commands=0,shape_count=1)`；旧双/三参数构造保持兼容。`bounds` 为页面坐标的 left/top/right/bottom，`path_commands` 是合计计入场景预算的非负整数命令数；`shape_count` 是正整数，包含适配器自身输出的组及全部后代。编译器在 prepare 合计声明成本，在 emit 后仍递归核对实际形状预算。

`PreparationContext(parameters,translation,scale,style=None,max_shapes=5000,max_path_commands=20000)` 保留原三个位置参数；`context.point(x,y)` 和 `context.numeric(value)` 用于参数求值/变换。编译器提供的 `context.style` 是已求值并含累计字号/线宽缩放的只读顶层映射，适配器应只读；两个预算字段是全局上限，适配器自己的预算只能进一步收紧，多个对象的成本仍由编译器合计。它们不表示当前剩余额度。

`emit(canvas,id,payload,style)` 必须返回一个新顶层原生对象；复杂对象先把自身所有新对象分组。不能改写、重组先前对象或添加额外幻灯片，也不能返回图片或 OLE。适配器是受信任的 Python 代码，调用者负责真实几何边界、科学语义、资源声明和自身计算预算；它不是隔离不可信代码的沙箱。

目前三个基础 JSON 案例为微流控分流、折叠光路和层状传感器，锚点集成案例为概念流动测量链；区域、SVG 路径、显式网格及可选处理案例进一步验证适配器组合。它们证明同一协议能够组合不同对象；它们不是独立盲测，亦不证明任意科研对象的自动创作能力。PowerPoint 实测仅覆盖证据中指定的显示、移动和保存重开。完整约束求解、科学数据适配、自动布局、完整 SVG 文档导入、增量局部编译和任意人工修改合并仍待实现。

## 固定页面的斜向实体颜色场

斜视金属片、平面上的多块不等宽自由形状、管侧示意渐变等，如果需要在同一投影中保持高光线的位置，使用原生闭合 `path` 或 `svg_path` 的 `style.fill.page_affine_rgb`。下例的两点是屏幕页面逻辑像素上的 0% 与 100% 色站，不是物体局部坐标、真实 3D 光源、BRDF 或化学场。每个路径单独保留可编辑 DrawingML 渐变，重叠关系仍由场景决定。

~~~json
{"stops":[[0,"182A42",100],[42,"FAFAFA",100],[100,"213446",100]],
 "page_affine_rgb":{"start":[32,90],"end":[48,122]}}
~~~

- 使用已经验证的 `native_color_field.compile_field` 将同一标量场裁取至每个最终路径的实际控制框，不把普通 `angle` 的完整色带重复铺到每个形状上。参数、父组的平移/等比缩放、最终位置和已支持的 SVG 路径矩阵生效后再计算；保持页面方向和色站不随形状移动。路径视觉随内外轮廓裁切，未知裁剪或旋转不引入额外推断。渐变量化和显示依赖宿主，不能保证所有渲染器像素等价。
- 2～32 个严格递增、明确六位 RGB 的 stop，所有不透明度必须为 100；端点以外颜色恒定。本模式不接受半透明场、主题槽、混合局部渐变、开放子路径、渐变描边、原生三维或外部渲染。每个显式闭合路径最多 1200 条命令，编码后最多 33 个 stop；数值与量化范围不足时拒绝。原 `page_linear` 仍用于轴向 rect/ellipse（可含透明度），限制不变。

### 固定页面的单色不透明度场（仅按参考启用）

若同一片可见色膜被多个闭合形状裁开，且参考图确有**同一颜料浓淡变化**，可显式使用 `style.fill.page_affine_alpha`。例如下述两点位于页面上；在小路径上只截取其覆盖的区间，不让每块形状的浓淡都从头开始。原生渐变停止点中的 opacity 是 **0＝完全透明、100＝完全不透明**，而非界面里的“透明度”百分数。

~~~json
{"stops":[[0,"145B8B",12],[42,"145B8B",85],[100,"145B8B",22]],
 "page_affine_alpha":{"start":[32,90],"end":[48,122]}}
~~~

各 stop 必须使用**相同的六位 RGB 颜料**；跨色与透明度同时变化、主题色、描边、开放路径、原生三维和混用其他渐变模式均拒绝，编码后最多 32 个 stop。截断边界的 opacity 按两站之间线性插值，范围外延用端点。PowerPoint 内仍是分别可选的原生路径与局部渐变；源场改动需重新编译，不会让手工移动后的两个独立形状实时联动。此为固定二维视图中的显示近似，不能从一幅参考图恢复真实材料透过率、后侧物体、折射或接触力学。普通线稿、均匀色块和透明处没有可见浓淡变化时应保持原样，不为展示能力添加高光。原 `page_affine_rgb` 依然只接受全不透明色站。

## 版本比较与受限属性更新

[scene-diff.md](scene-diff.md) 的 `diff_scenes` / `compare_pptx` / `analyze_regeneration` 分别比较场景、识别手改和分析重生成风险；内置 `mesh_scene` 通过 [scene-diff-mesh.md](scene-diff-mesh.md) 比较源模型/相机/处理/可见性证据与实际准备后路径、顺序及样式。完全隐藏的源变化可列为声明或依赖变化，而不误列为当前可见输出变化。差分报告不能从 PPTX 面片恢复模型或使网格变成可应用更新的目标。

将源修订应用到已有文件时，使用 [scene-update.md](scene-update.md) 的 `create_update_plan(base,revised,baseline,edited)`，核对逐属性三方决定，再用 `apply_update(plan,new_destination)` 写入**最新手改 PPTX 的新副本**。当前只支持根级二维 `rect/ellipse/text` 的显式位置、矩形/椭圆已有纯色的 RGB 值，以及现有单段单 run 一行文本；不改变尺寸、组/嵌套结构、路径、网格、三维或任意格式。未被源修订拥有的用户属性与包内容必须通过保留核对；同属性冲突、输入或运行时哈希变化、未知身份/上下文会阻止整批 apply。journal 记录结果，`revert_update` 仅在精确哈希匹配时向另一新路径恢复保留输入的原始字节。

原生扩展对象（如 `sphere_material`、空间扫掠、周期结构）可与这些受限更新对象共存；规划、差分、基线和版本验收使用同一扩展注册表与字体约束。生成器子组内部的无独立 Scene ID 图元归属其外层语义对象并整体核对 XML；已手工改变的内部图元不会被静默忽略。对复杂组件本身的源几何修改视为需要重建或人工复核，不自动降级为简单对象编辑；含外部渲染器的混合场景不进入此原生更新规划。

编译新场景仍创建独立 PPTX；受限 apply 不会触发局部重新编译、重生成整页或写回源参数。其他已有文件修改按 [local-editing.md](local-editing.md) 处理，保留用户原件与未涉及内容。

## 锚点定位与依赖传播

根对象可带 `layout`，例如 `{"target":"cell","self_anchor":"left","target_anchor":"right","offset":["gap",0]}`。这会把该根对象的左中点定位到 `cell` 的右中点再加偏移。`target` 可前向引用其他根或其任意后代；绑定源限根对象，可为形状、路径、文字或组。目标不能属于自身根；循环、悬空引用、未知属性、超过 64 条边的依赖链以及不可表示的平移会在绘制前拒绝。

九种锚点为 `center/left/right/top/bottom/top_left/top_right/bottom_left/bottom_right`，两个锚点默认 center，offset 默认 `[0,0]`。偏移采用全局逻辑 px，可引用参数，不再乘源对象的 scale。每个依赖按根图求解；父根移动时所有后代同量移动。输出仍按源数组层级顺序绘制，依赖求解顺序不会改变遮挡。参数变更后重新编译整个新场景会重新求值，当前没有增量局部编译。

锚点基于**声明的布局边界**：文字是文本框，路径是包括控制点的包围框，原生三维是基础二维形状框，均不表示实际字形、贝塞尔极值轮廓、描边、阴影或三维可见范围。它不是自动碰撞、相切、容器包含或工程装配求解器。新场景的 `.scene.json` 记录每个对象的最终 bounds/anchors、根 translations 和 dependencies，原始场景与规范化哈希保留。

适配器 payload 为不透明值。锚点求解后，编译器用平移后的 `PreparationContext` 再次执行 prepare；返回边界必须与第一次边界的平移一致。适配器 prepare 应纯粹、确定，并通过 context 变换自己的几何；忽略 context 的扩展会被明确拒绝，编译器不会猜测如何改写其私有 payload。

## 场景中的原生连接符

场景顶层 `connections` 为数组，元素例如 `{"id":"transfer","source":"feed","target":"cell","source_site":3,"target_site":1,"kind":"straight","color":"628698","width_pt":2,"tail":"triangle"}`。只有根级二维 rect/ellipse 可作为目标；组、嵌套子对象、路径、文字、原生三维和扩展生成器目标均不在此范围。连接符在全部对象之后输出，因此位于它们上方；目前不提供任意层级插入或避障。

ID 必须与对象和其他连接符均不同。site 是原生零基编号：rect 0顶/1左/2底/3右；ellipse 0顶/2左/4底/6右，奇数为斜向。详见 [native-connections.md](native-connections.md)。kind 为 straight/elbow，width_pt 为 `(0,100]` pt，tail 为 none/triangle/stealth/diamond/oval/arrow。默认 source_site=3、target_site=1；跨不同形状时不要把默认编号当作同一方向。端点预检采用与 Canvas 相同的独立坐标/宽高 EMU 舍入，避免有限逻辑距离在文件精度下重合。

关系、样式、端点和合计节点预算在 emission 前验证；`max_nodes/max_shapes` 均包括连接符，实际生成计数仍在输出阶段检查。真正的 `p:cxnSp` 关系在 PowerPoint 内可跟随目标移动；锚点标签和其他依赖在重新编译时更新，不在 PPT 内实时联动。源场景参数不会被 PowerPoint 自动回写，不能用此功能覆盖用户手工修改。

### Discover an existing Scene IR edit without executing it

Pass the actual Scene IR JSON to the unified entry. For example, `--brief --request "把 dot 的填充改成浅蓝，然后保存基线" --source base.scene-ir.json` reports the source SHA, resolved object ID/type, parsed finite operations and requested closing step. This does not create a file. To execute, add `--execute --output <new directory>`. An explicit preview produces a candidate only on execution and does not accept it as a new baseline.

For a retained bundle's `scene.json`, discovery may check its stored manifest, member hashes and current runtime stamp. It **does not** regenerate a reference deck, prove full native equivalence, or issue a new review decision. An externally edited deck supplied with its original baseline also remains subject to native comparison; a request to save is not blanket approval for manual overrides. Use the execution-generated review evidence and exact tokens when required. A standalone raw IR does not adopt another nearby PPTX as a source of hand edits. Structured scene-workflow specs retain their own execution path.

### 已有绘图方案：不必记住编译器名称

给统一入口传一份已经写好的原生场景 JSON（含 `schema_version: 1`、`page`、`objects`），可以直接说：“按这份场景方案原样生成可编辑的 PPT，保留前后遮挡关系。”用 `--source 方案.json --brief --execute --output 候选.pptx`。简报给出实际发射的对象类型和数量，不把已安装的生成器全表当作本图使用的能力。只有输入已声明的几何、材质、分组和连接会被编译；它不从 PNG 推测隐藏结构。内含 Rendered/Hybrid 节点的方案不能按“全原生”交付。
