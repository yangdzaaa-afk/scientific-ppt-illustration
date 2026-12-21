# 保留已有文件的署名

编辑或另存已有 PPTX、DOCX、XLSX 时，传入编辑前的原文件。即使宿主重写属性，也按原文件恢复作者和创建日期，保留匿名状态。修改者使用本机当前账户。仅复制时保留全部原始字节。

```python
from office_output import save, write
save(document, "edited.pptx", source="original.pptx")
write(original_bytes, "copy.pptx", edited=False)
```

覆盖保存时可由已有目标读取原属性。新建文档可用 new=True 明确指定。内嵌 Office 文档按相同包内路径分别恢复作者、创建日期和最后修改者。替换或重排附件时需核对路径与对象的对应关系。专有二进制对象的内部属性由原生软件管理。

## 自动化会话保护

PowerPoint、Excel、Word 等 COM 自动化应创建独立实例，并在该实例中打开任务副本。当前工具统一复用 `scripts/office_session.py`，由它调用 `DispatchEx`。如果 Office 应用对象提供窗口句柄，脚本从该 COM 对象的窗口句柄读取 PID，再核对可执行文件。没有句柄时才使用启动前后的进程差集，并在出现多个同名候选时直接失败。不得通过普通 `Dispatch` 接管用户实例，不得按进程名、窗口标题或不确定的 PID 结束进程。只关闭本任务打开的文档和本任务创建的应用实例。关闭前复核 PID、路径与窗口状态。任务结束时通过同一自动化对象请求正常退出，并等待该进程句柄结束。若实例归属、文档归属或保存状态无法确定，保留现场并报告，不强制终止，也不关闭其他 Office 文档。

## Word 和 Excel 的实际编辑入口

需要宿主实际重算、更新字段或确认保存后显示内容时，使用 `scripts/office_documents.py`。它只接受新输出路径，先复制源文件到任务临时目录，再通过 `word_session()` 或 `excel_session()` 的私有实例编辑、保存、重新打开和回读。最终文件经过 `office_output.write(..., source=...)`，保留原作者和创建日期。源文件、用户已打开的文档和用户的 Office 进程不会被修改或关闭。

Word 用小型 JSON 替换表，支持正文以及可访问的故事范围：

```powershell
python scripts/office_documents.py word source.docx edited.docx word-edits.json
```

```json
{"replacements":[{"find":"TiO₂","replace":"TiO2"}]}
```

Excel 用小型单元格更新表，`value` 和 `formula` 必须二选一。公式更新后默认执行完整重算，再重开检查公式或数值：

```powershell
python scripts/office_documents.py excel source.xlsx edited.xlsx excel-edits.json
```

```json
{"updates":[
  {"sheet":"Data","cell":"B2","value":1.25},
  {"sheet":"Summary","cell":"C4","formula":"=SUM(Data!B:B)"}
]}
```

这条入口用于需要 Word/Excel 原生行为的编辑。仅需修改 OOXML 文本属性或保留未触碰的包部件时，继续使用 `native_scripts.py`、`openpyxl` 或现有文件级脚本，避免无意义地启动 Office。COM 实机验证仍只代表 Windows 上实际打开过的结果，不能外推到 macOS。
