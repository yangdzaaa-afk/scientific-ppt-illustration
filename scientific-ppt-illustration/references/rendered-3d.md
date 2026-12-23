# 高质量三维结构渲染

PyVista/VTK 是可选后端。普通 PPT 原生绘图不导入这组依赖。先准备经过现有结构校验的 `StructureData` JSON，然后运行：

```powershell
python scripts/render_structure.py molecule.json --mode native --chemistry organic --pptx editable.pptx
python scripts/render_structure.py molecule.json --out molecule.png --style chem3d --model ball-stick --chemistry organic
python scripts/render_structure.py molecule.json --out molecule.png --style vesta --model spacefill --pptx molecule-hybrid.pptx --label "Molecular structure"
```

`ball-stick` 使用解析球面和有限圆柱键，具有真实三维法线、光照、深度缓冲、默认 Phong 着色和可选 SSAO。显式指定 metallic 或 roughness 可启用 PBR。`licorice` 使用较细球和键。`spacefill` 按较大的显式显示半径绘制原子球，允许不同原子球重叠，且不绘制键。所有显示半径均是绘图控制，不是实测原子半径。PNG 默认使用不透明白底，避免图片查看器或 PowerPoint 把透明区域显示成黑色。需要透明背景时显式加入 `--transparent`。拓扑、坐标和来源指纹来自结构记录，不进行键推断、优化或实验结构预测。

有机单分子请显式指定 --chemistry organic，配位和周期片段分别可选 coordination 和 periodic。省略时只校验结构记录。Native 命令只支持球棍。两种后端按键的投影长度筛选视角，优先避免多重键正对镜头。渲染图的多重键投影短于或等于两球半径之和时拒绝输出，间隙不足 1.5 像素时在 warnings 中提示。复杂遮挡仍需目视检查。

球棍和细棍多重键严格使用输入记录中的 `order`。双键和三键分别生成两根和三根圆柱，环内双键会向环质心方向偏移，并保持可见的平行杆间距。这个环内布局只改变显示几何，不改变原子坐标、键级或芳香性判断。非环多重键使用对称平行杆。Native `cylinder_bonds` 与 PyVista 后端共用同一套规则，因此同一结构的双键表达不会因输出后端而改变语义。

`spacefill` 使用结构风格表中的完整范德华半径，允许相邻原子球重叠。缺少范德华半径的元素会明确报错，避免回退到共价半径后产生含义错误的空间填充图。球棍和细棍继续使用共价或 VESTA 显示半径。Scene IR 的 `rendered_structure` 类型可以把这类高质量分子图和原生文字、箭头组合在同一张 PPT 中，图片内部的原子和化学键仍按图片编辑边界处理。

Gaussian Cube 标量场可使用 `rendered_fields.cube_surfaces` 取得 PyVista 等值面，或使用 `render_cube_png` 输出 PNG。等值面使用 CubeData 的真实仿射世界坐标，支持多个正负 level、严格共注册的场相减和第二标量场着色。至少需要每个轴两个采样点。程序不把等值面自动称为 HOMO、LUMO、静电势或电荷密度，除非输入和调用者明确给出该语义。

结构与同网格标量场可通过 `render_scientific_3d_png` 组合。跨图比较时，在函数的 `camera` 参数或 Scene IR 的 `rendered_scientific_3d.geometry.camera` 中显式指定 `position`、`focal_point`、`up` 和 `parallel_scale`。前三项为三维向量，`parallel_scale` 是画面在世界坐标中的半高，使用 Å。需要局部窗口时，用 `CubeData.window(start, counts, periodic_axes=())` 选择原始采样点。起点与采样数使用从零开始的网格索引，给出的周期轴须与来源的网格约定一致。窗口保留完整仿射步长和来源指纹。联合渲染报告记录相机、等值、场单位与窗口。

PNG 是高质量栅格输出。Hybrid PPTX 将完整三维渲染作为一个可移动、缩放和裁切的图片对象，外围标签与其他图形仍是 PowerPoint 原生对象。分子内部原子和化学键不能在 PPT 内分别编辑。Scene IR 编译时可以继续携带源结构记录，但当前 PPT 图片对象不会把原子拆成独立编辑对象。Native 后端仍由 `ball_stick_scene`、`cylinder_bonds` 等现有模块负责。

Rendered 后端会按显示半径和颜色对原子进行 VTK glyph 批处理，减少大型结构的 actor 和球面网格分配。键仍按显式键级逐杆生成，以保留双键、三键和避障布局。当前没有对大规模键网络做统一的圆柱实例化缓存。

后端支持 `vesta`、`jmol`、`cpk`、`chem3d` 和 `soft_light` 样式。可选依赖安装方法为 `python -m pip install -r requirements-3d.txt`。Windows 无显示器时使用 VTK wheel 的 EGL/OSMesa 能力；是否可离屏运行取决于该机 VTK 构建和图形驱动。渲染失败会返回实际 VTK 异常，不会静默改用假三维图。

## 多层材质与光照

`rendered_scientific_3d` 在同一相机下渲染所有原子层、连接和等值面。给函数或 Scene IR 的 geometry 指定 `lighting={}` 开启共享的主光、补光、轮廓光及内存生成的线性环境贴图。每个 layer 的 `material` 可选 metal、brushed、ceramic、polymer、carbon、liquid、matte，也可同时指定 0 到 1 的 metallic 和 roughness。显式材质也会启用共享光照。未指定这两项的现有场景仍用原有照明。

~~~python
from rendered_scientific_3d import render_scientific_3d_png

layers = [
    {"kind":"atoms", "material":"metal",
     "atoms":[{"key":"site", "xyz":[0,0,0], "radius":0.5, "color":"CA7942"}]},
    {"kind":"atoms", "material":"ceramic",
     "atoms":[{"key":"support", "xyz":[0,0,-0.93], "radius":0.49, "color":"54738E"}]}
]
result = render_scientific_3d_png(layers, "sites.png",
    lighting={"key_from":[-0.6,0.8,1], "key":1.85, "fill":0.64, "rim":1.05, "environment":1.35})
~~~

- 相机坐标系内的 `key_from` 给出主光来向，四个强度系数均可设置为 0 到 5。金属度、粗糙度和光照是显示参数。透明度由 atom 或等值面上的 opacity 控制，未模拟折射。颜色用于材质反射，输出明暗会随照明改变。
- 不透明场景默认启用屏幕空间环境遮蔽 `ssao`。有透明层时改用 `depth_peeling` 并关闭 SSAO 以保留透明层。查看结果的 `lighting.notes` 和 `lighting.depth_peeling`，显卡不支持时检查透明前后次序。可单独设相应开关为 false。透明 PNG 背景与透明几何分别设置。
- 生成的 PNG 为 Rendered。将三维主体放进 PPT 并加原生标注时为 Hybrid。三维内部的单个原子改动需用原三维几何重渲染该主体。上例是展示几何，不含计算或实验数据。
