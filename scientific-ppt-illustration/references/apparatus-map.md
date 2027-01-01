# 按参考图重绘，移动一个部件

先看原图。沿管线从端口走到端口，沿引线从文字找到对象；交叉不自动相连。不要按箭头朝左、两处同名或颜色相同就纠正科学含义。按[先核实再表达](scientific-design.md#先核实再表达)处理；明确原样或仅改样式才保留已确证的表达错误，疑点另报。用户授权改图时，把实物流、电路与标注引线分别处理。一次只加载需要的路径。

## 先试原图，后改保存稿

从 Skill 根目录执行，输出为新目录。第二次只给第一版 PPTX，不依赖旁边的文件。

```sh
python scripts/scientific_ppt.py --brief --execute --request '照原图重绘这张装置图，保留标签与回流方向，做成可编辑 PPT' --source input.png --output draft
python scripts/scientific_ppt.py --brief --execute --request '把泵移到右边，保留回流方向，其他别动' --source draft/figure.pptx --output moved.pptx
```

- 能自动追踪的对象是浅色闭合框或椭圆、框内居中的单行英文/数字标签、正交实线和实心三角形箭头。边中点进出，至多两个折弯。支持满足条件的 PNG/JPEG。需本地 Pillow、NumPy、SciPy 和带 eng 数据的 Tesseract。不上传文件；没有 OCR 时走下面的读图路径。
- `local_trace` 只表示跟踪可见几何，不表示看懂了化学。逐字核对 OCR、流向和终点。若不对，用原图和下面的审阅方案重做，不能把图像当隐藏结构或工艺事实。
- `只把“P2”向右移 24 像素，其他不变` 可指定原图坐标的位移。省略距离时选择同方向有空间的位置。按唯一名称或标签定位；有歧义时看选择窗格，使用唯一 ID。支持 “Move Pump left 20 px, preserve connections”。输出给新目录则另存 reconstruction.json。
- 这是 Skill 对保存稿的定点再编辑，不是鼠标拖动监听器。线条是原生开放路径，关联信息在幻灯片内。移动部件时同移内部文字和细节，仅重排相接线段；按节点外框绕行，不承诺避开所有交叉、线宽或后来新增的形状。若原生编辑器删除关联、改过受控路径/几何，或调换了首页，请回到有完整关联的版本重新核对，别静默重画。
- 逐区比较导出的原图与新图，尤其复核回流弯道、箭头尖端和最终尺寸可读性。报告同名、多线共端或色义冲突的疑点，不擅改。手调过的其余对象应保持原样。

## 识别不全时由 Agent 看图补足

检查 reference_inspection.apparatus_review.starter。**由 Agent 填写，不要求用户制作 JSON。** 只要图上能确认，就补足下面的部件、端口、样式，保留原 source 和 sha256，暂存为 plan.json。图中缺少决定方向的证据时只核实那个问题。复杂遮挡、透明器件、非平面投影不压扁成方框，改用[原有的审阅场景](figure-reconstruction.md)与[装置部件](apparatus-detail.md)，不要承诺此移动命令能编辑任意场景。

以下只示意 starter 里的 apparatus_map 字段，尺寸必须与参考文件对应。

```json
{"schema":"apparatus-map-v1","width":800,"height":450,
 "nodes":[
  {"id":"tank","label":"Tank","box":[70,110,160,100],"fill":"F2F7FA",
   "details":[{"id":"level","points":[[0.1,0.8],[0.9,0.8]],"stroke":"13776A"}]},
  {"id":"p","label":"Pump","shape":"ellipse","box":[470,110,140,100]}],
 "links":[
  {"id":"supply","from":"tank","to":"p","source_port":"right","target_port":"left","color":"244350"},
  {"id":"return","from":"p","to":"tank","role":"recycle","source_port":"bottom","target_port":"bottom","via":[[540,340],[150,340]],"color":"13776A"}]}
```

- box 为原图像素左上 x、y、宽、高。shape 为 rect、roundRect、ellipse 或 diamond；可指定 fill、stroke、text_color（六位 RGB），font_pt、width_pt。details 是框内归一化坐标的原生笔画，有填色时闭合，留出文字空间。图中各 id 唯一。
- 端口为 left/right/top/bottom；via 依流向写原图折点，不写首末端。外部标记单列为节点，通过无箭头的 leader 连接。只认出箭头时记为 directed（默认），不推断输运；只表示无向连接时显式用 association。已知具体含义时可用 flow、recycle、electric、signal，箭头在 to 端；没有依据不得把普通接线补成电流方向。
- 把 `--source plan.json` 加到第一条命令，仍以原图作第一个源，换新目录。核查待审结果后，才交付用户。
