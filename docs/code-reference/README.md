# WordFormatter 代码导航

此目录是给维护者和后续 AI 的“先查索引、再读局部源码”入口。目标不是替代源码，而是把定位范围从整个仓库缩小到具体模块、类、函数和行号。

## 建议阅读顺序

1. 先看 [故障与扩展定位表](HOTSPOTS.md)，按需求或错误码找到主要入口。
2. 再看[完整符号总索引](INDEX.md)，进入对应包页面。
3. 在包页面搜索类名、函数名、API 路径或操作名，使用源码行链接只打开需要的实现。
4. 修改后运行相关测试，并刷新自动生成页面。

## 目录内容

- `HOTSPOTS.md`：人工维护的业务流程、常见故障、扩展点和测试定位表。
- `INDEX.md`：全部 Python 模块及符号计数，由 AST 自动生成。
- `<package>.md`：按顶层包分组的完整类/函数/方法说明，由 AST 自动生成。

自动生成页包含私有函数、类方法和 Web 路由中的嵌套函数，并记录：

- 完整限定名和同步/异步签名；
- 源码起止行链接；
- docstring 首段或稳定的名称推断用途；
- 装饰器、主要静态调用和显式抛出的异常。

名称推断说明只用于导航。涉及安全、保真、发布资格或模型路由时，必须继续阅读目标函数源码和对应测试，不能只依据自动摘要修改行为。

## 刷新与校验

源码新增、删除或移动符号后，在仓库根目录运行：

```powershell
python tools\generate_code_reference.py
```

只检查已提交文档是否与源码一致：

```powershell
python tools\generate_code_reference.py --check
```

生成器只解析 AST，不导入项目模块，不会启动 Web、连接 DeepSeek、调用 Word COM 或修改 DOCX。

## 给后续 AI 的约束

- 先从 `HOTSPOTS.md` 确认唯一应用服务边界，不要从 Web/CLI 复制业务逻辑。
- 任何写入操作必须能回溯到 Capability manifest 和 operation provenance。
- DeepSeek 只参与语义分类与消歧，不得生成 OOXML、改写正文或批准发布。
- 修改人工决定或配置后，必须让旧 plan、验证与批准失效。
- 工作区 DOCX 不是正式交付物；只有 `release_status=released` 的交付目录文件可对外使用。
- 更新代码后必须重新生成本目录，避免行号和签名误导下一位维护者。
