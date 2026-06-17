import time
from .AImanger import ask_ai
import asyncio
from .massagecreator import format_batch_message

def get_ai_response(contentslist):
    msg = format_batch_message(contentslist)
    tore = ask_ai(msg)
    time.sleep(1)
    return tore

async def get_ai_response_async(contentslist):
    """异步版本的 get_ai_response，将同步的 ask_ai 放入线程池"""
    msg = format_batch_message(contentslist)
    tore = await asyncio.to_thread(ask_ai, msg)
    await asyncio.sleep(1)
    return tore

if __name__ == "__main__":
    print(ask_ai("这是一个测试，如果你理解prompt含义，按照约定格式返回示例回复格式数据"))