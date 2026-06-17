import yaml
from openai import OpenAI
from .massagecreator import build_system_prompt

# 缓存：key=config_path, value=(aimanger, client)
_cache = {}
CONFIG_PATH = "StructuralAnalysis/AiRecog/config_ai.yaml"

MODEL = "aliyun"

def _get_client(config_path: str, model: str = "deepseek"):
    """获取指定配置文件的配置和客户端（带缓存）"""
    if config_path in _cache:
        return _cache[config_path]

    with open(config_path, 'r', encoding='utf-8') as f:
        aimanger = yaml.safe_load(f)[model]

    client = OpenAI(
        api_key=aimanger.get("apikey"),
        base_url=aimanger.get("baseurl"),
    )
    _cache[config_path] = (aimanger, client)
    return aimanger, client

def ask_ai(user_message: str, model=MODEL):
    system_prompt = build_system_prompt()
    if model == "deepseek":
        return ask_ai_deepseek(user_message, system_prompt)
    elif model == "aliyun":
        return ask_ai_aliyun(user_message, system_prompt)

def ask_ai_yinhe(user_message: str, system_prompt: str, config_path: str = CONFIG_PATH) -> str:
    try:
        aimanger, client = _get_client(config_path, model="yinhe")

        completion = client.chat.completions.create(
            model=aimanger.get("model")[-1],
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ]
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"错误信息：{e}\n 请参考文档：https://help.aliyun.com/model-studio/developer-reference/error-code"

def ask_ai_aliyun(user_message: str, system_prompt: str, config_path: str = CONFIG_PATH) -> str:
    try:
        aimanger, client = _get_client(config_path, model="aliyun")

        completion = client.chat.completions.create(
            model=aimanger.get("model")[-1],
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ]
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"错误信息：{e}\n 请参考文档：https://help.aliyun.com/model-studio/developer-reference/error-code"


def ask_ai_deepseek(user_message: str, system_prompt: str, config_path: str = CONFIG_PATH) -> str:
    try:
        aimanger, client = _get_client(config_path, model="deepseek")

        response = client.chat.completions.create(
            model=aimanger.get("model")[0],
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            stream=False,
            extra_body={"thinking": {"type": aimanger.get("thinking")}},
            response_format={
                'type': 'json_object'
            }
        )
        return response.choices[0].message.content
    except Exception as e:
        return f"错误信息：{e}\n 请参考文档：https://help.aliyun.com/model-studio/developer-reference/error-code"
    

if __name__ == "__main__":
    pass
    # ask_ai_yinhe("你好,请将我的信息translate into English"，"你是一个英文翻译机器人",)
