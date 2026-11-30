"""阶段4 评分卡：六维加权 + 领域特色奖惩，每项都带 why 证据串。

权重来自 config.PAPER_WEIGHTS。难以自动化的维度（机构/呈现/新颖性）
按开发文档「判断不了给 0 分」原则先给 0，不阻塞——0 分不代表不好。

总分 = sum(维度归一化分 * 权重) + 奖惩分 - 强扣分。
当前可得分上限：code 20 + impact_speed 15 + credibility 20 + 奖励 15 = 70。
"""
import json
import re

import config

from .contract import Paper, Signals


def score_one(p: Paper, sig: Signals) -> tuple[float, str]:
    """返回 (总分, dims字典)。dims 每项含 score 与 why。"""
    dims = {}
    body = p['abstract'] + ' ' + p.get('comment', '')

    # 代码可用性 20
    if sig.get('github'):
        dims['code'] = {'score': 1.0, 'why': 'repo=' + sig['github']}
    elif re.search(r'(code|implementation)\s+(is |will be )?(open.?source|available)', body, re.I):
        dims['code'] = {'score': 0.5, 'why': 'claims code, no link'}
    else:
        dims['code'] = {'score': 0.0, 'why': 'no repo signal (0=unknown)'}

    # 影响力速度 15：只用 influential，年龄越短含金量越高
    ic, age = sig.get('influential'), sig.get('age_days')
    if ic is None:
        dims['impact_speed'] = {'score': 0.0, 'why': 'S2 unavailable'}
    elif ic >= 5 and (age is None or age < 180):
        dims['impact_speed'] = {'score': 1.0, 'why': '%d influential' % ic}
    elif ic > 0:
        dims['impact_speed'] = {'score': 0.5, 'why': '%d influential' % ic}
    else:
        dims['impact_speed'] = {'score': 0.0, 'why': 'no influential cite yet'}

    # 结果可信度 20：ablation 最硬；基线/对比次之
    if re.search(r'ablation', body, re.I):
        dims['credibility'] = {'score': 1.0, 'why': 'mentions ablation (abstract-level)'}
    elif re.search(r'baseline|outperform|state-of-the-art|\bsota\b', body, re.I):
        dims['credibility'] = {'score': 0.5, 'why': 'baseline/comparison signal'}
    else:
        dims['credibility'] = {'score': 0.0, 'why': 'no credibility signal in abstract'}

    # 机构/新颖性/呈现：v1 给 0（需 PDF 或 LLM，留作增强）
    for k in ('affiliation', 'novelty', 'presentation'):
        dims[k] = {'score': 0.0, 'why': 'manual / TODO'}

    # 只累加 dims 里且在权重表中有定义的维度，避免键名不一致导致 KeyError。
    total = sum(dims[k]['score'] * config.PAPER_WEIGHTS[k]
                for k in dims if k in config.PAPER_WEIGHTS)

    # 领域特色奖惩
    bonus = 0
    why = []
    if re.search(r'gpt-4o-\d{4}-\d{2}-\d{2}|claude-[\d.]+|temperature\s*=\s*[\d.]+', body):
        bonus += 5
        why.append('precise version(+5)')
    if re.search(r'negative result|fails? to|does not improve', body, re.I):
        bonus += 5
        why.append('reports negative(+5)')
    if 'github.com' in body:
        bonus += 5
        why.append('repo in abstract(+5)')
    if re.search(r'(using|with)\s+(gpt-4|chatgpt)\b', body, re.I) and not why:
        total -= 10
        dims['penalty'] = {'score': 0.0, 'why': 'closed model, no version(-10)'}
    dims['bonus'] = {'score': 0.0, 'why': ', '.join(why)}

    return round(total + bonus, 1), json.dumps(dims, ensure_ascii=False)


def rank(papers: list[Paper]) -> list[Paper]:
    """对一批论文打分并按总分降序排序。每个 paper 应带 sig（外部信号）。

    返回新的 dict 列表，每个元素在原 paper 基础上多出 score 与 dims 字段。
    """
    out = []
    for p in papers:
        total, dims = score_one(p, p.get('sig', {}))
        item = dict(p)
        item['score'] = total
        item['dims'] = dims
        out.append(item)
    out.sort(key=lambda x: x['score'], reverse=True)
    return out
