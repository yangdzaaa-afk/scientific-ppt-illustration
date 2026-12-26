# 原生球体：在新文件上连续改基色

本选项针对**新生成**的一页场景。在原始 Scene IR 编译时把实际输出的完整 SpherePlan、配色系数及原生对象记录嵌入 PPTX。除了小份元数据，它不改变画风，也不把球、键或整图变成图片。普通场景编译不启用它。文件不需要另带计划 JSON。

```bash
python scripts/scientific_ppt.py --brief --execute --request '将场景JSON编译为支持跨环境球体改色的原生PPTX' --source scene.json --output issued.pptx
python scripts/scientific_ppt.py --brief --request '把第1页球体“Oblique-metal”的基色改为 #06D7B1' --source issued.pptx
python scripts/scientific_ppt.py --brief --execute --request '把第1页球体“Oblique-metal”的基色改为 #06D7B1' --source issued.pptx --output revised.pptx
# 球棍图：用分子原生对象的唯一名称/场景 ID 和结构里的原子编号，而非 PPT 对象序号：
python scripts/scientific_ppt.py --brief --execute --request '把第1页“Water-model”内编号1原子的基色改为 #FE014C' --source revised-water.pptx --output next-water.pptx
```

只读 brief 给出已绑定对象、当前基色、原始与拟选完整计划摘要。执行把结果写到新文件；下次以这份新文件为输入。每次只改整颗球的基色及对应着色记录，保留原光照、投影、材质、原生网格/路径、渐变位置与透明度、绘制顺序、键和其它对象。它不改元素种类，也不改原始科学数据或 Scene IR。

* 支持顶层协同光照球体，以及一页 Scene IR 原生球棍/圆柱键内的球。不授权任意既有渐变、Office 原生金属预设、平面 projected-gloss 或嵌套/手画球。每次最多 16 个拥有者、32 颗球，原始记录上限 2 MB、压缩上限 512 KB；超限拒绝，不降质替代。
* 所选球所在组必须保留原布局、备注标记、透明度、层、键与深度关系。外部装饰对象的局部修改可以保留；增删或重排顶层对象、改页尺寸、改所选分子里的几何/样式均会拒绝。不要移除隐藏的扩展数据：某些编辑器另存（实测 LibreOffice PPTX 另存）会删它。保留签发原件；丢失记录后请从可信原场景重新生成，而非给旧文件补盖标记。
* 内嵌摘要用于一致性校验，不是签名、作者证明或对恶意同步改写多个字段的保证。完整 CLI 仍需要安装正常发行包才能检查能力目录，但用这一约束编辑器改色不调用原几何生成器。没有保证任意 PowerPoint 版本打开再保存都保留扩展；实际 Windows PowerPoint UI 尚需单独验证。

## 从参考 PNG/JPEG 一次生成可再改色的原生 PPTX

不必把参考流程的 Scene IR 手动导出再另编译。将参考图交给代理时可说“按参考图重建为支持跨环境球体改色的原生PPTX”。单张图只能先检查；代理必须另有作者提供或审过的球体/成键几何，不能把像素解读为实验结构。保留参考哈希与原图路径，采用检查结果里的 `advanced_plan_template`；在**已审计划顶层**设置 `"portable_spheres": true`（与 `scene_ir` 并列）。这不是开启阴影/光泽的选项。仅支持 Native 来源绑定的高级场景；普通电路线稿、椭圆或 `projected_gloss` 不能为“可改色”偷偷换模型。

```bash
python scripts/scientific_ppt.py --brief --request '按参考图重建为支持跨环境球体改色的原生PPTX' --source reference.png --source reviewed.json
python scripts/scientific_ppt.py --brief --execute --request '按参考图重建为支持跨环境球体改色的原生PPTX' --source reference.png --source reviewed.json --output candidate
python scripts/scientific_ppt.py --brief --execute --request '把第1页“CO2-model”内编号2原子的基色改为 #D28420' --source candidate/figure.pptx --output revised.pptx
```

`reconstruction.json` 联系原图、实际已审计划、场景及这份候选 PPTX 的摘要；PPTX 内记录绑定已发出的原生场景与原始计划，不单独认证参考图或作者身份。通过可编辑性校验不代表视觉逼真度、化学解释或 PowerPoint 桌面验证合格。未启用时，参考工作流不添加此记录。

**区分旧稿、重签发新稿与测试证据。** 老式组备注记录 frame、material、source 及完整计划摘要，但不是完整 SpherePlan。PPT 的路径是舍入后的绘图坐标；即使基础颜色、各层名字、轮廓、光照输入都看似相同，也不足以授权替换。旧式的 atom_rgb 只有在当前生成器能精确复现该原子所存计划时才改色；同一旧分子的不同原子可以一部分可改、一部分被拒绝。明确要求跨环境改色时，未带原始签发记录的旧稿一律不冒充新签发件。

例如仓库已归档的 benzaldehyde-native.pptx 在这台 Linux 上，指定原子 5 的完整计划不能复现；从相同分子结构**另存新稿**后可以在新稿内反复改原子 5。新稿是重新生成的原生显示，不等于修复了旧文件，更不保证其投影、人工调整或画风与旧文件一致。若必须保持旧稿原貌，保留原件，使用能复现当时计划的原始环境，不能改成另一颗可重现的原子作为替代。
