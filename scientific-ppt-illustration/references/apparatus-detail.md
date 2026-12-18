# 装置局部与机理证据

从 [可编辑示例](../examples/apparatus_detail_demo.py) 复用所需部件。运行 `python examples/apparatus_detail_demo.py output.pptx`。示例使用示意尺寸与虚构索引，不作为实际制备步骤、操作参数或论文证据。

- `titanium_mesh` 用暗灰金属高光和奇偶交替的经纬遮挡。pitch 是网距，gauge 是丝径，skew 调整斜视方向。按材质分成九个原生路径，避免每个交点都生成一组形状。
- `liquid_glass` 将后壁、液体、前壁和弯月面依次叠放。level 为液高比例，不表示体积。返回的 surface 和 mouth 是中心线锚点。
- `quartz_furnace` 是纵向局部剖视，石英管、样品舟、陶瓷层和加热元件可独立编辑。用 inlet、outlet 和 boat 锚点接管或标注。具体密封和支撑结构以实物图纸为准。
- `evidence_arrow` 用实线、虚线、点线区分 experiment、calculation 和 proposed。次级路径设 secondary=True。前两类必须给出可追溯的 reference，写入箭头替代文字和对象属性，正文可见索引也要对应。仅有推测时用 proposed。图稿交付前逐一核对证据和因果方向。
