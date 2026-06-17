# RenderTree 驱动 Word 输出：完整设计思路

## 一、目标定义

下一阶段的核心目标是：

```text
render.json
↓
WordRenderer
↓
styled.docx
```

彻底替代当前：

```text
render.json
↓
legacy mapping
↓
StyleApplier
↓
styled.docx
```

因为目前项目虽然已经有 RenderTree、NumberingEngine、CaptionEngine、LayoutEngine，但 Word 输出仍优先走兼容旧路径，这是当前最大的架构风险。

---

# 二、总体设计原则

## 1. RenderTree 是唯一输入源

WordRenderer 不再读取：

```text
recognize.json
tree.json
```

只读取：

```text
render.json
```

也就是说：

```text
WordRenderer 不关心识别
WordRenderer 不关心 AI
WordRenderer 不关心原始文档结构
```

它只关心：

```text
我要渲染哪些节点
每个节点用什么样式
每个节点有哪些编号
每个节点有哪些布局约束
```

---

## 2. WordRenderer 不做判断，只做执行

判断应该在前面完成：

```text
DocumentTree
↓
RenderTree
```

WordRenderer 只执行：

```text
apply_style
insert_text
insert_caption
insert_table
insert_image
apply_layout
```

不要在 WordRenderer 中再判断：

```text
这是标题吗？
这是图题吗？
这是几级标题？
```

否则架构会重新退化。

---

## 3. 渲染过程必须可回放

每一步都应该来自 operation。

例如：

```json
{
  "op": "apply_paragraph_style",
  "target": "node_001",
  "style": "标题 1"
}
```

这样失败时可以知道：

```text
哪个节点
哪个操作
失败原因
```

---

# 三、推荐整体架构

```text
RenderTree
   ↓
RenderPlanLoader
   ↓
WordRenderer
   ↓
OperationExecutor
   ↓
Word COM / python-docx
   ↓
styled.docx
```

模块划分：

```text
RenderProcess/
├── renderer.py
├── plan_loader.py
├── operation_executor.py
├── word_session.py
├── node_renderers/
│   ├── heading_renderer.py
│   ├── paragraph_renderer.py
│   ├── caption_renderer.py
│   ├── figure_renderer.py
│   ├── table_renderer.py
│   └── formula_renderer.py
├── layout/
│   ├── paragraph_layout.py
│   ├── table_layout.py
│   └── image_layout.py
└── diagnostics/
    ├── render_report.py
    └── render_error.py
```

---

# 四、RenderTree 数据应具备的最小结构

`render.json` 中每个节点最好至少包含：

```json
{
  "id": "node_001",
  "type": "heading",
  "source_refs": ["para_12"],
  "content": {
    "text": "系统设计"
  },
  "render": {
    "style": "标题 1",
    "numbering": "第一章",
    "display_text": "第一章 系统设计"
  },
  "layout": {
    "page_break_before": true,
    "keep_with_next": true
  },
  "operations": [
    {
      "op": "apply_style",
      "style": "标题 1"
    },
    {
      "op": "set_text",
      "text": "第一章 系统设计"
    },
    {
      "op": "set_page_break_before",
      "value": true
    }
  ]
}
```

也就是说，WordRenderer 最好消费：

```text
RenderNode
+
RenderOperation
```

而不是重新推理。

---

# 五、两条实现路线

## 路线 A：原文档原位渲染

```text
原 docx
↓
根据 source_refs 找原段落
↓
修改样式和文本
↓
输出 styled.docx
```

优点：

* 保留原图片、表格、公式、复杂对象
* 实现快
* 风险低

缺点：

* 受原文档结构限制
* 很难支持纯 Tree 重建
* 脏格式可能残留

适合当前阶段。

---

## 路线 B：从 RenderTree 新建 Word

```text
render.json
↓
新建空 Word
↓
逐节点插入内容
↓
生成 docx
```

优点：

* 架构最干净
* 多输入格式兼容
* 真正文档编译器

缺点：

* 表格、图片、公式重建难度高
* 高保真恢复成本高

适合后续阶段。

---

# 六、我建议当前采用“双模式”

当前不要直接放弃原文档。

建议设计：

```python
class WordRenderer:
    def render(self, render_doc, mode="inplace"):
        if mode == "inplace":
            return InPlaceWordRenderer().render(render_doc)
        elif mode == "rebuild":
            return RebuildWordRenderer().render(render_doc)
```

当前主线：

```text
InPlaceWordRenderer
```

未来扩展：

```text
RebuildWordRenderer
```

这样既能尽快替代 legacy mapping，又不堵死未来路线。

---

# 七、核心执行流程

## Step 1：加载 render.json

```python
render_doc = RenderPlanLoader.load("render.json")
```

校验：

```text
version
sections
nodes
operations
source_refs
template_profile
```

如果缺字段，直接失败，不允许静默跳过。

---

## Step 2：打开 Word 文档

```python
session = WordSession(input_docx)
doc = session.open()
```

WordSession 负责：

```text
启动 Word
打开文件
异常重试
保存
关闭
释放 COM
```

不要把 COM 控制散落在各个 renderer 里。

---

## Step 3：建立 source_ref 映射

例如：

```text
para_12 -> Word Paragraph 12
table_3 -> Word Table 3
image_5 -> Word InlineShape 5
```

建立：

```python
SourceIndex
```

示意：

```python
class SourceIndex:
    paragraphs: dict[str, Any]
    tables: dict[str, Any]
    images: dict[str, Any]
```

这是 InPlace 渲染的核心。

---

## Step 4：按节点类型渲染

```python
for node in render_doc.iter_nodes():
    renderer = registry.get(node.type)
    renderer.render(node, context)
```

注册表：

```python
RendererRegistry = {
    "heading": HeadingRenderer,
    "paragraph": ParagraphRenderer,
    "caption": CaptionRenderer,
    "figure": FigureRenderer,
    "table": TableRenderer,
    "formula": FormulaRenderer,
}
```

---

## Step 5：执行 operations

每个 renderer 内部不直接写死逻辑，而是调用：

```python
OperationExecutor.execute(node.operations)
```

例如：

```python
executor.execute("set_text", target, text)
executor.execute("apply_style", target, style)
executor.execute("keep_with_next", target, True)
```

---

## Step 6：保存并生成报告

输出：

```text
styled.docx
render_report.json
render_errors.json
```

报告必须包含：

```text
总节点数
成功节点数
失败节点数
跳过节点数
每类 operation 成功率
耗时
```

---

# 八、各节点渲染设计

## 1. HeadingRenderer

输入：

```json
{
  "type": "heading",
  "render": {
    "style": "标题 1",
    "display_text": "第一章 系统设计"
  },
  "layout": {
    "page_break_before": true,
    "keep_with_next": true
  }
}
```

执行：

```text
定位原段落
替换文本为 display_text
应用标题样式
设置 PageBreakBefore
设置 KeepWithNext
```

注意：

替换文本时必须继续使用你之前已经验证过的：

```text
Range 收缩
```

避免段落合并。

---

## 2. ParagraphRenderer

执行：

```text
应用正文样式
清理直接格式
设置缩进
设置行距
设置段前段后
```

这里建议增加一个参数：

```json
"clear_direct_formatting": true
```

否则原始混乱格式可能残留。

---

## 3. CaptionRenderer

这是下一步重点。

Caption 不应该只是普通段落。

它要支持：

```text
图题
表题
公式题注
```

输入：

```json
{
  "type": "caption",
  "caption_type": "figure",
  "target_node_id": "fig_001",
  "render": {
    "style": "图题",
    "numbering": "图1-1",
    "display_text": "图1-1 系统架构图"
  }
}
```

执行：

```text
找到 caption 对应段落
写入 display_text
应用图题/表题样式
绑定 target
```

当前优先不要急着插 Word SEQ 域。

第一版先生成静态编号：

```text
图1-1 系统架构图
```

第二版再升级为 Word Field。

---

## 4. FigureRenderer

执行：

```text
图片居中
最大宽度约束
保持比例
与 caption 绑定
```

布局：

```text
图片段落 keep_with_next = false
caption 段落 keep_with_next = true 或 keep_together
```

如果图题在图片下方：

```text
Figure
Caption
```

如果表题在表格上方：

```text
Caption
Table
```

这个顺序应由 RenderTree 决定。

---

## 5. TableRenderer

第一版只做三件事：

```text
应用表格样式
重复表头
禁止表题分离
```

不要一开始追求复杂三线表。

最低目标：

```text
表格不炸
表题正确
表格样式一致
```

---

## 6. FormulaRenderer

第一版建议简单处理：

```text
公式段落居中
公式编号右侧静态文本
```

复杂的公式域和右对齐制表位可以放第二版。

---

# 九、Operation 类型设计

建议第一批 operation 不要太多。

## 文本类

```text
set_text
prepend_text
append_text
clean_text
```

## 样式类

```text
apply_paragraph_style
apply_character_style
apply_table_style
clear_direct_formatting
```

## 编号类

```text
set_display_number
set_caption_text
```

## 布局类

```text
set_page_break_before
set_keep_with_next
set_keep_together
set_alignment
set_spacing
set_indent
```

## 图片类

```text
resize_image_to_max_width
center_image
```

## 表格类

```text
set_table_width
repeat_header_row
set_table_borders
set_table_alignment
```

---

# 十、错误处理策略

Word COM 一定会失败。

所以必须设计错误分级。

## Level 1：节点失败，不中断

例如：

```text
某张图片缩放失败
```

记录错误，继续渲染。

---

## Level 2：文档级失败，中断

例如：

```text
Word 打不开
模板加载失败
文档保存失败
```

立即中断。

---

## Level 3：可恢复失败，重试

例如：

```text
RPC_E_CALL_REJECTED
```

做：

```text
等待
重试
重启 Word
```

---

# 十一、测试设计

## Test 1：最小文档

包含：

```text
一级标题
正文
二级标题
正文
```

验证：

```text
标题编号
样式
分页
```

---

## Test 2：图表文档

包含：

```text
图
图题
表题
表格
```

验证：

```text
图编号
表编号
图题表题写回 Word
```

---

## Test 3：复杂文档

包含：

```text
标题
正文
图片
表格
公式
```

验证：

```text
render.json 所有 operation 被执行
```

---

## Test 4：大文档

模拟：

```text
100页
300页
1000页
```

记录：

```text
总耗时
Word内存
失败节点
失败operation
```

---

# 十二、阶段性完成标准

这个阶段不要追求全部高级功能。

只要满足以下条件，就算成功：

## 1. 不再依赖 legacy mapping

```text
render.json
↓
WordRenderer
↓
styled.docx
```

独立跑通。

---

## 2. 编号真实写入 Word

包括：

```text
标题编号
图编号
表编号
公式编号
```

---

## 3. LayoutOperation 至少执行 3 类

```text
一级标题前分页
标题 KeepWithNext
图题/表题绑定
```

---

## 4. 输出 RenderReport

每次渲染都有：

```text
成功率
失败节点
失败操作
耗时
```

---

# 十三、开发顺序

我建议按这个顺序：

```text
1. RenderPlanLoader
2. WordSession
3. SourceIndex
4. OperationExecutor
5. HeadingRenderer
6. ParagraphRenderer
7. CaptionRenderer
8. FigureRenderer
9. TableRenderer
10. RenderReport
```

不要先做表格，不要先做页眉页脚，不要先做目录。

---

# 十四、最终形态

完成后，你的系统会变成：

```text
Extract
↓
Recognize
↓
BuildTree
↓
RenderTree
↓
WordRenderer
↓
DOCX
```

此时项目真正摆脱：

```text
识别结果直接套样式
```

进入：

```text
文档结构编译
```

阶段。

一句话总结：

**下一阶段的本质不是“写一个新的 Word 导出函数”，而是建立 RenderTree 到 Word 的稳定执行层，让 render.json 中的每一个节点、编号、布局 operation 都能被可追踪、可测试、可回放地写入 Word。**
