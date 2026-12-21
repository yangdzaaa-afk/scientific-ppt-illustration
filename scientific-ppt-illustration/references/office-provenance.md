# 保留已有文件的署名

编辑或另存已有 PPTX、DOCX、XLSX 时，传入编辑前的原文件。即使宿主重写属性，也按原文件恢复作者和创建日期，保留匿名状态。修改者使用本机当前账户。仅复制时保留全部原始字节。

```python
from office_output import save, write
save(document, "edited.pptx", source="original.pptx")
write(original_bytes, "copy.pptx", edited=False)
```

覆盖保存时可由已有目标读取原属性。新建文档可用 new=True 明确指定。内嵌 Office 文档按相同包内路径分别恢复作者、创建日期和最后修改者。替换或重排附件时需核对路径与对象的对应关系。专有二进制对象的内部属性由原生软件管理。

## 自动化会话保护

PowerPoint、Excel、Word 等 COM 自动化应创建独立实例，并在该实例中打开任务副本。当前 PowerPoint 工具统一复用 `scripts/office_session.py`，由它调用 `DispatchEx` 并在上下文结束时退出本任务实例。不得通过普通 `Dispatch` 接管用户实例，不得按进程名、窗口标题或不确定的 PID 结束进程。只关闭本任务打开的文档和本任务创建的应用实例。先记录启动前的 PID，再从自动化对象识别新实例并持有其进程句柄。关闭前复核 PID、路径与窗口状态。任务结束时通过同一自动化对象请求正常退出，并等待该进程句柄结束。若实例归属、文档归属或保存状态无法确定，保留现场并报告，不强制终止，也不关闭其他 Office 文档。
