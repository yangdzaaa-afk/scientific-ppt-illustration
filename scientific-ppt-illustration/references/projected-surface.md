# 参考图中的斜视颗粒表面

没有 CIF/XYZ，也不希望把参考图嵌入 PPT 时，可以从**看得见的颗粒位置**重建屏幕投影。使用扩展 Scene IR 的 `projected_surface`，把顶面、侧壁、护边分别组织成对象，按遮挡关系从后到前排列；不从颗粒颜色推断元素、氧化态、真实晶格、键合或样品身份。需要原子坐标与晶胞时使用 `periodic_structure`。

只需一个简单斜面时，四个角是远排起点、远排终点、近排终点、近排起点的**中心**，不是外轮廓。行间双线性插值是固定视角绘图布局，不是摄影机标定。每行的 `sites` 決定数量与配色，顺序为逻辑列从左至右，不局限于等长各行。

```json
{"id":"coating","type":"projected_surface","geometry":{
  "corners":[[52,35],[160,44],[187,86],[27,75]],
  "radii":[18,12],"palette":{"support":"718994","accent":"D5AC63"},
  "rows":[
    {"sites":["support","support","accent","support"]},
    {"v":0.48,"span":[-0.08,0.92],"sites":["accent","support","support","accent","support"]},
    {"sites":["support","accent","support","support"],"radii":[20,15],"offsets":{"1":[1.5,-0.5]}}
  ],
  "material":{"material":"ceramic","roughness":0.55,"edge_darkening":0.45},
  "appearance":{"light_from":[-0.6,-0.8],"gloss":true,"rim_fraction":0.01}
}}
```

- 顶面和原子簇的屏幕上方不一定是顶层。在选择窗格和实际渲染中检查**哪一排压住哪一排**。数组先绘远排、末绘近排；这个顺序可以与屏幕 y 顺序不同。行内 `reverse:true` 反转绘制顺序而不改变逻辑列编号。保留语义列而不强行“按列成组”，避免跨行成组改掉遮挡。
- 对不严格共面的侧壁/前沿，省略 `corners`，每行用 `start:[x,y],end:[x,y]` 两个实测端点；这时不能混用 `v/span`。 `radii:[rx,ry]` 是屏幕水平/竖直半径，行内可覆盖。可选 `offsets` 只修正该行个别已观察到的中心（键为 0 起的列序号，值为场景坐标偏移）。不需要猜成原子结构或对遮住的点做科研断言。
- 同一面共享指向光源的二维方向与 `projected_gloss` 材质配方。密集后排可关闭独立高光以减少对象；粗糙度、反光、色标及可选第二光带见[球体材质](sphere-material.md)。极深投影视图、相交真实实体、连续光线追踪，请用适当的真三维路径，不要宣称本方法可求解。
- 新生成的原生组 `coating/row-2`、`coating/row-2/site-3` 保存 1 起的逻辑行列号和 palette_key。要将某种材料批量调色而不改高光、其他行和用户手改件，先看 inventory；例如 `batch_edit.select={"within_semantic_id":"coating","role":"body","metadata":{"palette_key":"accent"}}`、`expected=4`、`set={"gradient_stops":[{"index":4,"rgb":"BE9258"}]}`。组或图层改显示名不影响该选择。用与实际 inventory 相符的 expected，别改成任意匹配。
- 一个阴影或包层可作为单独可编辑对象置于后方；有独立前沿装饰时要在侧壁之后绘制，核对是否遮住底部圆球。仅在真实出图后验收图层顺序、留白和色差；形状数量不能替代预览检查。

### 作者原图是纯色站点时

如果每个站点在参考图中只是一个不透明的纯色椭圆，而行、列和遮挡顺序也要保留，请在审定的 `projected_surface.geometry` 中明确写 `"appearance":{"mode":"flat"}`（可同时写 `"gloss":false`）。沿用同一套作者确认的 `rows`、`radii`、`palette`、角点或逐行起止点；不要再给 `material`、光向、反光或轮缘选项。它不会从图片补出被遮完全的站点，也不表示实际晶格或三维球半径。单写旧的 `gloss:false` 只是取消独立高光，仍是材质渐变，不会自动变成纯色。

例如，`按参考图原样重建为可编辑原生 PPT，保留表面位点阵列、纯色椭圆和原有配色，不要增加高光。` 图片单独提供只供查看；要生成保留逻辑行列的阵列，另附含该图 SHA 和上述几何的审定参考方案。结果中每一站仍是原生组，只有一个实色椭圆 `/ body`。需要仅改数据显示颜色，可用已有组内填充入口，如 `把第1页组“coating/row-2/site-3”内的形状“coating/row-2/site-3 / body”的填充色改为#B17D52，其余对象保持不变。` 同色站点与 source palette_key 不变；这不改数据、位点身份、源方案或全系列配色。
