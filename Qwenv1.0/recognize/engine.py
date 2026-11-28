"""课表识别的总入口：webui 和以后别的界面都只调这里的 recognize()。

    from recognize import recognize, status
    result = recognize("image", png_bytes)        # 粘贴的截图、图片文件
    result = recognize("xlsx", xlsx_bytes)        # Excel
    result = recognize("csv", csv_bytes)
    result = recognize("pdf", pdf_bytes)          # 需要 PyMuPDF

返回 {"engine": 用的哪套识别, "records": [...], "warnings": [...], "periods": 最晚第几节}。
出错抛 RecognizeError，message 可以直接显示给用户。

图片的识别顺序（engine 参数）：
  "auto"  配了云端密钥就用云端；云端失败或没密钥，自动退回本地 OCR
  "cloud" 只用云端
  "local" 只用本地（Windows 自带 OCR）
"""
import os
import tempfile

import config

from . import cloud, excel, layout, pdf, winocr
from .common import RecognizeError, sniff_image


def status():
    """这台机器现在有哪几套识别可用，给界面显示用。不发网络请求。"""
    return {
        "cloud": cloud.available(),
        "cloud_model": config.LLM_VISION_MODEL,
        "local": winocr.available(),
        "pdf": pdf.available(),
    }


def recognize(kind, data, engine="auto"):
    """kind 取 image / xlsx / csv / pdf，data 是文件的字节串。"""
    if not data:
        raise RecognizeError("没有收到内容。")
    if kind == "image":
        return recognize_image(data, engine)
    if kind in ("xlsx", "xls"):
        return _finish(excel.from_xlsx(data), "xlsx")
    if kind == "csv":
        return _finish(excel.from_csv(data), "csv")
    if kind == "pdf":
        return _finish(pdf.recognize(data, recognize_image), "pdf")
    raise RecognizeError("不认识的文件类型：%s" % kind)


def recognize_image(data, engine="auto"):
    """识别一张图片（字节串）。"""
    if engine not in ("auto", "cloud", "local"):
        raise RecognizeError("engine 只能是 auto、cloud 或 local。")
    sniffed = sniff_image(data)
    if not sniffed:
        raise RecognizeError("不是能识别的图片格式（支持 PNG、JPG、BMP、GIF、WebP）。")
    mime, ext = sniffed
    has_cloud, has_local = cloud.available(), winocr.available()

    if engine == "cloud" and not has_cloud:
        raise RecognizeError("没有配置云端识别的密钥。请设置环境变量 %s。"
                             % " 或 ".join(config.LLM_API_KEY_ENVS))
    if engine == "local" and not has_local:
        raise RecognizeError("本地识别只支持 Windows 10/11。")

    if engine in ("auto", "cloud") and has_cloud:
        try:
            return _finish(cloud.recognize(data, mime), "cloud")
        except RecognizeError as e:
            if engine == "cloud":
                raise
            if not has_local:
                raise
            fallback = "云端识别没成功，已改用本地 OCR。原因：%s" % e
    else:
        if not has_local:
            raise RecognizeError("这台机器不能本地识别（只支持 Windows 10/11），也没有配置云端密钥。"
                                 "请设置环境变量 %s。" % " 或 ".join(config.LLM_API_KEY_ENVS))
        if engine == "auto" and not has_cloud:
            fallback = ("没有配置云端密钥，这次用的是本地 OCR。想识别得更准，可以设置环境变量 %s。"
                        % " 或 ".join(config.LLM_API_KEY_ENVS))
        else:
            fallback = ""

    result = _finish(_local(data, ext), "ocr")
    if fallback:
        result["warnings"].insert(0, fallback)
    return result


def _local(data, ext):
    """本地 OCR：字节先落成临时文件，交给 Windows OCR，再推断版面。"""
    fd, path = tempfile.mkstemp(prefix="assist_img_", suffix="." + ext)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        ocr = winocr.recognize(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return layout.infer(ocr["lines"], "ocr")


def _finish(res, engine):
    """统一整理成对外的样子。"""
    return {
        "engine": engine,
        "records": res.get("records") or [],
        "warnings": list(res.get("warnings") or []),
        "periods": res.get("periods") or 0,
        "sheet": res.get("sheet"),
        "page": res.get("page"),
    }
