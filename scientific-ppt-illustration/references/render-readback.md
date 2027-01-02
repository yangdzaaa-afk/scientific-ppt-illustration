# 成图反读与局部修订

针对**容易被误读的科学关系**做一次独立核对。普通数据重绘、已给定分子结构、纯排版不加此流程。混合稿只审需要解释的示意部分。只读审稿到 assess 为止。

## 画前定事实，出图后再绑定对象

1. 按[科学设计](scientific-design.md#先核实再表达)核实对象、工况和关键关系。原图只能证明「原作者这样画了」。把**正确答案及对应依据**和**可以调整的视觉线索**分开。先写预期和不能变的关系；证据不足写 null，补查原始来源，不能按更好看的结果改答案。
2. 选最可能误读处和需要保留的邻近关系，各写一个中性问题。选项给出两种以上有意义的读法，不泄露正确答案。标注只说明对象身份，不能把题目答案写在图里当作几何验证。若只能凭图注或专业常识猜，记为不清楚。
3. 将已存单页原生示意图的对象号绑定到允许局部调整的线索。用 edit_native.read_inventory 查 shape_id，不用图层序号。每道题的 targets 只含可改外观的对象；空数组表示只观察，不能据此修改。颜色、线型本身编码科学含义时，不给对应修改权限。已有 Scene IR 的 view_basis、relation_basis、path_basis 按原值带入计划顶层，不能靠删除一项使检查过关。计划由执行者维护，不让使用者填表。

计划 plan.json 的最小结构（替换为实际依据、编号和问题）：

```json
{"mode":"create","checks":[
  {"question":"标记与边界的位置关系是什么？","choices":["内侧","外侧"],
   "expected":"内侧","basis":"设计剖面 A，第 3 层朝内","targets":[5]},
  {"question":"可见几个端点？","choices":["一个","两个","三个"],
   "expected":"两个","basis":"已核实的端点清单，条目 1 和 2","targets":[]}
]}
```

新绘用 create，普通还原用 reconstruct，明确要求照原样保留或受限的原图用 preserve。保留模式只报告疑点。不要用此命令改含宏、嵌入应用或多页整稿；用独立的原生示意页，最终组合后仍须按实际版面复看。只打开可信的本地文件。

## 统一入口

从 Skill 根目录运行。按顺序重复 --source。prepare 和 revise 默认用 LibreOffice 与 pdftoppm；使用 Windows PowerPoint 时两次都显式加 --allow-host。两次各写一个不存在的新目录，绝不覆盖原稿。

```sh
python scripts/scientific_ppt.py --execute --request "用户原话" --readback prepare --source figure.pptx --source plan.json --output v0
python scripts/scientific_ppt.py --execute --request "用户原话" --readback assess --source figure.pptx --source v0 --source first.json
python scripts/scientific_ppt.py --execute --request "用户原话" --readback revise --source figure.pptx --source v0 --source first.json --source edit.json --output v1
python scripts/scientific_ppt.py --execute --request "用户原话" --readback compare --source figure.pptx --source v0 --source first.json --source v1 --source second.json
```

- **独立反读**：prepare 后只让未见任务的独立读者看 v0/reader 内的 figure.png 和 questions.json，不给文件名线索、计划、讲解、旧版本或前一次意见。确认可分享的范围，脚本不会联网、调用模型或替读者作答。图不清楚选 ?。无法获得独立反读就保留待审状态，不代填通过。每次回答原样带回对应 review_id 和 image_sha256，answers 每题一项，如 `{"id":1,"answer":"?","cue":"只有轮廓，没有表示前后关系的遮挡线索"}`。核对依据是否真在图上；脚本不能鉴别读者是否独立或断言是否真实。
- **定位**：assess 将每条读法与冻结事实比对。verify_source 先补证据；review_native 先复核已保存的结构、视线或路径，不能用外观掩盖；review_targets 先核定可修改范围；preserve_and_report 不改稿。证据或原稿变化必须重新 prepare。
- **最小改动**：仅 revise_locally 时拟一份 edit.json，例如 `[{"slide":1,"shape_id":5,"opacity":45}]`。仅允许针对读错或看不清的目标调整不透明度（0–100）、填充色、线色和线宽。不得改文字、位移、连接、层序或其他对象。要改结构则回到设计核对，重新出稿，不继续叠补丁。
- **再读一次**：改后只给另一位独立读者 v1/reader。compare 重放局改并逐项核对包内容。像素确有改变、每个问题都读对且原生检查未报疑点，才建议采用 v1/candidate.pptx；否则保留原稿待改，不能把未解决的原稿当成合格稿。最后按目标尺寸确认线索、对比、图例、相邻面板和可编辑性，必要时用目标宿主重开。只交成品，工作记录另存。
