---
name: word-manuscript-si-crossrefs
description: 科研 Word 正文、SI 期刊排版和图表公式交叉引用审查。普通文书不使用。
---

先按本文件所在目录解析并读取 [科研工作流](../scientific-ppt-illustration/SKILL.md)。共用该目录的 scripts/scientific_ppt.py --brief --execute，传 --request 和各 --source 的绝对路径。只读任务不传输出文件路径。若主包缺失，说明安装不完整，避免误用其他同名脚本。

排版和核查分开绑定。排版只传待改的 DOCX 和新路径。核查传正文和 SI，保持用户要求的版本和顺序，以“只读核查正文和 SI 的图表交叉引用，检查 REF 域和书签，不修改任何文档。”运行，加 --audit-json 保存完整记录。逐项核实用户指定的公式、Scheme、同号错绑等覆盖范围，不刷新域。
