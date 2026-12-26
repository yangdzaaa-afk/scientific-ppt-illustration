# 保护人工修改的局部编辑

用户给回手动调整过的 PPTX 时，以这份最新文件为来源。先盘点实际页序、对象ID、名称、父组、文本和属性，再定位唯一目标及必要连接。不要从旧源码重新生成整页覆盖用户微调；不确定对象身份时先报告歧义。任意读取和修改始终写新副本。

`scripts/edit_native.py` 提供 `read_inventory(pptx)` 和 `patch_pptx(source, destination, operations, expected_sha256=None)`。清单同时报告对象的显式填充类型、颜色类型、RGB 或主题值、原有颜色变换以及是否允许保守改色，不把主题或继承样式解析成猜测的 RGB。操作可以给出 `slide` 和唯一的 `shape_id`、`name`、自有 `semantic_id`、`role`、`text_equals` 或 `text_contains`。文本和角色筛选必须只命中一个对象，多目标命中会拒绝输出。这样可以先按科研标签或语义角色定位，再修改有限的 `fill_rgb`、`opacity`、未旋转组内对象的 `move_mm` 和单 run 的 `text`。例如把电极下移 2 mm，使用 `[0,2]` 的局部位移，只核对这一对象及相关关系。复杂 runs、旋转或翻转组内坐标的操作会拒绝，不能通过把公式压平来强行编辑。未旋转且具有明确子坐标范围的组内对象会按累计缩放换算毫米位移。已有的 Unicode 上下标文本会保留在原对象中，结构审计把它列为提示，不会因为你修改同页另一个对象而阻止局部编辑。

`fill_rgb` 和 `opacity` 仅支持已经具有显式 `solidFill/srgbClr` 的原生形状。改 RGB 只改颜色的 `val`，原有 alpha、tint、shade、亮度与其他变换保持原样；显式调整 `opacity` 时只替换 alpha/alphaMod/alphaOff 合成，保留非透明度颜色变换。渐变、主题色、继承填充、图片填充和无填充均拒绝，不会为了执行普通改色把它们转换为纯色。需要改变这些填充的表达方式时，先独立分析并设计专门的修改方法。

用 `inventory --slide 1 --metadata '{"kind":"sphere_material_layer"}'` 列出本页球面材质层和渐变色标。现有球棍图可以用 `within` 指定原子组，再按 `metadata` 匹配层的 `role`。`gradient_stops` 的一基索引和 RGB 只改变选中色标，原有位置、透明度和光照层保留。需要仅改一个色标的浓淡时，可改用 `"gradient_stops":[{"index":2,"opacity":35}]`（35% **不透明**）；只改这个色标的原生 alpha，不改 RGB 或位置。只支持明确 sRGB、没有颜色变换或只有一个直接 alpha 的色标；其他变换、合成或重复色标不会被抹平。清单对不能按此方式解读的色标报告 opacity 为 null。

~~~json
[
  {"slide":1,"within":"Molecule / atom 12","metadata":{"role":"diffuse"},"gradient_stops":[{"index":2,"rgb":"4278A0"}]},
  {"slide":1,"semantic_id":"electron-flow","line_pt":1.2,"line_rgb":"286C75"}
]
~~~

`line_pt` 修改已有原生轴线、箭头或连接线的显式描边，`line_rgb` 适用于显式 RGB 实色描边。原有箭头端点、路径和连接关系保留。多个对象匹配同一条件时，补充对象 ID 或父组名称。

工具用 ZIP/XML 定点修改目标 slide part，不用 python-pptx 重存整个包。整批操作在内存中逐项校验和修改，全部完成、候选审计及来源哈希复查通过后才原子发布新副本；目标文件已存在或哈希变化则拒绝。报告列出变更对象和part。未修改包成员保持原始内容字节，目标页的非目标对象属性和语义保持原状。目标 slide XML 会重新序列化，PPTX ZIP 排列或压缩流字节可以变化，不能据此宣称整个二进制完全相同。

## 大文件中批量改图

只需一页时使用 `inventory --slide 3`。清单会读取全文件计算来源哈希，只解析页序和指定页，不解压无关图像。把同一版本的多条操作放在一个数组中提交。脚本按页复用对象索引，按顺序读取改后的文字、名称和属性，无需反复保存。比如先把标签 `Cu-2` 改为 `Cu-2*`，下一条就可以按 `text_equals` 匹配 `Cu-2*`。

PPTX 和 DOCX 局部改稿时，大型未改动图片和嵌入对象在条件允许时直接复制原有压缩数据。特殊条目和不支持该优化的 Python 环境使用标准 ZIP 读写。文件完整性检查保留。只替换单张图片可参见 [论文图稿联动](paper-series.md)。

`set_semantic_metadata()` 把自有标识存到专用扩展中，保留现有替代文字。语义ID辅助选择和映射，不会自动赋予科学正确性、对象锁定或CAD参数联动。Scene IR 生成的显式 `scene_id` 和作者登记的 `id` 均可用 `semantic_id` 精确选择；清单返回 `semantic_ids` 与 `semantic_role`（Scene IR 作者的显式 role，未凭形状猜测）。组重新命名后使用 `within_semantic_id` 保持作用域，并以 `expected` 保护批量修改数；同名/同语义ID命中多个对象时须进一步消歧。`semantic_registry.py figure.pptx --query-id 对象ID` 或 `--query-role 角色` 可直接发现现有对象，索引仍用来源 SHA 保护。已有自定义属性、动画、媒体、关系和说明均属于原件，未经当前操作授权不得丢弃。

定点编辑支持有限属性的保守继续修改，不是任意编辑后无损恢复生成参数的双向系统。更新后核对报告中的变更范围、重跑审计并在 PowerPoint 导出检查。多 run 化学式、高级主题色、动画或复杂嵌套目标需要专门处理；跨文件移植必须迁移资源、主题依赖和关系ID，不能简单复制 shape XML。

同一局部编辑操作也可使用 `rename` 改形状名称，或用 `z_order` 在同一层的兄弟对象之间移动，取值 `back`、`backward`、`forward` 和 `front`。组内层次按原分组处理，形状 ID 可继续用于后续编辑。

## 按原子编号改色

先从清单读取原生球棍图的父组名、原子的实际 `kind` 和 `identity`。当前默认圆柱键的原子组标为 `cylinder_bond_atom`，旧条带键的标为 `ball_stick_atom`；两者均按真实的球材质配方验算。按来源中的编号及类型选中唯一原子。以下请求使用[苯甲醛样例](../docs/gallery/3d-structures/benzaldehyde-native.pptx)的身份格式作为说明；历史样例在不同运行时的精确回放受下述校验限制。

~~~json
[
  {"slide":1,"within":"benzaldehyde-native","metadata":{"kind":"ball_stick_atom","identity":5},"atom_rgb":"007A84"}
]
~~~

`atom_rgb` 指定材质基色。脚本使用目标组自带的材质、光照和相机记录重新计算颜色，逐层比对原有色标后更新 RGB 与材质记录。透明度、形状路径、原子身份、键和组内坐标保留。颜色只能表达显示上的强调。报告包含旧基色和逐层修改数。目标组缺少配方，或色标已手工改动时，先盘点当前对象，再用 `gradient_stops` 指定需要调整的色标。

旧图记录的是完整高精度球体计划的指纹，而非仅记录配方。即使配方相同，不同运行环境也可能无法精确重现该计划。出现此提示会拒绝发布目标，不应覆盖指纹或放宽验证；优先使用原生成环境，或从保留的结构和显示参数在当前环境另生成一个新候选，再核对原子编号、几何、外观和手动编辑。不覆盖归档，也不要把重新生成的候选当作已经保留原件的手工改动。

## 给现有面板编组和定位

~~~json
[
  {"slide":1,"group":{"name":"Panel A","members":[{"name":"Panel A label"},{"semantic_id":"micrograph-a"}]}},
  {"slide":1,"name":"Panel A","fit_mm":[6,8,80,55]}
]
~~~

也可用 `{"slide":1,"group":{"name":"Legend","metadata":{"assembly":"labels"},"expected":4}}` 自动收拢匹配的对象，数量须与预期一致。编组保留成员原有的 ID、层次顺序及坐标。要求至少两个连续且同级的对象，适用于普通原生形状、图片、连接线和子组。动画目标、跨组连接和 OLE 使用各自的编辑入口。

`fit_mm` 按左、上、宽、高给出毫米矩形，等比缩放未旋转的顶层组并居中。该矩形约束组框，文字与阴影的最终可见范围需核对预览。对坐标系相同、未缩放或移动且无附加属性的普通组，可用 `{"slide":1,"name":"Legend","ungroup":true}` 解除分组。每个编组、解组、适配或原子改色操作独占一条记录，可在同一数组中顺序执行。

## 在原页重排多个科研面板

先用 `read_inventory` 核对顶层对象和标签。按目标阅读顺序给出面板。下例将反应示意放在第一排，下排两张曲线按 2 比 3 分栏。已有图中图与冷态曲线一起移动。

~~~json
[{"slide":1,"reflow":{
  "region_mm":[5,5,170,90],"gap_mm":2,"column_weights":[2,3],
  "relabel":true,"label_height_mm":5,"label_pt":8,"font":"Arial",
  "panels":[
    {"name":"routes","label":"routes_label","span":2,"also":["routes.Dioxygen"]},
    {"name":"cold","label":"cold_label","also":["cold_inset"]},
    {"name":"hot","label":"hot_label"}
  ]
}}]
~~~

- `region_mm` 依次为左、上、宽、高，默认整页。可指定等宽 `columns` 或用 `column_weights` 分栏。两者都省略时尝试可行列数，先让缩放最小的面板尽可能大，再比较缩放比例之和。行等高，`span` 表示跨列数，`break_before:true` 另起一行。
- 主对象支持唯一名称、形状 ID 或语义选择器。`also` 按顶层名称附带结构、插图或标尺，与主对象按共同外框等比变换，保留组内坐标、堆叠顺序和嵌入内容。可移动独立的 Origin、ChemDraw 嵌入框。未选对象保持原位，先为固定图例和页眉留出空间。
- `label` 指向独立原生文本框。可统一拉丁字体和字号。显式开启 `relabel` 后，按顺序修改开头单字母，支持 `a`、`(a)`、`a)`、`a.` 与后续文字用空白分隔，保留大小写、括号和化学上下标。最多 26 个。图中数据身份仍由对象和来源确定。
- 已旋转、带动画、跨面板连线、组内嵌入框等情况需单独处理。对照报告中的对象 ID、变换前后坐标与 PowerPoint 导出图，核对标签换行、局部放大范围和缩放后的印刷字号。需要更新正文和 SI 时，使用[联动修订](manuscript-workflow.md)。

### 已排好的一行/一列 Figure：原图表和原生组按明确阅读顺序换位

例如：`将第1页的面板从左到右排为：“Flux curve”（连同“Flux note”）、“Layer stack”（连同“Band edge”），沿用原版位，不缩放，其余对象保持原位`。已有一列面板也可用“从上到下”。面板主体须是唯一命名或有唯一语义 ID 的独立原生数据图表或原生示意组；这一路径针对两者混排，可列 2–8 个面板。普通矩形、预览图、Origin OLE 不当作数据图框。独立科学标注按名称显式放在对应主体后；多个可写 `（连同“标题”、“条件”）`。有未列出对象时要明确它们固定。

给一个已保存的 PPTX。`--brief` 列出来源 SHA、当前/目标顺序、主体和随附对象的原生 ID 及前后边框、哪些对象固定，并识别内部工作簿及原生图表序列。执行时写新 PPTX，整块刚性平移：把主体左上角移到指定顺序对应的**原有主体版位**，随附标注移动相同距离。保留尺寸（不同尺寸不会变等宽）、字体、上下标、绘图区与数据。它不搜索“较好看”的位置，不重标 a/b、不缩放以强行挤入空隙，不改变数据或层序。按显式原生边框检查重叠/出界，不宣称测量了每个字形、阴影或实际打印字号；视觉仍应验收。已是目标顺序时，不另写一个假改动版本。

几份独立单页 PPT **初次组装**可走原生组图入口，给行×列和明确图宽。例如按附件顺序组合 1×2、图宽 180 mm。它和对已保存混合 Figure 的原版位重排是两种操作；任意新网格、跨面板引线、结构源约束或 OLE 重排请用经过核对的相应计划。

## 跨页样式与图层

~~~powershell
python scripts/figure_styles.py lab.pptx --masters
python scripts/figure_styles.py figures.pptx roles.json --reference lab.pptx
python scripts/figure_styles.py figures.pptx roles.json --reference lab.pptx --output revised.pptx
~~~

~~~json
{
  "print_width_mm": 170, "min_pt": 6,
  "roles": [
    {"role":"panel","select":{"suffix":"_label"},"except":{"names":["inset_label"]},
     "learn":{"slide":1,"name":"cell_label","fields":["font","font_pt"]}},
    {"role":"leader","slides":[1,2],"select":{"within":"cell","suffix":"/ leader"},
     "set":{"line_pt":0.5,"line_rgb":"426C78"}}
  ]
}
~~~

先检查报告里的对象、显式样式、修改计划和例外。省略 `--reference` 时从当前稿件学习。只读模式不传 `--output`。有改动时生成新副本，无改动时只返回报告。可将 `operations` 用于原文件指纹对应的 `patch_pptx`。与换图操作组合前，重新核对当前绑定和页码。

- 通过 `names`、`prefix`、`suffix`、`within`、`metadata`、`semantic_id` 或 `shape_id` 限定对象。可用 `slides`、`except` 和预期总数 `expected` 收窄影响范围。同一属性不能同时指定两个值。
- `set` 和 `learn.fields` 支持 `font`（拉丁字体）、`font_pt`、`text_rgb`、`fill_rgb`、`line_pt`、`line_rgb`。按属性处理已有显式样式。继承、主题、渐变、域或链接保护导致的不可改项记入报告。保留原生上下标基线及色彩变换。不同字号或色彩有科学含义时，用例外或单对象操作保留差异。Origin 与 ChemDraw 内部样式从原应用处理。
- `print_width_mm` 指整页缩放后的物理宽度，`min_pt` 只提醒。估算使用显式字号，未计入字体替换、上下标字形缩放、自动适应和图片内文字。请同时核对最终导出效果。
- `--masters` 列出母版与版式的零基序号、主题字体和基础色。将 `template`、`master`、`layout` 传给[汇报脚本](research-talk.md)。已有页面保留，新增页使用所选母版下内容区为空的版式。

`edit_native.py` 的操作数组可包含以下独立操作。用 `stack` 从底到顶列出同级对象，只交换所选对象占用的层位，保留其余对象层位。下例中的 ID 和几何坐标都应先与实际稿件核对。

### 一次性批量改色

当多个原子或材质层需要同一种改色时，把它们放入一条 `style_batch` 操作。它只建立一次页内索引、一次写回和一次文件审计，避免为每个渐变站点单独调用脚本。`expected` 是必填的保护条件，数量变化会拒绝发布。`element` 只匹配对象名称中明确写出的 `O / 12` 这类原子标签，不从现有 RGB 猜元素身份。

```json
[
  {"slide":1,"style_batch":{
    "select":{"within":"c • Surface C–N adduct","element":"O"},
    "expected":2,
    "style":{"gradient_stops":[
      {"index":2,"rgb":"D96C4A"},
      {"index":4,"rgb":"8E2E22"}
    ]}
  }}
]
```

选择器也支持 `metadata`、`role`、`semantic_id`、`name_prefix`、`name_suffix`、`name_contains` 和 `within`。它们必须来自当前稿件的对象清单或已登记的语义元数据。批量操作在内存副本上先完整试运行，任何一个对象的渐变、主题色、继承样式或保护属性不符合要求，整批都会拒绝，不会留下半完成文件。返回报告中的 `objects` 和 `timings_ms` 可用于核对影响范围和实际局部修改耗时。

`style_batch` 是兼容入口，新的通用入口是 `batch_edit`。它复用同一选择器和原子性预检，`set` 或 `edit` 可以批量应用现有单对象编辑支持的 `fill_rgb`、`opacity`、`gradient_stops`、`line_rgb`、`line_pt`、`move_mm`、`text`、`formula`、`font`、`font_pt` 和 `text_rgb`。不适合把不同文字内容或不同位移混在一条批量操作中时，应拆成多个有明确 `expected` 的批次。这样原子、化学键、箭头、粒子、标签、字体和图例都可以共用一个执行入口，避免每个对象重新启动解释器或重复扫描整页。

批量选择支持 `except` 和 `except_expected`。`expected` 表示排除后的最终修改数量，默认的选择数量会按 `expected + except_expected` 进行保护。需要单独锁定排除前选择数量时，再提供 `select_expected`。排除对象必须属于选择集，否则最终数量守卫会拒绝发布。

```json
[
  {"slide":1,"batch_edit":{
    "select":{"metadata":{"role":"bond","sample":"CuSA"}},
    "expected":18,
    "set":{"line_pt":0.7,"line_rgb":"355C7D"}
  }}
]
```

### 持久对象语义

对象第一次被确认时，使用 `semantic_bind` 把样品、元素、分子、反应位点、数据系列或子图身份写入 PPTX 专用扩展。后续批量编辑、跨轮改稿和跨文档映射都按这些字段定位。该操作只保存用户或调用方明确提供的身份，不从颜色、位置或形状外观推断科学含义。

```json
[
  {"slide":1,"semantic_bind":{
    "select":{"name":"Cu / 4"},
    "expected":1,
    "metadata":{"role":"atom","element":"Cu","sample":"CuSA","entity_id":"CuSA-Cu-4"}
  }}
]
```

语义绑定与样式修改可以放在同一份操作计划中，但先绑定再用 `metadata` 选择器批量修改。绑定会保留已有元数据并返回更新后的对象清单。

~~~json
[
  {"slide":1,"stack":[{"name":"cell"},{"name":"arrow"},{"name":"gas_label"}]},
  {"slide":1,"name":"arrow","reconnect":{"start":{"name":"feed","site":3},"end":{"name":"port","site":1}}},
  {"slide":1,"name":"wall","merge":{"operation":"difference","with":{"name":"window"}}},
  {"slide":1,"name":"wall","path_point":{"path":1,"point":2,"from":[5000,0],"to":[5200,0]}},
  {"slide":1,"name":"overview","inset":{"name":"detail","roi":[0.5,0,0.5,0.5],"box_mm":[105,44,55,30]}}
]
~~~

- `reconnect` 支持顶层的直线与三段折线连接符。连接点使用原生零基序号，矩形依次为上、左、下、右，椭圆和自定义形状按 `native_connections.py`。保留箭头和线条样式，核对是否遮挡其他图元。
- `move_connected` 可以批量移动同页已有原生组件，并更新附着的直线和三段肘形连接符。位移用幻灯片毫米坐标，支持同一容器中的组内连接。查看[完整操作和限制](native-connections.md)。
- `merge` 对两个无文字、无绑定的顶层普通矩形应用 `union`、`difference`、`intersection` 或 `xor`。复用现有几何后端。结果继承第一个对象的 ID 和样式，第二个对象从新副本中移除。原件保留。路径和点号从 1 开始，按原生路径内所有点的顺序计数，包括控制点。`from` 和 `to` 使用路径局部整数坐标，需核对旧值。
- `inset` 从未裁剪、未旋转的顶层嵌入图片生成独立裁剪框，`roi` 按左、上、宽、高给出原图比例。两框共用同一图片资源，因此后续单独换图需先检查共享关系。显微图需用原始标定重算放大区比例尺。复制裁剪框本身不增加分辨率。
- 重排时可把一个面板换成 `{"nested":[{"name":"gas"},{"name":"background"}],"columns":1,"span":2}`。一个外层格内可再分一层，支持列权重与换行，按展开顺序编号。共用图例可放在重排区以外，或用独立的 `fit_mm` 安排。检查 `possible_overlaps` 中与固定对象相交的外框，透明留白和前景标注可能产生合理的相交。

## 混合宽窄子图按内容分行

已有幻灯片要换顺序、宽图搭配竖图、末行居中时，可在 reflow 里选 `flow: "balanced"`。使用现有面板和随附标尺的外接框，沿阅读顺序自动选择分行和行高，不拉伸图稿。同宽高比、同 span 的子图保持等尺寸。省略 flow 仍按原来的 grid 规则。

```json
[{"slide":1,"reflow":{
  "flow":"balanced","region_mm":[3,3,174,126],
  "columns":3,"gap_mm":2,"row_gap_mm":3,
  "panels":[
    {"name":"scheme","span":2,"label":"scheme_label"},
    {"name":"cell","label":"cell_label"},
    {"name":"micrograph","also":["scale_bar"],"break_before":true},
    {"name":"curve"}
  ]
}}]
```

columns 在此模式是每行允许的最大列数。span 占用相应列数并为宽图分配更大的面积权重。break_before 强制另起一行。可放入嵌套网格并单独指定内部列权重。外层宽度由图的宽高比决定，若需固定列权重则用 grid。重排结果中的 row_counts 记录每行外层块数。新增图稿时 [Origin 组图](origin-figures.md) 的 request.flow 使用同一规则。

重排已有 Origin OLE 时，reflow 的成员报告会给出 `estimated_tick_pt`。指定 `min_tick_pt` 后让可测的数字刻度参与选栏和分行，包含与图例、标尺共同缩放的图框。建议搭配 balanced。未设下限时只报告，不影响布局。没有可用 EMF 数字时显示 null，估算方法与边界见 [Origin 组图](origin-figures.md)。

## 重排报告：统一字体与重叠提示

- reflow 接受 `text_font`：对该页被移动面板中的原生文字统一字体族，保留原有字号、粗斜体、颜色和基线；不处理未移动对象、图片内文字和含特殊字体回退的文本。
- 报告中的 `warnings` 列出 `label_pt` 无法放进 `label_height_mm` 的标签（字号过大或行高不足），只提示不阻断。
- 报告中的 `moved_overlap` 列出被移动对象之间互相重叠的外框（固定对象遮挡仍记在 `possible_overlaps`）。透明留白、前景标注或图例与曲线重叠可能是有意设计，需结合预览判断。

### 按名称修改一支原生箭头的线色或线宽

对已有 PPTX，可说 `把第1页箭头“Link 1”的线色改成 #8C3545` 或 `将第1页箭头“Mechanism 5”的线宽设为 4 pt`。用真实页号和唯一对象名/语义 ID；一次只改一个属性；自然语言线宽范围为 0.1–36 pt。必须是未显式隐藏且描边为明确正宽、非零不透明度的箭头；不据此判断其是否被页内其他物体完全遮住。先用 `--brief --source 当前文件.pptx` 查看实际命中的形状 ID、现有线色/宽度、原生箭头标记与连接端点，再用 `--brief --execute --output 新文件.pptx` 执行。输入、其它图元、字体、渐变/透明度、虚线、箭头端型及连接关系不会被重绘。线宽改变时 PowerPoint 可随描边尺寸绘出更大的箭头端；这不是改了端型或端点绑定。只支持原有明确实色 RGB 的开路径/连接线及可验证的方向性端标；由多个自由图形拼成的箭头、填充箭头图标、主题或继承色、模糊命名、缺页号、缺对象名或多意图不按外观猜测。图注或文字提到箭头不授权编辑。移动、重新连线、改标签文字及公式上下标不属于本入口；已有专门编辑与关联守卫不改变。

### 按名称改现有标签文字或重写明确的原生上下标

对已有 PPTX，可用 `把第1页标签“Label 1”的文字改为“Inlet A”`，或 `把第1页的“Label 5”改为X_{ads}^{2−}，使用原生上下标`。页号和唯一的对象名/语义 ID 均须明确。用 `--brief` 查看来源 SHA、实际标签、原文字及拟写入的各 run 文字与 baseline，再用 `--execute --output 新副本.pptx`。这是保存文件上的局部编辑；不重新生成整页、不推断科学符号，也不为适应长标题改字号或扩大文本框。新文字是否仍适合原框，需按实际导出检查。

普通改字仅适用一个段落、一个未设置上下标的正规原生文本框 run，要求能证明只有实际文字改变。普通希腊字母照原样保留；不擅自把 `CO2` 变成化学式。若所给文字会触发已有的 Unicode/V_RHE 等自动分段或显式 `_{...}`/`^{...}`，本保守普通入口拒绝，请明确想要的原生上下标。明确的公式换写按作者给出的文字和标记形成独立正常、下标 −25000、上标 30000 的本体 run；不猜测上标/化学身份。已经由同一基础样式和这两种标准 baseline 表达的公式，只在用原有文字、层级、样式可精确复演为**原对象 XML**时允许整体换写。它不声称能辨识原公式是人或机器所写。

例如，过渡态自由能 `ΔG_{des}^{‡}` 的 `‡` 必须显式写在 `^{‡}`，输出仍是独立原生上标；储能模量 `G′_{sol}` 的 `′`（U+2032）则是基底字母后原样保留的字形，只有 `sol` 是下标。不将键盘引号自动换成撇号，也不从化学名称推导符号或放宽手工 baseline 的保护。

手工混合字体、颜色、多个普通 runs、非标准 baseline、链接、字段、占位符、隐藏/不唯一目标等均不直接覆盖。已带 native scripts 的标签不能用普通文字操作压平。需要保留更复杂的手改时，先盘点最新文件、明确目标，使用已有逐 run 编辑。模板/主版继承和原位长文字的排版仍需宿主实测。

### 平移独立的原生标签（不是移动整个组）

例如 `把第1页标签“Panel A”向右移动 2 毫米` 或 `将第1页标签“mark:A”下移 1.5 mm`。给一个当前 PPTX、明确页号及唯一名称或语义 ID；用 `--brief` 核对实际文件 SHA、形状 ID 和移动前后的边框（EMU），再用 `--brief --execute --output 新副本.pptx`。只平移该页顶层的普通水平文本框；原有混合字体、上下标和框宽高保持原样。移动前后的**框**必须都在页内，并不保证移动后的文字不与邻物重叠。需要再次移动时以刚保存的副本为源。

组内或旋转对象、隐藏/锁定标签、占位符、原生连接端点、动画目标、关联引线或锚点元数据、未知结构不走这一入口；不擅自改连接、重排标签或改参考图的源坐标与 sidecar。对仅凭外观贴近标签、没有任何关联记录的线条，不猜测其含义，也不随标签移动。有关联的参考图，应回到对应的场景/参考图编辑流程。

**有引线且要求跟随时，须明确说明。** 例如 `把第1页标签“Signal label”向下移动 2 毫米，并让相连的引线同步`。这仅适用于顶层普通标签刚好连着**一条原生直线连接符**、两端都已绑在当前实际连接点的情况。`--brief` 会列明哪一端移动、两端的对象/点位、连接符名称、前后坐标；执行只改变标签位置和这一端，另一端、线型和绑定原样。普通“移动标签”仍不会自动带动引线。多线、游离端、折线、端点手动错位或未知关联不猜测；已有低层 [move_connected](native-connections.md) 不是对任意引线改动的默认授权。

**参考图的锚点不等于绘有引线。** 若已有对象只记录 `anchor_id`，请用与当前平面重建 PPT 匹配的 `reconstruction.json`，执行 `python scripts/reference_reconstruction.py refresh 原稿.pptx reconstruction.json changes.json 新目录`。例如 `changes.json` 可含 `{"expected_sha256":"<实际PPT的SHA256>","move_px":{"sensor-note":[8,0]}}`。必须按报告的比例换算，此例 600 源像素对应 150 毫米，右移 2 毫米才是 8 px。这个路径同时保存新 PPT 与新报告；显式移动可把标注位置固定下来，并不创建缺失的引线。Scene IR/图表重建不能套用这个平面重建命令。

**保留逻辑锚点、同时更新匹配报告。** 例如 `在第1页把标签“sensor-note”向右移动 2 毫米，保留原源图关系（逻辑锚点）`。附当前单页原生平面重建 PPT 和**这份 PPT 匹配的** `reconstruction.json`；可以再附原始 PNG/JPEG（来源次序不限）。先用 `--brief` 核对对象、锚点、当前框、毫米换算出的**裁剪区域源像素**和新位置。然后加 `--execute --output 新目录`，同时得到 `figure.pptx` 和 `reconstruction.json`；再次编辑要用新的一对。

显式位移会固定标签位置、保留 `anchor_id`，不会新增或移动引线。附原图时会核验原文件 SHA 和尺寸；没附时**不复查原图**，只有当前页的物理尺寸、实际标签和锚定对象的边框、嵌入的源坐标与身份以及报告 SHA 绑定可以互相印证时才允许移动。这不是图像保真验收。错配旧报告、用户已另改但没配套报告、原生连接器、需布线的关系、Scene IR/图表后端、未知关联或越界请求一律不发布；更复杂的参考图回到其源感知专门流程。

### 按页、按名称平移整个原生组

已有 PPTX 中可用 `将第1页的组“tank”整体向右移动 2 mm`。只读简报注明实际原稿 SHA、唯一组 ID、后代数量及组在父级坐标系中的新旧偏移；执行时写新副本。同组子对象（包括手动修改过的样式）原样随组平移，不重画、不改变层序。按幻灯片平面的毫米位移换算局部偏移，仅接受能解析的父级变换；旋转或翻转的父组、已移动锁定或隐藏的组等不按猜测处理。内部连接器与所有已绑定端点均随同一组位移时保留，若连接器与它的端点分处组边界内外则拒绝，绝不擅自重连。没有真实连接引用的独立线条不会自动跟随。这里不是重排、改变大小、选择多组或编辑动画路径。

### 按页和对象名只改原生形状的实色填充

`只把第1页形状“middle-selective-membrane”的填充色改为 #A376B8` 可以用实际对象名或语义 ID 绑定一项。先用 `--brief --source 现稿.pptx` 查看已保存文件的 SHA、该对象原来的显式 RGB/不透明度及真正 shape ID，再用 `--brief --execute --output 新副本.pptx` 改色。只改原有 `a:solidFill/a:srgbClr` 的值；其直接非零 alpha、描边、相邻层、位置、分组及已绑的连接器都保留。原对象如果在其它层后面，实际可见部分取决于渲染和遮挡；不按科技物质名称、外观或空间位置猜目标、不重新绘图。

该入口限简单有面积的平面预设几何（矩形/圆角矩形、椭圆、三角形、菱形、六边形、梯形、平行四边形等）和显式闭合的原生填充路径。无填充、渐变、主题/继承色、图片、图表、组合、标签、三维对象、完全透明或复杂颜色变换、隐藏/歧义目标均不自动改。它不把任何材质的渐变或弯月线压成纯色。图注里提到颜色不授权修改；批量或多属性改动仍需另行指定。

球体不是普通纯色块；对新生成图的基色编辑见[原生球体可移植改色](portable-native-spheres.md)。

### 局部改图后，从新副本导出印刷页

例如，附已有原生图稿，向 `scripts/scientific_ppt.py` 请求：`只把第1页形状“Membrane / top”的填充色改为 #527E69，然后把修改后的图稿第1页按 8.6 cm 宽导出 PDF 和 300 dpi PNG`。`--brief` 分开列出实际绑定对象和印刷参数；不必再写 operations JSON。指定其它对象的旧操作表不会覆盖当前文字指令。给新输出路径；需要真实导出时，在有桌面 PowerPoint 的 Windows 环境明确使用 `--allow-host`。只有经核对的新 PPTX 是第二步输入，原稿不覆盖、不打印。

若宿主不可用而第一步已经保存，按返回的 `print_continuation` 续印；需要保留 PPTX 和匹配的回执。首件已改不等于 PDF/PNG 已经生成。未解析的第三步、歧义目标或冲突规格不按默认参数执行。

### 先清点，不改稿
“请先清点这份 PPTX 里的可编辑图及 Origin 嵌入对象，先不要改。”配一份实际 PPTX 即可用统一入口执行，不用给校准、输出目录，也不用打开 PowerPoint 或 Origin。逐页查看普通形状、组、自定义路径、图像、连接线、图表/表格框和 OLE。结果分开列出源文件中声明的 OLE 框与有内部关系和复合文件签名的对象（名称、shape_id、程序和部件）；外链不会访问，单张预览不等于嵌入工程。报告保留源文件 SHA，未验证解锁、可双击编辑、嵌入项目的工作表或曲线成组；这些需另行回读。不要拿这个盘点替代显微图标尺检查、实际改稿或科研含义判断。
