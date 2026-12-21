# 跨模块科研图的组合验收

`examples/build_integrated_scientific_figure.py` 创建“分级催化界面传递”的作者声明概念图。它同时使用空间板壁、带真实开窗的材质/晶界支撑面、斜视解析曲面、参数位点及外法线偏移、自动标签、保护参数文字的规划和 C1 箭头。示例不是实验器件模型，也不推断真实晶向、原子、化学键或反应路径。

```sh
<geometry-python> -B examples/build_integrated_scientific_figure.py --out-dir <new-directory>
<geometry-python> -B examples/build_integrated_scientific_figure.py --inputs source-inputs.json --out-dir <new-variant-directory>
```

`source-inputs.json` 保留 tube、camera、平台、开窗、光向、晶界和功能点 `(u,v)`。改变尺寸或相机后从同一源重算，不需要手动同步几个轮廓副本。

| 共用来源 | 实际消费者 |
| --- | --- |
| 世界平台的 outer/inner rings | 投影 top、mesh 墙面、真开窗、`visual_region` 材质与晶界、规划障碍 |
| 同一 `ObliqueTube` 与 `Camera` | 原生 shared-grid-cover 曲面、SurfaceMap 世界位点/法线、位点与 tether、规划轮廓 |
| 完成准备的材料域与曲面轮廓 | 不重复绘制实体的 `curve_arrow_scene` 障碍集合；墙和可见描边扩展纳入保护 |
| 自动标签的实测字体保护框及普通标题/参数框 | 引线和完整箭杆/head 规划；避免参数文字只在绘制后添加 |
| 表面和完整界面的包络 | 接触头尖与自由空间出口端口；source 端保持无豁免约定 |

本例对凸不透明管体使用包含全部原生 cubic 的控制凸包作保守路由轮廓，保留斜视边界，没有用 bbox 代替主体。它会牺牲部分可用净空，不能当任意非凸曲面的精确区域。表面标记是调用者声明的可见侧 UV 点；面朝向不等于任意场景遮挡证明。带孔支撑 top 的 plan 暴露实际序列化轮廓；板壁由同一世界环投影，规划合并其可见实体。

一个例子专属 `analytic_scaffold` adapter 把解析曲面与位点放入同一 SceneCompiler；它不加入默认 registry。已有 `visual_region`、`mesh_scene`、`curve_arrow_scene` 保持各自合同。箭头 source/target 的科学关系由本例作者声明；自动规划只负责布局及完整实体净空。

## 文章级混合后端复现

`python examples/build_publication_figure.py --out-dir <new-directory>` 会从维护中的公开作品库组合一页双栏 Figure。示例同时放入 COD TiO₂ 晶体、周期性 Native PPT、显式吸附渲染、Native 分子组图和 Cube 标量场。请求使用统一出版风格和固定毫米画幅，Native 面板保持形状可编辑，Rendered 面板保持单个 PNG 的编辑边界。源文件、颜色和科学含义来自各自作品库记录，组合脚本只负责组版。

独立最终 XML oracle 检查 SurfaceMap 之外的三角/投影公式、实际位点中心、平台/板壁的独立源投影，并用4096个角向采样核对实际曲面主体与近端面；另检查实际文本框、完整引线、shaft/head 与主体的净空和指定终端接触，将实际形状/命令成本与编译声明对照。解析相切方程的残差单独记录为源证据，不冒充实际输出接触检查。移动 support、主体或端面，删除板壁或端面的负例必须使 oracle 失败。密集采样是有限检查，不是全连续几何的严格误差界。

两组尺寸/相机/晶界间距参数用于传播验证，沿用同一生成器和接口。PowerPoint 的实际图面、原生编辑及保存重开结果见[第九轮组合验收](../assets/validation/round9-integrated-figure-macos.json)；可直接查看的文件和预览见[作品图册](figure-gallery.md)。手工移动对象仍是静态修改，不能据此宣称参数、附着点或路线实时重排。
