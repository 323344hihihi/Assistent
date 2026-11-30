"""阶段5 下载：把每次筛选的短名单 PDF 存到独立文件夹，并生成 README 说明入选理由。

文件夹命名 = 运行时间 YYYY-MM-DD_HHMMSS，便于按批次区分。
README.md 记录本次配置、阈值，以及每篇论文的分数与各维度证据。
manifest.json 记录本批次 arxiv_id -> 文件名 / 失败原因，供重写 README 与 LLM 重打分定位文件。
"""
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

import config
from . import net, store

_DIM_NAMES = {
    'code': '代码可用性',
    'impact_speed': '影响力速度',
    'credibility': '结果可信度',
    'affiliation': '机构',
    'novelty': '新颖性',
    'presentation': '呈现质量',
}


def _slug(title):
    s = re.sub(r'[^\w]+', '_', title)[:50].strip('_')
    return s or 'paper'


def _make_run_dir():
    """为本次下载创建独立文件夹，重名时追加序号。"""
    base = config.PAPER_DIR
    base.mkdir(parents=True, exist_ok=True)
    name = datetime.now().strftime('%Y-%m-%d_%H%M%S')
    folder = base / name
    i = 2
    while folder.exists():
        folder = base / ('%s_%d' % (name, i))
        i += 1
    folder.mkdir()
    return folder


def _read_manifest(folder):
    mf = Path(folder) / 'manifest.json'
    if not mf.exists():
        return {'saved': {}, 'failed': {}}
    try:
        return json.loads(mf.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return {'saved': {}, 'failed': {}}


def _write_manifest(folder, saved, failed):
    (Path(folder) / 'manifest.json').write_text(
        json.dumps({'saved': saved, 'failed': failed}, ensure_ascii=False, indent=2),
        encoding='utf-8')


def _rows_for_folder(folder):
    """从 manifest 取 arxiv_id，再从数据库取最新行（反映 LLM 重打分后的分数）。"""
    manifest = _read_manifest(folder)
    ids = list(manifest['saved'].keys()) + list(manifest['failed'].keys())
    if not ids:
        return [], manifest
    rows = []
    for aid in ids:
        r = store.get_by_id(aid)
        if r is not None:
            rows.append(r)
    rows.sort(key=lambda r: (r['score'] is None, -(r['score'] or 0)))
    return rows, manifest


def _readme_text(rows, saved, failed):
    """生成 README 内容：配置快照 + 每篇论文的入选理由。"""
    llm_used = any('llm' in store.parse_dims(r) for r in rows)
    lines = [
        '# 论文筛选结果',
        '',
        '- 生成时间：%s' % datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        '- 筛选分类：%s' % '、'.join(config.PAPER_CATEGORIES),
        '- 关键词：%s' % '、'.join(config.PAPER_KEYWORDS),
        '- 短名单阈值：%s 分' % config.PAPER_SHORTLIST_THRESHOLD,
        '- 本次入选：%d 篇（成功保存 PDF %d 篇）' % (len(rows), len(saved)),
        '- 评分方式：%s' % ('LLM 全文打分（六维）+ 摘要奖惩' if llm_used
                           else '摘要 + 外部信号（机构/新颖性/呈现恒 0）'),
        '',
        '筛选流程：关键词+分类抓取 → 三道门禁（相关性 / 有贡献 / 可证伪）'
        ' → 评分 → 达到阈值入选 → 下载 PDF。',
        '',
    ]

    for i, r in enumerate(rows, 1):
        dims = store.parse_dims(r)
        pub = (r['published'] or '未知')[:10]
        score = '%.1f' % r['score'] if r['score'] is not None else '未知'

        lines.append('## %d. %s' % (i, r['title']))
        lines.append('')
        lines.append('- arXiv：%s' % r['arxiv_id'])
        lines.append('- 发表：%s' % pub)
        lines.append('- 总分：%s' % score)
        if r['arxiv_id'] in saved:
            lines.append('- PDF：%s' % saved[r['arxiv_id']])
        else:
            lines.append('- PDF：下载失败（%s）' % failed.get(r['arxiv_id'], '未知原因'))
        lines.append('- 入选理由：')

        for key, weight in config.PAPER_WEIGHTS.items():
            if weight <= 0:
                continue
            d = dims.get(key)
            if not d:
                continue
            lines.append('  - %s：%.1f / %s 分，%s'
                         % (_DIM_NAMES.get(key, key), d.get('score', 0) * weight,
                            weight, d.get('why', '')))
        for key, label in (('bonus', '加分项'), ('penalty', '扣分项')):
            d = dims.get(key)
            if d and d.get('why'):
                lines.append('  - %s：%s' % (label, d['why']))
        llm = dims.get('llm')
        if llm and llm.get('overall'):
            lines.append('  - LLM 总评：%s' % llm['overall'])
        lines.append('')

    return '\n'.join(lines)


def write_readme(folder):
    """重写某批次文件夹的 README（从数据库取最新分数），LLM 重打分后调用。"""
    rows, manifest = _rows_for_folder(folder)
    (Path(folder) / 'README.md').write_text(
        _readme_text(rows, manifest['saved'], manifest['failed']), encoding='utf-8')


def download():
    """下载所有 shortlisted 的 PDF 到本次运行的新文件夹，并写 README + manifest。

    Returns:
        (list[(arxiv_id, 路径)], 文件夹路径)；没有候选时返回 ([], None)。
    """
    rows = store.list_by_status('shortlisted')
    if not rows:
        return [], None

    folder = _make_run_dir()
    saved, failed = {}, {}
    out = []

    for r in rows:
        if not r['pdf_url']:
            failed[r['arxiv_id']] = '缺少 pdf_url'
            continue

        pub = (r['published'] or '0000-00-00')[:10]
        name = '%s_%03d_%s.pdf' % (pub, int(r['score'] or 0), _slug(r['title']))
        dest = folder / name

        try:
            url = r['pdf_url'].replace('/abs/', '/pdf/')
            data = net.open_url(url, timeout=60).read()
            if not data.startswith(b'%PDF'):
                raise ValueError('返回内容不是 PDF（可能被限流或重定向到网页）')
            dest.write_bytes(data)
            store.mark_downloaded(r['arxiv_id'], pdf_path=str(dest))
            saved[r['arxiv_id']] = name
            out.append((r['arxiv_id'], str(dest)))
            print('  [已保存] %s (%.1f MB)' % (name, len(data) / 1048576))
        except Exception as e:
            failed[r['arxiv_id']] = '%s: %s' % (type(e).__name__, e)
            if dest.exists() and dest.stat().st_size == 0:
                os.remove(dest)
            print('[download 失败] %s: %s: %s' % (r['title'][:30], type(e).__name__, e))

        time.sleep(config.PAPER_MIN_INTERVAL)

    _write_manifest(folder, saved, failed)
    write_readme(folder)
    return out, folder
