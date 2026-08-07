# S01-S06：入口、输入和特征

## 当前状态：Verified

- S01：正式 CLI/workflow 统一成功、复核和异常终态。
- S02：输入和模板建立不可变工作副本并记录 SHA-256；原文件未修改。
- S03：对象提取保留段落、表格、节、图片和未知节点。
- S04：`document.xml` body 顺序和稳定 `SourceReference` 在真实 PDR 中完整生成。
- S05：RawDocument/schema 通过校验并写入 sidecar。
- S06：`UnrecognizedImageError` 被安全处理为未知图片度量；原媒体、关系和结构不变，完整 feature report 生成并进入 S07。

正式 PDR 的 1626 个段落、107 个表格、39 个节和 68 个图片关系均进入后续流程。ZIP 目录标记不再被误计为有效部件或媒体。
