"""网络公共工具：统一用 certifi 的 CA 证书发起 HTTPS 请求。

Windows 上 Python 默认 SSL 上下文常常找不到本地 CA，导致
CERTIFICATE_VERIFY_FAILED；fetch / signals / pdfdl 都走这里，避免各写一份。

SSL 上下文的构造已下沉到 core.net；这里保留 ssl_context 的导入，
让原有的 `from paper.net import ssl_context` 继续可用。
"""
import urllib.request

import config
from core import net

# 保留 paper.net.ssl_context 这个旧名字，避免外部代码失效。
ssl_context = net.ssl_context


def open_url(url, timeout=30, headers=None):
    """带 User-Agent 和 CA 证书的 urlopen；headers 用于附加接口鉴权等自定义头。"""
    h = {'User-Agent': config.PAPER_USER_AGENT}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    return urllib.request.urlopen(req, timeout=timeout, context=ssl_context())
