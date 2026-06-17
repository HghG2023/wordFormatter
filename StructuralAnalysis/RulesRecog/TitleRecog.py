import re
from typing import Optional, List, Protocol

# ==========================================
# 1. 定义规则接口
# ==========================================
class HeadingRule(Protocol):
    def match_level(self, text: str) -> Optional[int]:
        ...

# ==========================================
# 2. 每级标题独立规则类（1–6 级，从高到低定义但识别时倒序）
# ==========================================

class Level1Rule:
    """一级标题：第1章 / 一、 / 1. / I. 等，且不能误匹配 1.1 形式"""
    def __init__(self) -> None:
        # 注意：数字编号后必须紧跟非数字、非点（防止 1.1 误认）
        self.pattern = re.compile(
            r'^\s*(?:'
            r'第[0-9零一二三四五六七八九十百千万]+[章部节篇]|'   # 第1章、第三章
            r'[一二三四五六七八九十百千万]+[、]|'               # 一、
            r'\d+[、.]\s+(?![0-9])|'                           # 1. 但后面不能跟数字
            r'[IVXLCDM]+\.\s+'                                 # I. 罗马数字
            r')\s*'
        )

    def match_level(self, text: str) -> Optional[int]:
        return 1 if self.pattern.match(text) else None

class Level2Rule:
    """二级标题：1.1 / （一） / (1)"""
    def __init__(self) -> None:
        # 1.1 后面不能跟 . 以避免匹配 1.1.1
        self.pattern = re.compile(
            r'^\s*(?:'
            r'\d+\.\d+(?!\.)|'           # 1.1
            r'（[一二三四五六七八九十]+）|'   # （一）
            r'\(\d+\)'                    # (1)
            r')\s*'
        )

    def match_level(self, text: str) -> Optional[int]:
        return 2 if self.pattern.match(text) else None

class Level3Rule:
    """三级标题：1.1.1"""
    def __init__(self) -> None:
        self.pattern = re.compile(r'^\s*\d+\.\d+\.\d+(?!\.)\s*')

    def match_level(self, text: str) -> Optional[int]:
        return 3 if self.pattern.match(text) else None

class Level4Rule:
    """四级标题：1.1.1.1"""
    def __init__(self) -> None:
        self.pattern = re.compile(r'^\s*\d+\.\d+\.\d+\.\d+(?!\.)\s*')

    def match_level(self, text: str) -> Optional[int]:
        return 4 if self.pattern.match(text) else None

class Level5Rule:
    """五级标题：1.1.1.1.1"""
    def __init__(self) -> None:
        self.pattern = re.compile(r'^\s*\d+\.\d+\.\d+\.\d+\.\d+(?!\.)\s*')

    def match_level(self, text: str) -> Optional[int]:
        return 5 if self.pattern.match(text) else None

class Level6Rule:
    """六级标题：1.1.1.1.1.1"""
    def __init__(self) -> None:
        self.pattern = re.compile(r'^\s*\d+\.\d+\.\d+\.\d+\.\d+\.\d+(?!\.)\s*')

    def match_level(self, text: str) -> Optional[int]:
        return 6 if self.pattern.match(text) else None

# ==========================================
# 3. 辅助规则（可选，优先级最低）
# ==========================================
class MarkdownRule:
    """Markdown 标题：### 标题"""
    def __init__(self) -> None:
        self.pattern = re.compile(r'^\s*(#{1,6})\s+')

    def match_level(self, text: str) -> Optional[int]:
        m = self.pattern.match(text)
        if m:
            return len(m.group(1))
        return None

# 注意：ChineseKeywordRule 已移除，因为它会把普通文本误判为标题，影响准确率
# 如需保留，应加严格边界且放在最后，但为了 97% 准确率，不建议使用

# ==========================================
# 4. 主识别器（按优先级从高到低：六级 → ... → 一级 → Markdown）
# ==========================================
class HeadingRecognizer:
    def __init__(self, rules: Optional[List[HeadingRule]] = None) -> None:
        if rules is None:
            # 关键：最具体的规则（六级）放在最前面
            self.rules = [
                Level6Rule(), Level5Rule(), Level4Rule(),
                Level3Rule(), Level2Rule(), Level1Rule(),
                MarkdownRule()
            ]
        else:
            self.rules = rules

    def recognize(self, text: str) -> Optional[int]:
        if not text:
            return None
        for rule in self.rules:
            level = rule.match_level(text)
            if level is not None and 1 <= level <= 6:
                return level
        return None

# ==========================================
# 6. 图标题、表标题规则类
# ==========================================
class FigureTitleRule:
    """图标题规则：匹配 "图1", "图1-1", "图 标题", "Figure 1", "Fig. 标题" 等，数字可选"""
    def __init__(self) -> None:
        # 数字编号部分可选，要求后面至少有一个非空白字符（即标题文字）
        self.pattern = re.compile(
            r'^\s*(?:图|Figure|Fig\.?)\s*(?:\d+(?:[.-]\d+)*)?\s*\S',
            re.IGNORECASE
        )

    def match(self, text: str) -> bool:
        return bool(self.pattern.match(text))

    def get_type(self) -> str:
        return 'figure'


class TableTitleRule:
    """表标题规则：匹配 "表1", "表1-1", "表 标题", "Table 1", "Tab. 标题" 等，数字可选"""
    def __init__(self) -> None:
        self.pattern = re.compile(
            r'^\s*(?:表|Table|Tab\.?)\s*(?:\d+(?:[.-]\d+)*)?\s*\S',
            re.IGNORECASE
        )

    def match(self, text: str) -> bool:
        return bool(self.pattern.match(text))

    def get_type(self) -> str:
        return 'table'
# ==========================================
# 7. 段落分类器（整合标题、图、表、正文）
# ==========================================
class ParagraphClassifier:
    """
    识别段落类型：
    - 返回 'heading_1' 至 'heading_6'
    - 返回 'figure'
    - 返回 'table'
    - 返回 'paragraph'（正文，即不符合任何规则）
    """

    def __init__(self) -> None:
        self.heading_recognizer = HeadingRecognizer()   # 复用原有标题识别器
        self.special_rules = [FigureTitleRule(), TableTitleRule()]

    def classify(self, text: str) -> str:
        if not text or not text.strip():
            return 'paragraph'

        # 1. 优先匹配图/表标题（避免与标题规则冲突，但现有标题规则不会误匹配）
        for rule in self.special_rules:
            if rule.match(text):
                return rule.get_type()

        # 2. 再匹配章节标题
        level = self.heading_recognizer.recognize(text)
        if level is not None:
            return f'heading_{level}'

        # 3. 都不是则为正文
        return 'paragraph'


# ==========================================
# 8. 测试（扩展）
# ==========================================
if __name__ == "__main__":
    # 原有标题识别测试（不变）
    print("=" * 50)
    print("原有标题级别识别测试")
    print("=" * 50)
    recognizer = HeadingRecognizer()
    test_cases = [
        ("第一章 绪论", 1),
        ("一、背景介绍", 1),
        ("1. 引言", 1),
        ("II. 罗马数字", 1),
        ("1.1 二级标题", 2),
        ("（一）二级带括号", 2),
        ("(2) 二级括号数字", 2),
        ("1.1.1 三级详情", 3),
        ("1.1.1.1 四级细节", 4),
        ("1.1.1.1.1 五级", 5),
        ("1.1.1.1.1.1 六级", 6),
        ("### Markdown三级", 3),
        ("正文不是标题", None),
        ("第3节 内容", 1),
        ("2.2 二级测试", 2),
        ("1.1.1.1.1.1.1 超长", None),
        ("这是一级标题文本", None),
        ("1. 1.1 应该是一级", 1),
    ]
    for text, expected in test_cases:
        level = recognizer.recognize(text)
        status = "✓" if level == expected else "✗"
        print(f"{status} 文本: {text:<30} -> 识别级别: {level}, 期望: {expected}")

    # 新增：图/表及分类器测试
    print("\n" + "=" * 50)
    print("段落分类器测试（标题 + 图 + 表 + 正文）")
    print("=" * 50)
    classifier = ParagraphClassifier()
    test_paragraphs = [
        ("第一章 绪论", "heading_1"),
        ("1.1 分主题概述", "heading_2"),
        ("1.1 背景介绍", "heading_2"),
        ("### 特征分析", "heading_3"),
        ("图 系统架构图", "figure"),
        ("图 1-1 流程图", "figure"),
        ("Figure 2 性能对比", "figure"),
        ("Fig.3 示例截图", "figure"),
        ("表1 参数说明", "table"),
        ("表 2-1 测试数据", "table"),
        ("Table 3 统计结果", "table"),
        ("Tab.4 对比表", "table"),
        ("这是一个普通正文段落", "paragraph"),
        ("", "paragraph"),
        ("   ", "paragraph"),
    ]
    for text, expected in test_paragraphs:
        result = classifier.classify(text)
        status = "✓" if result == expected else "✗"
        print(f"{status} 文本: {text:<30} -> 识别类型: {result}, 期望: {expected}")