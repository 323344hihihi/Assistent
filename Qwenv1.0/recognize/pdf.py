"""PDF 课表。需要可选依赖 PyMuPDF（pip install PyMuPDF）。

两种 PDF：
  文字版（教务系统导出的）：直接抽出每个词和坐标，不用 OCR，最准。
  扫描版（图片）：把这一页渲染成 PNG，走图片识别（云端或本地 OCR）。

每一页都试，取读出课最多的那页。
"""
from . import layout
from .common import RecognizeError

_MAX_PAGES = 6          # 课表不会太长，最多看前几页
_MIN_WORDS = 15         # 一页的字少于这个数就当扫描件


def available():
    """装了 PyMuPDF 才能识别 PDF。"""
    import importlib.util

    return importlib.util.find_spec("fitz") is not None


def recognize(data, image_recognizer, source="pdf"):
    """data 是 PDF 的字节串。image_recognizer(png 字节, "auto") 用于扫描页。"""
    if not available():
        raise RecognizeError("识别 PDF 需要先安装 PyMuPDF：python -m pip install PyMuPDF")
    import fitz

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as e:
        raise RecognizeError("这个 PDF 打不开：%s" % e)
    results = []
    with doc:
        for index in range(min(len(doc), _MAX_PAGES)):
            page = doc[index]
            items = _text_items(page)
            if sum(len(i["words"]) for i in items) >= _MIN_WORDS:
                res = layout.infer(items, source)
                res["page"] = index + 1
                res["how"] = "文字"
                results.append(res)
                continue
            png = page.get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes("png")
            try:
                res = image_recognizer(png, "auto")
            except RecognizeError as e:
                results.append({"records": [], "warnings": [str(e)], "page": index + 1})
                continue
            res["page"] = index + 1
            res["how"] = "转成图片后识别"
            results.append(res)
    if not results:
        raise RecognizeError("这个 PDF 没有页面。")
    best = max(results, key=lambda r: len(r["records"]))
    if not best["records"]:
        raise RecognizeError("没有从 PDF 里读出课表。" + " ".join(
            w for r in results for w in r["warnings"]))
    best["warnings"] = list(best.get("warnings") or []) + [
        "取的是第 %s 页（%s）。" % (best["page"], best["how"])]
    return best


def _text_items(page):
    """一页里的每一行文字 -> layout 要的 items（坐标单位是 PDF 点）。"""
    grouped = {}
    for x0, y0, x1, y1, word, block, line, _ in page.get_text("words"):
        grouped.setdefault((block, line), []).append(
            {"text": word, "x0": x0, "y0": y0, "x1": x1, "y1": y1})
    items = []
    for words in grouped.values():
        words.sort(key=lambda w: w["x0"])
        from .common import join_words

        items.append({"text": join_words([w["text"] for w in words]),
                      "x0": min(w["x0"] for w in words), "y0": min(w["y0"] for w in words),
                      "x1": max(w["x1"] for w in words), "y1": max(w["y1"] for w in words),
                      "words": words})
    return items
