# VESTA 批量构型组图与 SI

输入用户指定的 POSCAR、CONTCAR 或 VASP 结构，输出逐构型 VESTA 工程、白底 PNG、PowerPoint、整页 PNG、Word SI 和面板映射。按指定标签、位点和反应顺序排版，不根据文件名推断反应路径或能量。只读源文件。未要求修改原稿时交付独立样稿。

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
- `"align": "bottom"` 使模型裁切框下边缘在行内对齐，适用于基底相同、吸附物高度不同的视图。默认 center 将模型在单元格内居中。底部裁切框对齐不表示原子处于同一物理高度。默认整图宽 4200 像素，草稿可用 1200 至 1800。
