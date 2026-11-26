"""阶段3 外部信号：补 arXiv 拿不到的维度。

  - Semantic Scholar：influentialCitationCount（比总引用抗刷榜）。
  - Hugging Face Papers：githubRepo 字段是最强的「代码可用性」信号。

任一接口失败都不致命，缺失填 None（评分时按 0 分处理）。稳定性设计：
  - 进程内缓存：同一篇只查一次；
  - 请求间隔 PAPER_SIGNAL_INTERVAL，避免把匿名额度打爆；
  - 熔断：某个源一旦失败（404 视为「未收录」，不算失败），本次运行内不再请求，
    避免逐篇重复等超时；
  - S2 支持环境变量 S2_API_KEY（走 x-api-key 头），429 时先退避重试一次。
"""
import json
import os
import re
import time
import urllib.error

import config
from . import net

_CACHE = {}
_S2_TIMEOUT = 8
_HF_TIMEOUT = 4
_S2_BACKOFF = 2.0

# 熔断开关（仅本次进程内有效）
_S2_OFF = False
_HF_OFF = False


def _s2_api_key():
    return os.environ.get('S2_API_KEY', '')


def reset():
    """开始新一轮筛选时调用：清空缓存并恢复两个源（熔断只在单次运行内有效）。"""
    global _S2_OFF, _HF_OFF
    _S2_OFF = False
    _HF_OFF = False
    _CACHE.clear()


def _s2_influential(bare):
    """查 S2 influential 引用数。404=未收录（正常），其他失败则熔断。"""
    global _S2_OFF
    if _S2_OFF:
        return None

    url = ('https://api.semanticscholar.org/graph/v1/paper/arXiv:%s'
           '?fields=citationCount,influentialCitationCount' % bare)
    key = _s2_api_key()
    headers = {'x-api-key': key} if key else None

    for attempt in (1, 2):
        try:
            d = json.load(net.open_url(url, timeout=_S2_TIMEOUT, headers=headers))
            return d.get('influentialCitationCount')
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None          # 论文尚未被 S2 收录，属正常情况
            if e.code == 429 and attempt == 1 and not key:
                print('[signals] Semantic Scholar 限流(429)，%.0f 秒后重试一次' % _S2_BACKOFF)
                time.sleep(_S2_BACKOFF)
                continue
            print('[signals] Semantic Scholar 失败(HTTP %s)，本次运行停用该源' % e.code)
            _S2_OFF = True
            return None
        except Exception as e:
            print('[signals] Semantic Scholar 不可用(%s)，本次运行停用该源'
                  % type(e).__name__)
            _S2_OFF = True
            return None
    return None


def _hf_signal(bare):
    """查 Hugging Face Papers 的 githubRepo / upvotes。404=未收录（正常）。"""
    global _HF_OFF
    if _HF_OFF:
        return None, None

    url = 'https://huggingface.co/api/papers/arxiv/%s' % bare
    try:
        d = json.load(net.open_url(url, timeout=_HF_TIMEOUT))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None, None
        print('[signals] Hugging Face 失败(HTTP %s)，本次运行停用该源' % e.code)
        _HF_OFF = True
        return None, None
    except Exception as e:
        print('[signals] Hugging Face 不可用(%s)，本次运行停用该源' % type(e).__name__)
        _HF_OFF = True
        return None, None

    gh = d.get('githubRepo')
    github = gh.get('url') if isinstance(gh, dict) else gh
    return github, d.get('upvotes')


def enrich(p):
    """返回信号字典。任何异常软降级，绝不让整批中断。"""
    aid = p['arxiv_id']
    if aid in _CACHE:
        return dict(_CACHE[aid])

    sig = {'influential': None, 'github': None, 'hf_upvotes': None}
    bare = aid.split('v')[0]

    sig['influential'] = _s2_influential(bare)
    # 两个源都仍启用时才需要限速等待
    if not _S2_OFF and not _HF_OFF:
        time.sleep(config.PAPER_SIGNAL_INTERVAL)
    sig['github'], sig['hf_upvotes'] = _hf_signal(bare)

    # 兜底：摘要/comment 里直接有 github/hf 链接
    if not sig['github']:
        m = re.search(r'https?://(?:github\.com|huggingface\.co)/[\w./-]+',
                      p['abstract'] + ' ' + p.get('comment', ''))
        if m:
            sig['github'] = m.group(0)

    sig['age_days'] = age_days(p.get('published', ''))

    _CACHE[aid] = dict(sig)
    return sig


def age_days(published, today=''):
    """论文发布到今的天数，用于影响力速度判断。"""
    import datetime as dt
    try:
        d = dt.datetime.strptime(published[:10], '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None
    return (dt.date.today() - d).days
