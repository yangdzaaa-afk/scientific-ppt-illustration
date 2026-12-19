# 含铁无机晶体的稳定性筛选

在相同的 15,311 个 WBM 候选上，对比 CHGNet 和 M3GNet 已发布的预测。前两图比较筛选预算相同的情况。后四图按 WBM 批次对照形成能误差，以及固定零阈值下的精确率、召回率和 F1。批次为数据来源分组，连线只引导阅读，不表示训练迭代或时间连续性。

| 模型 | 形成能 MAE (meV/atom) | 入选数 | 其中 DFT 稳定数 | 精确率 | 召回率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| CHGNet | 66.50 | 1,091 | 608 | 55.73% | 55.37% |
| M3GNet | 83.59 | 1,864 | 722 | 38.73% | 65.76% |

参考中共有 1,098 个稳定候选。按预测距凸包能量由低到高选前 1,532 个，CHGNet 召回 66.39%，M3GNet 召回 59.38%。零阈值时 M3GNet 入选样本更多，召回率次序随之改变。该对照只涉及选定含铁子集及本版基准，不推断合成可行性。

## 复现

在仓库根目录运行。第一步直接读取[配对表](fe.csv.gz)，无需下载原始大表或加载模型。第二步用装有 OriginPro 和 PowerPoint 的 Windows 环境。

```sh
python docs/gallery/ml-study/prepare.py work/fe-screen
python scientific-ppt-illustration/scripts/origin_figures.py build work/fe-screen/request.json work/fe-screen-figure
```

[分析参数](screen.json)指定固定阈值和预算。aligned.csv 的 CohortRow 与 fe.csv.gz 从 1 开始的数据行一一对应。analysis.json 含每个分组的混淆矩阵计数、误差、实际预算与命中数。可从输出目录用 `analyze screen.json 新目录` 单独重算，图版的标签、色板与显示范围由 prepare.py 添加。

## 来源、许可和变换

- Janosh Riebesell, [Matbench Discovery – Data Files, v45](https://doi.org/10.6084/m9.figshare.22715158.v45)，[WBM 参考数据 71653870](https://ndownloader.figshare.com/files/71653870)。[许可记录](https://api.datacite.org/dois/10.6084/m9.figshare.22715158.v45)。
- Janosh Riebesell, [Matbench Discovery – Model Predictions for Discovery, v55](https://doi.org/10.6084/m9.figshare.28187990.v55)，[CHGNet 71653801](https://ndownloader.figshare.com/files/71653801) 和 [M3GNet 72134203](https://ndownloader.figshare.com/files/72134203)。[许可记录](https://api.datacite.org/dois/10.6084/m9.figshare.28187990.v55)。
- 上述两项均按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。分发改编数据或图稿时保留作者、来源及许可并注明处理方式。方法参考 [Matbench Discovery](https://doi.org/10.1038/s42256-025-01055-1)、[CHGNet](https://doi.org/10.1038/s42256-023-00716-3) 和 [M3GNet](https://doi.org/10.1038/s43588-022-00349-3)。

从 256,963 行 WBM 参考中选 unique_prototype 为 True 且化学式含 Fe 的结构，按 material_id 一对一合并两模型的 e_form_per_atom。仅保留编号、化学式、DFT 参考凸包距离及三列形成能。WBM 批次取编号第二段。DFT 参考列采用 e_above_hull_mp2020_corrected_ppd_mp 和 e_form_per_atom_mp2020_corrected。每个候选的预测距离等于 DFT 参考距离加模型形成能再减 DFT 形成能。全部使用相同参考凸包，允许负值。将 eV/atom 换算为 meV/atom，保留三位小数。距离小于等于零计为稳定。预算向上取整，存在同分候选时整组纳入，以实际比例作横坐标。随机基线是总体正例比例或预算本身。没有删去误差大的样本。

可选核对时，将三份原表按文件编号命名为 71653870.csv.gz、71653801.csv.gz 和 72134203.csv.gz，准备命令追加 `--verify-raw 原表目录`。程序按文件摘要、编号与列值复核。
