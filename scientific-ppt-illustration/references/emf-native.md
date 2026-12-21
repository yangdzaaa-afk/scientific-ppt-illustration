# 将受支持的 EMF 轮廓转换为 PowerPoint 原生路径

适用于原理图轮廓、键线和已转曲的标记。需要继续编辑 Origin 数据、化学结构或分子连接关系时，保留 OLE 原件及其预览。转换结果只供路径编辑。原图不动，先检查每个图元与原始科研含义。

~~~powershell
python scripts/emf_native.py molecule.emf new-directory
~~~

新目录中的 `figure.pptx` 为原生形状组。`figure.scene.json` 保存可重新编译的场景、EMF SHA-256、物理图框、页面放大倍数和源记录标记。对象元数据 `source_id` 以 `emr-` 加原记录序号表示，头记录从 1 起算。一个填充或描边记录可能生成多个对象。Python 可用 `emf_native.import_emf(data)` 仅解析验证并返回场景。

- 限标准无扩展内容的 88、100 或 108 字节 EMF 头、正物理图框、方形参考像素和 MM_TEXT 坐标。支持实色画笔与画刷、黑白或空库存对象、矩形、椭圆、折线、多边形、MoveTo、LineTo、PolyBezierTo 和显式路径内的轮廓填充与描边。超出预算或遇到未知记录、字符、位图、变换、复杂画笔、EMF+ 等情况停止整个转换。当前预算为 1 MB、2 万条记录、500 个绘制图元，另受严格 SVG 和场景复杂度预算限制。
- 转换复用 `svg_import.py` 和场景编译器。ALTERNATE 填充通过已有轮廓后端和整页裁剪保留孔洞，需 `requirements-geometry.txt` 所列几何库。曲线采样、GDI 边界像素、圆头连接和 Office 路径量化可造成视觉差异。短边不足一英寸时等比放大画布，放入论文图稿时用 `metadata.emf.frame_mm` 恢复目标尺寸。对照源图检查空心字形、楔线、键线端点、图层和最终印刷线宽。已转曲的文字不会自动恢复为可编辑文本。
