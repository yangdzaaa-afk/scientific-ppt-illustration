# Scene IR 中的显式网格场景

`mesh_scene` 将已有 `Mesh / Camera / MeshLayer` 接入 `default_registry()`。JSON 只携带明确的顶点、面、层名和相机选项；不读取文件、不生成科学结构、不加载代码。一个网格场景输出一个原生 `p:grpSp`，内部每个可见面是可编辑的二维封闭路径。跨层面片共同排序，不按层分组。

```json
{
  "id": "surface",
  "type": "mesh_scene",
  "style": {"fill": "7298AB", "stroke": null},
  "geometry": {
    "layers": [{
      "name": "Patch",
      "vertices": [[0,0,0],[1,0,0],[0,1,0]],
      "faces": [[0,1,2]]
    }],
    "camera": {"origin": [300,250], "scale": 80, "azimuth": 0, "elevation": 0},
    "light": [-1,1,2],
    "ambient": 0.35,
    "seam_width": 0.2
  }
}
```

每层接受且仅接受 `name / vertices / faces / fill`。`name` 是 1–128 字符的 XML 安全非空名称，同一场景不能重名。顶点是三个数值字段，可引用已有参数或安全算术表达式；每轴绝对值不得超过 `1e9` 模型单位。面是 3–256 个不同的零基 JSON 整数索引，索引不接受表达式。沿用 `Mesh` 的非退化和平面性检查；非平面四边形须先三角化。绕序决定法向和背面剔除，输入方负责一致性，编译器不会自动修复。层没有额外的隐式模型变换。

每层 `fill` 可覆盖继承的 `style.fill`，颜色只接受六位 RGB（可带一个 `#`）。未设置层色时使用已求值的场景/父组/对象填充；透明色、空填充和渐变不能用作该层颜色。所有层均显式给出 RGB 时可以覆盖父级其他填充。`style.stroke` 必须为 null；缝隙处理由 `seam_width` 控制，始终采用面片明暗处理后的同色描边。通用字号/文本色/线宽不改变网格，显式 line_cap/line_join/miter_limit 仍按扩展生成器边界拒绝。

`camera` 仅接受 `projection / azimuth / elevation / origin / scale / focal_distance / near`，默认值沿用 `Camera`：orthographic、35°、25°、[0,0]、1、600、1。除 projection 枚举外均可引用参数。世界 Y 向上，相机正深度向观察者，`scale` 为每模型单位的逻辑 px。透视观察者位于 `focal_distance`，距观察者不大于 `near` 的部分裁掉，跨近裁面的多边形可增加顶点。

对象及父组的 `transform.translate:[x,y] / scale:s` 是**投影之后的页面变换**：相机 origin 经过 context.point、相机 scale 乘累计 s，缝线宽也乘 s。顶点、光源方向、角度、focal_distance 和 near 保留模型空间数值，不随页面变换改变。没有非均匀缩放、旋转或从 JSON 指定任意三维变换。最终 seam_width 仍须为 0–0.5 px；放大对象时可降低原始 seam_width，或用 0 关闭。camera.scale 单独调节投影大小，不调节缝线宽。

几何额外接受 `light`（三值非零向量）、`ambient`（0–1）、`cull_backfaces`（严格布尔）、`seam_width`（默认 0.4），以及正整数预算 `max_layers / max_vertices / max_faces / max_shapes / max_path_commands`。预算可引用整数值表达式，只能降低以下上限：32 层、100000 顶点、100000 输入面、5000 输出形状、20000 路径命令；另有 400000 输入索引总上限。全部层合计，输出形状包括网格场景外组。近裁剪后的 M/L/Z 命令才计入输出路径预算，所有输入面（包括背面和裁掉的面）计入输入面预算。SceneCompiler 全局预算仍会进一步限制、合计多个网格对象、父组及连接符。

prepare 不创建 Canvas；先检查全部输入数组预算，复用内核的颜色、相机、光照、投影、EMU 范围、局部精度和组合跨度预检，再返回冻结的排序路径。不能显示的空场景报错。投影面片任一非零轴跨度小于 Canvas 的 0.1 px 路径 viewport 时明确拒绝，防止声明布局边界与实际输出缩放不符。输出名称为 `对象 id / 层名 / face 索引`，对象组保存 Scene IR 语义元数据。emit 只添加本场景的新组，沿用内核失败回滚；编译器还校验前序对象未被更改或重组。

布局 bounds 是所有可见投影面的 left/top/right/bottom，不含缝线的半线宽，也不描述三维体积。根对象 layout 引用网格或网格根绑定其他对象时，编译器会在平移后的 context 中第二次 prepare；顶点和相机模型参数不变，路径及 bounds 同量平移。固定输入和上下文确定性地产生相同 payload，不缓存或改写原始 JSON。

排序为各面相机坐标的平均深度，沿用 centroid painter order。它不切分相交多边形，不解决循环遮挡、透明体精确可见性、投影阴影或精确隐藏面消除。适合深度关系明确的不相交不透明曲面；不是可在 PowerPoint 中旋转的三维模型。

## 新增公共接口与兼容性

- `spatial_geometry.prepare_mesh_scene(layers,camera,**options)` 返回冻结 `PreparedMeshScene(faces,bounds,seam_width)`。`faces` 每项为 `(depth,layer_name,face_index,commands,shaded_rgb)`，commands 是元组，已按共同深度排序；只读 `shape_count/path_commands` 给出实际输出成本。
- `emit_mesh_scene(canvas,name,prepared)` 输出一个新语义组。`draw_mesh_scene()` 保留原参数和行为，内部改为 prepare + emit，并新增可选 `max_path_commands=None`。已有有效示例的形状和排序保持不变。
- `PreparationContext` 原三个位置参数保留；新增可选 `style=None / max_shapes=5000 / max_path_commands=20000`。编译器传入已求值且含累计线宽缩放的只读顶层 style 映射及全局预算。适配器应只读这些值。
- `PreparedGeometry(payload,bounds,path_commands=0)` 保留；新增可选 `shape_count=1`，必须是正整数，包含适配器自己输出的组及后代。编译器在 prepare 合计声明成本，输出阶段仍递归核对实际 shape 预算，兼容旧适配器默认声明。声明不是对不可信 Python 扩展的安全隔离。
- `scene_compiler.py` 仅增加 mesh 注册及上述必要资源/样式接口，其他绘图模块和既有示例未改。

## 集成案例与交接验证

`examples/scenes/mesh-polyhedra.json` 将八面体和四面体放在同一正交相机中，展示继承色、层覆盖色、参数坐标和锚点标签。`mesh-surface-patches.json` 用两个不相交的三角曲面片展示透视、层间深度参数与网格根锚点的二次 prepare。均为示意几何，没有晶体坐标或计算结果含义。

```bash
"$SKILL_PYTHON" -B examples/build_mesh_scene_benchmark.py --out-dir <新的目录>
"$SKILL_PYTHON" -B -m unittest discover -s tests -p 'test_scene_mesh.py' -v
```

基准另生成 separation=4.8 和 depth_gap=1.3 两个可见参数探针，共四个 PPTX、场景侧车、逐文件原生审计和清单。Python 保存重读与审计证明结构，不代表 PowerPoint 实机显示、编辑或保存重开已验证；清单对应项目保持 `not verified`，由集成会话检查。建议检查和移动的顶层组分别为 `particles` 与 `patches`，再选择一个带层名的内部 face 路径检查改色与独立编辑。
