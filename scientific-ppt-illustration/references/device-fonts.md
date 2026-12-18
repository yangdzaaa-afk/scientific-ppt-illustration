# 多设备字体

按用户指定、已有原图、项目模板的顺序保留字体。新建文字由 Canvas 按西文、东亚文字、复杂文字分配字体，常用科学符号跟随西文字体并检查字形。没有目标清单时按本机字体选用。默认优先 Arial 和微软雅黑。不要拿一台机器上的字体清单代表其他设备。

在每台目标机用装有 Pillow 的 Python 导出清单。仅包含字体族和字重等样式名，不复制字体文件。可以使用已有清单。

```sh
python scripts/device_fonts.py --out laptop.json
python scripts/device_fonts.py main.pptx --device laptop.json --device meeting.json --origin --out fonts.json
```

Origin 组图时在 build 请求顶层加入 `"font_devices": ["laptop.json", "meeting.json"]`，路径相对请求文件。脚本自动把成品字体检查结果写入 `index.json` 的 `font_check`。保留工程字体，按报告决定是否改图。

检查已有文件是只读的。按页、对象和文字查 `review`，显式指定的字体即使目标机缺失也保留并报告。继承自主题、找不到的字重或缺字需要复核。加 `--origin` 后检查内嵌 Origin 的 EMF 预览字体名和字重，不能用它证明工程内每个字符可用。没有 Origin 对象时可省略。不要改原件或旧工程来消除警告。

从 scripts 加载模块，将目标机清单传给新建画布。没有共同候选字体时，先确认可用的同款字体或按设备另做副本，再用实际宿主导出核查。

```python
import json
from pathlib import Path
from pptx_primitives import Canvas

devices = [json.loads(Path(p).read_text(encoding="utf-8-sig"))
           for p in ("laptop.json", "meeting.json")]
canvas = Canvas(devices=devices)
canvas.text("sample", "样品 CO₂ → CO", 32, 30, 480, 65, 22)
canvas.save("sample.pptx")
```

本机用字体字符映射检查字形，目标清单比对字体族和样式。不同版本字库、主题继承、表格、图表、公式对象、复杂文字塑形和行间距仍需目标软件复核。检查对象是幻灯片原生形状的文字及可选的 Origin 预览。字体清单本身不包含字体文件。需要固定外观时可另附经核对的 PDF 或 PNG 供对照，保留可编辑原件。

## 嵌入和显示对照

指定跨平台时用 `Canvas(portable=True)`，传入设备清单时也启用明确的文本锚点和对齐。跨设备交付在可编辑权限、字体授权和格式支持的范围内，把实际用到的静态 TrueType 字体写入新 PPTX 副本。按 [OpenType OS/2](https://learn.microsoft.com/en-us/typography/opentype/spec/os2) 检查嵌入标志，按 [EOT](https://www.w3.org/submissions/EOT/) 封装，需 fonttools。禁止嵌入或仅允许预览打印的字体、缺字、可变字体和 CFF 需另选可用字体。保留现有嵌入项。嵌入增大文件，不能替嵌入的 Origin 工程或 ChemDraw 安装字体。

```sh
python scripts/font_pack.py source.pptx portable.pptx
python scripts/device_review.py capture portable.pptx win --device "Workstation PowerPoint"
python scripts/device_review.py capture portable.pptx other --device "Laptop PowerPoint" --images exported
python scripts/device_review.py compare win other differences.json
```

Origin 组图 build 可指定 `"embed_fonts": true`，对仅含图形或继承主题字体的幻灯片可用 `"embed_fonts":["Arial"]` 或命令行 --family 补充常规字重。PPT 原生文字按显式 run 取字体和字重。已有母版继承字体、软件另存时重组字库和第三方软件忽略字体的情况，必须重新检查。

Windows 可在两端直接 capture。其他设备先用本机演示软件导出 PNG，按 1.png、2.png 等编号，再用原文件配合 --images 登记。只使用相同文件的真实导出，外部图片的来源由提供者确认。逐页核对源文件和图像哈希、比例、16×12 网格内明显变化的位置。cells_16x12 从左上角按列、行编号，fraction 为超过阈值的像素占比，不代表字体错误率。保留两端导出供人工复核。没有第二台设备时只记录已经完成的实测。
