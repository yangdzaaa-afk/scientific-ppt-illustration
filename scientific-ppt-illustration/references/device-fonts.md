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

本机用字体字符映射检查字形，目标清单比对字体族和样式。不同版本字库、主题继承、表格、图表、公式对象、复杂文字塑形和行间距仍需目标软件复核。检查对象是幻灯片原生形状的文字及可选的 Origin 预览。字体不随文件分发。需要固定外观时可另附经核对的 PDF 或 PNG 供对照，保留可编辑原件。
