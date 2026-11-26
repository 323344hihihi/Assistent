# paper/fetch.py
import re
import time
import urllib.parse
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import config

# 命名空间常量（arXiv Atom Feed 标准命名空间）
_NS = {
    'atom': 'http://www.w3.org/2005/Atom',
    'arxiv': 'http://arxiv.org/schemas/atom',
    'opensearch': 'http://a9.com/-/spec/opensearch/1.1/',
}


def fetch_papers(max_results=None):
    """按关键词 + 分类从 arXiv API 抓取论文。

    查询规则：
      - 有关键词： (all:"关键词1" OR all:"关键词2" ...) AND (cat:cs.CL OR ...)
      - 无关键词： (cat:cs.CL OR ...)
    有关键词时按 relevance 排序（贴近主题），否则按提交时间倒序（看最新）。

    Returns:
        list[dict]: 每篇论文一个字典，含 arxiv_id / title / abstract /
                    categories / published / updated / authors / link /
                    pdf_url / comment 字段。
    """
    max_results = max_results or config.PAPER_MAX_RESULTS

    # 分类条件
    cat_terms = ['cat:%s' % c for c in config.PAPER_CATEGORIES if c.strip()]
    cat_query = '(%s)' % ' OR '.join(cat_terms) if cat_terms else ''

    # 关键词条件：短语用引号包住，走 all: 全字段匹配
    kw_terms = ['all:"%s"' % k.replace('"', '').strip()
                for k in config.PAPER_KEYWORDS if k.strip()]
    kw_query = '(%s)' % ' OR '.join(kw_terms) if kw_terms else ''

    if kw_query and cat_query:
        search_query = '%s AND %s' % (kw_query, cat_query)
    else:
        search_query = kw_query or cat_query
    if not search_query:
        print('[fetch] 未配置分类和关键词，无法构造查询')
        return []

    params = {
        'search_query': search_query,
        'start': 0,
        'max_results': max_results,
        'sortBy': 'relevance' if kw_terms else 'submittedDate',
        'sortOrder': 'descending',
    }

    # 使用 https 端点，避免 http→https 重定向
    url = config.ARXIV_API + '?' + urllib.parse.urlencode(params)

    # 构造带 CA 证书包的 SSL 上下文（修复 CERTIFICATE_VERIFY_FAILED）
    ssl_ctx = _build_ssl_context()

    # 带重试的请求
    xml_data = _request_with_retry(url, ssl_ctx)

    # 解析 Atom Feed
    return _parse_atom_feed(xml_data)


def _build_ssl_context():
    """构造 SSL 上下文，优先使用 certifi 提供的 CA 证书包。

    若 certifi 未安装，回退到系统默认上下文（可能仍报证书错误）。
    """
    try:
        import ssl
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        print("[fetch] 警告：certifi 未安装，尝试使用系统默认 SSL 上下文")
        import ssl
        return ssl.create_default_context()


def _request_with_retry(url, ssl_ctx, max_retries=3):
    """发送 HTTP 请求，带指数退避重试。

    Args:
        url: 完整请求 URL。
        ssl_ctx: SSL 上下文。
        max_retries: 最大重试次数。

    Returns:
        bytes: 响应体原始字节。

    Raises:
        urllib.error.URLError: 所有重试均失败时抛出。
    """
    req = urllib.request.Request(url, headers={'User-Agent': config.PAPER_USER_AGENT})

    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            response = urllib.request.urlopen(req, timeout=30, context=ssl_ctx)
            return response.read()
        except urllib.error.HTTPError as e:
            # HTTP 错误（4xx/5xx），不重试 4xx，重试 5xx
            if 400 <= e.code < 500:
                print(f"[fetch] HTTP 错误 {e.code}：{e.reason}，不重试")
                raise
            last_err = e
            print(f"[fetch] 第{attempt}次请求 HTTP {e.code}，准备重试...")
        except urllib.error.URLError as e:
            last_err = e
            reason = e.reason if hasattr(e, 'reason') else str(e)
            print(f"[fetch] 第{attempt}次请求失败：{reason}")
        except Exception as e:
            last_err = e
            print(f"[fetch] 第{attempt}次请求异常：{type(e).__name__}: {e}")

        if attempt < max_retries:
            wait = config.PAPER_MIN_INTERVAL * attempt  # 递增等待：3s, 6s
            print(f"[fetch] {wait:.0f}秒后重试...")
            time.sleep(wait)

    print(f"[fetch] arXiv 请求失败（已重试{max_retries}次）")
    raise last_err


def _parse_atom_feed(xml_data):
    """解析 arXiv Atom Feed XML，提取论文元信息。

    Args:
        xml_data: 响应体原始字节。

    Returns:
        list[dict]: 论文元信息列表。
    """
    papers = []
    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError as e:
        print(f"[fetch] XML 解析失败：{e}")
        return papers

    for entry in root.findall('atom:entry', _NS):
        paper = {}

        # arxiv_id（去掉版本号 v1/v2 等）
        raw_id = entry.findtext('atom:id', '', _NS)
        paper['arxiv_id'] = re.sub(r'v\d+$', '', raw_id.split('/abs/')[-1]) if raw_id else ''

        # 标题（去除换行和多余空白）
        title = entry.findtext('atom:title', '', _NS)
        paper['title'] = re.sub(r'\s+', ' ', title).strip()

        # 摘要
        abstract = entry.findtext('atom:summary', '', _NS)
        paper['abstract'] = re.sub(r'\s+', ' ', abstract).strip()

        # 分类
        cats = entry.findall('atom:category', _NS)
        paper['categories'] = [c.get('term', '') for c in cats if c.get('term')]

        # 日期
        paper['published'] = entry.findtext('atom:published', '', _NS)
        paper['updated'] = entry.findtext('atom:updated', '', _NS)

        # 作者
        authors = entry.findall('atom:author', _NS)
        paper['authors'] = [
            a.findtext('atom:name', '', _NS) for a in authors
            if a.findtext('atom:name', '', _NS)
        ]

        # 链接
        links = entry.findall('atom:link', _NS)
        paper['link'] = ''
        paper['pdf_url'] = ''
        for link in links:
            if link.get('title') == 'pdf':
                paper['pdf_url'] = link.get('href', '')
            elif link.get('rel') == 'alternate':
                paper['link'] = link.get('href', '')

        # 评论（如页数、会议信息）
        comment = entry.find('arxiv:comment', _NS)
        paper['comment'] = comment.text.strip() if comment is not None and comment.text else ''

        papers.append(paper)

    return papers


def fetch_and_sleep(max_results=None):
    """抓取论文并在结束后执行限速等待。

    供 triage.py 主流程调用，确保连续调用时遵守 arXiv 限流礼仪。
    """
    papers = fetch_papers(max_results)
    time.sleep(config.PAPER_MIN_INTERVAL)  # 限速礼仪
    return papers