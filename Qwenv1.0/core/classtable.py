"""
课表业务层：按 name 区分多张课表，长表存储（一行一个格子）。
与 main.py 对齐的接口：create / edit / show / drop / list_names。
另外保留 edit_schedule / show_schedule 两个批量录入辅助函数（操作"默认课表"）。
文件后半段是网格模型（一条课 = 星期 + 起止节 + 课程信息），网页界面、识别导入、
Excel 导出都走那一套。
"""
import config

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


# ---------------- 网格模型：网页界面、识别导入、Excel 导出共用这一套 ----------------
# 一条课 = {weekday: 1-7, start: 起始节, end: 结束节, course, teacher, location, weeks, source}
# 存进 class_tables 时：weekday 存成 "周一" 这种文字，period 存起始节，end_period 存结束节。

DAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
MAX_PERIODS = 20          # 节次上限，防止把年份之类的数字当成节次
ENTRY_FIELDS = ("weekday", "start", "end", "course", "teacher", "location",
                "weeks", "source")

_WEEKDAY_ALIASES = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7, "天": 7,
    "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7,
    "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6, "sun": 7,
}


def weekday_num(value):
    """"周一" "星期三" "3" "Fri" 这类写法统一成 1-7（1 是周一）。认不出来返回 None。"""
    s = str(value or "").strip().lower()
    if not s:
        return None
    for prefix in ("星期", "礼拜", "周"):
        if s.startswith(prefix):
            return _WEEKDAY_ALIASES.get(s[len(prefix):])
    if s in _WEEKDAY_ALIASES:
        return _WEEKDAY_ALIASES[s]
    for en, n in (("monday", 1), ("tuesday", 2), ("wednesday", 3), ("thursday", 4),
                  ("friday", 5), ("saturday", 6), ("sunday", 7)):
        if s.startswith(en):
            return n
    return None


def num_to_weekday(n):
    """1-7 转成 "周一" 这种库里存的文字。"""
    return DAY_NAMES[n - 1] if 1 <= n <= 7 else None


def _to_period(value):
    """把节次整理成 1-MAX_PERIODS 的整数。认不出来返回 None。"""
    try:
        n = int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= MAX_PERIODS else None


def normalize_entry(entry):
    """把外面传进来的一条课整理成标准形式。
    键很随意（认 name / course、period / start），整理后只留 ENTRY_FIELDS。
    课程名为空、或星期/节次定位不了，返回 None。"""
    if not isinstance(entry, dict):
        return None
    day = weekday_num(entry.get("weekday"))
    start = _to_period(entry.get("start", entry.get("period")))
    if day is None or start is None:
        return None
    end = _to_period(entry.get("end")) or start
    text = lambda k: str(entry.get(k) or "").strip()
    course = text("course") or text("name")
    if not course:
        return None
    return {
        "weekday": day,
        "start": start,
        "end": max(start, min(end, MAX_PERIODS)),
        "course": course,
        "teacher": text("teacher"),
        "location": text("location"),
        "weeks": text("weeks"),
        "source": text("source") or "manual",
    }


def _row_to_entry(row):
    """class_tables 的一行转成一条课。空行或定位不了的返回 None。"""
    e = normalize_entry({
        "weekday": row["weekday"], "start": row["period"],
        "end": row["end_period"] if "end_period" in row.keys() else None,
        "course": row["course"],
        "teacher": row["teacher"] if "teacher" in row.keys() else "",
        "location": row["location"] if "location" in row.keys() else "",
        "weeks": row["weeks"] if "weeks" in row.keys() else "",
        "source": row["source"] if "source" in row.keys() else "",
    })
    if e:
        e["id"] = row["id"]
    return e


def _insert(conn, name, e):
    cur = conn.execute(
        "INSERT INTO class_tables "
        "(name, weekday, period, course, end_period, teacher, location, weeks, source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (name, num_to_weekday(e["weekday"]), str(e["start"]), e["course"],
         e["end"] if e["end"] > e["start"] else None, e["teacher"],
         e["location"], e["weeks"], e["source"]))
    return cur.lastrowid


def list_schedules():
    """所有课表：[{name, count}]，count 是能放进网格的课数。按名字排序。"""
    with connect() as conn:
        rows = conn.execute("SELECT * FROM class_tables ORDER BY name, id").fetchall()
    out, seen = [], {}
    for r in rows:
        if r["name"] not in seen:
            seen[r["name"]] = {"name": r["name"], "count": 0}
            out.append(seen[r["name"]])
        if _row_to_entry(r):
            seen[r["name"]]["count"] += 1
    return out


def get(name):
    """一张课表的全部内容。
    entries 是能定位到网格的课；unplaced 是定位不了的旧行（星期或节次不是数字），
    原样列出，不丢。max_period 是最晚的结束节。"""
    name = (name or "").strip()
    with connect() as conn:
        rows = conn.execute("SELECT * FROM class_tables WHERE name = ? ORDER BY id",
                            (name,)).fetchall()
    entries, unplaced = [], []
    for r in rows:
        if not (r["course"] or "").strip():
            continue
        e = _row_to_entry(r)
        if e:
            entries.append(e)
        else:
            unplaced.append({"id": r["id"], "weekday": r["weekday"],
                             "period": r["period"], "course": r["course"]})
    entries.sort(key=lambda e: (e["weekday"], e["start"], e["end"], e["id"]))
    return {"name": name, "exists": bool(rows), "entries": entries,
            "unplaced": unplaced,
            "max_period": max([e["end"] for e in entries], default=0)}


def replace(name, entries):
    """整张替换：先删掉这张课表的所有行，再写入 entries（认不了的条目自动跳过）。
    课表不存在会被新建。返回写入条数。"""
    name = (name or "").strip()
    if not name:
        raise ValueError("课表名不能为空。")
    clean = [e for e in map(normalize_entry, entries) if e]
    with connect() as conn:
        conn.execute("DELETE FROM class_tables WHERE name = ?", (name,))
        if not clean:
            # 保留一行空占位，和 create() 一致，空课表在列表里才看得到
            conn.execute(
                "INSERT INTO class_tables (name, weekday, period, course) "
                "VALUES (?, ?, ?, ?)", (name, WEEKDAYS[0], "1", ""))
        for e in clean:
            _insert(conn, name, e)
    return len(clean)


def add_entry(name, entry):
    """往课表里加一条课，返回新行 id。"""
    e = normalize_entry(entry)
    if not e:
        raise ValueError("这条课缺课程名，或星期/节次不是有效数字。")
    name = (name or "").strip()
    if not name:
        raise ValueError("课表名不能为空。")
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM class_tables WHERE name = ? LIMIT 1",
                            (name,)).fetchone():
            raise KeyError("课表「%s」不存在。" % name)
        return _insert(conn, name, e)


def update_entry(entry_id, entry):
    """按 id 改一条课。entry 里没写的字段保持原样（可以只改课程名）。返回是否找到并改了。"""
    with connect() as conn:
        row = conn.execute("SELECT * FROM class_tables WHERE id = ?", (int(entry_id),)).fetchone()
        if not row:
            return False
        old = _row_to_entry(row)
        merged = dict(old) if old else {}
        merged.update({k: v for k, v in (entry or {}).items() if k not in ("id", "raw")})
        e = normalize_entry(merged)
        if not e:
            raise ValueError("这条课缺课程名，或星期/节次不是有效数字。")
        cur = conn.execute(
            "UPDATE class_tables SET weekday=?, period=?, course=?, end_period=?, "
            "teacher=?, location=?, weeks=?, source=? WHERE id=?",
            (num_to_weekday(e["weekday"]), str(e["start"]), e["course"],
             e["end"] if e["end"] > e["start"] else None, e["teacher"],
             e["location"], e["weeks"], e["source"], int(entry_id)))
        return cur.rowcount > 0


def delete_entry(entry_id):
    """按 id 删一条课。返回是否删到了。"""
    with connect() as conn:
        cur = conn.execute("DELETE FROM class_tables WHERE id = ?", (int(entry_id),))
        return cur.rowcount > 0


def rename(name, new_name):
    """课表改名。新名字已被占用或原课表不存在，返回 False。"""
    name, new_name = (name or "").strip(), (new_name or "").strip()
    if not name or not new_name or name == new_name:
        return False
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM class_tables WHERE name = ? LIMIT 1",
                            (name,)).fetchone():
            return False
        if conn.execute("SELECT 1 FROM class_tables WHERE name = ? LIMIT 1",
                         (new_name,)).fetchone():
            return False
        conn.execute("UPDATE class_tables SET name = ? WHERE name = ?",
                     (new_name, name))
        return True


def cell_text(e):
    """网格里一个格子显示的文字：课程、教师、地点、周次各占一行。"""
    lines = [e["course"]]
    lines += [e[k] for k in ("teacher", "location", "weeks") if e.get(k)]
    return "\n".join(lines)


def export_xlsx(name, path=None):
    """把课表写成 Excel 文件（.xlsx）。默认存到 config.EXPORT_DIR 下，返回实际路径。
    用的是 core/xlsx_io.py 里手写的最小读写，不需要 openpyxl。"""
    from core import xlsx_io

    data = get(name)
    if not data["exists"]:
        raise KeyError("课表「%s」不存在。" % name)
    rows = max(config.SCHEDULE_MAX_PERIODS, data["max_period"])
    sheet = xlsx_io.Sheet()
    sheet.set(0, 0, "%s 课表" % name, "title")
    sheet.merge(0, 0, 0, 7)
    sheet.row_height(0, 30)
    sheet.set(1, 0, "节次", "header")
    for i, d in enumerate(DAY_NAMES):
        sheet.set(1, i + 1, d, "header")
    sheet.row_height(1, 22)
    for r in range(rows):
        sheet.set(2 + r, 0, "第%d节" % (r + 1), "label")

    for day in range(1, 8):
        _write_day_column(sheet, day, 2, [e for e in data["entries"]
                                          if e["weekday"] == day])

    # 定位不了的旧行也不能丢，放在网格下面原样列出
    if data["unplaced"]:
        r = 2 + rows + 1
        sheet.set(r, 0, "以下记录的星期或节次不是数字，没放进网格：", "plain")
        for i, u in enumerate(data["unplaced"], 1):
            sheet.set(r + i, 0, str(u["weekday"]), "left")
            sheet.set(r + i, 1, str(u["period"]), "left")
            sheet.merge(r + i, 2, r + i, 7)
            sheet.set(r + i, 2, u["course"], "left")

    sheet.col_width(0, 10)
    for c in range(1, 8):
        sheet.col_width(c, 22)
    sheet.freeze_panes(2, 1)
    config.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    return xlsx_io.write_xlsx(path or _export_path(name), [(name[:31] or "课表", sheet)])


def _write_day_column(sheet, day, first_row, entries):
    """把某一天的课写进一列。连着几节的课合并单元格；同一节开始的几条（单双周不同课）
    拼在一个格子里；范围互相重叠的课并入已经占了那几行的那一格，保证不丢。"""
    owner = {}                      # 行号 -> 格子
    for e in sorted(entries, key=lambda e: (e["start"], e["end"], e["id"])):
        r0, r1 = first_row + e["start"] - 1, first_row + e["end"] - 1
        hit = next((owner[r] for r in range(r0, r1 + 1) if r in owner), None)
        if hit:
            hit["text"] += "\n" + cell_text(e)
            continue
        cell = {"r0": r0, "r1": r1, "text": cell_text(e)}
        for r in range(r0, r1 + 1):
            owner[r] = cell
    for cell in _unique_cells(owner):
        r0, r1, text = cell["r0"], cell["r1"], cell["text"]
        sheet.set(r0, day, text, "body")
        if r1 > r0:
            sheet.merge(r0, day, r1, day)
        # 行高：合并的几行平摊这些行文字需要的高度
        height = max(16.0, (15 * (text.count("\n") + 1) + 6) / (r1 - r0 + 1))
        for r in range(r0, r1 + 1):
            sheet.row_height(r, height)


def _unique_cells(owner):
    """owner 里多行指向同一个格子，这里每个格子只取一次，按起始行排序。"""
    cells, seen = [], set()
    for cell in owner.values():
        if id(cell) not in seen:
            seen.add(id(cell))
            cells.append(cell)
    return sorted(cells, key=lambda c: c["r0"])


def _export_path(name):
    from datetime import datetime

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe = "".join(c for c in name if c not in '\\/:*?"<>|').strip() or "课表"
    return str(config.EXPORT_DIR / ("%s_%s.xlsx" % (safe, stamp)))
