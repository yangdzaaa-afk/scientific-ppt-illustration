# 正文、SI 与源数据的一致性核查

## 从投稿目录开始

1. 根据内容确认正文 DOCX、SI、源图版和对应 PDF。用 `manuscript_objects.py inspect` 盘点题注、引用、公式和表格。根据请求范围核对样品名、缩写的首次定义、化学式原生上下标、单位和数值之间的空格、连字符与负号、图号和子图编号。分别记录正文、SI 和图内标注的原写法与位置。
2. 助手根据实际写法准备核查规则。已识别的样品异名和科学上下标用 `manuscript_review.py`，已识别的术语、符号、空格和编号变体用 `office_documents.py text` 省略 `--output`，查看各部件命中数。缩写含义、有效数字、空白歧义以及栅格化文字结合原页判断。
3. 用户要求修改时，复用同一份术语表和图号映射写入副本。可编辑图版和已有 Word 插图一起变更时，用[科研图稿与论文联动](manuscript-workflow.md)。检查导出显示时走[论文 PDF 核查](pdf-review.md)。

## 按已识别的规则核查

沿用 [论文对象与数据来源](manuscript-objects.md) 的配置。只核对正文与 SI 时，可把两份 DOCX 本身登记为 `sources`，在 `objects` 中用一条记录绑定这两份稿件。本文的工作簿和公式示例用于检查实际提供的数据来源。核查只读原件，发现项写入 `review`。

~~~powershell
python scripts/manuscript_review.py checks.json --output first.json
python scripts/manuscript_review.py checks.json --previous first.json --output second.json
~~~

~~~json
{
  "sources": {"run": "products.xlsx"},
  "objects": {"peroxide": {"inputs": ["run"]}},
  "documents": {"main": {"source": "manuscript.docx"}, "SI": {"source": "SI.docx"}},
  "samples": [{"canonical": "Ni&Fe–TiO_{2}/Ti", "aliases": ["Ni-Fe/Ti", "Ni&Fe-TiO2/Ti"]}],
  "citations": {"documents": ["main"], "require_bibliography": true},
  "quantities": [
    {
      "id": "peroxide_FE",
      "reference": {
        "formula": "FE",
        "electrons": 2,
        "faraday_C_per_mol": 96485,
        "product": {"source": "run", "sheet": "Run 1", "cell": "B2", "unit": "μmol"},
        "charge": {"source": "run", "sheet": "Run 1", "cell": "C2", "unit": "C"}
      },
      "equation": {
        "document": "main", "bookmark": "peroxide_FE",
        "expression": ["FE = ", {"frac": ["zFn", "Q"]}, " × 100%"]
      },
      "observations": [
        {"document": "main", "prefix": "Peroxide FE was ", "suffix": " at "},
        {"document": "SI", "table": 1, "row": 2, "column": 3, "unit_row": 1}
      ],
      "tolerance": 0.05
    }
  ]
}
~~~

## 样品名和上下标

`samples` 每条记录用 `canonical` 指定规范名，可加 `documents` 限定文档，默认逐份查找。列出 `aliases` 后，报告给出异名、缺失、上下标差异和段落序号。普通文字按大小写和标点精确匹配，允许紧邻中文。仅查找 Word 主文档可编辑文字，包括普通表格。跳过受保护的域、超链接和修订文字。显式给出 `O_{2}` 或 `O₂` 时核对下标，原生下标与对应 Unicode 字形均可识别。不要再把展平后相同的拼写列作别名。

## 公式与数值

每个工作簿输入均可用 `unit_cell` 代替 `unit` 指向表头或单位格。输入按物质的量和电荷量换算，浓度另支持 M、mM、μM 和对应的 mol/L、mmol/L、μmol/L 写法。百分数的 `tolerance` 使用百分点。

| formula | 输入及算法 |
| --- | --- |
| FE | 由明确给定的电子数、法拉第常量、产物物质的量 `product` 和正电荷量大小 `charge` 计算 100 z F n / Q |
| yield | 100 × `product` / `theoretical`，分母为按反应计量确定的理论产物物质的量 |
| selectivity | 100 × `product` / `total`，分母为同一计量基准下的产物总物质的量 |

作者指定分母口径和电子数。质量收率、面积归一化产率或按碳原子计的选择性需先在源表换算到相应口径。工作簿只读取已有值和公式缓存。缺缓存、单位冲突、非正分母、负产物量或超出 100% 均提示复核。可选 `equation` 按指定书签将一个原生 Word 公式与给定表达式比较，核对算符结构、参数顺序和文字，忽略普通字体样式。公式结构与数值分别核查。数学等价变形、变量的物理意义及公式与实验的适用性仍由作者判断。

## 引用域

仅对 `citations.documents` 指定的 Word 主文档盘点可读的 Zotero、CSL 和 EndNote ADDIN 引用与文献表域。检查显示缓存为空、同文档 Zotero 引用 ID 重复、无法解析的 Zotero 元数据，以及同一 Zotero 条目 URI 的题名或 DOI 在不同引用间冲突。仅在 `require_bibliography` 为真时要求有文献表域。`--previous` 可对照域代码和缓存文字的指纹及其配对变化。正常新增引用或刷新引文也会引起变化。报告不复制整段域代码或条目 URI，不连接文献库，不判断参考文献是否支持论点。

同一条目内，裸 DOI、`doi:` 前缀和常见的 `doi.org` / `dx.doi.org` 直链只比较 DOI 名，按 [DOI 手册 §3.2.5](https://www.doi.org/doi-handbook/DOI_Handbook_Final.pdf) 仅折叠 ASCII 大小写。不访问链接、不解码百分号、不丢弃查询或片段来推断等价。题名仅大小写不同时标记 `title_case_difference` 请作者核对（如 CO 与 Co）；不由题名相似或相同 DOI 自动合并不同条目。

### Excel 百分比与正文/SI 的对应

逐个量值比较以已保存的单元格为证据。Excel 原生百分比格式把存储的分数显示为百分数：原值 `0.42`、格式 `0.00%`、单位栏 `Selectivity (%)` 对应 **42%**，不是 0.42%。普通数值 `42`、格式 General、声明单位 % 同样对应 42%；引用单位若明确为 `fraction`，原生百分比单元格仍按存储分数比较。引号或反斜杠转义的字面 % 不是乘 100 的运算符。审查记录保留原值、静态格式及用来比较的值，不根据数值是否小于 1 推测，也不把格式显示小数位数当作测量舍入；容差始终在声明的参考单位中。参见[微软的百分比格式说明](https://support.microsoft.com/en-us/excel/format-numbers-as-percentages-in-excel)。

按正/负/零选取常见数字格式节；不确定的自定义遮盖/缩放、条件格式节、可能改变该单元格数字格式的标准条件规则、未能核实的行列继承或与声明量纲的冲突，返回需复核，不自动改写 Excel、正文或 SI。仅检查存储值或已有数值缓存，不刷新域、不重算公式，也不认证完整 Excel 渲染。

核对带书签的原生 OMML 公式时，保存有数字并不等于读者能看见它。根指数（`degHide`）及积分、求和等大运算符的上下限（`subHide/supHide`）若被隐藏且参数非空，会按显示的公式不符提示复核；未知、冲突的开关值单列为无法核实。正常省略空上下限、字体或上下限排在侧边/正上下方，不等于参数被改写。报告分别保留工作簿—正文/SI 的数字结论和公式的显示属性；此核查不自动展开、重写、重算公式或证明整份文档的排版。[Microsoft：根指数可见性](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.math.hidedegree?view=openxml-3.0.1)

### One read-only report: quantities and selected native Word fields

With one existing manuscript-review manifest, for example:

```sh
python scripts/scientific_ppt.py --brief --request '核对实验数值，同时只核查 SI 的原生 Word REF 域与书签' --source manifest.json --execute --audit-json review.json
```

The declared, nonempty `quantities` checks keep their own workbook sheets, cells, metric headings and exact Word observation bindings. **Only SI** in the second clause limits the native field inspection, not the quantity observations. Use `正文` or `正文和 SI` to select other field scopes. The existing `lint` section must enable every selected role in the manifest's named `main`/`SI` documents. This join does not run other manifest audits. The unmodified quantity-only and joint DOCX lint commands remain available separately.

The plan identifies bound files without reporting measurements. Execution includes `checks.quantities`, `checks.lint[].native_word_references`, the explicit role scope and source hashes. Native REF/PAGEREF targets are checked in each saved document’s own main story; a missing local bookmark is not proof of a broken field in every story. No fields are refreshed, no manuscript is edited, and unsupported extra tasks require a separate binding rather than partial success.

**派生百分数与 Word 表头。** 对 `formula: FE / yield / selectivity` 和按表格坐标声明的百分数，先照原始单元格、单位、法拉第常量/电子数或物质的量分母计算，再独立检查该列保存的表头。例如 CO 的 FE 与进料转化率恰好都为 40%，并不证明结果相同。可明确识别的普通表头包括 Faradaic efficiency / FE / 法拉第效率、Molar yield / 收率、Product selectivity / 选择性、Feed conversion / 转化率（后者不是新增公式）。表头不匹配、无法识别、受限定，或表格有合并/不可可靠回读的身份时，保留 `coordinate_comparison`、换算值与差值，但标记 `unverified_derived_metric_heading`，不会自动跳到另一列。相符也只验证公式类别，不证明产物、样品或实验身份。这不解释正文句义，不改变按作者明确文字锚点进行的数值核对。

**样品名中的 Word 批注、书签和拼写检查标记。** 普通可编辑文字中，零宽的书签、批注范围和拼写检查起止标记不是物理分隔符。例如给 MnO₂/C 的 `/C` 加书签后，同一文字不会据此变成单独的 MnO₂ 样品。核查保留原生 run 上下标，并在段落、域、修订、制表符、换行和对象处停止拼接；不读取引用域缓存作为普通样品证据，也不更改正文或 SI。此项检查样品拼写，不据此认定实际材料组成。
