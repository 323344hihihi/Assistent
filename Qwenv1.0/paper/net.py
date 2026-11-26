"""网络公共工具：统一用 certifi 的 CA 证书发起 HTTPS 请求。

Windows 上 Python 默认 SSL 上下文常常找不到本地 CA，导致
CERTIFICATE_VERIFY_FAILED；fetch / signals / pdfdl 都走这里，避免各写一份。
"""
import urllib.request

import config


def ssl_context():
    """优先用 certifi 提供的 CA 证书包，未安装时回退系统默认。"""
    try:
        import ssl
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        import ssl
        return ssl.create_default_context()


def open_url(url, timeout=30, headers=None):
    """带 User-Agent 和 CA 证书的 urlopen；headers 用于附加接口鉴权等自定义头。"""
    h = {'User-Agent': config.PAPER_USER_AGENT}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    return urllib.request.urlopen(req, timeout=timeout, context=ssl_context())
