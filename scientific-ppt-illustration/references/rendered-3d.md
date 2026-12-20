# 高质量三维结构渲染

PyVista/VTK 是可选后端。普通 PPT 原生绘图不导入这组依赖。先准备经过现有结构校验的 `StructureData` JSON，然后运行：

```powershell
python scripts/render_structure.py molecule.json --mode native --chemistry organic --pptx editable.pptx
python scripts/render_structure.py molecule.json --out molecule.png --style chem3d --model ball-stick --chemistry organic
python scripts/render_structure.py molecule.json --out molecule.png --style vesta --model spacefill --pptx molecule-hybrid.pptx --label "Molecular structure"
```

`ball-stick` 使用解析球面和有限圆柱键，具有真实三维法线、光照、深度缓冲、默认 Phong 着色和可选 SSAO。显式指定 metallic 或 roughness 可启用 PBR。`licorice` 使用较细球和键。`spacefill` 按较大的显式显示半径绘制原子球，允许不同原子球重叠，且不绘制键。所有显示半径均是绘图控制，不是实测原子半径。PNG 默认使用不透明白底，避免图片查看器或 PowerPoint 把透明区域显示成黑色。需要透明背景时显式加入 `--transparent`。拓扑、坐标和来源指纹来自结构记录，不进行键推断、优化或实验结构预测。

有机单分子请显式指定 --chemistry organic，配位和周期片段分别可选 coordination 和 periodic。省略时只校验结构记录。Native 命令只支持球棍。两种后端按键的投影长度筛选视角，优先避免多重键正对镜头。渲染图的多重键投影短于或等于两球半径之和时拒绝输出，间隙不足 1.5 像素时在 warnings 中提示。复杂遮挡仍需目视检查。

球棍和细棍多重键严格使用输入记录中的 `order`。双键和三键分别生成两根和三根圆柱，环内双键会把一根杆沿环质心方向布置，并保证杆心距超过直径以保持可见的平行杆。这个环内布局只改变显示几何，不改变原子坐标、键级或芳香性判断。非环多重键使用对称平行杆。Native `cylinder_bonds` 与 PyVista 后端共用同一套规则，因此同一结构的双键表达不会因输出后端而改变语义。

PNG 是高质量栅格输出。Hybrid PPTX 将完整三维渲染作为一个可移动、缩放和裁切的图片对象，外围标签与其他图形仍是 PowerPoint 原生对象。分子内部原子和化学键不能在 PPT 内分别编辑。Native 后端仍由 `ball_stick_scene`、`cylinder_bonds` 等现有模块负责。

后端支持 `vesta`、`jmol`、`cpk`、`chem3d` 和 `soft_light` 样式。可选依赖安装方法为 `python -m pip install -r requirements-3d.txt`。Windows 无显示器时使用 VTK wheel 的 EGL/OSMesa 能力；是否可离屏运行取决于该机 VTK 构建和图形驱动。渲染失败会返回实际 VTK 异常，不会静默改用假三维图。
