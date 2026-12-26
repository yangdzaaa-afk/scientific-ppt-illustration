# 糖、肽和配合物的可编辑示意图

从技能目录运行四页示例。

```powershell
python scripts/origin_figures.py organic examples/biomolecules.json ../work/biomolecules.pptx
```

[示例文件](../examples/biomolecules.json)中的每页都要填写 `kind: "biomolecules"`、`view` 和单行 `title`。可用 `note` 写简短图注，用 `source` 在标题对象的元数据中记录来源。绘制函数 `render_biomolecules(canvas, page, scheme)` 接收 800 × 450 逻辑单位的画布和 `SchemeScale`，返回新增的 PowerPoint 原生组合。线条、符号和文字可单独编辑。图中不含 ChemDraw 对象或三维坐标，手工修改文字后应同步核对结构和来源。

## 单糖投影 · `sugar`

`oh_sides` 按 C2、C3、C4、C5 顺序给出 Fischer 投影中羟基的位置，各项为 `left` 或 `right`。醛基在上，横键朝向读者。C5 羟基在右为 D 系列，在左为 L 系列。只支持 16 种未修饰的醛己糖。

Haworth 投影中环氧原子位于右后方，C1 在右侧。C2 至 C4 在 Fischer 投影中向右的羟基朝下，向左的朝上。C5 的羟甲基在 D 系列朝上，在 L 系列朝下。C1 羟基与羟甲基在环的异侧为 α，同侧为 β。例中 `["right","left","right","right"]` 对应 D-葡萄糖，环式分别标为 α-D-glucopyranose 和 β-D-glucopyranose。图中仅比较开链和两种吡喃糖形式，未表示构象或平衡比例。

命名及投影约定见 IUPAC–IUBMB [糖类命名建议](https://doi.org/10.1351/pac199668101919)中的 [2-Carb-3](https://iupac.qmul.ac.uk/2carb/03n04.html) 和 [2-Carb-5.4](https://iupac.qmul.ac.uk/2carb/05.html)。

## 糖链 · `glycan`

`residues` 将唯一编号映射到糖残基。按 [NCBI SNFG 符号表](https://www.ncbi.nlm.nih.gov/glycans/snfg.html)，Glc、Man、Gal 依次用蓝、绿、黄圆形表示，相应的 GlcNAc、ManNAc、GalNAc 用同色方形表示，Fuc 用红色三角形表示。

`root` 指定右侧还原端。每条 `links` 记录按供体编号、受体编号、异头构型、供体碳位、受体碳位排列。例如 `["m3","m","α",1,3]` 表示 m3 的 C1 与 m 的 C3 经 α(1→3) 糖苷键连接。异头构型须为 `α` 或 `β`，供体为 C1，受体为 C2、C3、C4 或 C6。受体位点不可重复，N-乙酰氨基糖的 C2 和 Fuc 的 C6 不可用。

糖链须为单棵连通树，含 2 至 24 个残基，从根到最远叶节点最多 7 条边，叶节点最多 4 个。分支从下向上按受体碳位递增。示例为双天线 N-糖链，未指定蛋白质连接位点。

## 肽链和二硫键 · `peptide`

`chains` 用单字符链名对应一条或两条从 N 端到 C 端的序列。每条含 2 至 32 个大写标准氨基酸单字母代码。每个 `disulfides` 条目按链名、链内序号、链名、链内序号排列。各链均从 1 编号。须明确给出 1 至 5 对未重复使用的半胱氨酸。当前版式不支持同链跨度重叠或链间连线交叉，不预测二硫键。符号和链方向见 IUPAC–IUBMB [氨基酸符号](https://iupac.qmul.ac.uk/AminoAcid/A1819.html)与[肽链表示](https://iupac.qmul.ac.uk/AminoAcid/A2021.html)。

人胰岛素示例取自 UniProt Consortium 的 [UniProtKB P01308 · INS_HUMAN](https://www.uniprot.org/uniprotkb/P01308/entry)（[结构化记录](https://rest.uniprot.org/uniprotkb/P01308.json)），依照 [UniProt 许可说明](https://www.uniprot.org/help/license)按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。示例截取成熟 A 链和 B 链，分别对应前体的 90–110 位和 25–54 位，重新编号并绘图。前体中的 95–100、31–96、43–109 三对位点分别对应 A6–A11、A7–B7、A20–B19。

## 配位几何 · `coordination`

```powershell
python scripts/scientific_ppt.py --brief --execute --request "画桥联配体和配位几何示意图" --source examples/coordination-bridges.json --output coordination.pptx
```

[三页示例](../examples/coordination-bridges.json)分别演示双中心桥联、平面四方顺反异构、八面体面式与经式异构。专用入口只接收配位页，直接生成原生 PowerPoint 组合。选中组合后再单击文字或虚线可编辑子对象。线条位置在生成时计算，手动移动中心后需要校对或重新生成桥联线。

`entries` 可含 1 至 3 项。每项填写中心原子 `centre`、几何类型 `geometry`、按下表顺序排列的短标签 `ligands` 和 −9 至 +9 的整数总电荷 `charge`。实楔朝向读者，虚楔指向纸面后方。

| 几何类型 | 配体顺序 |
| --- | --- |
| `square_planar` | 上、右、下、左 |
| `tetrahedral` | 右上和左上在纸面内，左下向后，右下向前 |
| `octahedral` | 轴向上、右后、左后、右前、左前、轴向下 |

`ligands` 中可用字符串，或 `{"label":"N","notation":"κ"}`、`{"label":"L","notation":"η^{2}"}` 等短标签。`notation` 以 η、κ 或 μ 开头。`stereochemistry` 可省略，平面四方支持 `cis`、`trans`，八面体另支持 `fac`、`mer`。对可明确比较的重复标签核对相对位置，不自动指定构型。

页级 `bridges` 示例为 `[{"a":[0,1],"b":[1,3],"label":"μ-pyz"}]`，每个端点依次写中心序号、配体槽位，两者均从 0 开始。这条虚线连接第一个平面四方中心的右侧配体与第二个中心的左侧配体。每页最多 8 条，须跨中心，不能重复。虚线表示同一桥联配体的两个配位位点，不能据此推断键级。多桥、交叉或带电荷括号时需检查遮挡。

自行调整配体标签，使配位原子靠近中心。例如羰基在左写 `OC`，在右写 `CO`。氨配体可写 `H_{3}N` 或 `NH_{3}`。示例给出 [PtCl₄]²⁻、Ni(CO)₄ 和 [Co(NH₃)₆]³⁺ 的理想化几何。绘制时不推断氧化态、价态、配位方式或异构体。参考 [OpenStax Chemistry 2e 第 19.2 节](https://openstax.org/books/chemistry-2e/pages/19-2-coordination-chemistry-of-transition-metals)和 [IUPAC 无机化学命名红皮书](https://iupac.org/what-we-do/books/redbook/)。

顺反、面式和经式必须有可辨认的同配体对或三元组；如 [PtCl₄]²⁻ 或 [CoCl₆]³⁻ 不得标这类异构。校验回读实际配体文字及上下标、中心、电荷、槽位、几何标签和虚线路径端点。移动整组或编辑后若桥端点失配会拒绝通过；旋转或缩放后的组合不在自动验收范围内。结果不代表已推断结构或核实实验构型。

**续改已保存的原生配位图。** 例如“把第 2 页的顺式 Pt 配位组整体向右移动 1 mm，反式保持不变”；同一金属的两个顺式组可用“把第 1 页含 Br 配体的顺式 Pd 配位组整体向上移动 1 mm”。也可说 “Move the trans Pt coordination group on slide 2 left by 1 mm.” 一次提供一份已有 PPTX、一页、一个方向和毫米距离。简报会列出唯一命中的组 ID、作者记录的中心、构型和配体；执行仅平移该组，不移动其余组或改动化学内容。组名不必唯一；元数据必须与可见标签、上下标和位点位置吻合。未声明构型、多个匹配或有独立桥联线的页面不会靠左右位置猜选。配体按原始标签匹配（不将 CO 与 OC 当作同一个）。不支持新推断构型或联动重绘。
