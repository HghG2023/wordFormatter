# PDR 真实运行证据

## 测试对象

- 输入：`C:\Users\12646\Downloads\PDR评审前卫星软件专项审查.docx`
- 输入 SHA-256：`C9F07E9A8E70D8046902BAED2E625CCBADDF0747F0F8B190B9912C76AD8C0213`
- 模板：`templates/enterprise-tamplate/enterprise_tamplate.docx`
- 模板 SHA-256：`5591E2943749657129F7DB300870883BED7F9C5535EA66B9A6C06CB0C6EADB84`
- 配置：rules-only、strict、refinement apply、默认仅表格/图片增强、conservative。

## 正式运行

目录：`output/audit_pdr_heading_table_guard_run/PDR评审前卫星软件专项审查_20260729_191749/`

S01-S24 均从正式 workflow 实际执行。`run_result.json` 为 `review_required`，`output_docx` 指向已发布的 `styled.docx`。渲染 4227 成功、0 失败；内容、结构、媒体、关系和模板校验通过。386 个标题完成全文结构比较，规则模式将 130 个异常来源显式列为复核。

有效结构为 132 个包部件、1626 个段落、107 个表格、39 个节、68 个图片关系和 615 个域，输入/输出数量一致。新增 527 个对象身份书签与计划一致。

## 复核与视觉

130 个标题结构异常、2 个源文档既有断链引用和 14 个低 DPI 图片为非阻断复核项。107 张表全部只执行一次经顶部位置验证的表头加粗。Word 只读导出最终输出为 287 页；只详细检查 `1、6、38、55、66、82、86、139、188、256` 共 10 页，未见表格越界、重叠、边框丢失或不可接受分页碎裂。
