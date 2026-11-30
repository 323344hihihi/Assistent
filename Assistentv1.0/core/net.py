"""网络基础工具：构造带 CA 证书的 SSL 上下文。

paper 的抓取/信号和 recognize 的云端识别共用这一份，避免两边各写一套。
只负责“怎么建上下文”，具体的 User-Agent、超时和重试仍留在各自模块。
"""


def ssl_context():
    """优先用 certifi 提供的 CA 证书包，未安装时回退系统默认。"""
    try:
        import ssl
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        import ssl
        return ssl.create_default_context()
