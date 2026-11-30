"""LLM 全文打分：把短名单论文的 PDF 全文 + 评分准则发给 LLM，由 LLM 按准则给六维打分。

准则保存在 config.PAPER_LLM_CRITERIA_FILE（txt，可永久编辑），运行时读取。
全文由 paper.pdftext 离线提取（PDF 解析库为可选依赖，缺失则回退到摘要）。

降级策略（任何一步失败都不中断主流程，保留原分数）：
  - LLM 不可用 / 未配置 -> 跳过本环节；
  - 某篇 PDF 提取失败 -> 用摘要 + 准则打分（信息少，仍尽力）；
  - LLM 返回无法解析 -> 跳过该篇，保留原分。
"""
import json

import config
from . import pdftext, store

# txt 缺失时的内置默认准则（同时会写回磁盘，便于用户编辑）
_DEFAULT_CRITERIA = """你是一位严格的学术论文评审专家。请依据下方论文内容对六个维度各打 0~1 分，
只输出 JSON：{"scores":{"code":0,"impact_speed":0,"credibility":0,"affiliation":0,"novelty":0,"presentation":0},"reasons":{...},"overall":"一句话"}。
维度：code 代码可用性(给链接=1)，impact_speed 影响力速度，credibility 实验可信度(有消融/多基线=1)，
affiliation 机构，novelty 新颖性(权重最高)，presentation 呈现质量。"""


def load_criteria():
    """读取评分准则 txt；文件不存在则用内置默认并落盘，供用户编辑。"""
    path = config.PAPER_LLM_CRITERIA_FILE
    try:
        if path.exists():
            return path.read_text(encoding='utf-8')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_DEFAULT_CRITERIA, encoding='utf-8')
        return _DEFAULT_CRITERIA
    except OSError as e:
        print('[llmscore] 读取评分准则失败，用内置默认：%s' % e)
        return _DEFAULT_CRITERIA


def _build_prompt(paper, full_text, criteria):
    meta = ('标题：%s\narXiv：%s\n摘要：%s\n'
            % (paper['title'], paper['arxiv_id'], paper.get('abstract') or ''))
    body = (full_text or '')[:config.PAPER_LLM_MAX_CHARS]
    return criteria + '\n\n【论文全文】\n' + meta + '\n' + body


def _parse_scores(data):
    """校验并钳制 LLM 输出的 scores：只取 PAPER_WEIGHTS 中的维度，值钳到 [0,1]。"""
    if not isinstance(data, dict):
        return None
    scores = data.get('scores')
    if not isinstance(scores, dict):
        return None
    out = {}
    for k in config.PAPER_WEIGHTS:
        v = scores.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = max(0.0, min(1.0, float(v)))
    return out or None


def score_one_with_llm(paper_row, client, criteria):
    """对单篇论文用 LLM 打分。成功返回 (old_score, new_score, dims_json)，失败返回 None。"""
    p = dict(paper_row)
    pdf_path = p.get('pdf_path')
    full_text = pdftext.extract(pdf_path) if pdf_path else None
    if full_text:
        source = '全文'
    else:
        full_text = (p.get('abstract') or '')
        source = '摘要（PDF 全文不可用）'

    messages = [
        {'role': 'system', 'content': '你是严格的论文评审专家，只能输出 JSON 对象，不要输出其它文字。'},
        {'role': 'user', 'content': _build_prompt(p, full_text, criteria)},
    ]
    try:
        data, raw = client.chat_json(messages, temperature=config.PAPER_LLM_TEMPERATURE)
    except Exception as e:
        print('[llmscore] %s 调用失败：%s: %s' % (p['arxiv_id'], type(e).__name__, e))
        return None

    scores = _parse_scores(data)
    if not scores:
        print('[llmscore] %s 返回无法解析，保留原分：%s'
              % (p['arxiv_id'], (raw or '')[:100].replace('\n', ' ')))
        return None

    reasons = data.get('reasons') if isinstance(data, dict) else None
    reasons = reasons if isinstance(reasons, dict) else {}
    overall = data.get('overall', '') if isinstance(data, dict) else ''

    old_dims = store.parse_dims(p)
    new_dims = dict(old_dims)
    for k, v in scores.items():
        new_dims[k] = {'score': round(v, 2),
                       'why': 'LLM(%s): %s' % (source, reasons.get(k, ''))}
    new_dims['llm'] = {'overall': overall, 'source': source}

    total = sum(new_dims[k]['score'] * config.PAPER_WEIGHTS[k]
                for k in new_dims if k in config.PAPER_WEIGHTS)
    return p.get('score'), round(total, 1), json.dumps(new_dims, ensure_ascii=False)


def rescore(arxiv_ids=None, client=None):
    """用 LLM 对论文重打分并写回数据库。

    Args:
        arxiv_ids: 指定篇目；None 则取全部短名单/已下载论文。
        client: 可复用的 LLMClient；None 时自行初始化（不可用则返回空）。
    Returns:
        [(arxiv_id, old_score, new_score), ...]
    """
    if not getattr(config, 'PAPER_LLM_SCORING', True):
        print('[llmscore] 已关闭 LLM 打分（config.PAPER_LLM_SCORING=False）。')
        return []

    if client is None:
        from llm import LLMClient, check_ready
        ok, msg = check_ready()
        if not ok:
            print('[llmscore] LLM 不可用，跳过全文打分：%s' % msg)
            return []
        try:
            client = LLMClient()
        except Exception as e:
            print('[llmscore] 初始化 LLM 失败，跳过：%s' % e)
            return []

    criteria = load_criteria()
    if arxiv_ids is None:
        rows = store.get_shortlist()
    else:
        rows = []
        for aid in arxiv_ids:
            r = store.get_by_id(aid)
            if r is not None:
                rows.append(r)

    results = []
    for r in rows:
        res = score_one_with_llm(r, client, criteria)
        if res is None:
            continue
        old, new, dims_json = res
        store.update_score(r['arxiv_id'], new, dims_json)
        results.append((r['arxiv_id'], old, new))
        print('[llmscore] %s  %.1f -> %.1f' % (r['arxiv_id'], old or 0, new))
    return results
