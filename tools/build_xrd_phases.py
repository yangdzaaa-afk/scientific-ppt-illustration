# SPDX-License-Identifier: MIT
"""Build assets/xrd/phases.json from a local folder of COD CIF downloads.

The CIF files are not stored in the repository. Every record keeps its COD
identifier, source URL, CC0 license and SHA-256 so the asset can be rebuilt
from the same public crystal structures. Calculated diffraction lines are
labelled as simulations of published structures, never as ICDD PDF cards.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scientific-ppt-illustration" / "scripts"))

from xrd_library import from_cif  # noqa: E402

# Display names, formula spellings and aliases that a plain CIF does not carry.
# Only identity metadata lives here; structures and lines come from the CIF.
NOTES = {
    "1000043": ("CaF2 (fluorite)", None, ["fluorite", "萤石", "calcium fluoride"]),
    "1000055": ("LaB6", "LaB6", ["lanthanum hexaboride", "六硼化镧"]),
    "1000054": ("Mg(OH)2 (brucite)", "Mg(OH)2", ["brucite", "氢氧化镁"]),
    "1008762": ("FeOOH (feroxyhyte)", "FeOOH", ["δ-FeOOH", "feroxyhyte"]),
    "1008766": ("FeOOH (goethite)", "FeOOH", ["α-FeOOH", "goethite", "针铁矿"]),
    "1011026": ("FeOOH (lepidocrocite)", "FeOOH", ["γ-FeOOH", "lepidocrocite", "纤铁矿"]),
    "1548811": ("Ni(OH)2 (theophrastite)", "Ni(OH)2", ["nickel hydroxide", "氢氧化镍"]),
    "9009112": ("Ni(OH)2 (theophrastite)", "Ni(OH)2", ["nickel hydroxide", "氢氧化镍"]),
    "9011314": ("Ni(OH)2 (theophrastite)", "Ni(OH)2", ["nickel hydroxide", "氢氧化镍"]),
    "1000062": ("SnO2 (cassiterite)", None, ["cassiterite", "锡石", "tin oxide"]),
    "1010486": ("Ag2O", None, ["silver oxide", "氧化银"]),
    "1011031": ("SiC (3C)", None, ["moissanite", "β-SiC", "silicon carbide", "碳化硅"]),
    "1011099": ("TiN", None, ["osbornite", "titanium nitride", "氮化钛"]),
    "1510113": ("CuAu (L10)", None, ["CuAu", "copper gold"]),
    "1514110": ("MnO2 (pyrolusite)", None, ["pyrolusite", "β-MnO2", "manganese dioxide", "二氧化锰"]),
    "1523590": ("NiPt (L10)", None, ["NiPt"]),
    "1524122": ("Cu3Sn", None, ["Cu3Sn", "ε-Cu3Sn", "copper tin"]),
    "1522310": ("NiTi (martensite, B19')", "NiTi", ["NiTi", "TiNi", "nitinol", "nitinol martensite", "镍钛合金"]),
    "1524232": ("CuNi", None, ["CuNi", "copper nickel"]),
    "1525331": ("CuPd (fcc)", None, ["CuPd"]),
    "1525472": ("CoPt (L10)", None, ["CoPt"]),
    "1531228": ("Pb", None, ["lead", "铅"]),
    "1533087": ("CoO", None, ["cobalt oxide", "氧化亚钴"]),
    "1534488": ("Sn (β)", None, ["β-Sn", "beta-Sn", "white tin", "锡"]),  # "tin" would shadow TiN
    "1537576": ("Ni2P", None, ["nickel phosphide", "磷化镍"]),
    "1538064": ("SiO2 (α-quartz)", None, ["α-SiO2", "quartz", "quartz low", "二氧化硅", "石英"]),
    "1538153": ("IrO2", None, ["iridium dioxide", "氧化铱", "iridium oxide"]),
    "1538531": ("Co3O4", None, ["cobalt oxide", "四氧化三钴", "tricobalt tetraoxide"]),
    "1541745": ("Er2O3", None, ["erbium oxide", "氧化铒"]),
    "1559964": ("BaTiO3", None, ["barium titanate", "钛酸钡"]),
    "2100916": ("LiFePO4", None, ["olivine", "lithium iron phosphate", "磷酸铁锂"]),
    "2101211": ("Cu6Sn5 (monoclinic)", None, ["Cu6Sn5", "η′-Cu6Sn5"]),
    "2101212": ("Cu6Sn5 (hexagonal)", None, ["Cu6Sn5", "η-Cu6Sn5"]),
    "2101930": ("RuO2", None, ["ruthenium dioxide", "氧化钌", "ruthenium oxide"]),
    "2106382": ("WO3 (monoclinic)", None, ["tungsten trioxide", "氧化钨", "WO3"]),
    "2310889": ("Bi", None, ["bismuth", "铋"]),
    "2310945": ("MoSe2", None, ["molybdenum diselenide", "二硒化钼"]),
    "4002817": ("CuBi", None, ["CuBi"]),
    "5910053": ("Cu3Au (L12)", None, ["Cu3Au"]),
    "5910109": ("Cu3Pd (L12)", None, ["Cu3Pd"]),
    "7206075": ("TiO2 (anatase)", None, ["anatase", "锐钛矿"]),
    "9000095": ("CaCO3 (calcite)", None, ["calcite", "方解石", "calcium carbonate"]),
    "9000107": ("ZnS (sphalerite)", None, ["sphalerite", "闪锌矿", "zinc sulfide"]),
    "9000139": ("Fe2O3 (hematite)", None, ["hematite", "α-Fe2O3", "赤铁矿", "ferric oxide"]),
    "9000926": ("Fe3O4 (magnetite)", None, ["magnetite", "Fe3O4", "磁铁矿"]),
    "9003112": ("KCl", None, ["sylvite", "potassium chloride", "氯化钾"]),
    "9003308": ("NaCl", None, ["halite", "sodium chloride", "氯化钠"]),
    "9005767": ("MgAl2O4 (spinel)", None, ["spinel", "镁铝尖晶石"]),
    "9006588": ("Fe", None, ["iron", "α-Fe", "铁"]),
    "9006864": ("SrTiO3", None, ["tausonite", "strontium titanate", "钛酸锶"]),
    "9007432": ("TiO2 (rutile)", None, ["rutile", "金红石"]),
    "9007496": ("Al2O3 (corundum)", None, ["corundum", "α-Al2O3", "alumina", "氧化铝", "刚玉"]),
    "9007497": ("Cu2O", None, ["cuprite", "cuprous oxide", "氧化亚铜"]),
    "9008747": ("TiC", None, ["titanium carbide", "碳化钛"]),
    "9008813": ("CuPd (B2)", None, ["CuPd", "skaergaardite"]),
    "9008814": ("ZnCu (β-brass)", None, ["ZnCu", "CuZn"]),
    "9008877": ("ZnO", None, ["zincite", "zinc oxide", "氧化锌"]),
    "9008962": ("AgO", None, ["silver oxide", "氧化银"]),
    "9009008": ("CeO2", None, ["cerianite", "ceria", "cerium oxide", "二氧化铈"]),
    "9009087": ("TiO2 (brookite)", None, ["brookite", "板钛矿"]),
    "9009144": ("MoS2", None, ["molybdenite", "二硫化钼"]),
    "9009669": ("MoO3", None, ["molybdite", "molybdenum trioxide", "三氧化钼"]),
    "9010017": ("FeNi (L10)", None, ["tetrataenite", "FeNi"]),
    "9011068": ("Mn (α)", None, ["manganese", "α-Mn", "锰"]),
    "9011577": ("C (graphite)", None, ["graphite", "carbon", "石墨", "碳"]),
    "9012546": ("Bi2O3", None, ["bismite", "bismuth oxide", "氧化铋"]),
    "9013941": ("FeNi3 (L12)", None, ["awaruite", "FeNi3"]),
    "9015887": ("CuO", None, ["tenorite", "cupric oxide", "氧化铜"]),
    "1008767": ("FeOOH (goethite)", "FeOOH", ["goethite"]),
    "1008768": ("FeOOH (goethite)", "FeOOH", ["goethite"]),
    "1010093": ("NiO", None, ["nickel oxide", "氧化镍"]),
    "1011101": ("TiN", None, ["titanium nitride"]),
    "1538610": ("NiPt (L10)", None, ["NiPt"]),
    "1548818": ("RuO2", None, ["ruthenium dioxide"]),
    "2104737": ("Si", None, ["silicon", "硅"]),
    "4001308": ("Mo", None, ["molybdenum", "钼"]),
    "4001309": ("MgO", None, ["periclase", "magnesium oxide", "氧化镁"]),
    "4001362": ("V", None, ["vanadium", "钒"]),
    "4329325": ("NiO", None, ["nickel oxide"]),
    "5000216": ("Cu", None, ["copper", "铜"]),
    "5000220": ("Cr", None, ["chromium", "铬"]),
    "9008459": ("Ag", None, ["silver", "银"]),
    "9008463": ("Au", None, ["gold", "金"]),
    "9008470": ("Ir", None, ["iridium", "铱"]),
    "9008476": ("Ni", None, ["nickel", "镍"]),
    "9008478": ("Pd", None, ["palladium", "钯"]),
    "9008480": ("Pt", None, ["platinum", "铂", "platinum fcc"]),
    "9008482": ("Rh", None, ["rhodium", "铑"]),
    "9008492": ("Co", None, ["cobalt", "钴"]),
    "9008506": ("Mg", None, ["magnesium", "镁"]),
    "9008517": ("Ti", None, ["titanium", "钛"]),
    "9008522": ("Zn", None, ["zinc", "锌"]),
    "9008546": ("Nb", None, ["niobium", "铌"]),
    "9008558": ("W", None, ["tungsten", "钨"]),
    "9008565": ("Si", None, ["silicon", "硅"]),
    "9017842": ("Ru", None, ["ruthenium", "钌"]),
    "9017843": ("Os", None, ["osmium", "锇"]),
    "9008543": ("Mo", None, ["molybdenum"]),
    "7212245": ("SrTiO3", None, ["strontium titanate"]),
    "9013529": ("Fe3O4 (magnetite)", None, ["magnetite"]),
    # --- Expanded coverage (2026-12-25.2): metals, oxides/hydroxides, spinels, perovskites,
    # --- sulfides, phosphides, nitrides/carbides/borides, salts and alloys.
    "1000307": ("LaNiO3", "LaNiO3", ["lanthanum nickelate", "镍酸镧"]),
    "1001769": ("Ca(OH)2 (portlandite)", "Ca(OH)2", ["portlandite", "氢氧化钙", "熟石灰", "slaked lime"]),
    "1006142": ("LaMnO3", "LaMnO3", ["lanthanum manganite", "锰酸镧"]),
    "1008750": ("AlOOH (diaspore)", "AlOOH", ["AlOOH", "diaspore", "α-AlOOH", "硬水铝石", "一水硬铝石"]),
    "1009013": ("Y2O3", None, ["yttrium oxide", "氧化钇", "yttria"]),
    "1009056": ("MoN (δ)", "MoN", ["MoN", "δ-MoN", "molybdenum mononitride", "一氮化钼"]),
    "1010131": ("MnFe2O4", "MnFe2O4", ["manganese ferrite", "铁酸锰"]),
    "1010452": ("Ni3Ti", "Ni3Ti", ["Ni3Ti", "TiNi3"]),
    "1010989": ("MnO (manganosite)", "MnO", ["MnO", "manganosite", "manganese monoxide", "氧化亚锰", "氧化锰"]),
    "1011013": ("FeS2 (marcasite)", "FeS2", ["marcasite", "白铁矿"]),
    "1011016": ("NaHCO3 (nahcolite)", "NaHCO3", ["NaHCO3", "nahcolite", "sodium bicarbonate", "碳酸氢钠", "小苏打"]),
    "1011037": ("CoS (jaipurite)", "CoS", ["CoS", "jaipurite", "cobalt sulfide", "硫化钴"]),
    "1011180": ("FeS (troilite)", "FeS", ["FeS", "troilite", "iron sulfide", "硫化亚铁", "陨硫铁"]),
    "1011184": ("Na2SO4 (thenardite)", "Na2SO4", ["Na2SO4", "thenardite", "sodium sulfate", "硫酸钠", "无水硫酸钠"]),
    "1011206": ("Co9S8 (cobalt pentlandite)", "Co9S8", ["Co9S8", "cobalt pentlandite", "八硫化九钴"]),
    "1011245": ("MgFe2O4 (magnesioferrite)", "MgFe2O4", ["MgFe2O4", "magnesioferrite", "magnesium ferrite", "铁酸镁"]),
    "1100044": ("ZnS (wurtzite)", "ZnS", ["wurtzite", "纤锌矿"]),
    "1100057": ("Cu5Zn8 (γ-brass)", "Cu5Zn8", ["Cu5Zn8", "γ-brass", "gamma brass"]),
    "1200016": ("Al(OH)3 (gibbsite)", "Al(OH)3", ["gibbsite", "三水铝石", "氢氧化铝"]),
    "1508503": ("LaAlO3", "LaAlO3", ["lanthanum aluminate", "铝酸镧"]),
    "1510857": ("ZrB2", "ZrB2", ["ZrB2", "zirconium diboride", "二硼化锆"]),
    "1514113": ("Mn2O3 (bixbyite)", "Mn2O3", ["Mn2O3", "bixbyite", "partridgeite", "三氧化二锰"]),
    "1514115": ("Mn3O4 (hausmannite)", "Mn3O4", ["Mn3O4", "hausmannite", "黑锰矿", "四氧化三锰"]),
    "1521385": ("NaTaO3", "NaTaO3", ["sodium tantalate", "钽酸钠"]),
    "1525705": ("ZrO2 (tetragonal)", "ZrO2", ["t-ZrO2", "tetragonal zirconia", "四方氧化锆"]),
    "1526176": ("LaCrO3", "LaCrO3", ["lanthanum chromite", "铬酸镧"]),
    "1527848": ("Ti2Ni", "Ti2Ni", ["Ti2Ni"]),
    "1527899": ("Cu3P", "Cu3P", ["Cu3P", "copper phosphide", "磷化铜"]),
    "1528398": ("SrZrO3", "SrZrO3", ["strontium zirconate", "锆酸锶"]),
    "1528678": ("Nb2O5 (ζ)", "Nb2O5", ["ζ-Nb2O5", "niobium pentoxide", "五氧化二铌"]),
    "1532743": ("BaZrO3", "BaZrO3", ["barium zirconate", "锆酸钡"]),
    "1532767": ("Ti3Al (α2)", "Ti3Al", ["Ti3Al", "α2-Ti3Al", "titanium aluminide (Ti3Al)"]),
    "1532769": ("TiAl (γ)", "TiAl", ["TiAl", "γ-TiAl", "titanium aluminide", "钛铝合金"]),
    "1533163": ("CoFe2O4", "CoFe2O4", ["cobalt ferrite", "铁酸钴"]),
    "1537836": ("Sm2O3", None, ["samarium oxide", "氧化钐"]),
    "1537842": ("La2O3", None, ["lanthanum oxide", "氧化镧"]),
    "1537846": ("Nd2O3", None, ["neodymium oxide", "氧化钕"]),
    "1539074": ("MoP", "MoP", ["MoP", "molybdenum phosphide", "磷化钼"]),
    "1539795": ("Mo2C", "Mo2C", ["Mo2C", "molybdenum carbide", "碳化钼"]),
    "1541226": ("Hg", None, ["mercury", "汞"]),
    "1541975": ("Mo2N", "Mo2N", ["Mo2N", "molybdenum nitride", "氮化钼"]),
    "1544665": ("LiNbO3", "LiNbO3", ["lithium niobate", "铌酸锂"]),
    "1544891": ("FeS2 (pyrite)", "FeS2", ["FeS2", "pyrite", "iron disulfide", "二硫化铁", "黄铁矿"]),
    "1548686": ("WO2", None, ["tungsten dioxide", "二氧化钨"]),
    "1548687": ("MoO2", None, ["molybdenum dioxide", "二氧化钼", "tugarinovite"]),
    "1548810": ("Co(OH)2", "Co(OH)2", ["cobalt hydroxide", "氢氧化钴", "cobaltous hydroxide"]),
    "1561804": ("LaFeO3", "LaFeO3", ["lanthanum ferrite", "铁酸镧", "orthoferrite"]),
    "2002799": ("TiB2", "TiB2", ["TiB2", "titanium diboride", "二硼化钛"]),
    "2004987": ("Ga2O3 (β)", "Ga2O3", ["β-Ga2O3", "gallium oxide", "氧化镓"]),
    "2020222": ("Te", None, ["tellurium", "碲"]),
    "2020756": ("V2O5", None, ["vanadium pentoxide", "vanadium(V) oxide", "五氧化二钒", "shcherbinaite"]),
    "2102087": ("KTaO3", "KTaO3", ["potassium tantalate", "钽酸钾"]),
    "2102123": ("Ta2O5 (β)", "Ta2O5", ["β-Ta2O5", "tantalum pentoxide", "五氧化二钽"]),
    "2102552": ("Si3N4 (β)", "Si3N4", ["Si3N4", "β-Si3N4", "silicon nitride", "氮化硅"]),
    "2106045": ("FeSi2 (β)", "FeSi2", ["FeSi2", "β-FeSi2", "iron disilicide", "二硅化铁"]),
    "2106881": ("Gd2O3", None, ["gadolinium oxide", "氧化钆"]),
    "2108252": ("Bi2WO6 (russellite)", "Bi2WO6", ["Bi2WO6", "russellite", "bismuth tungstate", "钨酸铋"]),
    "2214342": ("Ni5P4", "Ni5P4", ["Ni5P4", "pentanickel tetraphosphide"]),
    "2230972": ("Ag2Se (naumannite)", "Ag2Se", ["Ag2Se", "naumannite", "silver selenide", "硒化银"]),
    "2310009": ("In2O3", None, ["indium oxide", "氧化铟"]),
    "2310011": ("KNbO3", "KNbO3", ["potassium niobate", "铌酸钾"]),
    "2310465": ("MoTe2", "MoTe2", ["MoTe2", "molybdenum ditelluride", "二碲化钼"]),
    "4320485": ("Ni3N", "Ni3N", ["Ni3N", "nickel nitride", "氮化镍"]),
    "4501315": ("BiFeO3", "BiFeO3", ["bismuth ferrite", "铁酸铋", "BFO"]),
    "4509949": ("BiOCl", "BiOCl", ["bismuth oxychloride", "氯氧化铋", "bismoclite"]),
    "5000087": ("PbS (galena)", "PbS", ["PbS", "galena", "lead sulfide", "硫化铅", "方铅矿"]),
    "5000214": ("Sb", None, ["antimony", "锑"]),
    "7206470": ("SnO (romarchite)", "SnO", ["SnO", "romarchite", "tin(II) oxide", "氧化亚锡"]),
    "9000099": ("ZnCO3 (smithsonite)", "ZnCO3", ["ZnCO3", "smithsonite", "zinc carbonate", "碳酸锌", "菱锌矿"]),
    "9003475": ("MnO2 (ramsdellite)", "MnO2", ["ramsdellite", "γ-MnO2", "拉锰矿"]),
    "9004122": ("BaSO4 (barite)", "BaSO4", ["BaSO4", "barite", "barium sulfate", "硫酸钡", "重晶石"]),
    "9004225": ("Fe4N", "Fe4N", ["Fe4N", "roaldite", "iron nitride", "氮化铁"]),
    "9007047": ("FeSi", "FeSi", ["FeSi", "fersilicite", "iron silicide", "硅化铁"]),
    "9007572": ("CuFeS2 (chalcopyrite)", "CuFeS2", ["CuFeS2", "chalcopyrite", "copper iron sulfide", "黄铜矿"]),
    "9008085": ("Ga", None, ["gallium", "镓"]),
    "9008392": ("NiS2 (vaesite)", "NiS2", ["NiS2", "vaesite", "nickel disulfide", "二硫化镍"]),
    "9008393": ("CoS2 (cattierite)", "CoS2", ["CoS2", "cattierite", "cobalt disulfide", "二硫化钴"]),
    "9008464": ("Ca", None, ["calcium", "钙", "fcc calcium"]),
    "9008484": ("Sr", None, ["strontium", "锶"]),
    "9008490": ("Cd", None, ["cadmium", "镉"]),
    "9008499": ("Gd", None, ["gadolinium", "钆"]),
    "9008501": ("Hf", None, ["hafnium", "铪"]),
    "9008503": ("La", None, ["lanthanum", "镧"]),
    "9008508": ("Nd", None, ["neodymium", "钕"]),
    "9008512": ("Re", None, ["rhenium", "铼"]),
    "9008523": ("Zr", None, ["zirconium", "锆"]),
    "9008529": ("Ba", None, ["barium", "钡"]),
    "9008542": ("Li", None, ["lithium", "锂"]),
    "9008545": ("Na", None, ["sodium", "钠"]),
    "9008605": ("CaO", None, ["lime", "calcium oxide", "氧化钙", "生石灰"]),
    "9008665": ("LiCl", "LiCl", ["LiCl", "lithium chloride", "氯化锂"]),
    "9008667": ("LiF", "LiF", ["LiF", "griceite", "lithium fluoride", "氟化锂"]),
    "9008679": ("NaF (villiaumite)", "NaF", ["NaF", "villiaumite", "sodium fluoride", "氟化钠"]),
    "9008682": ("NbC", "NbC", ["NbC", "niobium carbide", "碳化铌"]),
    "9008731": ("TaC", "TaC", ["TaC", "tantalum carbide", "碳化钽"]),
    "9008764": ("VC", "VC", ["VC", "vanadium carbide", "碳化钒"]),
    "9008785": ("SnS (herzenbergite)", "SnS", ["SnS", "herzenbergite", "tin(II) sulfide", "硫化亚锡"]),
    "9008802": ("NiAl", "NiAl", ["NiAl", "nickel aluminide", "铝化镍"]),
    "9008857": ("ZnSe (stilleite)", "ZnSe", ["ZnSe", "stilleite", "zinc selenide", "硒化锌"]),
    "9008928": ("CoP", "CoP", ["CoP", "cobalt monophosphide", "磷化钴"]),
    "9008943": ("WP", "WP", ["WP", "tungsten phosphide", "磷化钨"]),
    "9008958": ("LiOH", "LiOH", ["lithium hydroxide", "氢氧化锂"]),
    "9008997": ("BN (h-BN)", "BN", ["BN", "h-BN", "hexagonal boron nitride", "boron nitride", "氮化硼", "六方氮化硼"]),
    "9009059": ("Li2O", "Li2O", ["Li2O", "lithium oxide", "氧化锂"]),
    "9009063": ("Na2O", "Na2O", ["Na2O", "sodium oxide", "氧化钠"]),
    "9009120": ("SnS2 (berndtite)", "SnS2", ["SnS2", "berndtite", "tin disulfide", "二硫化锡"]),
    "9009161": ("BiOBr", "BiOBr", ["bismuth oxybromide", "溴氧化铋"]),
    "9009202": ("Co2P", "Co2P", ["Co2P", "dicobalt phosphide", "磷化二钴"]),
    "9009240": ("NiS (millerite)", "NiS", ["NiS", "millerite", "nickel sulfide", "硫化镍", "针镍矿"]),
    "9009418": ("Na2CO3 (natrite)", "Na2CO3", ["Na2CO3", "natrite", "sodium carbonate", "碳酸钠", "纯碱"]),
    "9009449": ("CoOOH (heterogenite)", "CoOOH", ["CoOOH", "heterogenite", "cobalt oxyhydroxide", "羟基氧化钴"]),
    "9009584": ("CuS (covellite)", "CuS", ["CuS", "covellite", "copper sulfide", "硫化铜", "铜蓝"]),
    "9009641": ("Li2CO3 (zabuyelite)", "Li2CO3", ["Li2CO3", "zabuyelite", "lithium carbonate", "碳酸锂"]),
    "9009659": ("NaNO3 (nitratine)", "NaNO3", ["NaNO3", "nitratine", "sodium nitrate", "硝酸钠", "智利硝石"]),
    "9009905": ("Cr3C2", "Cr3C2", ["Cr3C2", "chromium carbide", "碳化铬"]),
    "9010210": ("MgCO3 (magnesite)", "MgCO3", ["MgCO3", "magnesite", "magnesium carbonate", "碳酸镁", "菱镁矿"]),
    "9010984": ("Y", None, ["yttrium", "钇"]),
    "9010987": ("Ce", None, ["cerium", "铈", "γ-Ce"]),
    "9011093": ("Ca5(PO4)3OH (hydroxyapatite)", "Ca5(PO4)3OH", ["Ca5(PO4)3OH", "hydroxyapatite", "hydroxylapatite", "羟基磷灰石"]),
    "9011118": ("Ag3Sn", "Ag3Sn", ["Ag3Sn", "silver tin"]),
    "9011261": ("MgTiO3 (geikielite)", "MgTiO3", ["MgTiO3", "geikielite", "magnesium titanate", "钛酸镁"]),
    "9011359": ("PbSe (clausthalite)", "PbSe", ["PbSe", "clausthalite", "lead selenide", "硒化铅"]),
    "9011414": ("Ag2S (acanthite)", "Ag2S", ["Ag2S", "acanthite", "silver sulfide", "硫化银", "辉银矿"]),
    "9011657": ("AlN", "AlN", ["AlN", "aluminum nitride", "氮化铝"]),
    "9011658": ("GaN", "GaN", ["GaN", "gallium nitride", "氮化镓"]),
    "9011663": ("CdS (greenockite)", "CdS", ["CdS", "greenockite", "cadmium sulfide", "硫化镉"]),
    "9011664": ("CdSe (cadmoselite)", "CdSe", ["CdSe", "cadmoselite", "cadmium selenide", "硒化镉"]),
    "9011704": ("Sc", None, ["scandium", "钪"]),
    "9011970": ("K", None, ["potassium", "钾"]),
    "9011999": ("Ge", None, ["germanium", "锗"]),
    "9012123": ("Fe2P", "Fe2P", ["Fe2P", "diiron phosphide", "磷化二铁", "barringerite"]),
    "9012191": ("WS2", "WS2", ["WS2", "tungstenite", "tungsten disulfide", "二硫化钨"]),
    "9012193": ("WSe2", "WSe2", ["WSe2", "tungsten diselenide", "二硒化钨"]),
    "9012374": ("In", None, ["indium", "铟"]),
    "9012438": ("CuFe2O4 (cuprospinel)", "CuFe2O4", ["CuFe2O4", "cuprospinel", "copper ferrite", "铁酸铜"]),
    "9012441": ("ZnFe2O4 (franklinite)", "ZnFe2O4", ["ZnFe2O4", "franklinite", "zinc ferrite", "铁酸锌"]),
    "9012501": ("Se", None, ["selenium", "硒"]),
    "9012702": ("PbO (litharge)", "PbO", ["PbO", "litharge", "lead(II) oxide", "氧化铅", "密陀僧"]),
    "9012754": ("KNO3 (niter)", "KNO3", ["KNO3", "niter", "potassium nitrate", "硝酸钾", "硝石"]),
    "9013303": ("WC", "WC", ["WC", "tungsten carbide", "碳化钨"]),
    "9013470": ("HfO2", None, ["hafnia", "hafnium dioxide", "二氧化铪", "氧化铪"]),
    "9013802": ("SrCO3 (strontianite)", "SrCO3", ["SrCO3", "strontianite", "strontium carbonate", "碳酸锶", "菱锶矿"]),
    "9014175": ("PbO2 (plattnerite)", "PbO2", ["PbO2", "plattnerite", "lead dioxide", "二氧化铅"]),
    "9014898": ("V2O3", "V2O3", ["vanadium trioxide", "karelianite", "三氧化二钒"]),
    "9016584": ("Fe3C (cementite)", "Fe3C", ["Fe3C", "cementite", "iron carbide", "碳化三铁", "渗碳体"]),
    "9016714": ("ZrO2 (baddeleyite)", "ZrO2", ["baddeleyite", "m-ZrO2", "monoclinic zirconia", "氧化锆", "斜锆石"]),
    "9016728": ("Cr2O3 (eskolaite)", "Cr2O3", ["Cr2O3", "eskolaite", "chromia", "chromium oxide", "三氧化二铬", "氧化铬", "绿铬矿"]),
    "9017753": ("FeP", "FeP", ["FeP", "iron monophosphide", "磷化铁", "murashkoite"]),
    "9017811": ("CaSO4 (anhydrite)", "CaSO4", ["CaSO4", "anhydrite", "calcium sulfate", "硫酸钙", "硬石膏"]),
}
VERSION = "2026-12-26.1"
CHECKED = "2026-12-26"
ELEMENTS = {
    "Cu", "Ag", "Au", "Pt", "Pd", "Rh", "Ru", "Ir", "Os", "Ni", "Co", "Fe", "Zn",
    "Sn", "Bi", "Pb", "Ti", "Al", "Mg", "Mn", "Cr", "Mo", "W", "V", "Nb", "Ta",
}


def build(cif_dir: Path, output: Path, version: str = VERSION, checked: str = CHECKED) -> dict:
    """Build the library from every CIF in *cif_dir*.

    Records keep the order of sorted CIF names; phases sharing (formula,
    space group) are kept once (first file wins), so the output is stable
    for a given folder of CIFs.
    """
    records, seen = {}, {}
    for path in sorted(cif_dir.glob("*.cif")):
        cod = path.stem
        try:
            name, formula, aliases = NOTES.get(cod, (None, None, []))
            row = from_cif(path, identifier=f"COD-{cod}", formula=formula)
        except Exception as exc:  # keep building; report skipped CIFs
            print(f"skip {path.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        key = (row["formula"], row["space_group"])
        if key in seen:
            continue
        seen[key] = cod
        row["name"] = name or row["formula"]
        keys = [row["formula"], row["name"], *aliases]
        row["aliases"] = sorted({a for a in keys if a and a != row["name"]} | set(row["aliases"]))
        row["source"] = {
            "type": "calculated from published crystal structure",
            "database": "COD",
            "number": cod,
            "license": "CC0-1.0",
            "url": f"https://www.crystallography.net/cod/{cod}.cif",
        }
        row["kind"] = "simulation"
        records[row["id"]] = row
    if len(records) < 50:
        raise SystemExit(f"Only {len(records)} phases built; check the CIF folder")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf8") as stream:
        json.dump({"schema": "spi-powder-1", "version": version,
                   "checked": checked, "phases": list(records.values())},
                  stream, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return {"phases": len(records), "bytes": output.stat().st_size}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cif_dir", type=Path)
    parser.add_argument("--output", type=Path,
                        default=ROOT / "scientific-ppt-illustration" / "assets" / "xrd" / "phases.json")
    parser.add_argument("--version", default=VERSION, help="library version string written to the JSON")
    parser.add_argument("--checked", default=CHECKED, help="verification date written to the JSON")
    args = parser.parse_args()
    print(json.dumps(build(args.cif_dir, args.output, args.version, args.checked), ensure_ascii=False))
