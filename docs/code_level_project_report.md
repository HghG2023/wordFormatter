# 项目代码层面说明报告

更新日期：2026-07-29。

## 主线与入口

主线包为 `src/document_engine`，正式入口为 `python -m document_engine.cli.main`，工作流由 `workflow/process.py`、`prepare.py` 和 `compile.py` 组织。兼容入口仍在仓库中，但不是当前 CLI 的验收依据。

## 当前调用链

```text
DOCX 安全检查/快照
  -> Ordered Block Stream / RawDocument / Features
  -> Evidence / Provider / 全局标题层级校验 / Resolver
  -> DocumentTree
  -> 模板 StyleCatalog / StyleBinding
  -> 基础 RenderTree
  -> refinement inventory / plan / operation graph
  -> 原位事务执行
  -> 字段终结
  -> 内容、结构、媒体、关系、布局和质量门禁
  -> 原子发布
```

Renderer 不负责重新猜测语义；样式角色来自 DocumentTree 和唯一 StyleBinding。refinement 通过 `RefinementPlanCompiler` 合入 RenderTree，而非绕过主树直接运行。

## 主要模块

- `input`、`raw`：DOCX 包、块流、源引用、事实和特征。
- `recognition`：规则证据、Provider、决策哈希、全局标题层级校验和 Resolver。
- `tree`：DocumentTree 构建与校验。
- `template`、`template_style`：真实模板样式、锚点、依赖与绑定。
- `refinement`：原生 Word 清单、插件计划、冲突/依赖和微排版。
- `render_tree`、`renderer`：声明式操作、注册处理器、原位事务、字段终结。
- `quality`、`review`：完整性、结构、字段、布局、视觉和审阅报告。
- `workflow`、`cli`、`batch`：正式编排、命令行和批处理。

## 最新实测边界

自动测试为 `168 passed, 1 skipped`。当前真实 PDR 已完成准备、决策、全文标题层级校验、DocumentTree、公司模板 StyleBinding、refinement、原位编译、完整性门禁和原子发布。正式状态为 `review_required`，4227 个渲染操作成功、0 失败；132/132 有效包部件、107/107 表格和 68/68 图片关系保持一致。107 张表都只执行一次顶部表头加粗；规则模式下 130 个标题结构异常进入复核。默认只启用表格与图片增强，其他增强由模板和显式配置决定。

完整逐节点证据见 `docs/project_flow/flow_registry.yaml`，详细报告见 `docs/testing/pdr_current_function_audit_20260729.md`。
