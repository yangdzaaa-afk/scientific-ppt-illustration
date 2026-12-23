# 从有标注的旧图重建可编辑科研示意

适用于只剩 PNG 或 JPEG 的装置图、反应流程与标注层。先核对来源、可复用范围、尺寸和方向，再对照原图确定轮廓、箭头和文字。按作者确认的标注生成原生对象。模糊处留待核实，不按像素猜测曲线数据、化学键、比例尺或显微结构。定量图请用原始数据和现有 Origin 流程。

~~~powershell
python scripts/figure_reconstruction.py inspect old.png
python scripts/figure_reconstruction.py build annotations.json rebuilt
# 需要按参考图重建时优先使用专用路由
python scripts/reference_reconstruction.py inspect old.png
python scripts/reference_reconstruction.py plan annotations.json plan.json
python scripts/reference_reconstruction.py build annotations.json rebuilt
~~~

第一条命令返回原图的 SHA-256 和像素尺寸。下面以 400 × 200 的示意图为例。使用实际指纹和原图坐标，输入路径相对于标注文件。

~~~json
{
  "source": "old.png",
  "sha256": "<inspect 输出的 sha256>",
  "width_mm": 90,
  "region_px": [0, 0, 400, 200],
  "objects": [
    {"id":"cell","kind":"rect","box_px":[12,15,376,170],"stroke":"315965","width_pt":0.8},
    {"id":"site","role":"catalyst","kind":"ellipse","box_px":[40,75,50,50],"fill":"CD762F"},
    {"id":"flow","kind":"path","path_px":[["M",100,100],["Q",150,60,230,100]],"arrow":true,"stroke":"287F85","width_pt":1.2},
    {"id":"product","kind":"label","box_px":[240,75,110,50],"text":"H_{2}O_{2}","size_pt":10,"bold":true}
  ]
}
~~~

- `region_px` 默认整图。`box_px` 和区域均按左、上、宽、高排列。所有坐标以完整原图左上角为原点，向右和向下为正，页面按 `width_mm` 等比缩放。字号和线宽使用最终页面上的磅值。
- `objects` 从底层到顶层。每项的 `id` 唯一，可加 `role`。路径支持 M、L、Q、C、Z 命令，填充轮廓需闭合，箭头使用开放路径。标签支持原生上下标和可选的六位 RGB `color`。
- 输出新目录中的 `figure.pptx` 和 `reconstruction.json`。第一页只有可编辑对象。报告保留原图指纹、像素区域、标注、形状 ID 和 PowerPoint 坐标。后续可用[局部编辑](local-editing.md)的 `semantic_id` 定位，如 `{"slide":1,"semantic_id":"site","fill_rgb":"A35A24"}`。
- 标注文件顶层可加 `"embed_reference": true`，在第二页隐藏原图，裁切视图与第一页对齐。该选项会把完整原始图像写入 PPTX，包含裁切区域之外的信息。仅在允许随稿保留原图时使用，默认关闭。交付前在 PowerPoint 中核对文字溢出、形状层次和箭头含义。对象与原图的对应由作者标注决定。
- 顶层可指定 `"delivery_mode":"Native"` 或 `"delivery_mode":"Hybrid"`，并用 `"require_split":true` 开启可拆分门禁。`Rendered` 不能用于这个重建入口。报告会列出原生对象、嵌入图片、未验证的视觉特征和 PowerPoint 验收状态。结构通过只说明对象和 ZIP 合法，不说明参考图的视觉相似度。
- 参考图包含三维材质、渐变、发光、纹理、复杂粒子或照片纹理时，必须在对象计划中明确这些组件的交付模式。入口不会把一组圆形、矩形和文字自动宣传为完整科学重建。需要高细节主体时使用 Hybrid，并保留可编辑的外围标注。
- 交付前运行 `python scripts/audit_pptx.py figure.pptx --delivery-mode Native --require-split --strict`。Windows 上可继续运行 `python scripts/powerpoint_visual_review.py figure.pptx --out visual-review.json`。PDF 导出通过后仍需人工确认视觉结果，报告不能伪造该步骤。
