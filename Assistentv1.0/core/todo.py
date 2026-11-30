"""待办模块。纯数据库存储。核心功能是「n 天内紧急待办」。""" 

from datetime import date, datetime, timedelta 

  

from .db import connect 

  

  

def add(title, day, content=''): 

    day = _norm_date(day) 

    with connect() as conn: 

        cur = conn.execute('INSERT INTO todos (title, date, content) VALUES (?, ?, ?)', 

                           (title.strip(), day, content.strip())) 

        return cur.lastrowid 

  

  

def list_all(only_pending=False): 

    sql = 'SELECT * FROM todos' 

    if only_pending: 

        sql += ' WHERE done = 0' 

    sql += ' ORDER BY date ASC, id ASC' 

    with connect() as conn: 

        return conn.execute(sql).fetchall() 

  

  

def urgent(days): 

    """n 天内紧急待办。含逾期（逾期更该提醒）。返回 (记录, 今天)。""" 

    today = date.today() 

    limit = today + timedelta(days=days) 

    with connect() as conn: 

        rows = conn.execute('SELECT * FROM todos WHERE done = 0 AND date <= ? ' 

                            'ORDER BY date ASC', (limit.isoformat(),)).fetchall() 

    return rows, today 

  

  

def mark_done(record_id): 

    with connect() as conn: 

        return conn.execute('UPDATE todos SET done = 1 WHERE id = ?', 

                            (record_id,)).rowcount > 0 

  

  

def delete(record_id): 

    with connect() as conn: 

        return conn.execute('DELETE FROM todos WHERE id = ?', (record_id,)).rowcount > 0 

  

  

def format_row(row, today=None): 

    """格式化一行，带剩余天数：逾期N天 / 今天 / N天后。""" 

    left = _days_left(row['date'], today) 

    if left is None: 

        hint = '' 

    elif left < 0: 

        hint = '  [逾期 %d 天]' % (-left) 

    elif left == 0: 

        hint = '  [今天]' 

    else: 

        hint = '  %d 天后' % left 

    flag = 'x' if row['done'] else ' ' 

    return '[%d] %s %s  %s%s' % (row['id'], flag, row['date'], row['title'], hint) 

  

  

def _norm_date(s): 

    s = (s or '').strip().replace('/', '-') 

    if not s: 

        return date.today().isoformat() 

    if len(s) == 5: 

        s = '%d-%s' % (date.today().year, s) 

    return datetime.strptime(s, '%Y-%m-%d').date().isoformat() 

  

  

def _days_left(day_str, today=None): 

    try: 

        d = datetime.strptime(day_str, '%Y-%m-%d').date() 

    except (ValueError, TypeError): 

        return None 

    return (d - (today or date.today())).days 