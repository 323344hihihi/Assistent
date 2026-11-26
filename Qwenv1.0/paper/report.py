"""导出计分卡 CSV（开发文档里 triage_scorecard.csv 的自动版）。

每行：标题 + 总分 + 维度分 + 证据 + 状态。utf-8-sig 让 Excel 不乱码。
"""
import csv

import config
from . import store


def export(papers=None):
    """导出 papers 为 CSV，返回路径。papers 为空时自动从库里读取。"""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    from core.db import connect
    if papers is None:
        with connect() as conn:
            rows = conn.execute('SELECT * FROM papers ORDER BY score DESC').fetchall()
    else:
        rows = papers

    path = str(config.PAPER_CSV)
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['arxiv_id', 'title', 'published', 'score', 'status',
                    'gate_reason', 'code', 'impact_speed', 'credibility', 'why'])
        for r in rows:
            dims = store.parse_dims(r)
            w.writerow([
                r['arxiv_id'], r['title'], r['published'], r['score'], r['status'],
                r['gate_reason'],
                dims.get('code', {}).get('score', ''),
                dims.get('impact_speed', {}).get('score', ''),
                dims.get('credibility', {}).get('score', ''),
                dims.get('code', {}).get('why', ''),
            ])
    return path
