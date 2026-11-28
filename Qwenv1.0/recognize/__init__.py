"""课表识别包（与 core / paper / rag / llm 平级）。

对外只有两个函数：
    recognize(kind, data, engine="auto")   识别一份课表，返回整理好的一条条课
    status()                               这台机器有哪几套识别可用

里面分成：
    engine.py   总入口，决定走哪套识别
    layout.py   版面推断：按文字坐标找出星期几、第几节（OCR、PDF、Excel 共用）
    winocr.py   Windows 自带 OCR 的调用
    cloud.py   云端视觉模型（通义千问 VL）
    excel.py   Excel / CSV
    pdf.py     PDF（需要 PyMuPDF）
    common.py  错误类型、图片格式判断等小件

全程只用标准库；PyMuPDF 是 PDF 才需要的可选项。密钥只从环境变量读。
"""
from .common import RecognizeError
from .engine import recognize, recognize_image, status

__all__ = ["recognize", "recognize_image", "status", "RecognizeError"]
