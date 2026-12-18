# 多中心吸附与机理示意

需要对照不同位点、配位或中间体时，复用 [adsorption_path_demo.py](../examples/adsorption_path_demo.py) 的多状态画布。示例用合成堆积层表示 CO 在相邻位点之间迁移的假设。示例中的接触、间距与路径均为示意，不能作为机理证据。

1. 建立每个状态的 `Atom(key, xyz, radius, color, role)` 列表。key 跨视图指向同一个原子。role 取 support、site 或 adsorbate。坐标与半径共用一个单位。Y 向上，模型深度朝观察者增加。使用真实构型时从已有结构读取，必要时先整体旋转，避免逐个移动原子以消除遮挡。
2. 明确给出连接 `[(atom1, atom2, "bond"), (site, adsorbate, "contact")]`。短划表示声明的接触，实杆表示连接，不编码键级。禁止从屏幕投影的距离推断连接。
3. 调用 `draw_adsorption(canvas, name, atoms, connections, origin=(x,y), scale=scale, source=source)`，同组图共用投影参数和比例。默认 azimuth 12、elevation 27，单位为度。函数返回可编辑组、圆投影及深度。源定位保存在组上。球体按深度绘制，连接在更靠前的球体处做分段裁切。对象过多时只显示与当前位点相关的结构片段，每幅最多 500 个原子。
4. 用 `transition(canvas, name, x1, x2, y, views, kind="proposed", exclusions=[(left,top,right,bottom)])` 给文字留空并搜索不穿过原子的水平通道。experiment 与 calculation 路径需传入可追溯的 reference。没有通道时扩大间距或重新布局。
5. 在 PowerPoint 实际渲染，检查有无被完全遮挡的重点原子或接触。视角正对连接轴时投影长度可能消失。调整整个场景视角后再检查。球面和光照是可编辑渐变近似，对互相穿透的球体或大量交叉连接不保证逐像素遮挡正确。
