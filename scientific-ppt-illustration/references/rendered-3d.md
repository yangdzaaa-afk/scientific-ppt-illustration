# 高质量三维结构渲染

PyVista/VTK 是可选后端。普通 PPT 原生绘图不导入这组依赖。先准备经过现有结构校验的 `StructureData` JSON，然后运行：

```powershell
python scripts/render_structure.py molecule.json --out molecule.png --style chem3d --model ball-stick
python scripts/render_structure.py molecule.json --out molecule.png --style vesta --model spacefill --pptx molecule-hybrid.pptx --label "Molecular structure"
```

`ball-stick` 使用解析球面和有限圆柱键，具有真实三维法线、光照、深度缓冲、PBR 材质和可选 SSAO。`licorice` 使用较细球和键。`spacefill` 按较大的显式显示半径绘制原子球，允许不同原子球重叠，且不绘制键。所有显示半径均是绘图控制，不是实测原子半径。PNG 默认使用不透明白底，避免图片查看器或 PowerPoint 把透明区域显示成黑色。需要透明背景时显式加入 `--transparent`。拓扑、坐标和来源指纹来自结构记录，不进行键推断、优化或实验结构预测。

PNG 是高质量栅格输出。Hybrid PPTX 将完整三维渲染作为一个可移动、缩放和裁切的图片对象，外围标签与其他图形仍是 PowerPoint 原生对象。分子内部原子和化学键不能在 PPT 内分别编辑。Native 后端仍由 `ball_stick_scene`、`cylinder_bonds` 等现有模块负责。

后端支持 `vesta`、`jmol`、`cpk`、`chem3d` 和 `soft_light` 样式。可选依赖安装方法为 `python -m pip install -r requirements-3d.txt`。Windows 无显示器时使用 VTK wheel 的 EGL/OSMesa 能力；是否可离屏运行取决于该机 VTK 构建和图形驱动。渲染失败会返回实际 VTK 异常，不会静默改用假三维图。
