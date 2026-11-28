# DrawingML 实现约定

以 python-pptx 创建包、页、对象和文本；lxml/OOXML 负责其高级接口未覆盖的功能。保留原始 PPTX 的关系文件、内容类型和资源引用。不要仅复制跨文件的 rId，必须迁移目标资源并重新建立关系。

- 单位：1 pt=12700 EMU，1 inch=914400 EMU，角度=度×60000；百分比=百分数×1000。渐变 stop 使用合法位置，alpha 为不透明度。
- `p:spPr` 顺序：xfrm → prstGeom 或 custGeom（二选一）→ fill → ln → effectLst/effectDag → scene3d → sp3d → extLst。不得重复互斥元素。
- `a:custGeom`：avLst、gdLst、ahLst、cxnLst、rect、pathLst；path 的 w/h 是本地坐标范围而非 EMU。多子路径同一复合轮廓；曲线使用 `a:cubicBezTo`/`a:quadBezTo`。
- `a:scene3d`：camera、lightRig；`a:sp3d`：extrusionH、prstMaterial、bevelT、bevelB、extrusionClr 等。camera/lightRig 的枚举值应采用规范允许值，不能将任意字符串写入 XML。原生 3D 不是全局三维相机。
- `a:gradFill`：gsLst 和 lin/path；`a:solidFill` 下 srgbClr 可带 alpha。主题色需结合 theme 与 lumMod/lumOff 等变换判断实际颜色。
- `a:blipFill` 可将纹理装入形状，仍可编辑容器。`a:effectLst` 可设置软边、内/外阴影等。只有实际资源可访问且授权适当时才用图片。
- 语义分组和命名：整机 / 腔体 / 连接件 / 电极 / 光学层等；不要将所有对象合为单一位图。用户要编辑时可进入组或取消组合。
- 生成后检查 ZIP 完整性、XML 可解析性、重复对象 ID、图片关系、对象数量、可见结果。审计脚本不等价于完整 ECMA-376 schema 校验。

`scripts/drawingml.py` 集中维护相机、材质、光照和光照方向允许值，生成器与审计共用。`native3d()` 在修改对象前校验枚举、有限数值、两项倒角及三项旋转角，错误输入不应破坏已有三维效果。边界框检查只覆盖顶层未旋转对象；组内坐标、三维投影外扩和视觉遮挡必须实际检查。

新建形状默认写空 `a:effectLst`，同时将 `p:style/a:effectRef/@idx` 设为 `0`，避免从模板主题继承未请求的阴影。仅写空 effectLst 在本机 LibreOffice 中仍可能显示主题阴影。需要阴影时显式设置对应形状的效果，再实际渲染。

允许值依据 Microsoft Open XML SDK 官方定义：
- [PresetCameraValues](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.presetcameravalues)
- [PresetMaterialTypeValues](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.presetmaterialtypevalues)
- [LightRigValues](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.lightrigvalues)
- [LightRigDirectionValues](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.lightrigdirectionvalues)
- 分组使用 [python-pptx Shapes API](https://python-pptx.readthedocs.io/en/latest/api/shapes.html)。
