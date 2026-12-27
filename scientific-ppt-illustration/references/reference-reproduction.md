# 按参考图复现

在用户要求“照示范图画”“高度还原”“复现”，或指出输出不像时读取。普通文字驱动的新图不需要此流程。

## 先判断需要保留什么

将科学内容和可见外观分别核对。相同标签、相同配色、没有图片或可打开，都不能证明复现成功。不要用通过多少代码测试回应“画得不像”。

先确认实际参考文件，记录其画幅比例。以整图为坐标系，记录主要区域、关键部件、原子中心、轮廓、箭头端点、文字基线和前后遮挡。优先记录归一化坐标或参考像素，避免不同输出尺寸之间反复猜位置。重绘保持参考比例；需要改画幅时整体等比放置。

## 分离三类信息

- **科学拓扑**：对象、元素身份、键级、反应步骤、吸附端位。分子式不能推导唯一分子结构；数值坐标需要注明依据。
- **投影几何**：参考图可见的 2D 中心、半径、朝向、锚点和遮挡。允许追踪这些屏幕位置，但不把它们称为计算得到的 XYZ 或真实键长。不要让所有分子套同一相机，导致原图中不同姿态全部被改平。
- **外观**：明暗、反射高光、透明、边缘软化和雾化。颜色不变仍可能因高光和遮挡不同而完全不像。

`scripts/projected_illustration.py` 提供有显式键表的固定视图球棍绘制、深度相关球径、横截面渐变圆杆、可编辑球体、柔和接触阴影、带状曲线箭头和可复现的示意堆积。`SPHERE_APPEARANCES` 区分分子球、抛光表面和缎面表面的高光/边缘/阴影强度；它们是视觉配方，不是实际的粗糙度或材质光学数据。

复现包含金属单原子或金属纳米颗粒时，先用 `native_metal_sphere(...)` 试圆形几何＋零挤出＋相对直径倒角＋原生金属材质与统一光照；接触阴影另作独立形状。球簇的前后顺序由投影位置和形状堆叠明确表达。只有 PowerPoint 导出能判定三维材质、倒角与旋转是否符合预期；LibreOffice 预览和 XML 参数检查不能替代这一步。颜色渐变球可用于明确为固定视角示意的情况，不应默认取代可用的原生三维路径。

分子复制前，分别检查元素计数、键级和价键总和。尤其不要给酰胺 N 同时接羰基 C、两个甲基 C 和额外 H；不要为了看起来像而制造五价 C。参考显示被遮挡的原子时，保留真实拓扑并允许遮挡；无法确定的中间态不得擅自补齐反应机制。

## 构造和检查

精细分子图中的球体半径、键宽、双键间距与各端深度应可分别控制。薄台座的顶面与侧面须共边；用闭合带状路径表现宽弧箭头，不能把明显的宽带替成细弧线。表面有近大远小、起伏和遮挡时，先建立这些关系再着色，避免等大圆点方阵。仅作为纹理时，使用固定随机种子和受限扰动，并保持语义分组。

组合几何缩放不保证所有渲染器同步缩放文字字号、线宽、三维厚度和效果。设置正常物理页宽及参考宽高比后，检查这些物理单位的实际显示，必要时同步缩放；不能只修改页面尺寸。

每轮渲染后，将参考和输出以**同一比例、同一裁切范围**并排查看。`scripts/compare_reference.py` 默认仅给出整图并排，不把所有图切成反应流程或表面。对局部，在审核计划里给线段、文字或边缘指定 `review_regions` 框；实际导出本版幻灯片后，运行 `reference_reconstruction.py assess rebuilt/figure.pptx --reference source.png --preview exported.png --panel-region 标签区 --panel-dir new-panels`。可重复指定至多 8 个存在的区域；源图裁区、白底合成、等比登记与数字对照共用同一份像素。回执列明每张局部图的区域名和原图坐标；它不识别对象、不自动改稿，也不返回“相似度通过”。记录仍然不同的具体对象，再修最影响观感的部分。

对高精度或争议较大的复现，可选记录归一化关键点、轮廓叠图或部件级差异，作为并排目视检查的辅助证据。按任务挑选有辨识度的部件并注明比较方式；不设通用相似度阈值，也不以几何指标替代对构图、姿态、明暗和遮挡的实际视觉判断。

结构审计、实际外观、参考相似性、编辑行为是四个独立结论。结构通过而构图或分子姿态不同，复现仍不通过。替代渲染得到的图注明来源；用户允许 LibreOffice 时可据其预览修改，不声称通过 PowerPoint 三维或编辑验收。对仍然存在的反射细节、背景纹理或其他差距，按事实说明，不能把近似重绘描述为精确复刻。

当前 C–N 示例使用实测画幅和屏幕标记重建，较早的通用投影版是复现失败案例；不要继续把其“全原生”“测试通过”的结果当成视觉合格母本。

### 用遮挡后仍可见的面取色（原生、可选）

当你的审核计划已确定投影面顶点及从后到前的顺序，但逐面猜色/手写渐变既慢又不像时，在 **Native 参考计划顶层**加 `"face_paint":"visible_opaque_faces"`。仍用同一张带 SHA 的参考图和同一份 `scene_ir` 生成。只接受由组及无描边、不透明的凸闭合 M/L/Z 路径、矩形或椭圆组成的投影场景；明确写出页空间坐标，可先给简单 RGB 底色。不要用于含照片、半透明、未展开变换、文字/箭头混排或不可信的遮挡顺序。普通显式计划不受影响。采样用 Pillow/NumPy，不需要额外建模软件。

该模式只从每个面没有被上层遮住的内区测量显示颜色，用留出的像素检查能否以一个实色或一个有限线性渐变改善；纯色/线稿策略不产生渐变。看不清、不可见或几何可能盖到纸面的区域保留作者原色并在 `face-paint.audit.json` 报告原因。`scene.source.json` 保存真正编译的填充，可直接重编/继续编辑。这不会修正错误顶点或堆叠、猜隐面、生成粗糙度和纹理，也不把取样误差称为实际导出相似度。继续比较原图、真实同尺寸导出和局部编辑。

在审核为轻明暗的原生面上，若参考图显示一个平滑、非水平/垂直/45° 的单轴色带，可以从互不重叠的可见小区独立估计其页内方向，再用留出的区域检验同一组颜色停点。只有投影方向一致、比既有填充明显更准、并且每个可见内区源像素都符合该色带时，才替换该面的一个原生线性渐变；外端保持最邻近的实测色，不补亮点或推断背面的材质。适用于完全不透明、无需降采样的注册参考区域（长边至多 1400 像素）。不确定、带明显纹理或局部标记、空间证据不足时不采用这个新模型；原有平涂、线稿与显式样式流程不变。审计 `oblique_tone.angle_deg_page` 是**页面向右为 0°、顺时针**的显示颜色轴，不是物理光源、晶面方向或材质鉴定。

### Visible curved tone

**只给固定视图、不提供半径或相机时**，斜圆柱的柔和明暗也能保留为原生可编辑曲线路径。先根据 PNG 审可见轮廓，遮挡留下的凹口和环内留空必须是真实路径，不用白色形状掩盖或补画看不到的另一侧。若柱面在几个无遮挡截面呈现相同的连续显示色调，可在一处测横向的页面起点、终点与不透明 RGB 色站，至少用另一处露出的截面核对，再用既有 `style.fill.page_affine_rgb` 和 `stops` 输出。示例字段和坐标约定见 [Scene IR](scene-compiler.md)。各段证据不一致就保留明确可证的外观，不强套一个渐变。端盖、夹持片和纯色环不随柱面增加渐变。单独改色后需要重开看实际导出的目标面、色带及空隙；这不是从像素推回真实三维、光源或材料参数。

### 矫正朴素图上的细直线（可选）

已审核为 line_art 或 flat 的参考计划可在顶层写 `"line_profiles":["ExcitedLevels","GroundLevels"]`，按确切组/对象名选择。程序以已声明 RGB 笔画为依据，在源图的不同横截面上估计原像素覆盖，只有足够多、跨越全段且偏移一致的截面才修正横向中心与粗细。只支持页内、足够长、无箭头、无变换、不带显式连接的水平/竖直线；组里的字与其它对象跳过，不是 OCR、推断能级或曲线反演。移幅至多 2.5 个源像素，轴向两端不找、不拉长；交叉、低反差或宽度不一致没有证据就保留原值。审计在 `line-profiles.audit.json`，实际场景在 `scene.source.json`。这不是任意线稿重建，也不替代真实导出的覆核。

## Visible polygon candidates

For a flat, consistently bordered single PNG of projected facets or ordinary planar parts, try the optional measured-perimeter route **before writing vertices**. Install the existing `requirements-micro.txt` only when needed. No extra segmentation runs during ordinary inspection. A complex shaded/photographic source, curved outline, dense thin strokes, hole/texture or ambiguous corner may produce a partial set or no candidates at all.

1. `python scripts/reference_reconstruction.py visible-polygons ref.png NEW_REVIEW_DIR` produces a short receipt, a source-hashed `candidates.json` with measured vertices and a numbered `review.png`. Only homogeneous color interiors and well-supported simple, straight-sided boundaries qualify. Read the overlay alongside the **original**; area coverage describes observed paint assigned to candidates, not correctness of meaning, layer ordering or full image fidelity. Rejected pieces, small artwork and seams may be missing.
2. Write a small JSON object mapping **chosen IDs only** to meaningful editable names, e.g. `{"F002":"UpperPlateVisibleLeft","F005":"UpperPlateVisibleRight"}`. Do not turn disconnected fragments into a single hidden face by default. Run `python scripts/reference_reconstruction.py select-visible-polygons ref.png NEW_REVIEW_DIR/candidates.json names.json reviewed.json --expected-sha256 SHA_FROM_STEP_1`. This verifies the pinned report against the original raster and emits editable scene geometry, not a deck. The explicit naming step is review, not automatic scientific recognition.
3. Build with the normal reference workflow, e.g. `python scripts/reference_reconstruction.py build reviewed.json NEW_NATIVE_DIR`. Review actual slide exports, add missing objects to an explicitly reviewed plan or leave the result partial; avoid passing a partial candidate set off as a finished reconstruction. No unseen faces, occlusion order, 3D data, chemical IDs or measurements are recovered. Moving a foreground patch cannot reveal an imaginary rear continuation; positions are visible 2D pieces.

斜视薄层、楔面和凹口侧壁可能很窄。若直边交点只落在色块紧像素框之外约 1–2 像素，工具会用相邻真实页面像素复核，不把坐标硬夹回框内而拉歪整条边。若栅格角点影响短侧边拟合，先留出角邻域再对完整周界、可见色块和内部吻合度复核。看候选中的 `supported_tip_outside_component_bbox_px` 与 `verified_reserved_corner_perimeter`（后者仅在启用角邻域复核时出现）。两者都只表示可见投影面的测量依据，不覆盖看不清的后侧。新候选不会重新解释已经审核的旧编号。

### 圆形颗粒的遮挡与表面颜色

对白底、只有圆形投影的单帧 PNG，可运行
`python scripts/reference_reconstruction.py disk-layers source.png candidate.json`。
依赖见 `requirements-micro.txt`。该命令只生成待核对的 Scene IR，依据可见弧线、交叠区边界和表面采样估计前后顺序、圆心、半径及填充。纯色保持纯色，有连续明暗的区域可以使用线性渐变近似。不会默认添加高光。请核对 `scene_ir.metadata` 中的 `behind_front`、接触未定项 `unresolved_contact_pairs` 和颜色残差，确认后再用常规 build 流程。遮挡下的延伸只是二维假设，不能据此确定化学身份、三维坐标或粒径数据。混合装置、文字、空心轮廓、复杂纹理或顺序不清的区域需要另行审阅。

**可见直边孔窗、镂空层与切面。** `visible-polygons` 现在也会尝试将一个平涂连通面的外边界和 1–8 个完全封闭、可分辨的直边留空（每个有 3–8 条足够长的直边）一起提交审核。参考图上被其他颜色占据的内部区域，不一定是真正的物理孔；候选只表示这块可见颜色在那里不出现，不恢复背面。逐项看 `review.png`，核对报告中的 `excluded_polygons_px`，再给候选号及准确原生命名。确认后是**一个带反向内轮廓的原生形状**，不是多个碎片或用背景色遮盖的“假孔”。孔内可看到独立对象或后来修改的底色，修改形状填充不会把孔填实。普通平面仍走原路径；旧版已审核的候选文件按原算法、原编号校验。可分辨的圆/椭圆、曲线、细桥、贴边、内部未分清或超过预算时，整体留待人工复核，不悄悄填平；亚像素圆角不是可测证据。PNG + 已审核计划才生成 PPTX；单张 PNG 和一句话不等于已经反演了 3D。

### 位图中的中心向外曲面明暗（不是“统一加高光”）

白纸上的圆形投影可先运行 disk-layers，**审阅**其圆轮廓及前后关系，再将原 PNG + 审定计划交给统一入口。拥挤圆片以外的图，提供已审定原生椭圆、矩形及无轮廓凸路径的页面位置和遮挡顺序；在 Native 计划顶层声明 face_paint:visible_opaque_faces。椭圆和矩形都要求显式 x/y/width/height、实色不透明面、无变换/描边。材质拟合只取本层**未被前景遮住**的像素。原始 PNG 可见内部若带有透明度，圆片提议或含椭圆/矩形的取色计划会拒绝生成不透明近似；透明纸边与抗锯齿轮廓不同于半透明材料。平面/线稿策略不增加渐变；不要把反射方向、真实半径或化学身份当测量结果。

若屏幕中的颜色确实从中心到外缘平滑增亮或变暗，多个方向和半径均有充分可见证据，且从训练中保留的整个角扇区显著优于旧填充、实色和任意方向的线性平面，才可能输出一个原生、**仍是单个椭圆**的径向渐变。保留中心和边缘实际观测到的颜色，不外推镜面白点/黑边；不把规则色环、偏心高光、强纹理或不可见中心硬说成材质。颜色按页面中的实际圆形距离和外框半对角线映射，不会把偏扁椭圆冒充已恢复的三维球；对观测不足的区域不引入该模型。看候选/face-paint.audit.json 中的 heldout_rgb_mae、竞争模型误差和可见半径范围；它们不是桌面 PowerPoint 视效保证。保存后可以按照第 1 页的真实图形名和现有色标序号，仅调整一个色标；需要更换光照或移动三维结构时应回到审定计划。

## Visible ruled plane

**平行栅条、条带阵列和不同色的交叉网格**：先看原图。若能指出一个完全可见、仿射投影为平行四边形的平涂区域，且条带均贯穿该区域，可让助手测出每根条带的实际位置和宽度。不必给每根线写端点，不会按周期补齐缺条。不适用于透视梯形、渐变/照片、被挡住的区域、曲线、无从区分前后覆盖的同色交叉线。普通平面走上节 `visible-polygons`；已有近似描线只需微调宽度时用 `line_profiles`。

1. Agent 按原图顺边审核四角、两轴方向和显示色，写一个小声明（勿让用户手填）。原图像素以左上为界，点序为原点、沿 u 到端、对角、沿 v 到端。例：`{"source_sha256":"<原图指纹>","id":"Gate","corners_px":[[40,60],[200,80],[220,180],[60,160]],"ground":"D3CCBB","u_ink":"365563","v_ink":"AA6633"}`。u 色条在不同 u 位置、平行 v 边；仅一组平行条不写 v_ink。单独一块、不接触白纸边缘、颜色有足够对比的平板，也可写 `"corners_px":"single-visible-paper-island"`，复用原有直边轮廓拟合审四角，无需逐点取边；原点为 x+y 最小的角，沿画面顺时针为 u 边，核对报告坐标/方向与原图。若方向不符或图上还有其他对象，改用明确审核的四角。两个方向各需 2–20 条（仅限声明的轴）。四角应由审阅过的两对平行边确定，不把透视图强行拉正。
   若两色条在不同交点轮流露出，可在同一声明中加 `"crossings":"measure-visible"`：逐交点检验可见墨色，不按棋盘规律补齐。核对报告中的 `visible_ink_by_u_then_v`（每行代表一根 u 条，每列代表一根 v 条）。某交点内混色、断缺或证据不足时不出候选。若条带在试样边缘内收，在条带共同的可见端部取四角，外侧留白另按原图保留。
2. `python scripts/reference_reconstruction.py visible-ruled-plane plate.png patch.json NEW_REVIEW`。原有可选的 `requirements-micro.txt` 与 `requirements-geometry.txt` 提供依赖。先核 `review.png`、原图、`measurement.json` 的条数、交叉处可见色及遮挡。通过只代表**候选**；不自动生成 PPT。整幅图如还有其他组件，将审过的 `group.json` 放入同源、同坐标单位的 Scene IR，补足其余部分。若原图只画这一组且其余确为白纸，可显式加 `--whole-page`，取 `candidate-plan.json` 审阅；远离该区域仍有其他墨迹时只交组件。纸白细节和近边界细节仍需目审。
3. 把 PNG 和**审过的**计划一起传回原自然语言请求的 `scientific_ppt.py --brief --execute`，用新**目录**作为 `--output`。检查已保存 PPT 的实际渲染；每条是组内可再编辑对象，每个下层条仅含可见断段。移动上层条不会神奇恢复未见的下层；同一条的可见片段仍能一次改色。新版登记过的组可直接对已保存的 PPT 说 `只把第1页织物区域内从左数第三根条带改成 #14917E，其余不变。` 不必知道叶对象名。按**当前页面中该组实际各根的位置**计数，不照搬对象名里的编号；单页可省页码。若同方向有多组，按回执指明 `条带组“Gate-u”`。旧稿没有登记、读不清方向、组被旋转翻转或条带重合时不自动猜选；确认后仍可按准确原生形状名改色。像素采样具有有限分辨率，不能核证真实格孔、材质、间距单位或科学数据。

**移开前景也不能露出原图没画过的后层颗粒**：白纸上的平涂、不透明圆片/微球投影，可用 `python scripts/reference_reconstruction.py disk-layers source.png NEW_PLAN.json --visible-only`。不是普通 `disk-layers` 的完整圆片假设：先由原有圆边候选得到显示范围，再从每颗独享的平涂区域、每对相交圆之间且不受第三颗影响的真实颜色像素判断覆盖次序，最后复用区域差集裁去前景覆盖。审 `scene_ir.metadata.visible_only` 的逐对证据、原图和原生计划后，将 PNG + 计划交回原话的 `scientific_ppt.py --brief --execute`；每颗仍是一个独立可编辑对象，后层是带缺口的原生路径，未被挡的是普通椭圆。移动前景后，原来未知处留下纸白，而不是冒出推断的整颗球或伪造底色。遮挡接触过浅、缺独立证据、内含其他墨迹、无法区分的同色交叠、透明/渐变/纹理都不猜；返回待审而不写“可见-only”稿。此路径不确认材料、粒径单位、三维深度。普通模式仍可在确实允许完整圆片的示意中使用；其相交圆计划不能当作明确要求“不补被挡部分”的稿件。

完整重建与拒绝猜测不是相反的要求。例如：“请按参考图原样重建为可编辑原生 PPT，不要推断未画出的内部结构。” 先审阅可见对象、遮挡与颜色，图片本身不足以生成原生场景；需要原图和匹配其 SHA 的审定计划。“不要重建”“仅检查”“不要生成 PPT”仍不会交付重绘文件。已知投影面或材料层只用作者已给的几何/配色；这类措辞不授权补内构，也不验证任意输入模型的科学真实性。
