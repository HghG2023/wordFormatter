# DOCX SourceReference

SourceReference 是从 JSON 决策一直回溯到 OOXML 原对象的稳定定位合同：

```text
source_id                 任务内稳定 ID
part_name                 例如 word/document.xml
body_order                document.xml body 的真实子节点顺序
object_kind               paragraph/table/figure_container/section_break/unknown
xml_tag / xml_path        结构位置
paragraph_index           兼容性索引，可为空
table_index               兼容性索引，可为空
relationship_ids          对象引用的关系 ID
fingerprint               原始元素 OOXML SHA-256
schema_version            source-reference-v1
```

提取器直接遍历 body 子元素，因此不会把 `document.paragraphs` 与 `document.tables` 两个列表错误拼接。图片段落保留为独立 `figure_container`，分节和未知节点也进入流。

编译阶段 SourceLocator 同时验证 source_id、part、body_order、对象类型和 fingerprint。准备后若源文件 SHA-256 改变，或对象发生移动/替换，操作会失败并进入审计；不会回退到“最近的段落”。历史字符串 source_ref 仅作为兼容读取能力保留。
