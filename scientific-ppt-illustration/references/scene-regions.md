# 场景中的区域几何

需要由 JSON 参数生成带孔膜片、微流道、材料剖面、异形电极或二维掩模时，使用 Scene IR 的 `region` 类型。它通过适配器调用现有 [planar_geometry](planar-geometry.md)，再生成一个原生复合路径；多个岛和孔洞不会被转成图片，也不会用背景色图块假装开孔。

```json
{
  "id": "plate", "type": "region",
  "geometry": {
    "op": "difference",
    "a": {"op": "polygon", "outer": [[0,0],["width",0],["width",180],[0,180]]},
    "b": {"op": "stroke", "points": [[40,50],[100,50],[150,100]], "width": "channel_width"}
  },
  "transform": {"translate": [200,150], "scale": 1.5},
  "style": {"fill": "A9BBC8"}
}
```

将对象放入 [scene-compiler.md](scene-compiler.md) 的完整场景，声明 width 和 channel_width 参数后即可编译。区域可置于嵌套组内，继承/覆盖样式，作为根对象绑定锚点，或作为其他根对象的锚点目标。连接符目标范围仍限已验证的根级二维 rect/ellipse。

## 表达式协议

| op | 必需字段 | 可选字段及默认值 |
| --- | --- | --- |
| `polygon` | `outer`：二维点数组 | `holes: []`：孔环数组 |
| `union/intersection/difference/xor` | `a`、`b`：两个区域表达式 | 无；多个操作数可嵌套 |
| `offset` | `input`：区域表达式；`distance`：有符号偏移量 | `join: "round"`、`quad_segs: 8`、`mitre_limit: 5` |
| `stroke` | `points`：中心折线；`width`：正宽度 | `cap: "round"`，以及同上的三个转角字段 |

坐标、width、distance、mitre_limit 和 quad_segs 可用 Scene IR 的有限算术表达式。quad_segs 求值后须为 1–64 的整数；cap 接受 round/flat/square，join 接受 round/mitre/bevel。未知 op 或字段明确拒绝。环可显式闭合；闭合 stroke 中心折线需重复首点。没有 SVG 弧线、贝塞尔区域布尔或自动自交修复。

所有区域运算在对象局部坐标进行，完成后统一应用累计的正均匀 scale 和 translation。因此孔壁、stroke 实体宽度、偏移距离都随组件 scale 同步变化；锚点二次 prepare 只改变最终位置。外观描边 style.line_width 沿用场景样式规则，与形成实体轮廓的 geometry.width 含义不同。

允许空的中间结果参与后续运算；最终结果为空会在 prepare 阶段报错，因为当前适配器要求输出一个形状。非空交集若降为线或点，仍按内核规则拒绝，不丢弃低维部分。无效输入、越界孔和无效结果均不自动修复。

## 预算与文件精度

每个区域表达式最多 16 层、128 个操作节点和合计 10,000 个输入点；每步计算结果也最多 10,000 个顶点。显式重复的闭合点计入输入预算。坐标和长度有 DrawingML 数值范围限制，最终变换还检查 EMU 可表示性。这些限制用于控制输入和输出规模，并非几何内核运行时隔离。

`PreparedGeometry(payload,bounds,path_commands=0)` 现在可声明路径命令开销。普通 path 和内置 region 都将命令（包括每个闭合命令）纳入场景 max_path_commands 合计。受信任的自定义适配器应如实声明自己的开销；原来的双参数构造仍可使用。

Canvas 的路径局部精度为 0.001 逻辑 px，视口每边至少 0.1 逻辑 px。区域适配器在输出前检查实际量化后的环有效性、绕向、孔洞和岛之间的关系；重复顶点、塌陷、孔触边或岛重叠会明确拒绝。整体宽或高小于 0.1 px 时也拒绝，避免视口钳制造成意外拉伸。应调整绘制尺度或输入细节，不能把被拒绝的结构当作成功导出。

Shapely 仅在 prepare 区域时加载。普通 rect/ellipse/path/text 场景不需要它；region 使用已核验的可选几何环境，见 [runtime.md](runtime.md)，不要为此修改共享 Office 环境。

## 可运行组合

```bash
"$SKILL_PYTHON" -B examples/build_region_benchmark.py --out-dir <新目录>
```

同一场景生成基准版与 plate_width/channel_width 改变后的版本。场景文件为 examples/scenes/region-geometry.json，包含两个真实孔洞的板、两条描边实体合并的分流结构、切除并向内偏移后的三个分离电极区域。底层异色图形贯穿孔洞，便于实际检查填充规则；组件、文字和邻近结构按边界锚点重新定位。

这些是开发者构造的概念集成案例，不是陌生对象盲测或真实设备设计。区域在 PowerPoint 中可作为原生轮廓编辑，布尔操作树和尺寸参数保存在源 JSON 中；它不是 PPT 内实时布尔历史或自动参数回写。重新编译仍创建新文件，不能覆盖人工修改。对应实机范围以 assets/validation/region-scene-macos-20261203.json 的指定案例为准。
