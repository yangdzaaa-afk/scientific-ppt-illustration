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
