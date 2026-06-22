import re
import json
import asyncio
from typing import List, Any, Optional, Callable, Awaitable, Dict
from tqdm import tqdm
from StructuralAnalysis.RulesRecog.TitleRecog import ParagraphClassifier
from .AiRecog import get_ai_response_async
from core import *
from core.json_utils import load_styles, parse_ai_response

# ── 编号剥离正则 ──────────────────────────────────────────────────────

_STRIP_PATTERNS = [
    r'^第[0-9零一二三四五六七八九十百千万]+[章部节篇]\s*',
    r'^[一二三四五六七八九十百千万]+[、]\s*',
    r'^\d+[、.]\s+(?![0-9])',
    r'^\d+\s+',                       # 新增：匹配 "1 内容" 这类格式
    r'^[IVXLCDM]+\.[\s　]+',
    r'^\d+\.\d+(?!\.)\s*',
    r'^\d+\.\d+\.\d+(?!\.)\s*',
    r'^\d+\.\d+\.\d+\.\d+(?!\.)\s*',
    r'^\d+\.\d+\.\d+\.\d+\.\d+(?!\.)\s*',
    r'^（[一二三四五六七八九十]+）\s*',
    r'^\(\d+\)\s*',
]

def strip_heading_number(text: str) -> str:
    for pattern in _STRIP_PATTERNS:
        stripped = re.sub(pattern, '', text, count=1).strip()
        if stripped != text:
            return stripped
    return text

# ── 规则分类输入构建 ─────────────────────────────────────────────────

def build_classifier_input(list_string: str, text: str) -> str:
    if not text:
        return ""
    if list_string:
        return (list_string + " " + text).strip()
    return text

# ── 有意义段落判断 ───────────────────────────────────────────────────

def is_meaningful_paragraph(p: dict) -> bool:
    text = p.get('text', '').strip()
    if not text:
        return False
    punct = set('。，、；：？！…—·～-.()（）/\\\n\r\t\u3000 ')
    if all(c in punct for c in text):
        return False
    return True

# ── AI 响应校验 ──────────────────────────────────────────────────────

def validate_ai_response(raw) -> Optional[dict]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return None
    if isinstance(raw, dict) and 'number' in raw and 'index' in raw:
        return raw
    return None

# ── 样式别名查找 ─────────────────────────────────────────────────────

def _find_style_by_alias(alias: str, styles_map: dict) -> Optional[str]:
    for entry in styles_map.values():
        if entry[2] == alias:
            return entry[0]
    return None

# ── 决策器类型 ────────────────────────────────────────────────────────
# 签名: (paragraphs, rule_results, ai_results, styles_map) -> {index: style_name}

DeciderFn = Callable[
    [list, Dict[int, str], Dict[int, dict], dict],
    Awaitable[Dict[int, str]]
]

async def hybrid_ai_decider(
    paras: list,
    rule_results: Dict[int, str],
    ai_results: Dict[int, dict],
    styles_map: dict
) -> Dict[int, str]:
    result = {}
    for p in paras:
        idx = p['index']
        ai = ai_results.get(idx)
        style_name = None

        if ai is not None:
            number = str(ai.get('number', ''))
            if number in styles_map:
                style_name = styles_map[number][0]

        if style_name is None:
            rule = rule_results.get(idx, 'paragraph')
            style_name = _find_style_by_alias(rule, styles_map)

        result[idx] = style_name or "GS-正文"
    return result

async def rule_only_decider(
    paras: list,
    rule_results: Dict[int, str],
    ai_results: Dict[int, dict],
    styles_map: dict
) -> Dict[int, str]:
    result = {}
    for p in paras:
        idx = p['index']
        rule = rule_results.get(idx, 'paragraph')
        result[idx] = _find_style_by_alias(rule, styles_map) or "GS-正文"
    return result

# ── AI 批处理（返回原始字符串列表） ───────────────────────────────────

async def process_batch(batch):
    return await get_ai_response_async(batch)

async def process_all(
    data_list: List[Any],
    batch_size: int = 10,
    max_concurrent_batches: int = 50,
    show_progress: bool = True
) -> List[Any]:
    batches = [data_list[i:i+batch_size] for i in range(0, len(data_list), batch_size)]
    total = len(batches)
    sem = asyncio.Semaphore(max_concurrent_batches)
    results = [None] * total

    async def run_one(idx: int, batch: List[Any]):
        async with sem:
            results[idx] = await process_batch(batch)

    if show_progress:
        bar = tqdm(total=total, desc="AI batches", unit="batch")
        async def task_with_bar(idx, batch):
            await run_one(idx, batch)
            bar.update(1)
        await asyncio.gather(*[task_with_bar(i, b) for i, b in enumerate(batches)])
        bar.close()
    else:
        await asyncio.gather(*[run_one(i, b) for i, b in enumerate(batches)])

    out = []
    for r in results:
        if r is not None:
            out.append(r)
    return out

# ── 主入口 ────────────────────────────────────────────────────────────

async def structuralmatch(
    input_json_file: str,
    output_json_file: str,
    decider: DeciderFn = None
):
    """
    段落结构识别主函数。

    参数:
        input_json_file:  提取阶段的 JSON 路径（DocumentSnapshot）
        output_json_file: 输出 JSON 路径（含 set_style / clean_text）
        decider:          决策策略，默认 hybrid_ai_decider
    """
    # 1. 读取
    full_data = read_json(input_json_file)
    paras = full_data['paragraphs']

    # 2. 规则分类（不突变原始数据，产出 rule_results 映射表）
    classifier = ParagraphClassifier()
    rule_results: Dict[int, str] = {}
    for p in paras:
        idx = p['index']
        combined = build_classifier_input(p.get('list_string', ''), p.get('text', ''))
        rule_results[idx] = classifier.classify(combined)

    # 3. 构建 AI 输入（副本，只含必要字段）
    meaningful_idxs = {p['index'] for p in paras if is_meaningful_paragraph(p)}
    feat_keys = ['font_name', 'font_size', 'bold', 'alignment',
                 'left_indent', 'first_line_indent', 'space_before',
                 'space_after', 'has_image', 'has_math', 'in_table']

    ai_input = []
    for p in paras:
        idx = p['index']
        if idx not in meaningful_idxs:
            continue
        entry = {'index': idx, 'text': p.get('text', '')}
        for k in feat_keys:
            if k in p:
                entry[k] = p[k]
        entry['rule_matched_style'] = rule_results.get(idx, 'paragraph')
        ai_input.append(entry)

    # 4. 并发 AI 请求 + 结果解析校验
    ai_results: Dict[int, dict] = {}
    use_ai = decider is None or decider is not rule_only_decider
    if use_ai and ai_input:
        raw_responses = await process_all(ai_input)
        for batch_raw in raw_responses:
            if not isinstance(batch_raw, str):
                continue
            try:
                parsed = parse_ai_response(batch_raw)
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(parsed, list):
                for item in parsed:
                    validated = validate_ai_response(item)
                    if validated is not None:
                        ai_results[validated['index']] = validated
            elif isinstance(parsed, dict):
                validated = validate_ai_response(parsed)
                if validated is not None:
                    ai_results[validated['index']] = validated

    # 5. 决策
    styles_map = load_styles()
    if decider is None:
        decider = hybrid_ai_decider
    set_style_map: Dict[int, str] = await decider(paras, rule_results, ai_results, styles_map)

    # 6. 回写段落（新增字段，不改原有字段）
    for p in paras:
        idx = p['index']
        rule_style = rule_results.get(idx, 'paragraph')
        p['rule_matched_style'] = rule_style
        p['set_style'] = set_style_map.get(idx, 'GS-正文')
        p['clean_text'] = strip_heading_number(p.get('text', ''))

    # 7. 保存
    full_data['paragraphs'] = paras
    write_json(output_json_file, full_data)
    print(f"结构识别完成，结果已保存至: {output_json_file}")
