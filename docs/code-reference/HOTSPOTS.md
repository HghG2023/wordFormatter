# 故障与扩展定位表

本页人工维护。它回答“改哪里”，自动生成的包页面回答“该文件里有哪些符号”。

## 主流程

| 需求/阶段 | 第一入口 | 下游实现 | 首选测试 |
| --- | --- | --- | --- |
| 新建、规划、执行、验证、发布 | `application/service.py` 的 `FormattingService` | `workflow/prepare.py`、`workflow/compile.py` | `tests/integration/test_application_service.py` |
| JobSpec、复核、批准、反馈契约 | `application/contracts.py` | `application/capabilities.py` | `tests/unit/test_application_contracts.py` |
| SQLite 状态和 append-only 历史 | `application/store.py` 的 `JobStore` | `application/service.py` | 应用服务集成测试 |
| Web 路由、CSRF、会话、SSE | `webapp/app.py` 的 `create_app` | `webapp/worker.py` | `tests/unit/test_webapp.py` |
| CLI 命令与本机 Web 启动 | `cli/main.py` | `application/service.py`、`webapp/app.py` | CLI 契约/回归测试 |

## DeepSeek 与语义分类

| 修改目标 | 定位点 | 必须保持 |
| --- | --- | --- |
| Flash/Pro 模型名、阈值、升级规则 | `recognition/providers/deepseek_provider.py` | Flash 低置信或冲突升级 Pro；Pro 不确定进入人工复核 |
| Responses API、JSON Schema、超时/重试 | `recognition/providers/openai_compatible_provider.py` | 请求 hash、覆盖率和响应 Schema 必须校验；不得记录密钥/原始正文 |
| 硬规则事实 | `recognition/rule_evidence.py`、`recognition/providers/rule_only.py` | 表格、图片容器等硬事实不能被模型覆盖 |
| 决策请求与响应契约 | `contracts/decision.py` | source hash 和全量 source ID 覆盖 |
| 低置信人工项 | `FormattingService._semantic_plan` | 金标校准前，纯 AI 结论不能绕过预审 |

新增模型 Provider 时实现同一决策契约，不要让 Provider 直接依赖渲染器。密钥只能来自环境变量或操作系统秘密存储。

## Capability 与范围门禁

| 修改目标 | 定位点 | 必须同步 |
| --- | --- | --- |
| 新增独立能力 | `application/capabilities.py` 的 `CAPABILITY_MANIFESTS` | 配置 Schema、读写集合、允许操作、风险、验证器、测试 |
| 插件到 Capability 归因 | `application/capabilities.py` 的 `plugin_capability` | 编译期 operation provenance 与实际 OOXML 差异归因 |
| 严格选择策略 | `contracts/job_manifest.py`、`refinement/config.py` | 默认 `scope_policy=strict-selected` |
| RenderTree 写范围 | `render_tree/builder.py`、`render_tree/validator.py` | 未选择能力只能保留/只读，不能写 |
| Refinement 操作范围 | `refinement/plan_compiler.py` | 越权操作返回 `CAPABILITY_SCOPE_VIOLATION` |
| 表格/图片/题注实现 | `refinement/feature_plugins.py` | source ID 稳定、对象级覆盖、内容保真 |

如果新增操作类型，还要更新 operation registry/executor、相应 OOXML operation、Capability `allowed_operations` 和范围测试。

## DOCX 写入与保真

| 对象/问题 | 主要实现 | 检查点 |
| --- | --- | --- |
| 原位样式编译 | `renderer/docx_inplace_compiler.py` | 不重建正文，不改变未授权文本 |
| OOXML 操作执行 | `renderer/operation_executor.py`、`renderer/ooxml_operations/` | 前置哈希、幂等键、目标定位、回滚组 |
| 表格 | `renderer/ooxml_operations/table_ops.py` | 文本、合并关系、公式默认不变 |
| 图片 | `renderer/ooxml_operations/image_ops.py` | 媒体字节、inline/floating 默认不变 |
| 题注/域/书签 | `field_ops.py`、`bookmark_ops.py` | 自动编号独立开启，复杂域不能误更新 |
| 分节/页眉页脚 | `section_ops.py`、`header_footer_ops.py` | 关系和节边界完整 |
| 源对象定位 | `renderer/source_locator.py` | source ID 与前置哈希匹配 |
| 样式导入 | `renderer/style_importer.py`、`template_package_importer.py` | 模板样式存在且引用闭合 |

## 质量门与发布

| 错误/目标 | 定位点 | 行为 |
| --- | --- | --- |
| 正文可见内容变化 | `quality/content_integrity.py`、`quality/text_fidelity.py` | 未授权变化阻断 |
| 修订、批注、SDT、OLE、外链、脚注尾注、公式变化 | `quality/refinement_integrity.py` | 严格服务路径阻断并生成证据 |
| OOXML 改动无法归因 | `FormattingService._write_diff_attribution` | 阻断发布 |
| Word 域更新 | `renderer/finalizers/word_com.py` | 逐域 allowlist，逐域报告，异常不能吞掉 |
| PDF/视觉回归 | `quality/visual_regression.py`、finalizer | 当前 Web PDF artifact 明确 501，不生成占位文件 |
| 发布资格 | `FormattingService.verify`、`FormattingService.release` | required gate、复核、DOCX hash 全部绑定 |
| 审计 ZIP | `FormattingService._write_audit_zip` | 不含密钥、Authorization、原始模型正文和不必要全文 |

## Web 问题定位

| 现象/错误码 | 优先查看 | 典型原因 |
| --- | --- | --- |
| `LOOPBACK_ONLY` | `webapp/app.py` 中间件、CLI `web` 分支 | 非本机来源或非 loopback 监听 |
| `CSRF_INVALID` | `local_session_and_csrf`、`static/app.js` | cookie/header token 不匹配 |
| 上传失败 | `create_job` 路由、`_validate_docx_upload` | 非 DOCX、ZIP 穿越、加密条目、体积/解压上限 |
| 页面一直 planning/running | `webapp/worker.py`、SSE `/events`、SQLite events | worker 异常、进程退出或事件游标问题 |
| `REVIEW_PENDING` | `FormattingService.run` | 尚有 `pre_apply` pending 项 |
| `STALE_PLAN_REVISION` | `FormattingService.decide_review` | 旧页面提交决定 |
| `RELEASE_NOT_ELIGIBLE` | `verify`、`release` | 门禁、复核或状态未满足 |
| `ARTIFACT_HASH_MISMATCH` | `release` | 最终批准绑定了旧 DOCX |
| `PDF_NOT_IMPLEMENTED` | `artifact`、Web artifact 路由 | 设计内未实现，不是空文件生成失败 |

## 扩展步骤模板

### 新增一种可独立启用的排版能力

1. 在 `CAPABILITY_MANIFESTS` 声明 ID、Schema、读写集合、依赖/冲突、风险和允许操作。
2. 在规划层生成带 Capability ID、source ID、前置哈希和幂等键的操作。
3. 在 operation registry 注册确定性执行器；不得让 LLM 生成 OOXML。
4. 增加对象级覆盖并验证只能使用 manifest 允许字段。
5. 增加独立运行、越权写入、冲突、幂等、保真和实际 OOXML 差异归因测试。
6. 在 Web 通用 Schema 表单或专用面板暴露配置。
7. 重新生成代码手册。

### 新增一种人工复核动作

1. 更新 `application/contracts.py` 的动作集合与数据契约。
2. 在 `FormattingService.decide_review` 明确状态转换、revision 检查和允许风险。
3. 确保记录 append-only decision 与 `FeedbackRecord`。
4. 确保动作改变会使旧 plan、gate 和 approval 失效。
5. 更新 Web 控件、REST 测试和审计 ZIP。

### 新增一种正式 artifact

1. 在应用服务中明确工作区产物与正式交付物的分离。
2. 为产物定义 required gates、hash 和批准绑定。
3. 在 `artifact` 路由做 owner、kind、根目录和记录 hash 校验。
4. 更新审计 ZIP、UI、REST 错误码和端到端测试。
5. 在实现完成前返回明确的 `not_implemented`，绝不生成占位文件。

## 修改后的最低验证

```powershell
python -m compileall -q src
python tools\generate_code_reference.py
python tools\generate_code_reference.py --check
python -m pytest -q
git diff --check
```

涉及 Word COM 时还需运行 `windows_word` 标记测试，并检查连续任务后无残留 `WINWORD.EXE`。涉及性能路径时分别记录事实提取、模型、规划、编译、Word/PDF、验证阶段的时间与峰值内存。
