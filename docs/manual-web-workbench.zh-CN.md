# WordFormatter 本机 Web 手动操作手册

本手册面向第一次使用 WordFormatter 的 Windows 用户。以下操作不会覆盖源 DOCX；只有完成排版、验证和最终人工批准后，系统才会生成正式交付文件。

## 1. 使用前准备

### 1.1 必需软件

- Windows 10 或 Windows 11。
- Python 3.9 或更高版本。建议使用 64 位 Python。
- Git。
- 如需真实 Word 域更新或 Word 渲染检查：本机安装 Microsoft Word，并安装项目的 `windows` 可选依赖。

在 PowerShell 中检查：

```powershell
python --version
git --version
```

### 1.2 取得代码并切换分支

```powershell
git clone --branch feat/2026-09-29 --single-branch https://github.com/HghG2023/wordFormatter.git D:\project\wf-260828
Set-Location D:\project\wf-260828
```

如果目录已经存在：

```powershell
Set-Location D:\project\wf-260828
git fetch origin
git switch feat/2026-09-29
git pull --ff-only
```

不要在包含未提交修改的目录中直接执行 `git pull`。先运行 `git status`，确认自己的修改已经提交或另行备份。

### 1.3 建立虚拟环境并安装

```powershell
Set-Location D:\project\wf-260828
python -m venv .venv
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[web]"
```

如需 Microsoft Word COM：

```powershell
python -m pip install -e ".[web,windows]"
```

每次新开 PowerShell 后，先回到仓库并重新激活环境：

```powershell
Set-Location D:\project\wf-260828
.\.venv\Scripts\Activate.ps1
```

## 2. 选择分类模式

### 2.1 DeepSeek + Rules

此模式使用确定性规则锁定表格、图片容器等事实，然后调用 `deepseek-flash` 分类常规语义；低置信、规则冲突、候选差距小或题注绑定不唯一时升级到 `deepseek-v4-pro`。模型仍不确定时，任务进入人工预审。

只在启动 Web 的同一个 PowerShell 窗口设置密钥：

```powershell
$env:DEEPSEEK_API_KEY = "你的 DeepSeek API Key"
```

验证变量是否存在时不要打印完整密钥：

```powershell
if ($env:DEEPSEEK_API_KEY) { "DEEPSEEK_API_KEY 已设置" } else { "尚未设置" }
```

密钥不会写入任务数据库或审计 ZIP。关闭该 PowerShell 后，这种设置会失效。

### 2.2 Rules + 人工

敏感文档、不允许文档文本特征发送到云端、没有 DeepSeek 密钥或网络不可用时，选择此模式。系统执行规则识别，并把非硬事实对象交给人工确认。

此模式不需要设置 `DEEPSEEK_API_KEY`，也不要勾选云调用确认。

## 3. 启动本机网页

在已激活虚拟环境的 PowerShell 中执行：

```powershell
wordformatter web --host 127.0.0.1 --port 8765 --open-browser
```

如果没有自动打开浏览器，手动访问：

```text
http://127.0.0.1:8765
```

保持 PowerShell 窗口开启。停止服务时在该窗口按 `Ctrl+C`。

默认任务数据保存在：

```text
%LOCALAPPDATA%\WordFormatter
```

需要把状态存到其他本机目录时：

```powershell
wordformatter web --host 127.0.0.1 --port 8765 --state-root D:\WordFormatterData --open-browser
```

为避免把文档暴露到局域网，当前版本只允许 `127.0.0.1`、`localhost` 或 `::1`。不要把 `--host` 改为 `0.0.0.0` 或本机局域网地址；程序会拒绝启动。

## 4. 新建任务

在首页按以下顺序操作。

1. 在“选择 DOCX 文档”中选择待排版文件。只接受 `.docx`，单文件最大 100 MiB。
2. 如有规范模板，在“选择模板 DOCX”中选择一个 `.docx` 模板。模板也是只读复制；不选择时使用引擎默认模板配置。Web 首版不接收模板目录或 JSON profile。
3. 选择分类方式：
   - 普通企业文档选择“DeepSeek + Rules”。
   - 敏感或离线文档选择“Rules + 人工”。
4. 选择能力组合：
   - “一键企业报告”：标题、正文、表格、图片、题注样式。
   - “仅标题”：只允许标题相关写入。
   - “仅表格”：只允许表格相关写入。
   - “自定义能力”：在输入框填写逗号分隔的 Capability ID。
5. 根据需要调整表格、图片和题注参数。
6. 只有在选择“DeepSeek + Rules”并同意发送文本特征时，勾选云调用确认。图片像素不会发送给模型。
7. 点击“创建本机任务”。

可用于自定义模式的 Capability ID：

| Capability ID | 作用 |
| --- | --- |
| `heading_style` | 标题样式与标题分页属性 |
| `paragraph_style` | 正文样式与段落属性 |
| `table_style` | 表格样式、宽度、表头和跨页策略 |
| `image_layout` | 图片对齐、尺寸约束和 DPI 检查 |
| `caption_style` | 图题/表题样式、位置与绑定阈值 |
| `caption_numbering` | 题注自动编号；独立高风险能力，默认关闭 |

例如只处理标题和图片：

```text
heading_style,image_layout
```

未选择的能力可以被只读分析，但不能产生写操作。需要额外写入却未显式选择时，任务会因 `CAPABILITY_SCOPE_VIOLATION` 被阻断。

## 5. 设置表格、图片和题注

### 5.1 表格

- “宽度策略”：优先选择“保持”；只有明确需要重新测量时选择“重新测量”。
- “跨页断行”：`自动` 由引擎判断；`保持` 不改变当前设置；`避免` 或 `允许` 是显式策略。
- “重复表头”：对识别出的表头行应用重复显示。
- 系统默认不修改单元格文本、合并关系和公式。

### 5.2 图片

- “对齐”默认保持原值，也可选择居中、左或右。
- 只有勾选“允许调整尺寸”后，最大宽度才会成为实际缩放约束。
- 调整尺寸仍保持纵横比，并保留原始媒体字节。
- 不勾选调整尺寸时，不会因为填写了最大宽度而修改图片尺寸。

### 5.3 题注

- 默认采用图下、表上的位置规则。
- “绑定阈值”越高，系统越倾向于把不确定绑定交给人工。
- 题注绑定目标不唯一时必须人工选择，模型不能自行绕过。
- “启用自动编号”是独立高风险能力，默认关闭；启用后可能改变可见编号表示，因此必须通过内容完整性和人工复核门禁。

### 5.4 按对象覆盖

“高级：按 source ID 覆盖”接收 JSON。先完成一次计划，在审计/复核信息中确认对象的稳定 source ID，再为单个对象覆盖参数。例如：

```json
{
  "table_style": {
    "object_overrides": {
      "table-0003": {"repeat_header": false, "width_policy": "preserve"}
    }
  },
  "image_layout": {
    "object_overrides": {
      "drawing-0007": {"alignment": "center", "max_width_inches": 5.5}
    }
  },
  "caption_style": {"object_overrides": {}}
}
```

JSON 中只能出现本任务已经选择的能力及其 Schema 允许的字段。网页配置只改变 JobSpec；不会绕过引擎直接写 DOCX。

## 6. 生成计划与人工预审

1. 进入任务页后点击“生成计划”。
2. 页面显示 `planning` 时等待；后台工作进程结束后页面会自动刷新。
3. 观察两个状态：
   - `pipeline_status`：`passed`、`review_required`、`blocked` 或 `failed`。
   - `release_status`：`not_ready`、`pending_approval` 或 `released`。
4. 若出现人工复核项，逐项查看 source ID、建议值、Rules/Flash/Pro 证据、置信度和风险等级。
5. 输入复核人姓名，然后选择允许的动作：接受建议、跳过对象或阻断任务。API 还支持选择备选项、覆盖标签和调整参数。
6. S0/S1 不能人工强行接受；阻断项未解决时不能执行或发布。

任何标签或参数决定变化都会使旧计划、旧验证结果和旧批准失效。看到“页面已过期”或 `STALE_PLAN_REVISION` 时，刷新页面并按当前 revision 重新操作。

## 7. 执行排版

所有必需的预审项处理完后：

1. 点击“执行排版”。
2. 页面显示 `running` 时等待。Word COM 队列默认一次只处理一个任务。
3. 事件区会依次显示事实提取、语义分类、规划、执行、Word 和验证相关进度。
4. 生成的 DOCX 此时仍位于任务工作区，不是正式交付物。
5. 如果出现新的执行后复核项，逐项处理后再进行验证。

浏览器刷新或 SSE 连接断开不会取消后台任务。确实要停止时点击“取消任务”；取消是幂等的，已经生成的工作区中间文件不会被误当成正式交付物。

## 8. 验证与最终人工批准

1. 执行结束后点击“验证结果”。
2. 检查页面中的实际修改、OOXML 差异归因、保护对象完整性、Word/布局状态和未解决问题。
3. 只有以下条件全部满足，`release_status` 才会进入 `pending_approval`：
   - 没有 S0/S1；
   - 没有未处理的必要复核项；
   - 所有 required gate 通过；
   - 工作区 DOCX 存在且哈希有效。
4. 下载或打开工作区 DOCX进行人工目视检查，重点查看目录、标题分页、表格跨页、图片大小、图题/表题绑定、修订、批注、公式和页眉页脚。
5. 回到任务页，输入最终复核人姓名，确认当前页面显示的 DOCX 哈希，再点击最终批准。

最终批准绑定 JobSpec hash、plan hash、DOCX hash 和 gate snapshot。文件被修改、标签改变或参数调整后，原批准自动失效，必须重新计划、执行、验证和批准。

## 9. 下载正式交付物

最终批准成功后下载：

```text
<原文件名>.formatted.docx
<原文件名>.audit.zip
```

审计 ZIP 包含 canonical JobSpec、规则/模型/人工决策、Capability 版本、操作计划、OOXML 差异归因、门禁结果、复核历史、批准记录和输入/计划/输出哈希。它不包含 API Key、Authorization、完整模型原始响应或不必要的全文副本。

PDF 按钮当前返回 `501 PDF_NOT_IMPLEMENTED`。这表示功能尚未实现，不会生成空 PDF，也不会阻止 DOCX 发布。

## 10. 常见问题

### `DeepSeek classification requires explicit cloud_consent=true`

选择了“DeepSeek + Rules”但没有勾选云调用确认。返回首页重新建任务并确认，或改用“Rules + 人工”。

### DeepSeek 不可用或密钥错误

系统不会静默伪装成功。硬事实仍按规则处理，其余对象转成人工复核。检查启动 Web 的 PowerShell 是否设置了 `DEEPSEEK_API_KEY`、网络是否可访问 DeepSeek，然后重新建立任务。

### `REVIEW_PENDING`

仍有执行前人工复核项。回到任务页，处理所有 `pre_apply` 且状态为 `pending` 的项目。

### `RELEASE_NOT_ELIGIBLE`

验证未完成、门禁未通过或仍有复核项。不要把工作区 DOCX手工改名为正式交付物；先处理页面列出的门禁和复核问题。

### `ARTIFACT_HASH_MISMATCH`

最终批准页面绑定的文件已变化，或页面过期。刷新页面，重新检查当前工作区 DOCX，再对当前哈希批准。

### `CAPABILITY_SCOPE_VIOLATION`

某个操作试图写入未选择能力的范围。回到新建任务页显式选择该能力，或修改配置使它不需要该写入；不要关闭范围门禁。

### 浏览器关闭后如何恢复

只要状态目录没有删除，重新启动同一个 `--state-root` 后任务仍保存在 SQLite 和独立 workspace 中。当前首版按浏览器会话隔离任务；请继续使用同一浏览器配置文件和本机地址。

### Word 进程残留

先等待任务完成。若任务失败，关闭 Word 中正在手工打开的同一文件，再重试。正式验收应连续处理 10 份文档并检查任务管理器中没有残留 `WINWORD.EXE`。不要在任务执行时强制结束正常工作的 Word 进程。

## 11. 管理员与排错命令

查看能力清单：

```powershell
wordformatter capability list
wordformatter capability describe table_style
```

运行测试：

```powershell
python -m pip install -e ".[dev,web]"
python -m compileall -q src
python -m pytest -q
```

查看服务参数：

```powershell
wordformatter web --help
```

查看 Git 版本：

```powershell
git branch --show-current
git rev-parse HEAD
git status --short
```

## 12. 使用原则

- 永远保留源 DOCX，不在原文件上直接覆盖。
- 首次用于新类型文档时先用少量样本验证，再批量处理。
- 对敏感文档优先使用 Rules + 人工。
- 不把“测试通过”当成业务排版准确；最终复核人仍需检查可见内容和关键版面。
- 不接受 S0/S1，不跳过 blocking item。
- 只有页面状态为 `released` 的 `.formatted.docx` 和配套 `.audit.zip` 才是正式交付物。
