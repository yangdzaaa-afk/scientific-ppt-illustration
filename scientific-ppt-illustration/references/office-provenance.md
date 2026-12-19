# 保留已有文件的署名

编辑或另存已有 PPTX、DOCX、XLSX 时，传入编辑前的原文件。即使宿主重写属性，也按原文件恢复作者和创建日期，保留匿名状态。修改者使用本机当前账户。仅复制时保留全部原始字节。

```python
from office_output import save, write
save(document, "edited.pptx", source="original.pptx")
write(original_bytes, "copy.pptx", edited=False)
```

覆盖保存时可由已有目标读取原属性。新建文档可用 new=True 明确指定。内嵌 Office 文档按相同包内路径分别恢复作者、创建日期和最后修改者。替换或重排附件时需核对路径与对象的对应关系。专有二进制对象的内部属性由原生软件管理。
