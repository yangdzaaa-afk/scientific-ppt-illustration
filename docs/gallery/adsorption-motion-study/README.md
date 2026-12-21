# 吸附构型、Pt/Ru 位点与分子运动

## 苯在高岭石上的吸附

并排展示苯在高岭石疏水面和亲水面上的已发表 DFT 构型。各面板从同一个 Quantum ESPRESSO Cube 读取原子坐标与总自洽电子密度，并提取局部网格窗口。两面板以相同的正交比例和等值 0.025 e bohr⁻³ 绘图。依据 Cube 的仿射步长放置体素，疏水面窗口沿第三网格轴跨周期边界。两台相机各自朝向吸附侧，让苯环出现在表面上方。等值和窗口均为展示参数。 [Critic2 Example 12.01](https://aoterodelaroza.github.io/critic2/examples/example_12_01_simple-nciplot/) · [Quantum ESPRESSO pp.x](https://www.quantum-espresso.org/Doc/INPUT_PP.html)

## Ru 表面的 Pt 单原子与 Pt 岛

使用同一篇研究的 Supplementary Data 1 和 2 中标为 “Bare structure” 的坐标块，得到 1 Pt + 90 Ru 和 45 Pt + 90 Ru 的两幅金属位点图。同一视角和投影比例用于比较 Ru 纳米颗粒的表面 slab 模型。原始坐标块还含 H、O，图和导出 XYZ 仅展示原位金属子集。每个原子球和图例均为 PowerPoint 原生对象。 [Poerwoprajitno 等，Nature Catalysis 5, 231–237 (2022)](https://www.nature.com/articles/s41929-022-00756-9)

## 分子运动

CO 球棍原生对象编组后随一条可编辑的 PowerPoint 运动路径由 A 移至 B。坐标、路点和时间用于示意。生成原始页、动画页和请求 JSON，供调整路点或时长。 [PowerPoint MotionEffect.Path](https://learn.microsoft.com/en-us/office/vba/api/powerpoint.motioneffect.path)

## 复现

下载来源文件，保留原始字节。脚本会核对 SHA-256。

| 本地文件名 | 来源 | SHA-256 |
| --- | --- | --- |
| `critic2-nci.tar.xz` | [Critic2 示例压缩包](https://aoterodelaroza.github.io/assets/critic2/example_12_01/example_12_01.tar.xz) | `0915916a0d6e2306070a669d53ed5490118cec96af0f43af094e69fd38ddd1b9` |
| `pt1-ru.txt` | [Supplementary Data 1](https://media.springernature.com/original/springer-static/esm/art%3A10.1038%2Fs41929-022-00756-9/MediaObjects/41929_2022_756_MOESM3_ESM.txt) | `a62c9ebd4c9e55be105b5aad5fd585a83472ceb4a02fae302e6cf809075eb369` |
| `pt-island-ru.txt` | [Supplementary Data 2](https://media.springernature.com/original/springer-static/esm/art%3A10.1038%2Fs41929-022-00756-9/MediaObjects/41929_2022_756_MOESM4_ESM.txt) | `1f2bea6763faf59250586d457311d6ea122c47205928c226b2b4ce1ee742f0a3` |

在仓库根目录使用已具备 Python 3.11+、python-pptx、ASE、PyVista/VTK 的环境。动画制作另外需要 pywin32 和 Windows 桌面版 PowerPoint。将输出指向新的目录。

```powershell
python docs/gallery/adsorption-motion-study/build.py work/adsorption-motion --archive critic2-nci.tar.xz --single pt1-ru.txt --island pt-island-ru.txt
```

单独生成时使用 `--only density`、`--only pt` 或 `--only motion`，提供对应案例所需的输入文件。输出的 `verification.json` 记录原始来源指纹、网格窗口、等值、相机、金属子集索引和动画的回写位置。播放时在 PowerPoint 中进入放映，或用其视频导出功能生成 MP4。 [PowerPoint CreateVideo](https://learn.microsoft.com/en-us/office/vba/api/PowerPoint.Presentation.CreateVideo)
