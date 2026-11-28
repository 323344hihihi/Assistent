"""数据库基础层：只负责连接和建表，不含业务逻辑。

连接用上下文管理器：正常结束自动 commit，异常自动 rollback，最后一定 close。
"""
import sqlite3
from contextlib import contextmanager

import config


def _ensure_dirs():
    """数据目录不存在就创建；sqlite3.connect 不会自动建目录。"""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.DIARY_DIR.mkdir(parents=True, exist_ok=True)


@contextmanager
def connect():
    """上下文管理器形式的连接，查询结果可用 row['列名'] 取值。

    SQL 里的值一律用 ? 占位符，不要用 f-string 拼接（防注入）。
    """
    _ensure_dirs()
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _has_column(conn, table, column):
    cols = {r[1] for r in conn.execute('PRAGMA table_info(%s)' % table)}
    return column in cols


def init_db():
    """程序启动时调用一次，建好所有表。幂等。"""
    with connect() as conn:
        conn.execute(config.CLASS_TABLE_SQL)
        conn.execute(config.TODO_TABLE_SQL)
        conn.execute(config.DIARY_TABLE_SQL)
        conn.execute(config.PAPER_TABLE_SQL)          # 论文筛选表

        # 老库迁移：缺列就补（SQLite 不支持 IF NOT EXISTS ADD COLUMN，故先判断）
        if not _has_column(conn, 'papers', 'pdf_path'):
            conn.execute('ALTER TABLE papers ADD COLUMN pdf_path TEXT')

        conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_class_unique '
                     'ON class_tables(name, weekday, period)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_todos_date ON todos(date)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_diary_date ON diary_index(date)')


def stats():
    """返回各表记录数，自检用。"""
    result = {}
    with connect() as conn:
        for t in ('class_tables', 'todos', 'diary_index', 'papers'):
            result[t] = conn.execute('SELECT COUNT(*) c FROM %s' % t).fetchone()['c']
    return result
