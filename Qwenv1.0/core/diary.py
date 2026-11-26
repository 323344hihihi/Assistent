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