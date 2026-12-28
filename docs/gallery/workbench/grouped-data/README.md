# 八行读数与误差棒 · Eight readings and their error bars

![Eight-row synthetic CSV rendered as signed group means with custom sample-standard-deviation error bars](preview.webp)

[可编辑图和表 / Native chart and table](voltages.pptx) · [全部八行 / Source CSV](readings.csv) · [许可 / License](../SOURCES.md)

两组各四个**合成**读数，以 V 为单位，不是实测数据。每个柱画均值，自定义误差棒为样本标准差，分母为 n−1；不是标准误或置信区间。

| Condition | n | Mean (V) | Sample SD (V) |
|---|---:|---:|---:|
| a | 4 | −0.240 | 0.05715 |
| b | 4 | +0.210 | 0.07071 |

**怎么核。** 在 PowerPoint 里选中柱状图→编辑数据，检查均值和 SD 两列；下方还有独立可编辑的统计表。A 组的柱端在零线以下、B 组在零线以上。改原始 CSV 时应另存并重新生成，使图和表一起反映新输入；这不是与外部 CSV 的实时链接。

**What to check.** Open the chart’s embedded workbook and compare it with the eight invented measurements. The positive and negative ends of the custom error bars reference the group SD cells. The table underneath is native, too. Regenerate from a changed CSV to keep the chart and table consistent; editing a workbook cell does not automatically update a separate slide table. This example does not start Origin or test OLE. [CLI setup](../README.md#replay)

```bash
python "$CLI" --brief --execute --request '按“Condition”列分别统计“a”和“b”两组“Voltage (V)”的均值和样本标准差；仅输出一页可编辑 PPT，用柱状图对比均值，在图下表格列出各组 n、均值和样本标准差，添加样本标准差误差棒。' --source readings.csv --output new-voltages.pptx
```
