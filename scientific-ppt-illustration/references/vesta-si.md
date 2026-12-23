# VESTA 批量构型组图与 SI

输入用户指定的 POSCAR、CONTCAR 或 VASP 结构，输出逐构型 VESTA 工程、白底 PNG、PowerPoint、整页 PNG、Word SI 和面板映射。按指定标签、位点和反应顺序排版，不根据文件名推断反应路径或能量。只读源文件。未要求修改原稿时交付独立样稿。

## 从文件夹或 ZIP 开始

只有结构包时，先按实际文件名生成清单。这个步骤只用 Python 标准库，不打开软件，不解压 ZIP，也不分析数据。给出本机 VESTA 路径后可用同一条命令出图。

```powershell
python scripts/vesta_plan.py structures.zip plates.json --kind contcar --start S31
python scripts/vesta_plan.py projects job.json --order order.csv --start S31 --vesta "D:/Software/VESTA-3.90.9a/VESTA.exe" --align bottom --render draft --width-px 1500
```

- 多个项目按名称自然排序，I2 排在 I10 前。默认按文件夹分组，`Cu/NO/POSCAR` 的标签是 NO，组名为 Cu。`--group-by directory` 按直接所在目录分组，`--group-by none` 合为一组。每组单独起页，默认两列、每页最多八个，平衡行数。用 `--columns` 和 `--per-page` 调整。
- 默认列出可识别的 POSCAR、CONTCAR、.vasp 和 .vesta。若只想展示弛豫结果，按用户指定给出 `--kind contcar` 等筛选项。同目录有 POSCAR 和 CONTCAR 时都保留，不替用户判断采用哪个。
- 已有顺序、分组和标注时，`--order` 接受 UTF-8 CSV，按行选取列出的文件，报告未选数量。file 使用相对于来源的精确路径，label 为标签。group 和 caption 可省略，连续相同的组一起排版，每组图注填一次即可。图注和反应顺序以用户提供为准。无图注时生成中性的占位文字，投稿前替换。
- 仅生成清单时可省略 `--vesta`，出图前将 job.json 里的 vesta 填为可信软件路径。新建图版用 `--render` 默认走 direct，已有模板用 `--renderer powerpoint`。重排时加 `--reuse 上轮目录`。需要设定视角、模板或插入位置时，先编辑 job.json，再按下一节出图。

```csv
file,label,group,caption
Cu/NO3/POSCAR,NO_{3}*,Cu,Adsorption configurations at the Cu site.
Cu/HNO3/POSCAR,HNO_{3}*,Cu,
Ag/NO3/POSCAR,NO_{3}*,Ag,Adsorption configurations at the Ag site.
```

## 使用

Windows 上复用已安装的 VESTA 和桌面 PowerPoint，以及 Python 的 Pillow、python-pptx、python-docx、pywin32。使用 [配置示例](../examples/vesta-si.json)，将可执行文件指向本机已知安装，勿运行压缩包中的程序。路径相对配置文件。仅在 VESTA 空闲时运行，已有工作窗口不接管。使用 [VESTA 命令行](https://www.jp-minerals.org/vesta/en/doc/VESTAch17.html) 的图形导出功能。VESTA 图稿按 [第三方说明](../THIRD_PARTY_NOTICES.md) 引用。

```powershell
python scripts/vesta_si.py job.json new-output
```

1. 只列出 ZIP 内的成员路径或给定目录中的文件。按用户的图序填写 pages，每个 figure 用 S31 这样的编号，caption 填图注正文。panels 中 file 为精确路径，label 可用 NO_{3}* 或 NO₃*。先试画一个代表性构型。不要将结构、电荷或分子式中的数字一律下标化。
2. 例如 26 个构型按两类反应和两个位点分 8、8、5、5 张子图，依次填四个页面对象。每页从 a 重新编号。columns 默认 2，末行居中。批内共用图像缩放，视口宽度 width_angstrom 以 Å 计，scale 为 1 到 6 的整数。画面触边时加大视口宽度。白底下默认去除左下独立三色坐标轴，需保留时用 hide_axes=false。
3. 默认直接使用有限坐标。需要跨周期展示团簇时填写 focus_elements，沿 a、b 两个分数坐标方向以选中元素的最大空隙为显示边界。c 方向不变。right_element 只用于唯一原子，若它在 a 方向前半区，附加绕 z 轴 180° 的旋转。rotate_zx 依次绕 z 和 x 旋转，单位为度，单个面板可覆盖。投影后核对吸附物遮挡、跨边界断裂和位点方向。
4. 可选 pptx 指向已有组图，after_slide 指定插在第几页后，0 表示最前。可选 si 指向已有 Word，before 为唯一的独立段落全文，例如 Tables。未指定位置时追加。优先使用纵向白底图版和独立标题作为锚点。源文件均另存副本。图号由配置指定，简单重复题注会提示。既有目录、正文引用、后续图号和页码不自动重写，另按[联动流程](manuscript-workflow.md)处理。
5. 检查 page-*.png 与最终 Word 分页。脚本只导出新增的幻灯片。PDF 需要时通过 Word 另行导出。layout.json 对应源成员、构型文件名、面板顺序、图注与页码。

## 编辑边界

VESTA 读取由给定坐标生成的有限 XYZ 显示副本，线条和配色沿用本机 VESTA 显示设置。自动显示的连线仅用于绘图。工程不含原始周期晶胞或计算约束。保留源 POSCAR，涉及周期晶体、等值面或明确键表时另选[周期结构](rendered-structures.md)。PPT 内每个构型是独立图片，字母和标签是原生文字。Word 每张组图为一张图片，图注可编辑。已有复杂模板、长标签、跨节分页和非标准视角需逐页看图。

## 快速改稿和局部重画

```powershell
python scripts/vesta_si.py job.json round1 --renderer direct --width-px 1500
python scripts/vesta_si.py update.json round2 --reuse round1 --renderer direct --width-px 1500
python scripts/vesta_si.py update.json final --reuse round2 --width-px 4200
```

- 只给构型和白底 SI 时可用 direct。它把 VESTA 图片、编号和标签放在与 PPT 相同的物理坐标上，用 PyMuPDF 输出整图 PNG 和带独立文字的 PDF，同时写出可编辑 PPT 与 Word。不读取母版装饰，不模拟 PowerPoint 字体替换和换行。标准路径由 Windows PowerPoint 实际导出。模板和宿主核验走标准路径。
- `--reuse` 只指向自己上一轮可信输出。用同一套输入模板加上本轮请求，生成新目录。图注变化只改 Word，标签变化复用构型，角度或坐标变化重画相应构型。颜色配置、VESTA 版本、视口宽度、倍率或坐标轴设置变化会重新出图。全局最大宽高变化可能影响其他页面的统一比例，相关组图也会重新导出。
- 复用前核对上次工程和图片指纹。上一轮文件缺失或内容已改会从本轮坐标重新绘制；不会继承手动改过的工程。机器、显卡、Office 或字体环境更换后请省略 `--reuse` 重新出图。layout.json 保存各面板的实际位置与本次复用情况。原始配置与上轮文件保留在原处。
- `vesta_si.py` 的返回结果包含 `timing_ms`，分别记录配置校验、VESTA 渲染、PPT 排版、PDF/PNG 导出、Word SI 写入和发布阶段的实际耗时。它用于定位当前任务的瓶颈，不是对其他电脑或 VESTA 版本的性能承诺。
- `"align": "bottom"` 使模型裁切框下边缘在行内对齐，适用于基底相同、吸附物高度不同的视图。默认 center 将模型在单元格内居中。底部裁切框对齐不表示原子处于同一物理高度。默认整图宽 4200 像素，草稿可用 1200 至 1800。

## 已有 VESTA 工程与原子配色

`source` 也可以指向上一轮工程目录。用 `file` 精确选择单个 `.vesta`，例如下面的面板。保留工程保存的视角、键、坐标和显示样式，省略 focus_elements、right_element 和 rotate_zx。按批内统一的 width_angstrom 与 scale 导出。支持白底、单结构、内含 STRUC、SITET 和 ATOMT 的 VESTA 3 工程。只用可信输入，多相、外链、体数据和缺少位点表的工程不走此路径。

```json
{"file":"vsi_001.vesta","label":"NO_{3}*","site_colors":{"Cu1":"#FF9B00"}}
```

- 单原子改色用面板级 `site_colors`，按工程中唯一、区分大小写的位点标签精确匹配。先看工程中的 STRUC 行，Cu1 与 Cu10 分别定位。对称等价的晶体位置共用一个位点样式。
- 统一元素配色时在顶层设置 `"element_colors":{"Cu":"#BB6842","Ag":"#9FA8B2"}`。各元素至少要在本批的一张图中出现。面板内指定的位点优先。颜色为材质基色，明暗仍受光照影响。
- 两种配色也可用于 POSCAR 输入。先用 VESTA 生成带标签的显示工程，再按需修改颜色并重新导出。已有工程无需这一步。不要把 POSCAR 的原子序号当作 VESTA 位点标签。
- 论文级语义色板可在 Python 结构入口传入同一份 `palette.json`，例如
  `atom_displays(structure, semantic_palette="palette.json")` 或
  `periodic_colors(["Cu", "Ag"], semantic_palette="palette.json")`。只覆盖
  色板中明确登记的元素，半径、材质和其他元素继续使用 VESTA 预设。
- 同一批工程只改一个位点时沿用 `--reuse` 和相同视口设置。导出结果仍为可继续编辑的 VESTA 文件，PPT 中的该构型是单张图片。未指定改色的原生工程逐字节保留。此组图命令按给定模板重新生成文档，不保留上次输出文档内的手动修改。

## 保留手改内容，局部更新 PPT、SI 与正文

已有整批输出后，用 `vesta_revise.py` 对当前文档做局部更新。给出上轮目录、改稿请求和新目录。以后可直接以上一轮结果继续。无需原始结构 ZIP。

```powershell
python scripts/vesta_revise.py round1 edits.json round2
```

```json
{
  "vesta":"D:/path/to/VESTA.exe",
  "edits":{"S31.a":{"site_colors":{"Cu1":"#FF9B00"}}},
  "pptx":"author.pptx",
  "si":"author-si.docx",
  "links":{
    "paper.docx":{"source":"draft.docx","images":[{"figure":"S31","bookmark":"mechanism"}]},
    "talk.pptx":{"source":"seminar.pptx","images":[{"figure":"S31","slide":3,"name":"Adsorption"}]}
  }
}
```

- `pptx` 和 `si` 可省略，默认读取上轮的 SI_Figures.pptx 和 SI.docx。如有另存的手改稿，在此指定。脚本按幻灯片名称 Figure S31、构型名称 S31.a.model 和 Word 绘图名称 Figure S31 定位，支持换页，保留组图中的原生文字、其他页面与 Word 题注。不要重命名这些绑定对象。
- 可一次指定多个面板，面板内可用 `element_colors` 或 `site_colors`。只加载选中构型的已保存工程重新着色，沿用原视口和裁切。仅需发布手改 PPT 页面时用 `{"refresh":["S31"]}`，不启动 VESTA。未选中的页沿用上轮整页图片。
- 默认 auto 在原样白底 direct 页继续快速排版。幻灯片内容有变化或使用模板时由 PowerPoint 输出选中页面，保留手改内容。涉及母版、主题或特殊效果时指定 `--renderer powerpoint`。原生输出页只有 PNG，不沿用旧 PDF。强制 direct 无法重现编辑内容时会提示。
- 可选 `links` 用于其他 Word、PPT 文件，路径相对改稿请求。仅向本轮绑定的位置同步整张图。默认要求旧图与上轮整图字节相同；若正文另有版本，可在对应位置显式给出旧图片的 `expected_sha256`。每轮明确列出需要联动的文件及位置，重复使用的图片单独换。正文论述和科学结论保持原样。
- 新目录有更新的工程、独立图片、整图、Office 稿件、layout.json 与 revision.json。后者列出实改的包部件，含编辑者属性。layout.json 是原始布局和渲染记录，手改文字与位置以当前 PPT 为准。工程或旧图指纹不符、视口或裁切变化时不发布半成品。重排或改变视角时回到批量出图流程。
