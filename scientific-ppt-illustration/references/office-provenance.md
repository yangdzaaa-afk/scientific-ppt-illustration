# 保留已有文件的署名

编辑或另存已有 PPTX、DOCX、XLSX 时，传入编辑前的原文件。即使宿主重写属性，也按原文件恢复作者和创建日期，保留匿名状态。修改者使用本机当前账户。仅复制时保留全部原始字节。

```python
from office_output import save, write
save(document, "edited.pptx", source="original.pptx")
write(original_bytes, "copy.pptx", edited=False)
```

覆盖保存时可由已有目标读取原属性。新建文档可用 new=True 明确指定。内嵌 Office 文档按相同包内路径分别恢复作者、创建日期和最后修改者。替换或重排附件时需核对路径与对象的对应关系。专有二进制对象的内部属性由原生软件管理。

## 文件级文字与插图更新

术语、图号、图注和 PPT 备注优先走文件级替换。省略输出时只回报各部件的命中数，带输出时写入修订稿。正文和 SI 可复用同一份术语表。

~~~powershell
python scripts/office_documents.py text source.docx edits.json
python scripts/office_documents.py text source.docx edits.json --output revised.docx
~~~

~~~json
{"replacements":[{"find":"Material X","replace":"Material X_{2}","expected":2}]}
~~~

匹配区分大小写，可跨同一段的普通文本 run。检索统一使用基础字符，例如下标数字 ₂ 与 2 共用检索键。针对独立术语、编号和标识符，在对应规则中加 `"match":"whole_word"`。Unicode 字母、数字和下划线算作词内字符，因此 `xy` 只匹配独立的 `xy`，`xy2`、`xyz`、`zxyz` 保持原样。标点和空格可作边界。`"match":"substring"` 及省略 `match` 都沿用子串匹配。

同一位置的合格命中取最长项，替换结果本次跳过。新文字继承起始 run 的样式，按 `_{…}`、`^{…}` 标记应用原生上下标。覆盖 Word 正文、页眉页脚、脚注和尾注，以及 PPT 幻灯片和备注。字段、追踪修订、超链接与段内制表或换行构成匹配边界。`expected` 是当前文件的可选命中数守卫。

化学式规则可用 `"match":"chemical_formula"`。检索 `"O₂"` 时可命中 `"O₂自由基"` 中的式子，邻接拉丁字母、数字以及显式电荷和自由基符号会阻止局部命中。检索带电式可直接写 Unicode 或用 `"O_{2}^{−}"`，电荷中的 `-` 和 `−` 可以互换。此模式按明确书写的式子和边界匹配。

同步 Word 里的 Figure 预览时，顶层可加 `images`。每项给出 `part`、`source` 和 `expected_sha256`。`part` 是 Word 包内现有 PNG 或 JPEG 的路径，`source` 相对请求文件解析。工具校验旧图指纹、唯一引用与宽高比，沿用原有版面、尺寸及裁切。源文件被占用时，可先交付独立路径的修订稿。

## 自动化会话保护

三个宿主统一使用 `scripts/office_session.py` 和 `DispatchEx`。脚本先记录已有 PID，拒绝可见实例、已有文档或受保护视图。优先从 COM 窗口句柄绑定 PID。Word 没有应用句柄时读取临时空白文档窗口，隐藏 PowerPoint 没有窗口时通过该实例打开唯一的临时 PPTX，由 Windows Restart Manager 查询唯一占用者。探针用完立即关闭，禁止从同名进程差集猜测归属。

PID 必须为新进程，进程句柄和宿主程序名必须一致。退出前再次核对绑定、可见性和文档数。归属不明时拒绝 Quit，确认后仅正常退出该实例并等待最多 30 秒。调用方须先关闭任务文档并释放 COM 子对象，禁止强制结束进程。

自写批处理时，离开私有会话前在 `finally` 关闭文档并清空 Python 持有的 Document、Presentation、Slide、Shape 或 Range 引用。`Close()` 后，仍被 Python 变量持有的 COM 引用可能让宿主留到退出超时。PowerPoint 检查受影响页时可使用[原生预览入口](quality-gates.md#在改稿中检查受影响的页)，由现有代码管理会话和引用释放。

## Word 和 Excel 的实际编辑入口

需要宿主实际重算、更新字段或确认保存后显示内容时，使用 `scripts/office_documents.py`。它只接受新输出路径，先复制源文件到任务临时目录，再通过 `word_session()` 或 `excel_session()` 的私有实例编辑、保存、重新打开和回读。最终文件经过 `office_output.write(..., source=...)`，保留原作者和创建日期。源文件、用户已打开的文档和用户的 Office 进程不会被修改或关闭。

Word 用小型 JSON 替换表，支持正文以及可访问的故事范围：

```powershell
python scripts/office_documents.py word source.docx edited.docx word-edits.json
```

```json
{"replacements":[{"find":"Figure S3","replace":"Figure S4"}]}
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

## 只换一个共用图片的对象

Word 正文图片可用唯一的绘图名称 `name` 或包围单张图片的 `bookmark` 定位。PPT 使用实际页序 `slide` 与唯一的 `name`。图片多次复用时加 `"isolate":true`，只为选中对象新建图片和引用，其余对象继续引用原图。独占图片仍只替换媒体字节。支持在同一次操作里为多个位置分别换图、改普通文本。干跑也会检查旧图指纹和尺寸。

```json
{"images":[{"name":"Figure S31","source":"page-1.png","expected_sha256":"<旧图 SHA-256>","isolate":true}]}
```

直接指定 Word 媒体路径 `part` 时无法区分使用位置，仅用于独占图片。保留图形尺寸与裁切，图片须同格式且宽高比接近。PPT 支持另选 `fit: "contain"`。不替换 OLE 预览或 SVG 后备图。变动包部件列在 `changed_parts`，新图片路径列在 `images`。
