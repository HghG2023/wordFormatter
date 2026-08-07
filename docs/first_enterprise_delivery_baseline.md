# 第一次企业级交付基线审计

> 历史记录：本文保留首次交付时的基线事实，不代表当前产品状态。2026-07-29 代码和 PDR 结果见 `docs/testing/pdr_current_function_audit_20260729.md` 与 `docs/current_code_audit.md`。

审计时间：2026-07-24

基线分支：`EnterpriseProductVersion`（提交 `945102c`）
开发分支：`feat/enterprise-docx-semantic-pipeline`

## 测试基线

- 运行环境：本机 `D:\Anaconda\python.exe`，Python 3.11.5。
- 依赖版本：python-docx 1.1.2、PyYAML 6.0.2、pytest 7.4.4。
- 命令：`python -m pytest -q`。
- 结果：23 passed，0 failed，0 skipped，耗时 1.30 秒。
- 用户明确要求复用本机 Python 环境，因此没有保留虚拟环境。

## 当前模块结构与主链路

当前唯一主包为 `src/document_engine`，已经具备 input、raw、recognition、tree、template、template_style、render_tree、renderer、quality 和 cli 等模块。可运行主链路为：

```text
DOCX/TXT/Markdown/OCR
  -> RawDocument
  -> rules 或旧 ai_rules 识别
  -> DocumentTree
  -> TemplateProfile/AnchorMapping
  -> RenderTree
  -> inplace/rebuild renderer
  -> styled.docx + 基础 JSON/HTML 报告
```

## 本次修改的核心模块

- `contracts`：结构化 SourceReference、语义角色、决策协议、样式绑定、任务清单。
- `input` / `raw`：DOCX 正文统一 Block Stream、高保真特征、包清单和稳定事实 Schema。
- `recognition`：规则证据、可替换 Provider、请求哈希、Resolver 和可回放协议。
- `tree`：仅消费已解析决策，补齐标题恢复、主标题、题注评分绑定与安全透传。
- `template`：样式目录、严格 StyleBinding、依赖闭包与编译前校验。
- `render_tree` / `renderer`：默认不改文本的 RenderOperation、结构化 SourceLocator、原位编译与操作级报告。
- `quality` / `workflow` / `cli`：内容完整性与 DOCX 包检查、prepare/compile/process 工作流、全量产物与状态门禁。
- `tests` / `examples` / `docs`：契约、集成、回归、幂等、性能基线和可运行示例。

## 已发现兼容风险

1. DOCX 段落、表格和图片当前分别枚举，真实混排顺序会丢失。
2. `paragraph:12` / `table:0` 是唯一定位信息，无法检测对象替换或结构漂移。
3. RawDocument 当前混合事实字段且缺少 schema 级验证、源文件 hash 和包清单。
4. `ai_rules` 依赖单一 `classify_with_ai()` 占位函数，不能回放、替换或严格校验。
5. Tree Builder 当前自行选择最高置信候选，规则、AI 和全局解析职责未分离。
6. 题注当前绑定最近同类对象，无法表达多候选、低置信度和章节约束。
7. 模板锚点把 style name/style id 拼接成逗号字符串，Renderer 运行时试错，存在错误样式静默通过风险。
8. RenderTree 默认生成 `set_text`，会改写标题/题注；direct formatting 清理会破坏局部 run 语义。
9. 原位渲染只建立分离的 paragraph/table 索引，找不到 source_ref 时会跳过而非阻断。
10. 现有集成测试主要验证产物存在，尚未验证正文、图片、表格和 OOXML 关系完整性。
11. 现有全局 ID 生成器会 reset，不适合并发任务和稳定回放。
12. 现有 CLI 把业务流程写在入口函数中，缺少 prepare/compile、外部决策包和完整产物契约。

本记录仅描述修改前基线。最终交付能力、测试数量和已知限制以 `docs/first_enterprise_delivery.md` 与 `docs/testing_and_acceptance.md` 为准。
