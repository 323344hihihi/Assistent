"""云端识别：把课表图片发给视觉大模型，让它直接读出每一门课。

走的是 config.LLM_BASE_URL 那个 OpenAI 兼容接口（默认通义千问），模型名在
config.LLM_VISION_MODEL。只用标准库发 HTTPS，不需要装 openai 包。
密钥只从环境变量读（config.LLM_API_KEY_ENVS），不写进代码。
"""
import base64
import json
import os
import urllib.error
import urllib.request

import config

from core.classtable import normalize_entry
from .common import RecognizeError, parse_json_block

PROMPT = (
    "这是一张课程表（课表）的截图。请找出表格里的每一门课，只输出一个 JSON 对象，"
    "不要输出任何解释。格式："
    '{"records": [{"weekday": 1, "start": 1, "end": 2, "name": "课程名", '
    '"teacher": "教师", "location": "上课地点", "weeks": "周次"}]}\n'
    "规则：\n"
    "1. weekday 是 1 到 7，1 表示周一，7 表示周日。\n"
    "2. start 和 end 是这节课占的节次序号（整数），以表格最左边的节次栏或时间栏为准；"
    "只占一节时 start 和 end 相同。\n"
    "3. 连着占几节课的格子只输出一条。\n"
    "4. 同一个格子里写了单双周不同的两门课，拆成两条，周次分别写清楚。\n"
    "5. 空格子、表头、标题、备注都不要输出。teacher、location、weeks 没有就给空字符串。\n"
    "6. 看不清或拿不准的字，照你看到的写，不要编。"
)

# 百炼兼容接口单张图片的上限
MAX_IMAGE_BYTES = 10 * 1024 * 1024
_CLOUD_MIMES = ("image/png", "image/jpeg", "image/bmp", "image/webp", "image/gif")


def api_key():
    """按 config.LLM_API_KEY_ENVS 的顺序找第一个设了的环境变量。"""
    for name in config.LLM_API_KEY_ENVS:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def available():
    """配置了密钥才算可用。只看环境变量，不会发请求验证密钥对不对。"""
    return bool(api_key())


def build_request(data, mime):
    """拼出要发给接口的请求体（字典）。单独拿出来是为了不发请求也能测试。"""
    if len(data) > MAX_IMAGE_BYTES:
        raise RecognizeError("图片超过 10 MB，云端接口不收。请裁剪或压缩后重试。")
    if mime not in _CLOUD_MIMES:
        raise RecognizeError("云端接口不支持 %s 格式，请换 PNG 或 JPG。" % mime)
    return {
        "model": config.LLM_VISION_MODEL,
        "temperature": 0.1,
        "max_tokens": 4096,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {
                    "url": "data:%s;base64,%s" % (mime, base64.b64encode(data).decode("ascii"))}},
                {"type": "text", "text": PROMPT},
            ],
        }],
    }


def recognize(data, mime):
    """识别一张图片的字节，返回 {"records": [...], "warnings": [...], "raw": 模型原始回答}。
    records 是整理过的一条条课（同 core.classtable.normalize_entry，另带 raw）。"""
    key = api_key()
    if not key:
        raise RecognizeError("没有配置云端识别的密钥。请设置环境变量 %s。"
                             % " 或 ".join(config.LLM_API_KEY_ENVS))
    url = config.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    body = build_request(data, mime)
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer %s" % key,
                 "User-Agent": "Assistent/1.0"})

    from paper.net import ssl_context

    try:
        with urllib.request.urlopen(req, timeout=config.LLM_VISION_TIMEOUT,
                                    context=ssl_context()) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as e:
        raise RecognizeError("云端识别失败（HTTP %s）：%s" % (e.code, _http_detail(e)))
    except urllib.error.URLError as e:
        raise RecognizeError("连不上云端接口（%s）：%s" % (url, getattr(e, "reason", e)))
    except ValueError:
        raise RecognizeError("云端接口返回的不是 JSON。检查 config.LLM_BASE_URL 是否填对。")
    except OSError as e:
        raise RecognizeError("云端识别请求出错：%s" % e)

    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise RecognizeError("云端接口的返回里没有回答内容：%s" % _short(json.dumps(payload, ensure_ascii=False)))
    if isinstance(content, list):
        content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    return parse_answer(str(content))


def parse_answer(text):
    """把模型的回答变成 records。"""
    parsed = parse_json_block(text)
    raw_records = parsed.get("records") if isinstance(parsed, dict) else None
    if not isinstance(raw_records, list):
        raise RecognizeError("云端模型的回答里没有 records 列表。")
    records, dropped = [], 0
    for item in raw_records:
        if not isinstance(item, dict):
            dropped += 1
            continue
        record = normalize_entry(dict(item, source="cloud"))
        if record:
            record["raw"] = json.dumps(item, ensure_ascii=False)
            records.append(record)
        else:
            dropped += 1
    warnings = []
    if dropped:
        warnings.append("模型返回的 %d 条缺少课程名或星期/节次不是数字，没有采用。" % dropped)
    if not records:
        warnings.append("模型没有从这张图里读出任何课。")
    return {"records": records, "warnings": warnings, "raw": text}


def _http_detail(e):
    """尽量从错误响应体里把接口给的提示抠出来（比如"Invalid API-key"）。"""
    try:
        body = json.load(e)
        err = body.get("error", body)
        msg = err.get("message") or err.get("msg") or body.get("message")
    except Exception:
        msg = None
    if not msg:
        return e.reason
    msg = str(msg)
    if e.code == 401:
        return "%s（检查密钥是否有效，或者是否设在了 %s 里）" % (msg, " / ".join(config.LLM_API_KEY_ENVS))
    if e.code in (400, 404) and config.LLM_VISION_MODEL in msg:
        return "%s（模型 %s 不可用，可以改 config.LLM_VISION_MODEL）" % (msg, config.LLM_VISION_MODEL)
    return _short(msg, 300)


def _short(text, limit=200):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit] + "…"
