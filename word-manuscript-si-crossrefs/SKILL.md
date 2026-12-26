---
name: word-manuscript-si-crossrefs
description: 科研 Word 正文按主图 PPT 换图、SI 期刊排版和图表公式交叉引用审查。普通文书不使用。
---

先按本文件所在目录解析并读取 [科研工作流](../scientific-ppt-illustration/SKILL.md)。共用该目录的 scripts/scientific_ppt.py --brief --execute，传 --request 和各 --source 的绝对路径。只读任务不传输出文件路径。若主包缺失，说明安装不完整，避免误用其他同名脚本。

保持用户原话和各输入角色。若要求按期刊排版正文并核查正文及 SI，先向主入口提交完整联合请求、两份原文件及新输出目录，核对 main.docx、原样 SI.docx 和 journal-review.json，确认核查指纹绑定排版后的正文。仅在联合路由不支持或用户明确要求审查其他版本时分步；必须核对审查版本，不能默认审查排版前正文。独立排版只传待改的 DOCX 和新路径；独立只读核查传正文和 SI，不传输出目录，加 --audit-json 保存完整记录。不刷新域，逐项核实用户指定的公式、Scheme、同号错绑等覆盖范围。

正文/SI 引用核查与 XANES 半高边位要做成一页可编辑组会 PPT 时，不拆成互不相干的脚本。向共用主入口一次传原请求、两份 DOCX、共享 X 的谱表和新目录，见[联合简报](../scientific-ppt-illustration/references/agent-paper-workflows.md)。

按已保存主图 PPT 更新 Word 组图时走[先核图再替换](../scientific-ppt-illustration/references/peer-figure-sync.md)。可从 scientific_ppt.py 直接生成整图/局部审阅包；凭明确授权和收据指纹另存候选稿，保留正文、题注、引用和 SI。

JACS Communication 没有授权正文版式时，不套用 Article 样式。若作者提供本地样式，可用「用本地样式 style.json 排版正文，按 JACS Communication 投稿要求核查正文和 SI」，依序传主文、SI、指名的 JSON 和新目录。一次生成保留修订的候选稿与联合核查；跟踪关闭不等于未决修订清零。见[范围和命令](../scientific-ppt-illustration/references/manuscript-semantics-lint.md)。
