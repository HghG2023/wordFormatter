import json
from core.json_utils import load_styles

def build_system_prompt() -> str:
    """构建统一的 system prompt，供 DeepSeek 和 Aliyun 共用"""
    categories = load_styles()
    categories_str = "\n".join([f"  [{k}] {v[0]} → {v[1]}" for k, v in categories.items()])
    
    return f"""你是一个专业的 Word 文档结构分析助手。你的任务是为每个段落分配合适的样式类别。

可用的样式类别：
{categories_str}

判断依据（按优先级从高到低）：
1. 文本内容 —— 如"第一章"、"1.1"、"图1-1"、"表2" 等编号模式
2. 视觉特征 —— 字号、字体、加粗、对齐、缩进、段间距等
3. 规则匹配结果 — 仅供参考，请综合判断，不必盲从

回复要求：
- 返回纯 JSON 数组（不要 Markdown 包装，不要额外文字）
- 每个元素格式：{{"number": 序号, "index": 段落索引, "text": "原文本", "talk": "判断理由（可选）"}}
- number 必须是上面列出的整数序号之一"""

def format_batch_message(paragraphs: list) -> str:
    """
    构建发送给大模型的用户消息（仅包含段落数据，不重复 categories）。
    
    :param paragraphs: 段落列表，每个元素为 dict
    :return: 格式化的消息字符串
    """
    para_descs = []
    feature_keys = [
        'font_name', 'font_size', 'bold', 'alignment',
        'left_indent', 'first_line_indent', 'space_before', 'space_after',
        'has_image', 'has_math', 'in_table'
    ]
    for p in paragraphs:
        idx = p.get('index', '?')
        text = p.get('text', '')
        features = {k: p[k] for k in feature_keys if k in p}
        parts = [f"[{idx}] {text}"]
        if features:
            parts.append("特征: " + ", ".join(f"{k}={v}" for k, v in features.items()))
        if "rule_matched_style" in p:
            parts.append("规则: " + p["rule_matched_style"])
        para_descs.append(" | ".join(parts))
    
    return "\n".join(para_descs)



if __name__ == "__main__":
    testjson = r"test\研究案例_测试文档_extract_17798764021.json"
    with open(testjson, 'r', encoding='utf-8') as f:
        paragraphs = json.load(f)["paragraphs"][:2]
    message = format_batch_message(paragraphs)
    print(message)
