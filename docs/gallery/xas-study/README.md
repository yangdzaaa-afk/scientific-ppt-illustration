# Cu K-edge spectra of Cu-CHA during reoxidation

[Origin figure request](request.json) · [Source dataset](https://doi.org/10.5281/zenodo.7096004) · [Associated article](https://doi.org/10.1021/acs.jpclett.2c01107)

[中文说明](#中文说明)

The sample is Cu-CHA with Cu/Al = 0.5 and Si/Al = 15. The authors collected in situ X-ray absorption spectra at 200 °C in a Microtomo reactor at ESRF beamline BM23, Grenoble, France. They reduced the sample in nitric oxide and ammonia, then reoxidized it in oxygen. The plot compares published normalized data and transform outputs. It contains no newly fitted quantities.

| Panel | Source and processing |
| --- | --- |
| a | [Normalized XANES](xanes.csv), 8950–9050 eV. Reduced sample and oxygen scans 1 and 10, using the authors’ scan numbering. |
| b | The same spectra at 8978–8988 eV, with markers at the 33 sampled energies in the window. At 8982.9191 eV the three normalized signals are 1.254117, 0.54860763 and 0.30584251. These are direct readings at one energy. They do not measure oxidation-state fractions. |
| c | [Fourier-transform magnitudes](ft.csv) for reduction and reoxidation. The authors transformed k²χ(k) over 2.4–12.0 Å⁻¹ and reported magnitudes in Å⁻³. R denotes the Fourier coordinate, without any additional phase correction here. The deposited oxidized curve has no scan number. |
| d | [Published Morlet wavelet map](wt.csv) for the oxidized sample, σ = 1 and η = 7. The source gives 100 columns from k = 0 to 12 Å⁻¹ and 51 rows from R = 1.9949 to 4.0151 Å. The color scale retains the deposited coefficients, for which the file gives no unit. The k axis follows the supplied matrix header, independent of the Fourier window in c. |

### Wavelet coordinate and color checks

Source columns run left to right and source rows run bottom to top. With zero-based column j and row i, k = 12j/99 and R = 1.9949 + 2.0202i/50. No axis is flipped or transposed during extraction.

| Matrix corner in the plot | k (Å⁻¹) | R (Å) | Deposited value |
| --- | ---: | ---: | ---: |
| Lower left | 0 | 1.9949 | 0.06286 |
| Lower right | 12 | 1.9949 | 0.04292 |
| Upper left | 0 | 4.0151 | 0.000227074 |
| Upper right | 12 | 4.0151 | 0.00405 |

The 5,100 cells contain 4,146 distinct values spanning 0.000227074 to 0.37221. The maximum is in the first row, column 28 (k ≈ 3.273 Å⁻¹, R = 1.9949 Å), at the lower boundary of this cropped map. The source gives neither a physical unit nor a normalization convention for these values. Display colors represent the original WT values. Changing the number of color intervals leaves the matrix unchanged.

## Rebuild

Run from the repository root on a machine with the project dependencies and OriginPro. Choose a fresh output directory. No archive download is needed to build the figure.

```sh
python scientific-ppt-illustration/scripts/origin_figures.py build docs/gallery/xas-study/request.json work/cu-cha
```

To regenerate the three CSV files from the [original ZIP](https://zenodo.org/records/7096004), download `Martini et al JPCL 22.zip` and run the following command with its local path. The Python standard-library script checks the archive SHA-256 before selecting any data.

```sh
python docs/gallery/xas-study/extract.py "Martini et al JPCL 22.zip" work/cu-cha-tables
```

The extract uses one-based source columns. Decimal strings are copied exactly. The only changes are selecting columns, joining the two Fourier tables on their identical R coordinates, simplifying headings, moving the matrix coordinates into the request and converting tabs to commas. No interpolation, normalization, smoothing, energy shift or additional transform is applied.

| Archive member | Selection |
| --- | --- |
| `fig_01_XANES/b_CuCHA_0.5-15_red-ox.txt` | Columns 1, 2, 3, 12. All 270 data rows go to both panels. |
| `fig_03_EXAFS_FT_WT/a_RED_NO-NH3_200C_FT-EXAFS.txt` | Columns 1 and 3, 163 rows. |
| `fig_03_EXAFS_FT_WT/c_OX_O2_200C_FT-EXAFS.txt` | Column 3, after checking column 1 against the reduced data. |
| `fig_03_EXAFS_FT_WT/d_OX_O2_200C_CuCHA_0.5-15_WT_zoom.txt` | Full matrix in original row order after three metadata lines. |

## Attribution and license

Andrea Martini, Chiara Negri, Luca Bugarin, Gabriele Deplano, Reza K. Abasadabi, Kirill Lomachenko, Ton V.W. Janssens, Silvia Bordiga, Gloria Berlier and Elisa Borfecchia (2022). *Assessing the Influence of Zeolite Composition on Oxygen-Bridged Diamino Dicopper(II) Complexes in Cu-CHA DeNOx Catalysts by Machine Learning-Assisted X-ray Absorption Spectroscopy*. Zenodo, [10.5281/zenodo.7096004](https://doi.org/10.5281/zenodo.7096004).

The three CSV files are adaptations of that deposit under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Retain the credit, source, license link and modification notice when redistributing the data or figure. The panels use an original layout and contain no copied article artwork. The project code license applies to the extraction script.

## 中文说明

本例采用 Martini 等人在 ESRF BM23 线站测量的 Cu-CHA 样品，Cu/Al 为 0.5，Si/Al 为 15。样品在 200 °C 经一氧化氮和氨气还原，随后在氧气中重新氧化。图 a、b 共用原作者归一化的 Cu K 边 XANES 数据，分别显示较宽能区和吸收边局部。蓝、橙、绿依次代表还原后、氧化第 1 次扫描和第 10 次扫描。扫描序号不等同于反应时间。图 c 对比作者给出的还原和氧化状态 FT-EXAFS 模，图 d 展示氧化状态的 Morlet 小波矩阵。后两项均未标具体扫描序号，不能与第 10 次扫描直接等同。

从仓库根目录按上面的 build 命令即可重建。表中已列明各源文件、列号及转换方式。数据依据 CC BY 4.0 再分发，转载时请保留以上作者、来源、许可和改动说明。
