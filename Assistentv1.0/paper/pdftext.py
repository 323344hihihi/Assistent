"""离线提取 PDF 全文，供 LLM 打分使用。

设计原则：简单、尽量不联网、可选依赖优雅降级。
按顺序尝试纯 Python 的 PDF 解析库：pypdf → PyPDF2 → pdfplumber → pymupdf(fitz)。
任何一个可用即可；都没装时返回 None 并打印安装提示，主流程降级为「仅摘要打分」。

提取结果会缓存为同名 .txt 侧车文件（与 PDF 同目录），二次运行直接读缓存，
既快又完全离线。PDF 比缓存新时自动重提取。
"""
import os
from pathlib import Path


def _try_import():
    """按优先级返回第一个可用的 (库名, 模块)，都不可用返回 (None, None)。"""
    for name in ('pypdf', 'PyPDF2', 'pdfplumber', 'fitz'):
        try:
            mod = __import__(name)
            return name, mod
        except ImportError:
            continue
    return None, None


_LIB, _MOD = _try_import()


def available():
    """是否有可用的 PDF 解析库。"""
    return _MOD is not None


def _cache_path(pdf_path):
    return Path(str(pdf_path) + '.txt')


def _extract_with(pdf_path):
    """用当前可用的库提取文本。失败抛异常，由上层捕获。"""
    if _LIB in ('pypdf', 'PyPDF2'):
        reader = _MOD.PdfReader(str(pdf_path))
        return '\n'.join((page.extract_text() or '') for page in reader.pages)
    if _LIB == 'pdfplumber':
        text = []
        with _MOD.open(str(pdf_path)) as pdf:
            for page in pdf.pages:
                text.append(page.extract_text() or '')
        return '\n'.join(text)
    if _LIB == 'fitz':  # PyMuPDF
        doc = _MOD.open(str(pdf_path))
        return '\n'.join(page.get_text() for page in doc)
    raise RuntimeError('无可用 PDF 解析库')


def extract(pdf_path):
    """提取 PDF 全文文本，带 .txt 缓存。

    Returns:
        str 全文；无可用库或提取失败返回 None。
    """
    if not available():
        print('[pdftext] 未安装 PDF 解析库，跳过全文提取（仅用摘要打分）。'
              '可执行：pip install pypdf')
        return None

    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        return None

    cache = _cache_path(pdf_path)
    if cache.exists() and cache.stat().st_mtime >= pdf_path.stat().st_mtime:
        try:
            return cache.read_text(encoding='utf-8')
        except OSError:
            pass

    try:
        text = _extract_with(pdf_path)
    except Exception as e:
        print('[pdftext] 提取失败 %s: %s: %s'
              % (pdf_path.name, type(e).__name__, e))
        return None

    if not text or len(text.strip()) < 200:
        print('[pdftext] %s 提取到的文本过短（可能是扫描版/图片 PDF），'
              '回退到摘要打分。' % pdf_path.name)
        return None

    try:
        cache.write_text(text, encoding='utf-8')
    except OSError:
        pass
    return text
