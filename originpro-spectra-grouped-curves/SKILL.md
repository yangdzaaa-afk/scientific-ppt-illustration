---
name: originpro-spectra-grouped-curves
description: Origin 原始光谱分析、原生曲线分组、联动图例与 OPJU 编辑。普通文档或无关分析不使用。
---

先按本文件所在目录解析并读取 [科研工作流](../scientific-ppt-illustration/SKILL.md)。共用该目录的 scripts/scientific_ppt.py --brief --execute，传 --request 和各 --source 的绝对路径。只读任务不传输出文件路径。若主包缺失，说明安装不完整，避免误用其他同名脚本。

只要求所有半高交点、区分上下穿时，使用同一只读入口。已明确归一化、谱数、第一列能量单位和线性插值时保留原话，不把“半高交点”改成导数峰。要求同目录 JSON 时传 --audit-json 和源表同目录的新路径，核对 xanes_report 及完整交点，不启动 Origin。

分析和原始曲线建图分步做。先核实列、单位和边位定义。半高边位可用「分析 XANES 半高边位，第一列为能量 eV，其余三列为样品谱。」按实际单位和列数调整。仅对边阶已归一至 0–1 的谱把 0.5 当作半高，列出多次穿越和适用条件，不用导数峰替代。原生分组建图用明确的图形子请求，例如「用 Origin 在同一图框绘制原生分组折线，第一列为 X，其余列为 Y，纵轴为‘信号’，组内批量换色」。替换为已核实的轴名，未知单位不臆造。只在获准时加 --allow-host 输出新 OPJU。用私有实例重开核查原表、曲线组与联动图例。

正文/SI 引用核查与 XANES 半高边位要做成一页可编辑组会 PPT 时，不拆成互不相干的脚本。向共用主入口一次传原请求、两份 DOCX、共享 X 的谱表和新目录，见[联合简报](../scientific-ppt-illustration/references/agent-paper-workflows.md)。
