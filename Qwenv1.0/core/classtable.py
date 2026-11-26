"""
课表业务层：按 name 区分多张课表，长表存储（一行一个格子）。
与 main.py 对齐的接口：create / edit / show / drop / list_names。
另外保留 edit_schedule / show_schedule 两个批量录入辅助函数（操作"默认课表"）。
"""
from .db import connect

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五"]
MAX_SLOTS = 6
DEFAULT_NAME = "默认课表"


def create(name):
    """新建一张课表。已存在同名返回 False。"""
    name = (name or '').strip()
    if not name:
        return False
    with connect() as conn:
        exists = conn.execute(
            'SELECT 1 FROM class_tables WHERE name = ? LIMIT 1', (name,)).fetchone()
        if exists:
            return False
        # 插一行占位，保证空表也能在 list_names 里被看到（course 为空不影响展示）。
        conn.execute(
            'INSERT INTO class_tables (name, weekday, period, course) VALUES (?, ?, ?, ?)',
            (name, WEEKDAYS[0], '1', ''))
        return True


def list_names():
    """返回所有课表名。"""
    with connect() as conn:
        rows = conn.execute(
            'SELECT DISTINCT name FROM class_tables ORDER BY name').fetchall()
        return [r['name'] for r in rows]


def edit(name, weekday, period, course):
    """编辑某张课表的一个格子。course 为空表示清空该格。返回提示字符串。"""
    name = (name or '').strip()
    weekday = (weekday or '').strip()
    period = (period or '').strip()
    course = (course or '').strip()
    if not (name and weekday and period):
        return '课表名/星期/时段不能为空。'
    with connect() as conn:
        if course == '':
            cur = conn.execute(
                'DELETE FROM class_tables WHERE name = ? AND weekday = ? AND period = ?',
                (name, weekday, period))
            return ('已清空 %s %s 第%s节。' % (name, weekday, period)
                    if cur.rowcount else '未找到该格子。')
        # 先删后插，避免依赖唯一索引是否存在（老库可能没有）。
        conn.execute(
            'DELETE FROM class_tables WHERE name = ? AND weekday = ? AND period = ?',
            (name, weekday, period))
        conn.execute(
            'INSERT INTO class_tables (name, weekday, period, course) VALUES (?, ?, ?, ?)',
            (name, weekday, period, course))
    return '已更新 %s %s 第%s节：%s' % (name, weekday, period, course)


def drop(name):
    """删除整张课表。删除成功返回 True。"""
    name = (name or '').strip()
    if not name:
        return False
    with connect() as conn:
        cur = conn.execute('DELETE FROM class_tables WHERE name = ?', (name,))
        return cur.rowcount > 0


def _to_slot(period):
    """period 在库里是 TEXT，尽量转成 int 以便排序展示。"""
    try:
        return int(period)
    except (ValueError, TypeError):
        return period


def show(name):
    """返回课表的可读字符串。"""
    name = (name or '').strip()
    with connect() as conn:
        rows = conn.execute(
            'SELECT weekday, period, course FROM class_tables WHERE name = ? '
            'ORDER BY weekday, period', (name,)).fetchall()
    if not rows:
        return '课表「%s」不存在或为空。' % name

    grid = {}
    slots = set()
    for r in rows:
        slot = _to_slot(r['period'])
        grid[(r['weekday'], slot)] = r['course'] or ''
        slots.add(slot)

    # 数值时段按数字排，否则按字符串排
    num_slots = sorted(s for s in slots if isinstance(s, int))
    str_slots = sorted(s for s in slots if not isinstance(s, int))
    ordered_slots = num_slots + str_slots
    if not ordered_slots:
        ordered_slots = list(range(1, MAX_SLOTS + 1))

    lines = ['课表：%s' % name]
    header = '%-8s' % '节次' + ''.join('%-10s' % d for d in WEEKDAYS)
    lines.append(header)
    lines.append('-' * len(header))
    for s in ordered_slots:
        cells = ['%-10s' % grid.get((d, s), '') for d in WEEKDAYS]
        lines.append('%-8s' % ('第%s节' % s) + ''.join(cells))
    return '\n'.join(lines)


def edit_schedule():
    """快速录入默认课表：一天一行，逗号分隔。"""
    print("\n=== 课表录入（默认课表）===")
    print("格式：每行输入一天的课程，用逗号分隔，留空表示没课")
    print("示例：高数,英语,,体育,自习  （第3节没课）")
    print("每天最多 %d 节，不足自动补空\n" % MAX_SLOTS)

    rows = []
    for day in WEEKDAYS:
        while True:
            raw = input("%s：" % day).strip()
            courses = [c.strip() for c in raw.split(",")]
            if len(courses) > MAX_SLOTS:
                print("  ⚠ 超过%d节，请精简" % MAX_SLOTS)
                continue
            courses += [""] * (MAX_SLOTS - len(courses))
            rows.append((day, courses))
            break

    with connect() as conn:
        conn.execute("DELETE FROM class_tables WHERE name = ?", (DEFAULT_NAME,))
        count = 0
        for day, courses in rows:
            for slot, course in enumerate(courses, 1):
                if course:
                    conn.execute(
                        "INSERT INTO class_tables (name, weekday, period, course) "
                        "VALUES (?, ?, ?, ?)",
                        (DEFAULT_NAME, day, str(slot), course))
                    count += 1
    print("\n✅ 课表已保存，共 %d 门课" % count)


def show_schedule():
    """展示默认课表。"""
    print(show(DEFAULT_NAME))
