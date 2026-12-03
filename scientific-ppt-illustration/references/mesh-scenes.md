# 多网格共同相机与面片排序

把几个不透明曲面放在同一空间中，并让面片从远到近共同排序时，使用 `spatial_geometry.MeshLayer` 和 `draw_mesh_scene()`。它适合正负等值面、多个分离材料网格或其他固定视角科研结构。输入必须是已有的 `Mesh`；该模块不读取科学文件，也不推测颜色的物理意义。

```python
from spatial_geometry import Camera, MeshLayer, draw_mesh_scene

# positive_mesh / negative_mesh 来自已确认来源的独立网格。
layers = (
    MeshLayer('Positive level', positive_mesh, 'B35D49'),
    MeshLayer('Negative level', negative_mesh, '4D7B9C'),
)
group = draw_mesh_scene(canvas, 'Signed surfaces', layers,
                        Camera(origin=(400, 300), scale=40),
                        max_shapes=5000, max_faces=100000)
```

`MeshLayer(name, mesh, fill='AAB8C4')` 是冻结记录。名称须非空且可编码为 XML，颜色须为六位 RGB（允许一个前导 `#`）。同一场景中的层名称必须唯一。透明、纹理、图片与渐变填充不在这个接口范围内。

`draw_mesh_scene(canvas, name, layers, camera, *, light=(-1,1,2), ambient=.35, cull_backfaces=True, max_shapes=5000, seam_width=.4, max_layers=32, max_faces=100000)` 使用一个共同的 `Camera`、光源与环境明暗参数。所有层的可见面根据相机坐标的平均深度共同从远到近排列。每个面保留 `场景名 / 层名 / face 索引`，便于选择窗格和程序检索；返回一个语义场景组。它不会给每层建立独立的嵌套组，因为多个层的面片可能需要交错，独立组会使整组的前后顺序覆盖这种关系。

三项正整数预算各自限制输入层数、输入面数和输出对象数。`max_shapes` 包含外层场景组；`max_faces` 统计全部输入面，包括稍后剔除的背面；`max_layers` 在读取迭代输入时也生效，因此无限生成器会及时拒绝。超预算不会静默删减网格，也不会只画一部分曲面。不能显示的空场景明确报错，某一层完全不可见则不会强制保留空组。

参数、颜色、所有投影坐标、DrawingML EMU 范围、局部路径精度及最终组合跨度在添加对象前检查。绘制或分组发生异常时，只移除本次新建的顶层元素，保留原有对象及其 XML 引用。这里只构造新图形，不允许回调修改用户对象。

当前实现采用平面 Lambert 明暗、背面剔除、透视近裁剪和平均深度的画家排序。适用范围是不存在深度循环且面片深度关系明确的不相交不透明曲面。它不提供相交多边形切分、循环遮挡求解、透明体排序、投影阴影或精确隐藏面消除。两个完整曲面分别调用 `draw_mesh()` 不能获得同样的跨曲面面片交错；`draw_mesh_scene()` 也不能把任意相交网格变成可靠的 CAD 渲染器。

`seam_width` 为同填充色的细描边，采用 Canvas 逻辑 px（90 px/in），范围 0–0.5；默认 0.4 可减轻不透明面之间的细白缝。边缘可能扩展至半个描边宽度，应在目标出版尺寸实际检查。固定视角输出均是原生二维路径，可编辑性取决于场景的命名与分组，不能称为 PPT 内可旋转三维实体。

测试覆盖跨层的实际形状排序、背面剔除、近裁剪、预算、无限迭代输入、显示精度和溢出拒绝、绘制/分组失败回滚，以及 PPTX 保存重开与原生结构审计。实际显示和其他 PowerPoint 平台仍须用对应的渲染记录验证。
