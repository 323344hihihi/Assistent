"""papers 表读写。状态机：fetched -> gated_out / scored -> shortlisted -> downloaded。

淘汰也入库（status=gated_out + gate_reason），便于审计假阴性。
复用 core.db.connect 同一个数据库连接。
"""
import json

from core import connect

from .contract import Paper


def upsert(p: Paper, status: str, score: float | None = None, gate_reason: str = '',
           dims: str = '', pdf_path: str | None = None) -> None:
    """插入或更新一条论文记录。"""
    with connect() as conn:
        conn.execute(
            'INSERT INTO papers (arxiv_id, title, abstract, published, pdf_url, '
            'status, score, gate_reason, dims, pdf_path) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) '
            'ON CONFLICT(arxiv_id) DO UPDATE SET '
            'title=excluded.title, abstract=excluded.abstract, '
            'published=excluded.published, pdf_url=excluded.pdf_url, '
            'status=excluded.status, score=excluded.score, '
            'gate_reason=excluded.gate_reason, dims=excluded.dims, '
            'pdf_path=COALESCE(excluded.pdf_path, papers.pdf_path)',
            (p['arxiv_id'], p['title'], p['abstract'], p['published'],
             p['pdf_url'], status, score, gate_reason, dims, pdf_path))


def exists(arxiv_id):
    with connect() as conn:
        return conn.execute('SELECT 1 FROM papers WHERE arxiv_id=? LIMIT 1',
                            (arxiv_id,)).fetchone() is not None


def get_by_id(arxiv_id):
    with connect() as conn:
        row = conn.execute('SELECT * FROM papers WHERE arxiv_id=?',
                           (arxiv_id,)).fetchone()
    return row


def update_score(arxiv_id, score, dims):
    """更新某篇论文的分数与 dims（LLM 重打分后用），不改状态。"""
    with connect() as conn:
        conn.execute('UPDATE papers SET score=?, dims=? WHERE arxiv_id=?',
                     (score, dims, arxiv_id))


def list_by_status(status):
    with connect() as conn:
        return conn.execute('SELECT * FROM papers WHERE status = ? '
                            'ORDER BY score DESC', (status,)).fetchall()


def count_by_status():
    with connect() as conn:
        rows = conn.execute('SELECT status, COUNT(*) c FROM papers '
                            'GROUP BY status').fetchall()
    return {r['status']: r['c'] for r in rows}


def mark_downloaded(arxiv_id, pdf_path=None):
    with connect() as conn:
        if pdf_path:
            conn.execute('UPDATE papers SET status="downloaded", pdf_path=? '
                         'WHERE arxiv_id=?', (pdf_path, arxiv_id))
        else:
            conn.execute('UPDATE papers SET status="downloaded" WHERE arxiv_id=?',
                         (arxiv_id,))


def parse_dims(row):
    try:
        return json.loads(row['dims']) if row['dims'] else {}
    except (ValueError, TypeError):
        return {}


# ---------------- main.py / triage 用到的查询入口 ----------------

def get_shortlist():
    """短名单：shortlisted 及已下载的（下载后状态变成 downloaded，但仍在短名单）。"""
    with connect() as conn:
        return conn.execute(
            'SELECT * FROM papers WHERE status IN ("shortlisted","downloaded") '
            'ORDER BY score DESC').fetchall()


def get_rejected():
    """淘汰审计：status = gated_out。"""
    return list_by_status('gated_out')


def get_all_scored():
    """已打分（含短名单与已下载），用于导出 CSV。"""
    with connect() as conn:
        return conn.execute(
            'SELECT * FROM papers WHERE status IN ("scored","shortlisted","downloaded") '
            'ORDER BY score DESC').fetchall()


def save_all(scored, shortlist, rejected=None):
    """把打分结果入库：短名单 -> shortlisted，其余 -> scored，淘汰 -> gated_out。"""
    short_ids = {p['arxiv_id'] for p in shortlist}
    for p in scored:
        status = 'shortlisted' if p['arxiv_id'] in short_ids else 'scored'
        upsert(p, status, score=p.get('score'),
               gate_reason=p.get('gate_reason', ''), dims=p.get('dims', ''),
               pdf_path=p.get('pdf_path'))
    for p in (rejected or []):
        upsert(p, 'gated_out', score=p.get('score'),
               gate_reason=p.get('gate_reason', ''), dims=p.get('dims', ''),
               pdf_path=p.get('pdf_path'))
