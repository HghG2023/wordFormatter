# 企业级智能文档排版引擎产品规划书（V1.0）

## 一、项目定位

### 项目名称

智能文档结构恢复与自动排版引擎（Intelligent Document Structure & Layout Engine）

---

### 项目使命

将任意来源文档：

* DOCX
* PDF
* OCR结果
* TXT
* Markdown

自动转换为符合企业规范的高质量Word文档。

---

### 核心目标

解决：

```text
人工排版耗时
格式不统一
图表编号混乱
目录维护困难
模板切换成本高
```

问题。

---

### 产品本质

不是：

```text
AI写文档
```

也不是：

```text
Word格式修复工具
```

而是：

```text
Document Recovery
+
Document Rendering
```

即：

```text
结构恢复
+
标准化重排版
```

---

## 二、产品现状评估

当前项目已经完成：

### 文档提取层

```text
DOCX
↓
DocumentSnapshot
```

包含：

* ParagraphData
* TableData
* ImageData
* FormulaData

---

### 结构识别层

```text
DocumentSnapshot
↓
Recognize
```

实现：

* 标题识别
* 图题识别
* 表题识别
* AI辅助分类

---

### 样式应用层

```text
Recognize
↓
Word Style
```

实现：

* 样式复制
* 样式映射
* 表格格式化
* 图片格式化

---

### 当前产品形态

本质属于：

```text
智能套模板工具
```

能力边界：

```text
已有结构文档
↓
自动规范化
```

---

### 当前技术成熟度

| 模块   | 完成度 |
| ---- | --- |
| 提取   | 90% |
| 识别   | 80% |
| 样式应用 | 80% |
| 结构恢复 | 20% |
| 编号系统 | 0%  |
| 布局系统 | 0%  |
| 渲染系统 | 10% |

综合：

```text
约40%
```

达到最终目标。

---

## 三、产品未来形态

### 最终目标

构建：

```text
Document Compiler
```

即：

```text
文档编译器
```

---

工作流程：

```text
输入文档

↓ Parse

DocumentTree

↓ Optimize

RenderTree

↓ Compile

Word/PDF
```

---

与编译器类比：

```text
C++
↓
AST
↓
机器码
```

对应：

```text
Word
↓
DocumentTree
↓
Word
```

---

## 四、核心架构演进路线

### 第一代架构（当前）

```text
DOCX
↓
Extract
↓
Recognize
↓
ApplyStyle
↓
DOCX
```

---

特点：

* 快速验证
* 易开发

缺点：

* 扩展困难
* 无法支持高级排版

---

### 第二代架构（未来一年）

```text
DOCX
↓
Extract
↓
Recognize
↓
BuildTree
↓
RenderTree
↓
DOCX
```

---

特点：

* 支持结构恢复
* 支持多模板

---

### 第三代架构（最终形态）

```text
DOCX/PDF/TXT/OCR
↓
Parse
↓
DocumentTree
↓
LayoutEngine
↓
RenderTree
↓
Compiler
↓
DOCX/PDF/HTML
```

---

特点：

* 多输入
* 多输出
* 企业级排版

---

## 五、DocumentTree战略地位

DocumentTree将成为：

```text
系统唯一事实来源
```

原则：

```text
所有功能围绕Tree实现
```

而不是：

```text
直接操作Word
```

---

### Tree负责

保存：

* 标题层级
* 图表归属
* 引用关系
* 公式关系
* 章节结构

---

### Word负责

仅负责：

```text
最终渲染
```

---

## 六、AI战略

### 不采用路线

```text
全文理解
```

原因：

* 成本高
* 延迟高
* 不可解释

---

### 采用路线

```text
结构识别
```

AI职责：

* 标题候选识别
* 图表标题识别
* 层级推断辅助

---

### 未来比例

```text
规则引擎      50%

结构分类器    40%

LLM           10%
```

---

原则：

```text
AI负责猜测

系统负责证明
```

---

## 七、未来模块规划

### Module 1：BuildTree

目标：

建立：

```text
Heading
→ Paragraph

Heading
→ Figure

Heading
→ Table
```

关系。

---

### Module 2：RenderTree

目标：

实现：

```text
逻辑结构
↓
模板结构
```

映射。

---

### Module 3：NumberingEngine

支持：

* 标题编号
* 图编号
* 表编号
* 公式编号

---

### Module 4：CaptionEngine

支持：

* 图题
* 表题
* 图目录
* 表目录

---

### Module 5：LayoutEngine

支持：

* 孤行控制
* 图片绑定
* 表格绑定
* 自动分页

---

### Module 6：WordCompiler

负责：

```text
Tree
↓
Word
```

生成。

---

## 八、商业化产品路线

### V1

智能套模板

客户：

* 个人
* 学生

---

### V2

结构恢复

客户：

* 科研院所
* 研究生

---

### V3

企业自动排版

客户：

* 国企
* 航天单位
* 科研机构

---

### V4

文档审校系统

自动发现：

* 标题错误
* 图表错误
* 引用错误
* 页码错误

---

### V5

企业文档平台

支持：

* 模板中心
* 审核中心
* AI排版中心

---

## 九、近期开发计划（未来3个月）

### 第一阶段

BuildTree完善

周期：

2周

输出：

```text
稳定DocumentTree
```

---

### 第二阶段

RenderTree

周期：

2周

输出：

```text
模板解耦
```

---

### 第三阶段

NumberingEngine

周期：

1周

输出：

```text
图表公式编号
```

---

### 第四阶段

LayoutEngine

周期：

3周

输出：

```text
分页与图表控制
```

---

### 第五阶段

WordCompiler

周期：

3周

输出：

```text
Tree→Word
```

---

## 十、最终产品形态

最终形成：

```text
Document Engine

├── Extractor
├── Recognizer
├── BuildTree
├── LayoutEngine
├── NumberingEngine
├── CaptionEngine
├── RenderTree
├── WordCompiler
├── PDFCompiler
└── ReviewCenter
```

系统目标：

```text
输入：
300页技术报告

输出：
符合企业规范Word

人工修订时间：

8小时
↓
15分钟以内
```

这将使产品从“自动套样式工具”升级为真正具备商业价值的“企业级文档编译与排版引擎”。

---

### V0.5（当前）
DocumentTree验证阶段

完成。

### V0.8（未来1个月）
RenderTree驱动Word输出

完成。

### V1.0（未来3个月）
目录
图目录
表目录
图表编号
布局控制

完成。

### V2.0（未来半年）
企业级自动排版引擎

完成。

## 十一、当前实现进度更新（2026-06-17）

### 已完成

- [x] DOCX 提取层：已实现 `DocxExtractor -> DocumentSnapshot`，覆盖段落、表格、图片、公式基础信息。
- [x] 结构识别层：已实现规则识别与 AI 辅助识别，输出 `recognize.json`。
- [x] 基础样式应用：已实现模板样式复制、段落样式应用、表格/图片后处理。
- [x] BuildTree 初版：已实现 `recognize.json -> tree.json`，支持 heading、paragraph、figure、caption、table、formula 节点。
- [x] DocumentTree 合约校验：已实现 version、section、body、node id、source_refs 校验。
- [x] RenderTree 初版：已实现 `tree.json -> render.json`，生成 `RenderDocument / RenderSection / RenderNode / RenderOperation`。
- [x] 模板 Profile 初版：已新增 `templates/enterprise_default.render.json`，支持样式、编号、布局配置外置。
- [x] NumberingEngine 初版：已计算 heading、figure、table、formula 编号，并写入 `render.json`。
- [x] CaptionEngine 初版：已支持 caption 与 figure/table/formula 的基础绑定。
- [x] LayoutEngine 初版：已生成标题分页、标题跟随、图表绑定、图片缩放等布局 operation。
- [x] 兼容渲染路径：已实现 `RenderTree -> legacy mapping -> StyleApplier`，当前 Word 输出优先消费 `render.json`。
- [x] 测试基础：已有 BuildTree 与 RenderProcess 单元测试，当前 7 个测试通过。

### 进行中

- [~] 编号渲染到 Word 内容：当前编号已在 `render.json` 中计算，但尚未写回标题、图题、表题、公式题注文本。目标：让 caption 节点继承目标 figure/table/formula 编号，并在 legacy mapping 或 WordRenderer 中更新显示文本。
- [~] LayoutEngine 实际执行：当前只生成 layout operations，尚未完全落实到 Word COM/python-docx 操作。目标：优先实现一级标题前分页、标题孤行控制、图题/表题绑定。
- [~] WordRenderer：当前只有兼容旧 StyleApplier 的 mapping 导出，还未实现真正 `RenderTree -> DOCX` 重建。目标：先实现基于现有 DOCX 的稳定渲染器，再考虑纯 Tree 重建 Word。
- [~] DocumentTree 结构恢复增强：当前支持基础层级和资源归属。目标：增强图表邻近归属、caption 前后绑定、层级跳变修正策略。
- [~] 多模板切换验证：当前 Render Profile 已支持配置外置。目标：补充至少两个 profile，验证同一 `tree.json` 生成不同 `render.json`。

### 未完成

- [ ] 多输入格式：PDF、TXT、Markdown、OCR 尚未统一进入 RawDocument/DocumentTree 流程。
- [ ] 目录、图目录、表目录自动生成尚未真正写入 Word。
- [ ] 交叉引用系统尚未实现。
- [ ] 页眉页脚、章节页码、奇偶页规则尚未实现。
- [ ] 完整 WordCompiler / PDFCompiler 尚未实现。
- [ ] ReviewCenter / 审校系统尚未实现。
- [ ] 100 页、1000 页性能基线尚未建立。

