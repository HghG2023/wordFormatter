import json
from pathlib import Path
import time
import re


def get_11digit_timestamp() -> str:
    """
    返回当前时间的 11 位时间戳字符串。
    基于毫秒级时间戳（13 位）截取前 11 位。
    """
    ms = int(time.time() * 1000)      # 13 位毫秒时间戳，如 1748256000000
    return str(ms)[:11]               # 返回前 11 位，如 "17482560000"

def read_json(file_path: str):
    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)
    
def write_json(file_path: str, data):
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def wait_for_file_ready(file_path: Path, timeout: float = 5.0, check_interval: float = 0.2):
        """等待文件生成完毕（存在且大小稳定）"""
        start = time.time()
        last_size = -1
        stable_count = 0
        while time.time() - start < timeout:
            if not file_path.exists():
                time.sleep(check_interval)
                continue
            current_size = file_path.stat().st_size
            if current_size == last_size and current_size > 0:
                stable_count += 1
                if stable_count >= 2:  # 连续两次检查大小不变，认为写入完成
                    return True
            else:
                stable_count = 0
                last_size = current_size
            time.sleep(check_interval)
        return file_path.exists() and file_path.stat().st_size > 0

STYLES_PATH = r'FormatProcess\tamplates\styles.json'

def load_styles(config_path: str = STYLES_PATH) -> dict:
    """加载 styles.json，自动过滤非数字键（如"序号"）"""
    with open(config_path, 'r', encoding='utf-8') as f:
        raw = json.load(f)
    return {k: v for k, v in raw.items() if k.isdigit()}

def extract_json_from_marked_string(s):
    """从类似 ```json ... ``` 的字符串中提取 JSON 对象/数组"""
    # 匹配 ```json 可选空格 + 内容 + ```
    pattern = r'```json\s*([\s\S]*?)\s*```'
    match = re.search(pattern, s)
    if match:
        inner = match.group(1).strip()
        return json.loads(inner)   # 解析内部的 JSON
    else:
        # 如果没有标记，尝试直接解析（兜底）
        return json.loads(s)

def parse_ai_response(text: str):
    """统一解析 AI 返回的文本，兼容 JSON 数组、对象、Markdown 包裹等多种格式"""
    text = text.strip()
    # 情况1: ```json ... ``` 包裹
    if text.startswith('```'):
        return extract_json_from_marked_string(text)
    # 情况2: 直接 JSON
    data = json.loads(text)
    if isinstance(data, list):
        return data
    # 情况3: JSON 对象中包含列表字段
    if isinstance(data, dict):
        for key in ('response', 'data', 'result', 'paragraphs', 'choices'):
            if key in data and isinstance(data[key], list):
                return data[key]
    return data

def load_nested_marked_json(outer_list: list):
    all_dicts = []
    for item in outer_list:
        if isinstance(item, str):
            inner_data = extract_json_from_marked_string(item)
            # inner_data 通常是列表，也可能单个对象
            if isinstance(inner_data, list):
                all_dicts.extend(inner_data)
            else:
                all_dicts.append(inner_data)
        elif isinstance(item, list):
            # 如果最外层元素直接是列表（罕见情况）
            all_dicts.extend(item)
        else:
            all_dicts.append(item)
    
    return all_dicts
# 使用示例
if __name__ == '__main__':
    data = load_nested_marked_json(r"test/研究案例_测试文档_recognize_17798729905.json")
    print(type(data))  # list
    print(len(data))