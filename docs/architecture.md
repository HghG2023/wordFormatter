# 企业 DOCX 编译架构

正式主链路是单向、可回放的编译流程：

```mermaid
flowchart LR
  A["DOCX ZIP / OOXML"] --> B["Ordered Block Stream"]
  B --> C["RawDocument + SourceReference"]
  C --> D["Feature Report + Rule Evidence"]
  D --> E["Provider-neutral Decision Request"]
  E --> F["OpenAI-compatible / File / Callback / RuleOnly"]
  F --> G["Decision Resolver"]
  G --> H["DocumentTree"]
  H --> I["StyleCatalog + exact StyleBinding"]
  I --> J["Base RenderTree"]
  J --> R["Refinement Inventory + Plan"]
  R --> O["Plan Compiler / Operation Graph"]
  O --> K["In-place DOCX Compiler"]
  K --> L["Integrity + Quality Gates"]
  L --> P["Atomic Publish"]
```

## 分层职责

`input` 以 `document.xml` 的真实 body 顺序提取段落、表格、图片容器、分节和未知对象，同时检查 ZIP 规模、路径、XML 和关系。`raw` 只保存源事实，不做语义分类。

`recognition` 将特征、上下文窗口和规则证据放入中立决策协议。Provider 只返回语义角色、层级、置信度和简短原因；Word 样式名不得进入决策协议。首次识别后，`heading_hierarchy` 统一比较全文标题的跳级、编号深度、列表形态、同级格式和样式冲突；AI 模式只对异常标题执行禁止升级的二次复核，规则/外部文件模式保守标记复核。Resolver 再执行对象类型硬约束、标题唯一性、正文误判保护以及图表题绑定，并避免把全局异常标题确定性提升。

`tree` 只消费 `resolved_decisions`。Tree Builder 不重新猜测语义。未实现的注册角色进入复核并安全透传。

`template` 从模板 DOCX 建立 StyleCatalog，按 profile 或已确认锚点解析唯一 StyleBinding，并收集 basedOn/next/link/numbering 依赖。严格模式下任何缺失或冲突都会阻断。

`render_tree` 生成基础声明式 RenderOperation。启用 refinement 时，原生 Word 清单和插件生成确定性计划，`RefinementPlanCompiler` 把计划操作并入同一 RenderTree。正式路径默认禁止无授权 `set_text`；`renderer` 先导入必要样式和编号，再通过结构化 SourceReference 定位原对象并事务执行。

`quality` 比较处理前后的可见文本 hash、对象计数、media hash、关系目标、XML、样式依赖及 `python-docx` 重新打开结果。失败不能静默降级。

## 不变量

- 每个 RawItem、Decision、TreeNode、RenderNode 和 RenderOperation 均能关联 `source_id`。
- 决策 request/response 通过 canonical JSON hash 绑定。
- 原位编译前验证源文件 SHA-256，防止在准备和编译间被替换。
- 文件写入采用同目录临时文件加 `os.replace`。
- job 工作区内的路径必须解析在工作区根目录之下。
- Provider 对象、SDK 响应和凭据不会进入后续产物。

旧 Recognition/Renderer 仅由 deprecated `process_one()` 和历史测试使用，不是正式 CLI 或 workflow 的主链路。

## 复杂文档边界

未知图片尺寸、既有断链引用、复杂域、浮动对象和未注册语义角色会进入保守透传或人工复核。引擎不执行宏，不把 PDF 当作正式结构输入，也不保证仅凭 `python-docx` 即可获得与目标 Office 环境完全一致的分页。需要新鲜域结果或 PDF 时，必须选择可用的 Word/LibreOffice 终结后端并通过对应质量门禁。
