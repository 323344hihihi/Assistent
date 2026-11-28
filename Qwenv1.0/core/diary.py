"""日记模块——Markdown 文件是主存储，数据库只做索引。 

不运行程序也能用任何编辑器读 data/diary/*.md。删库不丢日记， 

scan() 可从文件重建索引；正文不依赖数据库。 

文件格式：## 标题 / - Date: 日期 / 正文 / --- 分隔符（一篇一块）。 

""" 

import re 

from datetime import date, datetime 

  

import config 

from .db import connect 

  

  

def append(title, day, content): 

    """追加一篇日记：先写 Markdown 文件（主存储），再更新数据库索引。""" 

    day = _norm_date(day) 

    title = title.strip() or '未命名' 

    config.DIARY_DIR.mkdir(parents=True, exist_ok=True) 

    filename = '%s.md' % day 

    path = config.DIARY_DIR / filename 

    prefix = '' if path.exists() else '# %s 日记\n\n' % day 

    block = '## %s\n- Date: %s\n\n%s\n\n---\n\n' % (title, day, content.strip()) 

    with open(path, 'a', encoding='utf-8') as f: 

        f.write(prefix + block) 

    with connect() as conn: 

        conn.execute("INSERT OR REPLACE INTO diary_index (date, title, file, updated_at) " 

                     "VALUES (?, ?, ?, datetime('now', 'localtime'))", 

                     (day, title, filename)) 

    return path 

  

  

def read(day=None): 

    """读某天日记全文（Markdown 原文）。不存在返回空串。""" 

    day = _norm_date(day) if day else date.today().isoformat() 

    path = config.DIARY_DIR / ('%s.md' % day) 

    if not path.exists(): 

        return '' 

    with open(path, 'r', encoding='utf-8') as f: 

        return f.read() 

  

  

def list_files(): 

    if not config.DIARY_DIR.exists(): 

        return [] 

    return sorted((p.name for p in config.DIARY_DIR.glob('*.md')), reverse=True) 

  

  

def all_entries(): 

    """读出所有日记，返回 [(id, 文本), ...]，供 RAG 建库。直接解析文件。""" 

    entries = [] 

    if not config.DIARY_DIR.exists(): 

        return entries 

    for path in sorted(config.DIARY_DIR.glob('*.md')): 

        text = path.read_text(encoding='utf-8') 

        for i, block in enumerate(text.split('\n---\n')): 

            block = block.strip() 

            if block: 

                entries.append(('%s_%d' % (path.stem, i), block)) 

    return entries 

  

  

def scan(): 

    """从 Markdown 文件重建数据库索引（索引丢失或和文件不一致时修）。""" 

    entries = all_entries() 

    with connect() as conn: 

        conn.execute('DELETE FROM diary_index') 

        for key, block in entries: 

            m_date = re.search(r'Date:\s*([\d-]+)', block) 

            m_title = re.search(r'^##\s+(.+)$', block, re.M) 

            day = m_date.group(1) if m_date else key.split('_')[0] 

            title = m_title.group(1).strip() if m_title else '未命名' 

            conn.execute('INSERT OR IGNORE INTO diary_index (date, title, file) ' 

                         'VALUES (?, ?, ?)', (day, title, '%s.md' % day)) 

    return len(entries) 

  

  

def _norm_date(s): 

    s = (s or '').strip().replace('/', '-') 

    if not s: 

        return date.today().isoformat() 

    if len(s) == 5: 

        s = '%d-%s' % (date.today().year, s) 

    return datetime.strptime(s, '%Y-%m-%d').date().isoformat()  

  

def add_entry(day, title, content):

    """新增一条日记，返回它在当天的序号。和 append() 一样写进 Markdown 文件。"""

    day = _norm_date(day)

    path = _ensure_day_file(day)

    count = len(_chunks(path)[1])

    with open(path, 'a', encoding='utf-8') as f:

        f.write(_block(title, day, content))

    scan()

    return count

  

  

def list_entries(day=None):

    """某天的所有条目，按写入顺序：[{index, title, content}]。"""

    return [{'index': i, 'title': t, 'content': c}

            for i, (t, c) in enumerate(_parse_all(_path(day)))]

  

  

def update_entry(day, index, title, content):

    """改写某一条日记。返回是否成功。"""

    day = _norm_date(day)

    path = config.DIARY_DIR / ('%s.md' % day)

    header, chunks = _chunks(path)

    if not 0 <= index < len(chunks):

        return False

    chunks[index] = _block(title, day, content)

    _write(path, day, header, chunks)

    scan()

    return True

  

  

def delete_entry(day, index):

    """删除某一条日记。返回是否成功。"""

    day = _norm_date(day)

    path = config.DIARY_DIR / ('%s.md' % day)

    header, chunks = _chunks(path)

    if not 0 <= index < len(chunks):

        return False

    del chunks[index]

    _write(path, day, header, chunks)

    scan()

    return True

  

  

def list_days():

    """有日记的日期，新的在前：[{date, count, titles}]。"""

    out = []

    if not config.DIARY_DIR.exists():

        return out

    for path in sorted(config.DIARY_DIR.glob('*.md'), reverse=True):

        parsed = _parse_all(path)

        out.append({'date': path.stem, 'count': len(parsed),

                    'titles': [t for t, _ in parsed]})

    return out

  

  

def search(keyword):

    """在所有日记里找包含关键词的条目：[{date, index, title, snippet}]。"""

    kw = (keyword or '').strip().lower()

    if not kw:

        return []

    out = []

    for d in list_days():

        path = config.DIARY_DIR / ('%s.md' % d['date'])

        for i, (title, content) in enumerate(_parse_all(path)):

            text = title + '\n' + content

            pos = text.lower().find(kw)

            if pos >= 0:

                out.append({'date': d['date'], 'index': i, 'title': title,

                            'snippet': _snippet(text, pos, len(kw))})

    return out

  

  

def _path(day=None):

    """某天日记的文件路径。不传日期指今天。"""

    day = _norm_date(day) if day else date.today().isoformat()

    return config.DIARY_DIR / ('%s.md' % day)

  

  

def _ensure_day_file(day):

    """当天文件不存在就建一个只带标题行的。"""

    path = config.DIARY_DIR / ('%s.md' % day)

    if not path.exists():

        config.DIARY_DIR.mkdir(parents=True, exist_ok=True)

        path.write_text('# %s 日记\n\n' % day, encoding='utf-8')

    return path

  

  

def _block(title, day, content):

    """一条日记的 Markdown 块。正文里单独成行的 --- 会被当成块分隔符，换成全角。"""

    title = (title or '').strip() or '未命名'

    content = re.sub(r'(?m)^---\s*$', '－－－', (content or '').strip())

    return '## %s\n- Date: %s\n\n%s\n\n---\n\n' % (title, day, content)

  

  

def _chunks(path):

    """把一天的文件读成 (文件头, [各条目的原文...])。文件不存在返回 ('', [])。"""

    if not path.exists():

        return '', []

    parts = path.read_text(encoding='utf-8').split('\n---\n')

    header = ''

    if parts[0].lstrip().startswith('# '):

        line, _, rest = parts[0].partition('\n')

        header, parts[0] = line + '\n\n', rest.lstrip('\n')

    return header, [p for p in parts if p.strip()]

  

  

def _parse_all(path):

    """一天文件里的所有条目：[(标题, 正文), ...]。"""

    return [_parse_chunk(c) for c in _chunks(path)[1]]

  

  

def _parse_chunk(chunk):

    """一个块拆成 (标题, 正文)。开头的 '- Date:' 行不算正文。"""

    lines = chunk.strip('\n').split('\n')

    title, k = '未命名', 0

    if lines and lines[0].startswith('## '):

        title = lines[0][3:].strip() or '未命名'

        k = 1

    while k < len(lines) and (not lines[k].strip()

                              or re.match(r'-\s*Date\s*:', lines[k])):

        k += 1

    return title, '\n'.join(lines[k:]).strip()

  

  

def _write(path, day, header, chunks):

    """把文件头和各条目原文写回文件。"""

    header = header or ('# %s 日记\n\n' % day)

    text = header + ''.join(c.rstrip('\n') + '\n\n---\n\n' for c in chunks)

    path.write_text(text, encoding='utf-8')

  

  

def _snippet(text, pos, length):

    """关键词前后各截一段，去掉换行。"""

    start, end = max(0, pos - 30), min(len(text), pos + length + 50)

    s = text[start:end].replace('\n', ' ')

    return ('…' if start else '') + s + ('…' if end < len(text) else '')

