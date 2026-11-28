"""课表识别的公共小件：错误类型、图片格式判断、文本拼接。"""
import re

# 各种识别相关的错误都用这一个类型，界面原样把 message 显示给用户。
class RecognizeError(Exception):
    pass


_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"BM", "image/bmp", "bmp"),
    (b"GIF8", "image/gif", "gif"),
    (b"RIFF", "image/webp", "webp"),
    (b"II*\x00", "image/tiff", "tiff"),
    (b"MM\x00*", "image/tiff", "tiff"),
)

# 云端视觉模型接口明确支持的图片格式（百炼兼容接口）。
_CLOUD_OK = ("image/png", "image/jpeg", "image/bmp", "image/webp", "image/gif")


def sniff_image(data):
    """看文件头判断图片格式，返回 (mime 类型, 扩展名)。认不出来返回 None。"""
    for magic, mime, ext in _MAGIC:
        if data.startswith(magic):
            if mime == "image/webp" and data[8:12] != b"WEBP":
                continue
            return mime, ext
    return None


_CJK = r"\u3400-\u9fff\u3000-\u303f\uff00-\uffef"


def tidy_text(text):
    """整理 OCR / PDF 认出来的文字：
      - 数字之间的"一 · ．"是认歪的连接号，改回"-"（"1 一 16 周" -> "1-16周"）
      - 汉字两边的空格去掉（"高 等 数 学" -> "高等数学"，"张 三 0012345" -> "张三0012345"），
        英文单词之间的空格保留
    """
    text = (text or "").replace("\u3000", " ")
    text = re.sub(r"(?<=[\dA-Za-z])[ \t]*(?:一|[·．])[ \t]*(?=\d)", "-", text)
    text = re.sub(r"(?<=\d-\d) (?=\d)", "", text)      # "1-1 6周" -> "1-16周"
    text = re.sub(r"(?<=[%s])[ \t]+|[ \t]+(?=[%s])" % (_CJK, _CJK), "", text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def join_words(parts):
    """把 OCR 的一串词拼回一行：两边都是英文数字时加空格，中文之间不加。"""
    out = ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if out and re.search(r"[A-Za-z0-9]$", out) and re.match(r"[A-Za-z0-9]", p):
            out += " "
        out += p
    return tidy_text(out)


def parse_json_block(text):
    """从模型回答里抠出第一段完整的 JSON 对象（模型常会用 ```json 包起来）。"""
    text = text.strip()
    start = text.find("{")
    if start < 0:
        raise RecognizeError("云端模型没有返回 JSON。")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                import json
                try:
                    return json.loads(text[start:i + 1])
                except ValueError as e:
                    raise RecognizeError("云端模型返回的 JSON 格式不对：%s" % e)
    raise RecognizeError("云端模型返回的 JSON 不完整。")
