# 从有标注的旧图重建可编辑科研示意

先按[先核实再表达](scientific-design.md#先核实再表达)辨认主体与关系。普通还原允许纠正确证的表达错误并另行说明；明确原样、仅改风格或局改范围外则保留并另报疑点。像素相似不保证原理成立。

例如只附 PNG 并说“用 PPT 帮我复刻这张扫描电镜的装置图，光路和标签都要能改”，要求的是按该参考图重建，而不是修改一份已有 PPT 或根据装置名套预设。复杂图先给出与原图绑定的规划入口；调用者须核对可见部件和遮挡，再将原图与审阅过的对象计划一起执行。只有 PNG 不能推回仪器内部尺寸。明确要求放入原图、局部改标签或按内置模板另画时，不把它改解释为整图复刻。

若把“请按这张参考图原样重建可编辑 PPT”和“做好后希望能只改某处”一起描述，入口可能按局部修改保守停下。只有本次确实要求整图重建时，才将两阶段分开：先用原图和当下的重建要求审阅可见对象计划，再用该计划生成新稿；之后以保存的新 PPTX、页码和实际对象名单独改局部。仅要求局部修改时，不要重建整图。

**明确绑好两个原生修改时可真正另存**：若已审阅的扁平原语计划、原话、对象和旧/新值均能精确绑定，请使用[受限版本执行入口](reviewed-reference-versions.md)；否则按下面的待处理交付逻辑，不把原稿算作整链。

若原话先要求把这张参考图复刻为可编辑 PPT，再明确要求“做第二版，只改某处”，单份重建计划也不能代表两份文件。受限的中英文直接句式会列出原稿与其修改稿，先不写文件；先按已审阅计划生成原稿，再对实际保存的 PPTX 按稳定对象标识改动、另存并复核。只要求最终版时不要交付中间稿；额外交付要求不清楚时先确认。符合扁平原语、命名对象和单个明确填色/文字修改条件时，也可使用已有的[单步已审阅绑定](reviewed-reference-versions.md)一次生成要求的两份或仅最终版，其余仍按待处理请求。

对明确的三步请求（按参考图重建可编辑 PPT，保留原稿并修改第二版，再从指定的先前版本继续修改），本入口只识别有限的中、英文表述。若要求“分别交付三份文件”，会列出三个未交付版本及其来源；若明确只要最终版，则只列出第三版，前两步只是必要的工作；若交付数量未明确或互相矛盾，则要求先确认，不把三个修改步骤当作三个应交付文件。不能确定用哪一版继续时保留待确认，不按关键词猜。该保护不自动改稿：用已审阅计划生成原稿，再从实际保存的父版本逐次另存、复核未改对象，并只交付用户要求的文件。其他句式和缺少步骤的请求不保证命中；Agent 应另行核对实际文件，不能以成功生成原稿冒充完成整链。

原图上可辨的平行条纹、斜向格栅或双色交叉网格，可[一次测量每根可见条带](reference-reproduction.md#visible-ruled-plane)，不按间距补线。原图中明确可见的平面开孔和槽口，可以在审阅后的 Scene IR 使用 `region` 的 `difference` 生成原生复合路径（见 [平面区域布尔运算](scene-regions.md)）。不是白色盖片，也不是推断隐藏空腔、自动三维剖切或 Office 可实时重算的布尔关系。保留原图画风。

适用于只剩 PNG 或 JPEG 的装置图、反应流程与标注层。先核对来源、可复用范围、尺寸和方向，再对照原图确定轮廓、箭头和文字。按作者确认的标注生成原生对象。模糊处留待核实，不按像素猜测曲线数据、化学键、比例尺或显微结构。定量图请用原始数据和现有 Origin 流程。

优先在 Skill 根目录直接运行专用入口。旧 figure_reconstruction.py 保留为底层构建器。统一入口先以 `--brief --request "用户原话" --source reference.png` 获取 `reference_inspection` 和按视觉部件选择的 `capability_handoffs`；复杂裸图执行会保留待审阅计划的状态，不会伪造低质量原生重建。传入 `--source reference.png --source annotations.json`（或单独 `annotations.json`）实际调用同一 `reference_reconstruction.build`，校验源图路径、SHA，并执行已定义的材质、关系、粒子场和构图逻辑。计划由 Agent 对照原图整理；只有科研语义或范围不明时才问用户。其他高级几何直接使用下文的扩展 Scene IR 重建方案（`scene_compiler.py --list-kinds`）。按参考图分别标记各面板的主体、标注、图例和路径，注明共同的对照物与各自独有的结构。能看清的内容由 Agent 整理标注。歧义处保留待核实记录。

**裸图执行受阻时**：`--brief --execute` 只返回原图身份、不能自动复原的原因、形状候选的审阅边界与下一步；不会新建 PPT。Agent 可将 `reviewed_plan_starters.common` 与一个 `variants` 合并，填入对照原图审过的内容后再执行，无需用户写 JSON。坐标记录是非穷举的视觉候选，不是对象/原子数量。需要精确候选坐标、单位/标签合约或方法参数时，用相同原话和来源运行 `--brief`（不带 `--execute`、`--output`），读取完整的 `reference_inspection`；不必重跑写稿步骤。

~~~powershell
python scripts/reference_reconstruction.py inspect old.png
python scripts/reference_reconstruction.py plan annotations.json plan.json
python scripts/reference_reconstruction.py build annotations.json rebuilt
python scripts/reference_reconstruction.py assess rebuilt/figure.pptx --reference old.png --preview rebuilt/review/page-1.png
~~~

第一条命令返回原图的 SHA-256 和像素尺寸。下面以 400 × 200 的示意图为例。使用实际指纹和原图坐标，输入路径相对于标注文件。

~~~json
{
  "source": "old.png",
  "sha256": "<inspect 输出的 sha256>",
  "width_mm": 90,
  "region_px": [0, 0, 400, 200],
  "objects": [
    {"id":"cell","kind":"rect","box_px":[12,15,376,170],"stroke":"315965","width_pt":0.8},
    {"id":"site","role":"catalyst","kind":"ellipse","box_px":[40,75,50,50],"fill":"CD762F"},
    {"id":"flow","kind":"path","path_px":[["M",100,100],["Q",150,60,230,100]],"arrow":true,"stroke":"287F85","width_pt":1.2},
    {"id":"product","kind":"label","box_px":[240,75,110,50],"text":"H_{2}O_{2}","size_pt":10,"bold":true}
  ]
}
~~~

- 普通 `objects` 中带描边的 `path` 可按可见折角选 `line_join`。尖角用 `miter`，圆角用 `round`，削平用 `bevel`，省略则沿用宿主默认。锐角仍须检查实际导出。Q/C 曲线控制点越过图框时，程序尝试等价分段并保留同一个原生对象。曲线越界或分段后仍无法确认边界会拒绝。对照原图检查线宽和箭头是否触边。
- 需要整组拖动时，在普通 `objects` 计划顶层可加 `"component_groups":[{"name":"Transport","members":["shaft","tip","label"]}]`。先核对这些 ID 确实属于同一组件。每组至少两个连续的同层对象，按原绘制顺序成组。成员不能重复或跨组，交错对象保留独立名称，不按颜色自动分组。可在 PowerPoint 选中组再点子项，或用 `edit_native` 的 `within` 和 `semantic_id` 定位。组外连线不会随动。需要旧版 `refresh` 重排时使用未分组计划，重排后重新核对组员。
- 从原图独立确认必保标签，例如顶层 `"required_labels":{"electrode0":"Anode"}`。写出前及 `assess` 均核对来源指纹、唯一对象 ID 和实际原生文字，写可见字符，不写上下标控制符。已有带指纹报告的复刻稿也可用 `assess figure.pptx reconstruction.json --required-labels labels.json` 增加核查，文件内容为上述 ID 到文字的映射。不能用候选稿自己生成必保清单。缺字或错绑即失败，即使全图相似度很高。另查真实渲染中的遮挡、位置和箭头方向，文字核验不执行 OCR。
- `region_px` 默认整图。`box_px` 和区域均按左、上、宽、高排列。所有坐标以完整原图左上角为原点，向右和向下为正，页面按 `width_mm` 等比缩放。此处普通 `objects` 方案的 `width_pt`、`size_pt` 使用最终页面上的磅值；不要把这一规则套到高级 `scene_ir` 的描边。
- 使用 `advanced_plan_template.scene_ir` 时，几何和 `style.line_width` 均为**场景逻辑像素**（1 逻辑 px = 10160 EMU）；文字的 `style.font_size` 为**磅**（1 pt = 12700 EMU）。这些是组变换之前的输入。统一入口返回的 `capability_handoffs[].unit_contract` 给出这两条路径的单位和原图到当前模板的比例。对未裁剪、均匀缩放且无额外组缩放的模板，根级 `line_width = 参考线宽像素 × template_scene_px_per_reference_px`。例如比例为 1 时，原图 3 px 的线直接写 `line_width:3`，最终物理宽度才是 2.4 pt。改用其他页面、裁剪范围或组缩放时先重新确定比例，不能把源图像素直接当成磅。字形可见墨迹高度也不等于字号；上下标须在实际导出的幻灯片上比较字面大小和相对位置。
- 普通 `kind: "label"` 可显式提供 `font_name`（如作者说明或已审阅的字体族）、`size_pt`、粗斜体、颜色、旋转与 `box_px`。省略字体保留原默认值。不要从 PNG 或已转曲的字形猜测真实字体；本机没有指定字体时宿主可替代，须看实际导出。普通 label 居中于单个原生文本框；需分别指定 run 的字体、粗细或字号时，可用高级 Scene IR 的 `geometry.runs`。常规下标 `_{...}` / 上标 `^{...}` 保持同一名义字号并用原生 baseline（−25000 / +30000），不是多个小字号文本块；这两个标准入口不表示作者任意自定义的偏移都可恢复。验收主字和脚标前应排除裁剪框里的线条或圆弧，再比较实际 PPT 导出的字形和相对位置。
- `objects` 从底层到顶层。每项的 `id` 唯一，可加 `role`。路径支持 M、L、Q、C、Z 命令，填充轮廓需闭合，箭头使用开放路径。标签支持原生上下标和可选的六位 RGB `color`。
- 输出新目录中的 `figure.pptx` 和 `reconstruction.json`。第一页只有可编辑对象。报告保留原图指纹、像素区域、标注、形状 ID 和 PowerPoint 坐标。后续可用[局部编辑](local-editing.md)的 `semantic_id` 定位，如 `{"slide":1,"semantic_id":"site","fill_rgb":"A35A24"}`。
- 标注文件顶层可加 `"embed_reference": true`，在第二页隐藏原图，裁切视图与第一页对齐。该选项会把完整原始图像写入 PPTX，包含裁切区域之外的信息。仅在允许随稿保留原图时使用，默认关闭。交付前在 PowerPoint 中核对文字溢出、形状层次和箭头含义。对象与原图的对应由作者标注决定。
## 风格保真，而非默认美化

简单原生实色对象、论文线稿和普通科研示意是合理交付。参考图是扁平轮廓时保持平面层次、线宽、填充和留白；已有适度材质时匹配相应程度。只有观察到明显光照/反光或用户明确要求增强时才选择球材质、高光、阴影和投影适配器。复杂压力测试只是能力上限；不应将其材质参数复制到不同风格的参考图。不得用定量色差替代科学含义和风格忠实度的审阅。

## 高级 Scene IR 直接接入参考图重建与再编辑

对于带多个材料、方向箭头及文字的审定参考，可在一个 **Native** `scene_ir` 计划顶层列出独立核过的 `required_labels`，例如 `{"inlet-label":"IN","sensor-label":"SENSOR"}`。键是实际 `type:"text"` 的场景 ID，可以位于组内；值是源图审过的精确原文，不要从待验输出自动抄回。生成时重读原生文本、按场景摘要和唯一 ID 核验；错字、漏项、重复身份或移成轮廓不能算通过。后续 `assess` 可用原报告复验。文字存在**不证明**可见、位置正确或箭头方向正确：还要看真实导出及局部改稿。图表内置标签及非文本适配器不在此合同内。


当图像含多种复杂空间部件、球体、管道、晶胞或复杂自由曲线时，可在同一源图重建计划里声明 `scene_ir`，而不是退回平面对象或仅另行调用独立编译器。先看图并选择实际适配器（`python scripts/scene_compiler.py --list-kinds`），由 Agent 编排场景协议，参见[场景协议](scene-compiler.md)。下例仅演示语法，球体在参考图里的位置、半径、光照和成分需要单独审阅。

~~~json
{
  "source": "old.png",
  "sha256": "<inspect 输出的 sha256>",
  "delivery_mode": "Native",
  "scene_ir": {
    "schema_version": 1,
    "page": {"width": 400, "height": 200},
    "objects": [
      {"id":"bead","type":"sphere_material",
       "geometry":{"frame":{"center":[110,80],"radius":28},
                   "material":{"material":"metal","base_rgb":"B88763"},
                   "appearance":{"kind":"native_metal","shadow":true}}},
      {"id":"site","type":"ellipse","geometry":{"x":220,"y":65,"width":50,"height":50},
       "style":{"fill":"DDE6EC"}}
    ]
  }
}
~~~

- 参考图中可见的光泽球或椭圆投影可用 `sphere_material` 的 `appearance.kind=projected_gloss`，按真实画面指定 `light_from`、`aspect_y` 和可选 `rim_light_from`。球身与反光分别可编辑；不要把此示意材质误当真实三维结构，亦不要强套所有球。与其他材质做实际导出对照再选。详见[球材质](sphere-material.md)。 对斜视基底、颗粒阵列和前侧/底边分层，使用 [projected_surface](projected-surface.md) 的有序行列与共用光向，并保留分组及材质键。画面上的投影坐标不等于真实晶胞。
- 这个入口验证原图哈希、区域、Scene 页面比例及对象 ID，使用实际扩展注册表；与旧 `objects` / `relations` / `composition` 请求互斥，不会将两套坐标或图元自动混合。Scene 使用自己的逻辑像素（90 px/in），比例与源图裁区一致但分辨率可不同。如显式给 `width_mm`，须匹配 Scene 页面宽度；宽度不会被静默改写。
- `delivery_mode: Native` 不允许实际渲染子图；需要已声明的局部渲染部件则显式 Hybrid，并核对其编辑边界。两种模式皆不把原图嵌入。汇报显示实际使用的生成器、对象数、原生形状和图片、源图与场景指纹。即使门禁通过也保持待视觉审阅，不自动认定科学或审美正确。
- 成功后目录中并列 `figure.pptx`、`reconstruction.json`、`scene.source.json`、`scene.record.json` 及必要的 `scene.sidecar.json`。保留这些文件，不能只保留最终 PPTX。改已有 PPTX 的明确图元使用 `edit_native.py` 的 `semantic_id` / `within_semantic_id`；自然语言的受支持源场景小范围修订可用 `scientific_ppt.py --brief --execute --request "把 site 的填充改成浅蓝" --source rebuilt/scene.source.json --output new`。如果已经实际手改了 PPTX，同时提供原始基线和手改副本（顺序见[场景协议](scene-compiler.md)），不要重新生成并覆盖用户原件。未支持的复杂源属性编辑必须单独明确，不声称全双向自动同步。旧对象计划使用 `refresh`，高级 Scene IR 使用自己的版本化编辑流程。
- 比较实际 PowerPoint 预览、原图和逐区差异再验收。屏幕上看似立体的几何是明确建模的示意图，不是从 2D 图像恢复出的真实晶体或材料物理属性。

## 先匹配原图风格，不自动增强

- 默认 `style_policy: {"mode":"preserve"}`。线稿、平面填色、柔和的单向明暗和高光材料是不同输入。配色、线宽与已有局部光照要与原图对照；不要仅由“催化剂”“金属”“球”选出抛光与阴影。需要手动确认时，优先用现有轮廓、路径、填色、文字解决，不让用户手写 JSON。
- 审阅者可以设置 `source_look: "line_art" | "flat" | "light_shading" | "shaded" | "mixed" | "unreviewed"`。混合 Scene IR 的对象可按 `metadata.reference_look` 标记局部处理。仅在确有原图依据时为对应区域建光泽或分层材质；高光如果原本就是离散色块，应以可编辑色块忠实复现，不改成连续 PBR 效果。没有足够证据时不要猜光学或化学身份。
- 零散平面/线稿可由基础椭圆、矩形、路径与文字组成；“都是基础形状”本身不是失败。对精确少色、仅边缘抗锯齿的简单图或明确标为平面的风格契约，最终检查可见页原生图形是否引入额外渐变、阴影、倒角等。未被保守检测覆盖的抗锯齿、大型或复杂混合面板以及 Hybrid 图片内部不能仅靠这一检查判断；仍需与实际渲染配对比较。
- 默认自动球体处理只采样已审阅的原图对象框：均匀面用实色，稳定的单圈轮廓测量线宽，可靠的局部一阶明暗用原生线性渐变，不擅自加投影/反射。不规则光泽、纹理或遮挡复杂时明确请求审阅源区域；可用显式 `sphere_material`、`projected_surface` 等匹配复杂参考图，而不是自动“增强”。普通 surface 会检查各已标明颗粒的局部内区，不从相邻色块的色差造高光；在颗粒内部确有不均匀着色或遮挡时，需要审阅相应材质/原生场景，不能静默压平成色点。schematic particle_fields 没有已确认局部材质时不默认加高光。
- 若用户明确要重设计，记录例如 `style_policy: {"mode":"enhance","requested_change":"添加柔和的金属高光"}`。统一自然语言执行会将这句与本次请求的完整肯定分句核对，不让旧计划覆盖“保持原样”。如果只给一张可精确恢复的平面图、同时明确要求新光泽，入口不能把原样画回去就报完成：先产生待审阅增强计划，保留其余区域。独立 JSON 构建以调用方明确给出的契约为准。说明增加了什么，以及哪些外观是示意，不称为忠实复原。
- 报告中 `style_policy`、`scene.materials`（基础重建）和 `native_style_gate` 区分原图匹配、独立请求的增强以及实际原生绘图效果。这些回执不是自动视觉通过。

## 重建有深度的表面

可将下面的对象放入示例的 objects 数组。四角为后排左、后排右、前排右、前排左的球心。每行颜色按左到右显式给出，按行从后往前绘制，直径在前后排之间插值。角点与球心使用同一坐标系。需要衬底时按同一投影轮廓留出球半径，再沿边放置支撑结构。这里的二维位置不代表晶体坐标。

~~~json
{"kind":"surface","id":"face","corners_px":[[65,70],[125,76],[102,114],[34,106]],
 "diameters_px":[30,34],"appearance":"polished_surface",
 "colors":[["397B96","397B96","397B96"],["397B96","397B96","397B96"],["397B96","397B96","397B96"]]}
~~~

- 这个**明确选择抛光**的示例每个球有独立径向渐变和阴影；不是所有 surface 的默认结果。按 face/行/列 从零开始定位。单球用 kind=sphere、正方形 box_px 和 fill。材质可设 atom、polished_surface 或 satin_surface。
- 路径可设 dash 为 dash、dot、dashDot 或 lgDash。用闭合轮廓和透明度渐变表现尾迹，例如填充 {"angle":0,"stops":[[0,"E38747",0],[100,"E38747",95]]}。检查箭头的起点、落点、方向和虚实是否各自符合原图。
- 标签支持 rotation 角度和 italic。只在 role=equation 时将 E_c 一类单字母下标转为原生格式。复杂表达用 E_{cat} 等明确标注。
- Native 是可见页原生对象。Hybrid 须显式设置 delivery_mode，并用 kind=image、asset、sha256 和 box_px 标记单独渲染的局部 PNG/JPEG，保持长宽比。不可声称图片内部可编辑。隐藏参考页只作来源留存。Rendered 整图放置另走 graphical_abstract.py。
- 专用入口默认要求独立对象。用 python scripts/audit_pptx.py figure.pptx --require-split --strict 检查可见页。单图覆盖至少 95%、无法判断覆盖的旋转图、图片填充与组内图片需复核。门禁不能识别所有拼接图片或判断对象是否有科学意义。

## 实际看图再交付

Windows 专用入口默认请求独立 PowerPoint 保存重开，输出 review 目录中的 PNG 和 PDF。已有文件用 python scripts/powerpoint_visual_review.py figure.pptx --output-dir review 。只生成草稿时可设 visual_review 为 false。宿主失败、未看图或尚未对照时保持草稿状态。人工或 Agent 在最终报告分别记录可编辑边界、导出结果、实际对照及未还原区域。脚本不自动签署视觉通过。

可设置 review_regions 为 {"surface":[15,30,150,130],"legend":[15,155,370,30]}，框使用原图像素。默认按 4 × 4 区域定位差异。逐区对照原图和实际预览，特别检查对照组是否丢失差异、坐标轴和波形是否完整、箭头与标签是否遮挡、图例是否拥挤。RGB 平均绝对差和亮度标准差可帮助定位改动区域、比较同一输入的预览，不能单独判定质量。外部 preview 应由同一版 PPTX 导出。`assess` 可附加 `--panel-dir 一个新目录 --panel-region 图例`（可重复选至多 8 个已记录区域），得到与指标使用同一像素的局部并排 PNG；左右分别是参考、提供的预览。程序验证源图和图稿的报告绑定，但不能证明外部预览来自该图稿，也不会按像素推断文字身份或自动移动对象。选择实际误差点作局部改稿后，用新图稿与其新报告、重新导出的 PNG 再次对照，不能沿用旧图稿的回执。

例如仅修订源 Scene 的 `PhaseLabel` 位置时，可先用 `scientific_ppt.py --brief --execute --request "把 PhaseLabel 向下移动 2 px" --source rebuilt/scene.source.json --output moved`。普通 `scene_workflow` 的 `updated.pptx` **不是**参考重建包；把它和旧的 `reconstruction.json` 配对会正确地拒绝。若原 PPTX 没有另行手改，复制原来经审核的参考计划到同一目录，保留源图、SHA、区域、样式约束，只将 `scene_ir` 换成本轮 `moved/input/revised.scene-ir.json` 中的对象。用同一句复刻请求、原 PNG 和这份新计划重建到新目录；新包带本版报告。实际导出并核对与 `updated.pptx` 的图面后，再按同一命名区域评估。若 PPTX 中另有人工修改，不能这样从源重编覆盖；保留其副本，按场景版本流程审阅冲突。该说明不把截图鉴定为真实宿主导出。

名称约定可帮助复查旧图。例如 A_plane 与 A_ball_0 用于判断直线多边形和球心的关系，A_label_0 与 B_label_0 等编号标签用于提醒检查重复布局。这些提示不会改写结构或判断化学结论。

## 场景编排与复核

专用入口 `reference_reconstruction.py inspect` 以有限分辨率检测分隔线、空白带、底部共享区和相连的前景块。返回的 `scene_candidates` 使用原图像素。先看原图，逐区核对主体、支撑、前景粒子、方向、条件和标签。密集区域可能粘连，色带和坐标轴可能造成误分。候选框只辅助分析，科学身份和投影仍需明确。整图有多个候选分区时默认用它们对照导出结果，单区或裁切视图回退到 4 × 4 网格。手工 `review_regions` 优先。

下例为宽 800、高 360 像素、宽度 160 mm 的独立测试片段。将两个字段合并进含源文件及指纹的请求。仅有自动标签或机理连线时才需要 Shapely 2。

~~~json
{
  "objects": [
    {"id":"a","kind":"sphere","box_px":[72,148,84,84],"role":"metal","fill":"C77945","appearance":"auto"},
    {"id":"b","kind":"sphere","box_px":[644,148,84,84],"role":"oxide","fill":"168080","appearance":"auto"},
    {"id":"e","kind":"label","anchor_id":"transfer","text":"e⁻","size_pt":13}
  ],
  "relations": [
    {"id":"transfer","type":"electron_transfer","source":"a","target":"b","condition":"schematic"}
  ]
}
~~~

- 默认/auto 以源图局部实际着色为凭，不根据 metal、oxide、atom、ion 自动抛光。只有用户明确增强且选择相应配方时，角色才可用于挑选示意材质；亮度跨度无法证明成分或恢复真实反射率。
- 关系支持 transport、authored_conversion、reagent_entry、product_branch、recycle、association、electron_transfer 和 proton_transfer。association 无箭头。使用独立实体作为端点。原图与对象方案一同传入时，先看简报中的 relation_review：它只比对方案里的关系和角色，不判断事实。遇到方向冲突先查原始依据，不默认翻转。若只要求复刻，照录并另报疑问。条件进入元数据，想在图上显示需另设标签。检查相反方向、电子与质子供受体角色（如 electron_donor 和 electron_acceptor）。明确给出的多个方向保留独立通道。有机化学电子对、单电子鱼钩及键级变化交给专用机理模块。
- 路径优先选择直线，然后尝试平滑二次曲线，再尝试避障折线。主体不可穿越，背景和装饰可指定 role 为 background 或 decoration。标签可绑定实体、表面或连线，提供 box_px 时保留位置。自动放置适用于水平单行标签，使用字体度量与八方向候选。空间不足时调整主体或明确路径与位置。在 PowerPoint 手工移动对象后不会自动重算连线。
- 从 plan 和 reconstruction.json 的 scene 查看选择、标签框与连线。先看缩略图判断主次，再按印刷尺寸核对信息密度和辨识度。composition 提供区域前景占比、相对重心与边缘变化，阈值仅用于提示。白底对比度提醒应结合实际局部背景复核。不得凭统计差异修改科学含义或宣称审美通过。

## 怎样读面板与圆弧候选

`scene_candidates.review_regions` 是用于对照预览的区域，不是已识别的文章分图。窄长实线只有在大多与两侧内容分离且连续时才建议作为分隔线；晶胞棱、坐标轴和相连杆件可产生同样的投影。空白带单独不足以断言两面板，只有两侧都有独立图框/坐标或矩形图块的几何证据才作为默认分区。近外缘的细公共轴可与正文分开判断。证据不足时，`partition_status=whole_body_for_review` 保留整图核对。候选含义并未丢失：`cut_hypotheses` 中 `used` 为本次用于核对的切线，`review_only` 给出位置与未采用原因。没有框线的多个稀疏原理图、共享注释、复杂小图或穿过页边的主图仍可能误判；由 Agent 看原图并用显式 `review_regions` 覆盖，不能直接把自动区域数写成样品组数。

保留 `round_candidates` 的原有含义：仅孤立的彩色连通区域，可能把同色球与连杆误合、漏掉灰球。新增 `circular_arc_hints.candidates` 只报告可见轮廓证据：在有界低分辨率图上沿局部对比度法向投票，再核对周向支持的方向和八分区。适用于部分连接、被遮挡或低饱和标记，但不是通用圆检测器。手工复核不同候选是否指向同一物体，不相加计数；不要从圆弧颜色、候选数或构图推断元素、真实位点数、坐标或配位。太小或过密纹理会返回明确的未评估状态。

全图候选漏掉明显大弧或混排页内的小标记时，Agent 可按原图给出粗框，不要求作者手标。运行 `python scripts/reference_reconstruction.py local-arcs source.png boxes.json NEW_DIR`，复用已有 Pillow/NumPy；仅按需输出标号核查图与 JSON，不写场景/PPT。boxes.json 形如 `{"source_sha256":"原图指纹","items":[{"id":"mark-a","box_px":[左,上,宽,高]}]}`（四项换原图整数像素）。逐框核对实际有边的方向、拟合偏差和所见颜色采样；缺失方向不等于遮挡已证实，低残差也可能只是文字或同心描边的其中一条边。仅人工核准后才将所需投影坐标用于已审 Scene IR；不补未见轮廓，不猜材质、离子或符号含义。

## 参考图中的圆形标志与粒子场

`inspect` 的 `scene_candidates` 返回共享区内至多 16 个 `swatch_candidates` 和主体中至多 64 个 `round_candidates`。根据连通区域、长宽比和占空比筛选孤立彩色标志。若中位颜色的 CIEDE2000 色差小于 10 且次优候选至少相差 3，给出从零开始的 `swatch_index`。相连球阵列、遮挡、渐变或文字都可能导致漏检和误判。逐一核对图例正文和原始标注，禁止自动赋予元素身份或据此统计真实数量。

在专用请求顶层可添加以下字段，单位为源图像素。这里沿用上文 800 × 360 示例。

~~~json
{
  "light_from": [-1, -1.4],
  "particle_fields": [
    {"id":"mist","schematic":true,"count":12,"seed":23,
     "box_px":[30,35,320,270],"diameters_px":[12,26],"gap_px":6,
     "fill":"36DAD7","density":"left","appearance":"water_drop"}
  ]
}
~~~

- `light_from` 是屏幕上指向光源的非零向量，右、下为正。高光朝光源，投影向反方向。可用 `water_drop` 半透明球或 `porous_carbon` 低光泽球表现外观。后者不构造真实孔隙。
- 粒子场使用 Shapely 2 和固定种子的排斥采样，保留已画主体、连线、标签和其他粒子的间距。可选 uniform、left、right、top、bottom 指定分布偏向。对象以 mist/0 等 ID 标记，保留 schematic 元数据。放不下时指出对应区域，不减少数量。对照图按各自的科学意图设置区域和参数。仅适用于示意，真实结构或测量点使用明确坐标。
- Windows PowerPoint 重建预览在首轮导出后读取实际标签框。仅对未显式指定颜色、背景足够均一、估算对比度低于 4.5 的水平标签尝试局部改色。复用同一独立会话，至多再导出一次。对比度提升、可见字形及框外像素一致性均确认后才采用修改。混合背景、旋转文字和手工颜色保留人工复核。查看 `quality_gate.label_feedback` 和实际导出图。单独运行 assess 不改文件。

## 传质与机理关系的局部改稿

`relations` 还可声明 adsorption、desorption、diffusion、photoexcitation、energy_transfer。明确输入每条边的方向、step、species 和 condition。报告里的 scene.mechanism 记录入边、出边、分支、汇合点及同一步的电子和质子转移。共同出现不能证明协同机理或反应先后。单电子鱼钩、具体成断键和双电子箭头走有机机理入口。

~~~json
{"id":"to-site","type":"adsorption","source":"feed","target":"site","step":"A",
 "species":"R","condition":"Adsorption","bend":-0.35,"stroke":"197C8A",
 "trail":{"mode":"flow","width_px":20,"opacity":55}}
~~~

连接两端用有面积的对象。bend 为二次曲线控制点相对端点间距的有符号法向偏移，范围 −1 到 1。省略时自动绕障。仅在 transport、diffusion、adsorption、desorption、recycle 上使用 trail。flow 沿箭头方向加深，diffusion 向下游展开并淡出。两个渐变轮廓和箭杆可分别编辑。没有速度、通量或浓度定量含义。已有测量或仿真轨迹应按数据绘制，矢量场流线用 visual_fields。

要跟随条件修改，在 objects 中添加 `{"id":"cap","kind":"label","anchor_id":"to-site","relation_field":"condition","size_pt":9}`。也可绑定 species 或 step。与手工 text 互斥。

~~~powershell
python scripts/reference_reconstruction.py refresh old/figure.pptx old/reconstruction.json changes.json new
~~~

~~~json
{"move_px":{"site":[12,-8]},"relations":{"to-site":{"condition":"Binding"}},"visual_review":true}
~~~

- 位置是相对当前对象的源图像素增量。可修改边的 source、target、condition、species、step 或 bend。局部更新沿用现有对象 ID、笔画和媒体，重算受影响的连线、尾迹与自动标签。只改关系文字时无需重新绘制轨迹。
- 支持本工具生成的独立对象首页。若在 PowerPoint 中做过手工修改，先核对副本及其语义 ID，再将当前文件 SHA256 写入 changes 的 expected_sha256。手工移动的标签固定，相关路径控制点冲突、身份丢失或新增分组需复核。每轮使用最新输出文件和同目录报告。局部更新默认不启动 Office。
- 设 `visual_review=true` 后，同一私有 PowerPoint 会话负责重开、导出和针对本轮变动的底图避障。只有受影响的自动连线、尾迹和标签能被重排，未改对象留在底图中。保留手动位置、明确指定的曲率和已有文字颜色。用 `preview_layout=false` 仅导出。核对 `quality_gate.label_feedback.scope` 与 `layout.status`，`unconfirmed` 表示未取得可用的底图。修复复核失败时保留本轮主动修改，撤销自动修复。原构图比较保留为历史记录，改稿后不采用旧预览作本轮验收依据。

## 候选构图和 PowerPoint 底图避障

对允许重新构图的示意图，在请求顶层写 `"composition":{"movable":["feed","site","product"]}`。只列可以平移的球、矩形、椭圆或独立图片。不要列受实际测量坐标、分子拓扑、对照视角或精确复刻约束的对象。其他主体和手工标签保持原位。各候选重新计算连线、自动标注和示意粒子，先比较碰撞、间距、重心、留白和偏移，默认只生成选中的一份 PPT。plan 的 scene.composition 记录指标、候选位置及无法放置的原因。可通过 select 明确选中候选名称，例如 original。几何代价用于排序，不能判定科学权重或出版质量。

需要在 Windows PowerPoint 中比较实际效果时，将下面的字段合并到同一份请求。先执行 `plan`，再执行 `build`。

~~~json
{
  "visual_review": true,
  "composition": {"movable": ["feed", "site", "product"], "preview_count": 3}
}
~~~

- `preview_count` 默认为 1。设置 2–5 时，先按几何代价去重并筛选至多指定数量的可行方案，不能同时指定 `select`。仅 `build` 会启动一个独立 PowerPoint 会话，逐份另存重开、导出并比较。同一批只交付获选的 PPTX、预览、PDF 和报告。导出失败或无可测前景的候选不参与排序。全部失败时不发布文件。
- `scene.composition.geometry_selected` 是几何首选，`selected` 是实机选择。`previews` 记录各候选预览指纹、比较区域数、遮挡、局部低对比度和排序代价。首先减少未消除的遮挡和标签冲突，再比较低对比度标签数量，最后综合几何代价、前景重心和有细节区域的差异。空白参考区域不计入细节损失。相同代价保留先出现的方案。仍须复核画面和科学含义。
- 多预览默认开启底图避障。明确设置 `preview_layout=false` 可关闭这一步，报告中的 `not_requested` 表示没有测量该项。固定方向、刻意叠放及低对比度纹理需要单独检查。

在 `visual_review` 开启时，带复杂 background 或 decoration 的场景默认检查自动标签和自动连线。也可用布尔参数 `preview_layout` 单独控制。为允许箭头经过一张局部图片内部的空白区，把它的 role 指定为 background。保留整个边框作为障碍时请用其他角色。

1. 在隔离的 PowerPoint 副本中导出原预览，然后临时隐藏自动标签、未指定 bend 的箭头及对应尾迹，提取底图的实际前景。
2. 检查标注和轨迹覆盖范围，局部重排受影响的对象。复用同一会话再导出一次，验证目标可见、遮挡消失且影响区域外像素相同。箭头按路径、线宽、末端切向三角形及抗锯齿边缘检查。曲线围住的其他内容仍受保护。
3. 核对 `quality_gate.label_feedback.layout` 的 before、after、changed 及 status。无法验证时保留原稿并提示检查。手工固定的标签、明确曲率及方向不应由自动修复改变。全幅纹理、渐变、低对比度或有意遮挡仍需人工判断。

### 平面定量组图：原始数据 → 可改数据的 PowerPoint 原生图表

有曲线或柱图的参考图仅用于观察版式，不能从像素反推定量数据。代理将用户提供的原始表（或已注明的公开/合成原始表）绑定到图框，走同一参考图构建入口：传参考图、复核计划、一个新的输出目录。例如 `scientific_ppt.py --brief --execute --request "按参考图重建可编辑PPT" --source reference.png --source reviewed-plan.json --output result`。助手准备计划，不用让用户抄 JSON。无原始数据则说明缺项。不要用渐变或投影替换平面图。

**数量级跨度大的实测 XY 图。** 在审阅计划的数值 XY 面板用 `"log_axes":{"x":[0.001,10000]}` 指定十进制对数 X 轴与实际单位下的上下限；Y 或双轴同理。工作表和图表缓存均保留原始数值，不预先取对数、不平移零值。所有该轴测量值须在正数范围内；不要用对数掩盖负值或缺测。线性轴仍用 `ranges`，同一轴不能同时指定两种标度。例如阻抗幅值可配对数频率，而有符号相位保留线性 Y；不要把相位取绝对值来迁就对数轴。跨媒介交付时应从测量表保存频率、实部、虚部及单位。

**原生配对/有序类别图。** 如果横轴是阶段、处理或组别而非数值 X，且每条线有明确的同一对象身份，Agent 可在已审阅图表计划中用 `kind: "category_line"`，`table.csv` 首列为有序且唯一的文字类别，后续各列为明确的系列名与对应测量（例如每个样品不同阶段）。空单元格表示确实缺测，原生工作表与图表缓存均保留为空，设置 gap；不补零、不跨空值连线、不自动配对或汇总技术重复。可按证据设置系列 `markers`（circle/diamond/square/triangle），如同一样品配对线用圆点、未配对的实测点用菱形；不以颜色单独承载科学区别。单图不需要子图字母时可显式 `mark: ""`、`require_split: false`，图仍是一个独立可编辑图表；若不需图例用 `legend: "hide"`，不能与要求原生/独立共用图例同时使用。数值 XY 模式的有限完整数据约束不变。作者无需手写计划，Agent 从给定原始数据按明确统计口径生成并验证内部计划；源原始表和衍生表都需保留，导出实际图后核对缺测、轨迹及样品身份，不把本图当统计显著性证明。

**保留原表列布局，而不只保留曲线外观。** 提供已核实的图与数值计划后，可说“按参考图重建可编辑PPT。每个图表的内嵌工作表中，各条曲线共用原表的一列 X，保留原始列名和列顺序。”单图也可说“内嵌工作表中各系列共用原表的 X 列”。“编辑数据”中的 A 列是原始 X（使用原表表头，不以图上轴标题代替），其余列依原顺序各属一个 Y；每条原生曲线的 X 公式引用同一段 A 列。多图各有自己的工作簿，面板之间不共享单元格。这个选项不排序、不合并重复点、不插值，也不改变标记/线型/图例。适用于原表为一列 X + 一列 Y 的单系列数值 XY 图，也适用于第一列原本就是各系列共同采样坐标的多系列图；不能用来将独立测量的 X 拼成公用坐标。以上自然语言单独用于这项重建；复杂组合或指定部分面板时，可在相应 `chart_figure.panels[]` 中明确写 `"workbook_layout":"source_columns"`。没选的面板沿用原有纵向系列块。交付报告逐图记录原始 X 表头与实际工作表范围；不宣称已在桌面 PowerPoint 刷新过缓存。

在复核计划的 `source/sha256/width_mm/delivery_mode: Native` 外用 `chart_figure.panels`，每项给唯一 `id`、`mark`、`box`（相对整页左上角的 x/y/宽/高，0..1）、`kind`（line、line_symbol、scatter、column）、`axes`（两条含单位轴名）、`colors`（每个 Y 一个 #RRGGBB），以及 `table: {csv, sha256, provenance}`。其中 csv 是原始 UTF-8 CSV 的完整文本，sha256 必须与该 UTF-8 内容一致（保留 CRLF）；provenance 只用 provided/public/synthetic，公开数据应另存其出处。首列 X，其余每列一个 Y，保留点序，必须为有限数。误差棒、缺失值、对数坐标等不在此通道支持范围，不用插值弥补。可写 `ranges: {x:[min,max,majorStep],y:[min,max,majorStep]}`（柱图 X 为类别）、`frame: "axes"|"box"`；图框不相叠。顶层 `chart_figure.style` 可指定 `body_pt/mark_pt/line_pt`（最终物理 pt）。若所有图共享相同有序命名和颜色，可以用 `shared_legend: [x,y,w,h]` 放置独立、可编辑的共用图例；它**不会**自动跟随手改的跨图配色或线型。

**预测曲线和独立实测点来自同一张原始图时**，先读作者源表，分别核对单位、标度、列名和点/线身份。PNG/JPEG 与 CSV/TSV/XLSX 本身不是已审绘图方案。审定后可用下方的独立 `xy_tables`；在一个 `kind:"line"` 面板中按实际系列名声明 `"xy_marker_only":{"Measured A":{"symbol":"circle","legend":false}}`。仅这样的系列可只含一个实测点，永不连线；其余系列至少两个真坐标。为避免宿主截短后续系列或错配图例，首个审定系列必须具有最长记录数；同长度可，无需改动采样次序，不可暗中重排。`legend:false` 只从图例去除该项，不去掉数据。符号支持原生圆、方、三角和菱形（无填充描边，部分宿主会显示实心）；不支持的符号须说明，不增加或复制数据点。单图 `native_legend:"top_right"` 为右上原生图例；对数轴用原始正数而非预取对数后的数值。模型曲线不是实验样本。

**每条曲线单独采样时**不要填齐、排序或插值成共用 X。当问题是比较同一物理横轴上的多次测量，可在一个图框叠画；局部值得细看时，旁边保留原全图，局部图只改变显示窗口。可用面板原生 `title` 说明哪个是全貌、哪个是局部。助手按已核对的各份原始两列 CSV，在面板中用 `xy_tables: [{csv, sha256, provenance}, …]` **代替** `table`：各表第一列名称相同（先核对单位、参照和测量方向），第二列表头是唯一系列名，行数、X 间距和扫描折返可不同。文件内每条系列引用自己相邻的两列 Excel 单元格；逐系列核对原始行序、两列数值、缓存及工作表。不是 Origin 工程，不可同时指定共享原表 X 列。也不把量纲、参照不同的表仅凭相同表头混画。

单张两条或以上系列的图，如需在 PowerPoint 手改系列名、颜色、标记或线型后，图例自动跟随，请使用**图表自身图例**。省略 `shared_legend` 已会产生各图自身的默认右侧图例；若要横排在图表顶部，使用 `chart_figure.native_legend: "top"`（也可选 bottom、left、right），不要同时给独立图例框。提供已审定的源图、数值表及面板计划后，可说“图例在图表上方，并跟随修改的系列名、颜色和线型”。位置在图表内，留出空间后绘图区范围可能变化；并非把外部固定图例框变成链接。需维持原独立框几何时则保留 `shared_legend`，不承诺自动跟随。若同时明确要求“系列改名或改色后，图例也要自动更新”，会先指出两项要求冲突，不会把分离的文字和色键当作联动图例交付。若是多个图框，不把多个默认右侧本图图例冒充一个跟随全部图表的顶部图例；需要统一布局时应重新审定方案。没有单图多系列源计划时不靠图片伪造其他系列。

多个面板也可以**各自保留本图表的联动图例**。例如：“按参考图重建可编辑 PPT。每个面板各自的联动图例都放在各自图表下方。” 对应 `chart_figure.native_legend: {"each":"bottom"}`；也支持 top、left、right。须有 2–16 个已审定面板，每个面板至少两个有明确名称、颜色和原始数值的系列。只改变各自图例的位置，字号和系列数据不变；不同面板无须共享系列。图表宿主会为位置分配绘图区空间。这不是把几个图例合并为一个，也不改变已声明的独立共享图例。

若原图用线型区别系列，在 line 或 line_symbol 面板写 `"line_styles":["solid","dash"]`，逐一对应 Y 列，可选 solid、dash、dot、dash_dot。必须显式核对，不按颜色或像素自动猜；省略不主动换样式。同类型的共享图例用真实的线、线加点、独立圆点或柱形色块；所有面板的系列名、颜色和线型顺序须一致。混合图种只能在各系列颜色不同且不依赖线型时共用纯色方块；否则省略 shared_legend，保留各图原生图例。共享标记和文字均可编辑。桌面中单改一条线不会联动；要一次改整组，请把成稿 `figure.pptx` **和**当次的 `reconstruction.json` 交回统一入口，例如：`请把所有面板和共享图例中系列“Rinsed”的线型改为点划线。`输出新目录，不动原稿。[整组改色和改线型的范围与示例](local-editing.md#shared-chart-series)。

输出 figure.pptx 的各面板是真正的 PowerPoint 图表，每张带独立 Excel 工作簿。保存后逐行核对工作簿和图表缓存，不承诺视觉复刻与桌面验收已完成。可在 PowerPoint 中用“编辑数据”修改，按语义 ID 在已有版本上定位并移动图框，或单独调整面板字母。不是 Origin OLE；需要回 Origin 编辑时改用相应 Origin 工作流。

<a id="signed-surface-reference"></a>
### 正负等值面与轨道波瓣：把显示约定绑定到当前参考

1. 区分**有数据的表示**和**参考图示意**。有 Cube/网格时，保留标量含义、单位（未知就写未知）、正负等值面及原始坐标；有独立注明的解析模型时，可以做有说明的示意。PNG 只能提供观察证据，不能反推出数值波函数、原始电子密度、等值面阈值或真实相机。
2. 在 `scene_ir.metadata` 记录这张源图的指纹、相位显示锚点（可辨认的区域、像素位置/取样颜色、图例依据）以及模型分量与显示色的对应。别沿用上一张图的“红正蓝负”；无法由源材料确定绝对号时只称 A/B 显示区域。坐标轴朝向、倾斜、页内边界和整体等比缩放也应按本图记录，不用独立拉伸修饰几何。
3. 留一个能暴露错误遮挡的局部对照：例如同一环面前缘挡住轴向波瓣、而后缘被它挡住。整块按照中心深度排序不足以表达这个关系。已有 `mesh_scene` 可以在同一观察坐标里对多层面片排序；需要局部深度处理时检查 `opaque_visibility` 的范围和成本。不要强求把互相穿插的绘制层合成一个物理组。给逻辑分量/材质层明确命名；可用 `batch_edit.select.within_semantic_id`、`name_prefix` 和盘点得到的 `expected` 数对同一分量作定点编辑，保留交错层次。
4. 从真正导出的幻灯片分别检查轮廓、两种显示色、切面/环孔与前后缘。只有整体轮廓接近、红蓝交换或环孔被填补，都不能称为视觉复原成功。复测时预先保留另一张参考，用同一流程但重新读取该图的显示证据，不用训练图的像素成绩代替复测。

如作者提供了已审球形几何，并希望从参考图生成后连续改基色，见[原生球体跨环境改色](portable-native-spheres.md)；不是让普通参考图一律增加光泽。

### 可见色的局部复核（不反推材质）

看到的 RGB 已经叠加了照明、渐变、背景和宿主渲染，不能直接当作三维材质的 `base_rgb`。先问：原作者是用平涂、二维渐变，还是有显式相机和材质输入的三维显示？平涂和轻微线性明暗沿用源风格。作者给出二维锚色及焦点时，可用已有原生 `ellipse` 的 `style.fill`，例如 `{"stops":[[0,"B7D9E5",100],[28,"5594AA",100],[64,"366D85",100],[100,"233F55",100]],"path":"circle","focus":[0.665,0.64]}`。此例是二维画法，不是通用光泽预设；百分比 stop 和相对于形状框的焦点不能保证任意原 SVG 半径/插值等价。作者确有三维几何与同一显示模型的基色时再用 `sphere_material`；皮肤、阴影或图框像素不能充当未知物理常数。

可选只读命令（不需要启动 Office）：

```bash
python scripts/reference_reconstruction.py assess bundle/figure.pptx \
  --reference source.png --preview exported.png --tone-region particle-core=F8F7F4
```

`particle-core` 必须是该报告中已有、你明确选定的 `review_regions` 名称；`F8F7F4` 是它**已知**的纸面/背景色，不能确定时不要启用。可以重复选不同名称；最多 64 个，选中矩形的注册像素合计不超过 16,777,216（重叠也计）。原图取 `region_px` 的裁剪；预览须同内容同方向，按原裁剪像素大小调整。同一注册位置，RGBA 先合白，RGB 为 8-bit 显示值；源像素相对于指定背景任一通道差 **>12** 才纳入，预览严格用源掩码（不能把缺画的球从比较中抹掉）。输出像素数、源均色、预览均色以及 `preview_minus_source_mean_rgb`；空掩码不报告数值。色差正负只表示该通道偏亮/暗，不是下一步应给 `base_rgb` 加减的量。大框、错位、遮挡、近背景色以及框内另一图元都会影响结果，尽量选择不含边缘/文字的内部小区域，另查原 MAE、轮廓和预览。未显式选择时，原比较输出不变；这些观察不是自动验收、前景语义分割或 PowerPoint 真机认证。

在已审核的 `scene_ir` 中，如果线稿明确有方向且后续要按“箭头”改线色或线宽，可给普通 `type:"path"` 指定 `geometry.end_marker:"triangle"`、`"stealth"` 或 `"arrow"`，配 `style:{"fill":null,"stroke":"246789","line_width":2}`。只接受单条开放 M/L/Q/C 路径、可见的实色描边、非零末端方向，不与 ribbon、smooth 或原生 3D 混用。可写成 `"end_marker":{"type":"stealth","width":"lg","length":"lg"}`；宽和长独立选用标准 sm / med / lg 档位（默认 med），不是自定义物理尺寸。标记固定在最后一个路径点，随同一描边改色；不会把两个独立形状强行认作同一箭头。可放入已命名的原生组，保留文字和路径独立编辑。用户可对保存稿说`把第1页箭头“Flow”的线色改为 #008394`。几何边框仍描述路径，不是精确箭头墨迹外框；标记不是自动路由，也不建立拖动联动。旧式 objects 中的 `path.arrow:true` 与连接器/曲线避障已有路径保持不变。


**保留与修改不要混读。** “复原成可编辑 PPT，不增加高光”是保留约束，不是授权做高光；“不增加高光，但加深右侧阴影”只授权后一项修改。已有的高光能照原样画，不等于默认添加新高光。正向修改须与本次请求及审阅方案一致，不能拿旧的增强方案替代；未知立体结构仍需核对几何，不会因为说了“保持质感”就自动补全。

### 明确要求有名字的原生组合

原图 PNG/JPEG 加已审阅的 Native Scene IR 可把同页不同部件保留为有名字的顶层 PowerPoint 组合。每组在 Scene IR 中用对应的 `type: "group"`、精确 `id` 和独立 `children`，不能把它们展平后只依靠外观。对于明确的名字清单（如「原生组合，分别命名为“左支”和“右支”」；英文如 `native groups named "Left" and "Right"`），入口在交付前重开原生对象并逐组记录真实子对象名。单张 PNG 不证明组身份，不会自动绑定。

若明确要求箭杆、箭头和文字能独立编辑，该有限检查要求原生可见开路径箭杆、与其端点相接的独立实心三角箭头和单独原生文字，不把一体化箭头、图片或三个无关矩形当成三件可编辑图元。这一有限检查面向同组内未旋转、未翻转的直绘图元，只证实独立对象、文字和端点接触；箭的科学含义、对应面板以及与参考图的实际外观仍须人工对照。已保存的组可再用现有的[局部编辑入口](local-editing.md)平移；不要从参考图重画来代替修改实际保存的 PPTX。

For reviewed numeric XY panels, `"reverse_x": true` is a **display property only**: retain the original coordinate signs, row order, source workbook and positively ordered range limits. The Y-axis ticks and text stay at its left-side crossing. For one chart say “横轴从大到小显示”; for multiple charts explicitly say “所有面板的横轴从大到小显示” or set each panel separately in the reviewed plan. An explicit X endpoint pair must agree with the reviewed range. Leave the option absent for the original increasing display. Never apply this to categories, convert wavelength into wavenumber, convert % transmittance into absorbance, or infer an unmeasured interval from point spacing. Explicit conflicting spectral quantities/units are refused; unlabeled columns are not independently identified by their values.

For a shared-X native line chart with **explicit windows**, keep its whole numeric source table. Set panel `data_windows` to `{"basis":"selected","windows":[{"id":"early","source_rows":[1,4]},{"id":"late","source_rows":[8,12]}]}` to plot the two selected inclusive 1-based data-row ranges (not spreadsheet row numbers). For two separately measured blocks use `basis:"measured"` and partition all supplied rows without omissions. A numeric jump by itself never declares a window. Each named spectrum remains one editable native series and one native legend owner. The workbook's editable **Source** sheet retains every observation; **Sheet1** projects its source-cell formulas and includes the window ID, source data row and basis. The structurally blank X/Y spacer is not an observation or interpolation. An author who explicitly asks not to connect intervals must supply checked row windows; do not substitute a screenshot or claim an acquisition gap from a display crop.
