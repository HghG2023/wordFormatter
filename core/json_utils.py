import json
from pathlib import Path
import time
import re


def get_11digit_timestamp() -> str:
    ms = int(time.time() * 1000)
    return str(ms)[:11]


def read_json(file_path: str):
    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def write_json(file_path: str, data):
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def wait_for_file_ready(file_path: Path, timeout: float = 5.0, check_interval: float = 0.2):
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
            if stable_count >= 2:
                return True
        else:
            stable_count = 0
            last_size = current_size
        time.sleep(check_interval)
    return file_path.exists() and file_path.stat().st_size > 0


STYLES_PATH = r'FormatProcess\tamplates\styles.json'


def load_styles(config_path: str = STYLES_PATH) -> dict:
    with open(config_path, 'r', encoding='utf-8') as f:
        raw = json.load(f)
    return {k: v for k, v in raw.items() if k.isdigit()}


def extract_json_from_marked_string(s):
    pattern = r'```json\s*([\s\S]*?)\s*```'
    match = re.search(pattern, s)
    if match:
        inner = match.group(1).strip()
        return json.loads(inner)
    else:
        return json.loads(s)


def parse_ai_response(text: str):
    text = text.strip()
    if text.startswith('```'):
        return extract_json_from_marked_string(text)
    data = json.loads(text)
    if isinstance(data, list):
        return data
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
            if isinstance(inner_data, list):
                all_dicts.extend(inner_data)
            else:
                all_dicts.append(inner_data)
        elif isinstance(item, list):
            all_dicts.extend(item)
        else:
            all_dicts.append(item)
    return all_dicts
