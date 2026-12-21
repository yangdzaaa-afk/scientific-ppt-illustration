# 三维结构与场混合绘图作品库

这些文件由当前仓库代码在 Windows、Python 3.13、PyVista 0.48.4 和 VTK 9.6.2 环境中生成。它们用于验证绘图能力和编辑边界，不能被解释为新的实验或计算结果。

| 样本 | 后端 | 内容 | 科学来源与边界 |
| --- | --- | --- | --- |
| [periodic-crystal-vesta.png](periodic-crystal-vesta.png) | VTK | 显式 P1 Si/O 周期结构、晶胞、a/b/c 轴、位点标签和两条显式连接 | 仓库内合成 POSCAR fixture。没有对称性或距离成键推断 |
| [coordination-polyhedron-vtk.png](coordination-polyhedron-vtk.png) | VTK | 调用者声明顶点和面片的配位多面体 | 几何示例，不代表特定晶体的测量配位环境 |
| [adsorption-typed-vtk.png](adsorption-typed-vtk.png) | VTK | support/site/adsorbate 以及 surface bond、coordination、weak contact | 显式示意构型。连接类型由输入声明 |
| [mixed-structure-scalar-field.png](mixed-structure-scalar-field.png) | VTK | 原子、显式连接和 Cube 等值面同场渲染 | 合成标量场回归样本，未标注为 HOMO/LUMO、密度或静电势 |
| [benzaldehyde-rendered-vtk.png](benzaldehyde-rendered-vtk.png) | VTK | 苯甲醛真实结构记录的球棍图 | 仓库 fixture，结构和键表经 `StructureData` 校验 |
| [benzaldehyde-native.pptx](benzaldehyde-native.pptx) | Native PPT | 苯甲醛独立原子、键和可编辑文字 | 原生组按比例居中。已在 Windows PowerPoint 导出、另存并重开，随后再次[按编号改变单个原子颜色](../../../references/local-editing.md)。 |
| [tio2-rutile-cod9004141-vtk.png](tio2-rutile-cod9004141-vtk.png) | VTK | 真实金红石 TiO₂ 晶体的 2×2×2 周期显示、VESTA 元素色和晶胞 | COD 9004141，Meagher and Lager, *Canadian Mineralogist* 17 (1979), 77–85。按 CIF 列出的对称操作显式展开。未输入或推断化学键，原图是单一 PNG 对象。 |

## 复现

```powershell
& D:\Python\Python313\python.exe -m pytest scientific-ppt-illustration/tests/test_rendered_structures.py scientific-ppt-illustration/tests/test_rendered_scientific_3d.py -q
```

VTK 图像中的结构主体在 PPT 中作为一个图片对象。文字、箭头、图例和外围面板可以保持原生编辑。需要逐原子或逐键修改时，使用 Native 后端。`rendered_scientific_3d` 的 `orbital`、`scalar_field` 和 `isosurface` 仅代表显示层名称，物理解释必须由调用者提供。

COD 条目缺少显式 `_atom_site_type_symbol` 和 `_atom_site_occupancy`，示例按 CIF 的全占位缺省值 `1.0` 补齐类型和占位，并移除了不影响坐标几何的各向异性位移参数。原始下载文件只用于本地渲染，没有随项目复制，来源 URL 与文献引文保存在清单中。COD 要求注明原始期刊文献。
