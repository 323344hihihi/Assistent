"""版面推断：只知道"哪段文字在什么位置"，推断它属于星期几、第几节。

输入 items，每项是一段带坐标的文字：
    {"text": "...", "x0": 左, "y0": 上, "x1": 右, "y1": 下,
     "words": [{"text", "x0", "y0", "x1", "y1"}, ...]}   # words 可省略

坐标单位无所谓（像素、Excel 的行列号都行），只要同一批 items 用同一种单位。
OCR、PDF、Excel、CSV 四种来源都先整理成 items，再交给这里。

推断步骤：
  1. 找表头：同一行上出现两个以上的"周一…周日"。
  2. 定列：表头每个星期的横坐标是这一列的中心。
  3. 定行：最左边一列有"第1节""08:00-08:45"这类文字时，每一行是一个节次；
     没有的话按各列文字的上下位置估计。
  4. 每段文字按横向重叠归到某一列，按纵向位置归到某几节。
  5. 一个格子里的几行文字拆成课程、教师、地点、周次。

只靠位置推断，看不到表格线，所以合并单元格多的表会出错。识别结果一定先给人看一遍
再入库（网页界面的导入预览就是干这个的）。
"""
import re
import statistics

from core.classtable import normalize_entry, num_to_weekday, weekday_num

from .common import tidy_text

# 一格文字里表示"第几节"的行，识别到后丢掉
_PERIOD_LINE = re.compile(r"^第?\s*\d{1,2}\s*(?:[-–~—至到]\s*\d{1,2})?\s*节?$")
_TIME_TOKEN = re.compile(r"\d{1,2}\s*[:：点时]\s*\d{2}|\d{1,2}\s*[：:]\s*\d{2}")
_PERIOD_RANGE = re.compile(r"(\d{1,2})\s*[-–~—至到]\s*(\d{1,2})\s*节?")
_PERIOD_ONE = re.compile(r"第\s*(\d{1,2}|[一二三四五六七八九十]{1,3})\s*节|(\d{1,2})\s*节")
_CN_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8,
              "九": 9, "十": 10, "十一": 11, "十二": 12, "十三": 13, "十四": 14,
              "十五": 15, "十六": 16, "十七": 17, "十八": 18, "十九": 19, "二十": 20}

_WEEKS_TOKEN = re.compile(
    r"\d+\s*[-–~—至到]\s*\d+\s*(?:周)?\s*[（(]?\s*(?:单|双)\s*[)）]?\s*周?"   # 1-16周 / 1-16(单)
    r"|(?:第\s*)?\d+\s*[-–~—至到]\s*\d+\s*周"                                 # 1-16周
    r"|(?:第\s*)?\d+\s*周|单周|双周|单双周|单双|每周|前半|后半|隔周")           # 不以空白开头，免得抢先匹配
# 周次后面跟的零碎："每周三晚""1-16周(晚)"里的"三晚"
_WEEKS_TAIL = re.compile(r"^(?:\s|[一二三四五六日周早中晚上下午晚前后半期])*$")
_WEEKS_LINE = re.compile(
    r"每周|(?:周[一二三四五六日天]?|[一二三四五六日天]周|每?周)[早中晚上下午晚]?")
# 看着像人名但不是的词
_NOT_PERSON = re.compile(
    r"每周|单周|双周|必修|选修|必选|任选|考试|考查|闭卷|开卷|讲座|实验|上机|实践|理论|双语"
    r"|外教|全英|线上|线下|待定|补考|重修|预选|课程")
_LOC_KEYWORD = re.compile(
    r"教学楼|实验楼|实验中心|实验\s*\d|科技楼|逸夫|图书|体育馆|体育馆|机房|教室|阶教|报告厅"
    r"|讲堂|会堂|楼|栋|馆|厅|操场|场|线上|线下|网络|待定|studio|lab\b|room\b|hall\b|building",
    re.I)
_LOC_CODE = re.compile(r"[\u4e00-\u9fa5A-Za-z]{1,10}\s*[-－]?\s*\d{1,4}\s*[-－]?\s*\d{0,4}\s*[A-Za-z]?(?:\s*[（(][^()（）]{1,6}[)）])?$")
_STAFF_ID = re.compile(r"^[\u4e00-\u9fa5]{2,4}\d{5,}$")     # 张三0012345
_PERSON = re.compile(r"^(?:(?:Prof\.?|Dr\.?|Mr\.?|Ms\.?|Mrs\.?)\s+)?"
                     r"(?:[\u4e00-\u9fa5]{2,4}|[A-Z][a-z]+(?:\s+[A-Z][a-z.]+)+)"
                     r"(?:\s*(?:老师|教授|副教授|讲师))?$")
_TEACHER_PREFIX = re.compile(
    r"^(?:教师|任课教师|授课教师|老师|教员|te[a-z.]{1,6}r|instructor|lecturer|prof\.?)\s*[:：]\s*(.+)$",
    re.I)
_LOC_PREFIX = re.compile(r"^(?:地点|教室|上课地点|上课教室|位置|room|location)\s*[:：]\s*(.+)$",
                         re.I)


def infer(items, source="ocr"):
    """推断一张课表。返回 {"records": [...], "warnings": [...], "periods": 节数, "method": ...}。

    source 写进每条课的来源标记（ocr / xlsx / csv / pdf）。
    records 每项是整理好的一条课（键同 core.classtable.normalize_entry 的输出，外加 raw 原文）。
    推不动时 records 为空，warnings 里说明原因。
    """
    items = _tidy_items(items)
    warnings = []
    if len(items) < 4:
        return _result([], ["文字太少，不像一张课表。"], 0, "none")
    header = _find_header(items)
    if not header:
        return _result([], ["没找到表头（周一到周日那一行）。请确认截图里能看到星期几。"], 0, "none")
    cols, header_bottom, left_edge = header
    cols, filled = _fill_header(cols, items, header_bottom)
    lh = _line_height(items) or 10.0
    bands = _column_bands(cols, left_edge)
    if filled:
        known = "、".join(num_to_weekday(d) for d in sorted(c[0] for c in header[0]))
        warnings.append("表头只认出了%s，其余 %d 列是按列间距和下面的内容推出来的，请重点核对星期几。"
                        % (known, len(filled)))

    placed = []                       # (列下标 or "time"/"right", 子项)
    for it in items:
        if it["y1"] <= header_bottom + 0.2 * lh:
            continue                  # 表头以上的标题、学期信息
        for sub, where in _assign(it, bands):
            placed.append((where, sub))

    time_items = sorted((s for w, s in placed if w == "time"), key=lambda s: (s["y0"], s["x0"]))
    day_items = [(w, s) for w, s in placed if w != "time"]

    rows = _rows_from_time_column(time_items, lh, warnings)
    if not rows:
        rows, row_of = _rows_by_position(day_items, lh)
        method = "estimated"
        warnings.append("没找到「节次/时间」那一列，每个格子是第几节是按上下位置估计的，请核对。")
    else:
        row_of, method = None, "time_column"

    cells = {}                        # (列下标, 行下标) -> {"parts": [...], "y": [...], "end": 行下标}
    for w, members in _blocks(day_items, lh, chain=(source == "ocr")):
        hit = []
        for s in members:
            if row_of is not None:
                hit.append(row_of[id(s)])
            else:
                hit.extend(_cover_rows(s, rows))
        if not hit:
            cy = (members[0]["y0"] + members[-1]["y1"]) / 2
            hit = [min(range(len(rows)), key=lambda i: _dist(cy, rows[i]))]
        first, last = min(hit), max(hit)
        cell = cells.setdefault((w, first), {"parts": [], "ys": [], "end": last})
        cell["parts"].extend(s["text"].strip() for s in members)
        cell["ys"].extend(s["y0"] for s in members)
        cell["end"] = max(cell["end"], last)

    records = []
    for day in range(len(bands)):
        col_cells = sorted((c for (w, c) in cells if w == day), key=lambda c: c)
        for i, c in enumerate(col_cells):
            cell = cells[(day, c)]
            end = cell["end"]
            if i + 1 < len(col_cells) and end >= col_cells[i + 1]:
                end = col_cells[i + 1] - 1        # 和下一格重叠就缩到自己这一行，不互相盖住
            text = "\n".join(p for _, p in sorted(zip(cell["ys"], cell["parts"])))
            fields = parse_cell(text)
            record = normalize_entry({
                "weekday": bands[day][0], "start": rows[c]["n"], "end": rows[end]["n"],
                "name": fields["name"], "teacher": fields["teacher"],
                "location": fields["location"], "weeks": fields["weeks"], "source": source})
            if fields["name"] == "未命名" and not (fields["teacher"] or fields["location"]):
                continue                        # 格子里只有"第3节"之类的字，不是一门课
            if record:
                record["raw"] = text
                records.append(record)

    if not records:
        warnings.append("找到了表头，但没从格子里读出任何课。")
    return _result(records, warnings, rows[-1]["n"] if rows else 0, method)


def _blocks(day_items, lh, chain):
    """同一列里属于同一个格子的几段文字归成一块：[(列下标, [文字, ...])]。

    Excel / CSV 一个格子就是一段文字，直接一块。OCR 是一行一段，"高数""张三""教101""1-16周" 分成四行，
    行与行之间只隔零点几个字高，上下挨着的行串成一块。紧贴着（间距为 0）的不串：那是表格线两侧的两个格子。
    串错的代价：上下两节课挨得很紧（间距不到一个字高）会被当成一节，识别预览里要能看出来。
    """
    by_col = {}
    for w, s in day_items:
        by_col.setdefault(w, []).append(s)
    for w in sorted(by_col):
        members, cur = [], []
        for s in sorted(by_col[w], key=lambda s: (s["y0"], s["x0"])):
            if cur:
                gap = s["y0"] - max(x["y1"] for x in cur)
                if not (chain and 0 < gap <= 0.8 * lh):
                    members.append(cur)
                    cur = []
            cur.append(s)
        if cur:
            members.append(cur)
        for group in members:
            yield w, group


def _result(records, warnings, periods, method):
    return {"records": records, "warnings": warnings, "periods": periods, "method": method}


def _tidy_items(items):
    """去掉空文字，整理认歪的字和多余的空格。"""
    out = []
    for it in items:
        it = dict(it)
        it["text"] = tidy_text(it.get("text") or "")
        if it.get("words"):
            it["words"] = [dict(w, text=tidy_text(w.get("text") or ""))
                           for w in it["words"] if (w.get("text") or "").strip()]
        if it["text"]:
            out.append(it)
    return out


def _fill_header(cols, items, header_bottom):
    """表头漏认了几个星期时，按"各列等宽"和下面有没有内容，把缺的列补出来。返回 (补全后的列, 补的列)。
    补不补得出不好猜，所以只要补了就返回非空，让调用方提醒用户核对。"""
    if len(cols) < 2:
        return cols, []
    days = [c[0] for c in cols]
    xs = [c[1] for c in cols]
    steps = [xs[i + 1] - xs[i] for i in range(len(cols) - 1)
             if days[i + 1] == days[i] + 1 and xs[i + 1] > xs[i]]
    if not steps:
        return cols, []
    step = statistics.median(steps)
    if max(steps) > step * 1.15 or min(steps) < step * 0.85:
        return cols, []                      # 间距不均匀，不敢推
    below = [it for it in items if it["y1"] > header_bottom]
    has_content = [False] * len(below)

    def occupied(x):
        """以 x 为中心、宽 step 的范围里，正中（中间 70%）有没有没被用过的文字。"""
        for i, it in enumerate(below):
            if has_content[i]:
                continue
            cx = (it["x0"] + it["x1"]) / 2
            if abs(cx - x) < 0.35 * step:
                has_content[i] = True
                return True
        return False

    result, added = list(cols), []
    for direction in (-1, 1):
        day, x = (days[0], xs[0]) if direction < 0 else (days[-1], xs[-1])
        while 1 <= day + direction <= 7:
            day, x = day + direction, x + direction * step
            if not occupied(x):
                break
            result.append((day, x))
            added.append(day)
    return sorted(result, key=lambda c: c[1]), added


def _dist(v, row):
    if v < row["y0"]:
        return row["y0"] - v
    if v > row["y1"]:
        return v - row["y1"]
    return 0.0


def _line_height(items):
    hs = [it["y1"] - it["y0"] for it in items if 0 < it["y1"] - it["y0"] < 10 ** 6]
    return statistics.median(hs) if hs else 0.0


# ---------------- 1. 表头 ----------------

def _atoms(it):
    """一段文字拆成用于找表头的小块：有 words 用 words；没有就整段算一块。"""
    words = it.get("words")
    if words:
        for w in words:
            if (w.get("text") or "").strip():
                yield w
        return
    yield it


def _find_header(items):
    """找表头行。返回 ([(星期几, 列中心 x)], 表头下沿 y)；找不到返回 None。"""
    hits = []
    for it in items:
        for a in _atoms(it):
            t = re.sub(r"[\s()（）\[\]【】:：]+", "", a.get("text") or "")
            if not t or len(t) > 6 or t.isdigit():
                continue
            day = weekday_num(t)
            if day is not None:
                x0, y0, x1, y1 = a["x0"], a["y0"], a["x1"], a["y1"]
                hits.append({"day": day, "x": (x0 + x1) / 2, "y": (y0 + y1) / 2,
                             "y1": y1, "h": max(y1 - y0, 1.0)})
    days = {h["day"] for h in hits}
    if len(days) == 1:
        # 只有一列星期（单日课表）：左边得有"节次/时间"列才算，免得把正文里出现的"周五"当成表头
        h = hits[0]
        cx = h["x"]
        left = [it for it in items if it["y0"] > h["y1"] and it["x1"] < cx
                and (_TIME_TOKEN.search(it["text"]) or _period_label(it["text"]))]
        if left:
            return [(h["day"], cx)], h["y1"], max(it["x1"] for it in left)
        return None
    if len(days) < 2:
        return None
    # 按 y 聚成几簇，取"不同星期最多"的那一簇当表头
    hits.sort(key=lambda h: h["y"])
    clusters, cur = [], [hits[0]]
    for h in hits[1:]:
        if h["y"] - cur[-1]["y"] <= 1.2 * max(h["h"], cur[-1]["h"]):
            cur.append(h)
        else:
            clusters.append(cur)
            cur = [h]
    clusters.append(cur)
    best = max(clusters, key=lambda c: len({h["day"] for h in c}))
    mid = statistics.median(h["y"] for h in best)
    cols, bottom = [], -1e18
    for h in sorted(best, key=lambda h: abs(h["y"] - mid)):
        if h["day"] not in [c[0] for c in cols]:
            cols.append((h["day"], h["x"]))
        bottom = max(bottom, h["y1"])
    return sorted(cols, key=lambda c: c[1]), bottom, None


def _column_bands(cols, left_edge=None):
    """每个星期一列的范围 [(星期几, 左边界, 右边界)]。最左边界左边算"节次/时间列"。"""
    xs = [c[1] for c in cols]
    bands = []
    for i, (day, x) in enumerate(cols):
        if i == 0 and left_edge:
            left = (x + left_edge) / 2          # 只有一列时，和节次列右沿取中点
        else:
            left = x - (xs[i] - xs[i - 1]) / 2 if i > 0 else x - (xs[1] - xs[0]) / 2
        right = x + (xs[i + 1] - x) / 2 if i + 1 < len(xs) else 1e18
        bands.append((day, left, right))
    return bands


# ---------------- 2. 归列 ----------------

def _band_index(x, bands):
    """横坐标 x 落在哪一列；落在节次列返回 "time"，太靠右返回 "right"。"""
    if x < bands[0][1]:
        return "time"
    for i, (_, left, right) in enumerate(bands):
        if x < right:
            return i
    return "right"


def _split_by_words(it, bands):
    """OCR 的一行可能横跨两个格子：按词归列，连续同列的词再拼成一段。"""
    subs, cur_where, cur_words, box = [], None, [], None
    for w in it.get("words") or []:
        if not (w.get("text") or "").strip():
            continue
        where = _band_index((w["x0"] + w["x1"]) / 2, bands)
        if cur_where is not None and where != cur_where:
            subs.append((cur_where, cur_words, box))
            cur_words, box = [], None
        cur_where = where
        cur_words.append(w["text"])
        box = [w["x0"], w["y0"], w["x1"], w["y1"]] if box is None else [
            min(box[0], w["x0"]), min(box[1], w["y0"]), max(box[2], w["x1"]), max(box[3], w["y1"])]
    if cur_words:
        subs.append((cur_where, cur_words, box))
    return [(where, _sub_item(words, box)) for where, words, box in subs]


def _sub_item(words, box):
    from .common import join_words

    return {"text": join_words(words), "x0": box[0], "y0": box[1], "x1": box[2], "y1": box[3]}


def _assign(it, bands):
    """一段文字归到哪一列。返回 [(子项, 列)]。
    横跨两个以上星期列的整行文字（"上午""午休"这种合并整行的分隔条）不归任何列。"""
    if it.get("words") and len(it["words"]) > 1:
        return [(s, w) for w, s in _split_by_words(it, bands)]
    where = _band_index((it["x0"] + it["x1"]) / 2, bands)
    if where not in ("time", "right"):
        across = sum(1 for _, left, right in bands
                     if min(it["x1"], right) - max(it["x0"], left) >= 0.5 * (right - left))
        if across >= 2:
            return []
    return [(it, where)]


# ---------------- 3. 行 ----------------

def _period_label(text):
    """从节次列的一格里读出节次：(起始, 结束)。读不出返回 None。"""
    cleaned = _TIME_TOKEN.sub(" ", text)      # 先去掉 08:00 这种时间，免得被当成节次
    m = _PERIOD_RANGE.search(cleaned)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if 1 <= a <= 20 and 1 <= b <= 20:
            return a, max(a, b)
    m = _PERIOD_ONE.search(cleaned)
    if m:
        tok = m.group(1) or m.group(2)
        n = _CN_DIGITS.get(tok) if not tok.isdigit() else int(tok)
        if 1 <= n <= 20:
            return n, n
    m = re.search(r"(?<!\d)(\d{1,2})(?!\d)", cleaned.strip())
    if m and re.fullmatch(r"[\s\d一二三四五六七八九十第节大节小]+\s*(?:[-–~—至到]\s*\d+)?", cleaned.strip()):
        n = int(m.group(1))
        if 1 <= n <= 20:
            return n, n
    return None


def _rows_from_time_column(items, lh, warnings):
    """节次列的文字聚成行，每行一个节次。返回 [{"y0", "y1", "n": 节次}, ...]，
    返回空列表表示没有节次列。"""
    if not items:
        return []
    clusters = []
    for it in items:
        if clusters:
            c = clusters[-1]
            # 和当前这一行有实质性的上下重叠才算同一行（同一行里"节次"和"时间"两个格子）。
            # 上下紧挨着的两行不能算：Excel 里行与行之间没有空隙，靠这一点区分。
            overlap = c["y1"] - it["y0"]
            if overlap > 0.2 * min(c["y1"] - c["y0"], it["y1"] - it["y0"]):
                c["items"].append(it)
                c["y1"] = max(c["y1"], it["y1"])
                continue
        clusters.append({"y0": it["y0"], "y1": it["y1"], "items": [it]})
    labeled = 0
    for c in clusters:
        c["text"] = " ".join(i["text"] for i in sorted(c["items"], key=lambda i: i["x0"]))
        c["label"] = _period_label(c["text"])
        c["has_time"] = bool(_TIME_TOKEN.search(c["text"]))
        labeled += bool(c["label"] or c["has_time"])
    if not labeled:
        return []
    _join_time_cells(clusters, lh)
    rows, skipped, n = [], 0, 0
    for c in clusters:
        if c.get("joined"):
            continue                 # 已经并进别的格子了
        if not (c["label"] or c["has_time"]):
            skipped += 1
            continue                 # "上午""中午"这类分隔行不算节次
        if c["label"]:
            a, b = c["label"]
            if b > a:                # 一格写了"1-2节"，拆成两行，边界取整格的一半
                rows.append({"y0": c["y0"], "y1": (c["y0"] + c["y1"]) / 2, "n": a})
                rows.append({"y0": (c["y0"] + c["y1"]) / 2, "y1": c["y1"], "n": b})
                n = b
                continue
            n = a
        else:
            n = n + 1               # 只有时间没有节次号的，接着上一行往下数
        rows.append({"y0": c["y0"], "y1": c["y1"], "n": n})
    if skipped:
        warnings.append("节次列里有 %d 行没有节次信息（比如“上午”），没有算作一节。" % skipped)
    return rows


def _join_time_cells(clusters, lh):
    """节次列的一格里常常有好几行字（"1-2节"下面还有"08:00""09:40"）。Excel 是一个格子一段文字，
    OCR 和 PDF 是一行一段、上下并不重叠，所以要把同一格里的行并回去：写了节次的那一行是这一格的"头"，
    离头近的行并进来；离得远的"08:00-09:40"是自己单独一格，什么都不像的是"上午"这类分隔行。"""
    heads = [c for c in clusters if c["label"]]
    if not heads:
        return
    pitch = [b["y0"] - a["y0"] for a, b in zip(heads, heads[1:]) if b["y0"] > a["y0"]]
    limit = 0.6 * lh
    if pitch:
        limit = max(limit, 0.35 * statistics.median(pitch))
    for c in clusters:
        if c["label"] or not c["has_time"]:
            continue                 # "上午""中午"这类分隔行不并进任何一格
        gap = lambda h: max(h["y0"] - c["y1"], c["y0"] - h["y1"], 0.0)
        near = min(heads, key=gap)
        if gap(near) <= limit:
            near["items"].extend(c["items"])
            near["y0"] = min(near["y0"], c["y0"])
            near["y1"] = max(near["y1"], c["y1"])
            c["items"], c["joined"] = [], True


def _rows_by_position(day_items, lh):
    """没有节次列：按各列文字的上下位置聚出行。返回 (rows, {子项 id: 行下标})。"""
    rows, row_of = [], {}
    for _, s in sorted(day_items, key=lambda p: (p[1]["y0"], p[1]["x0"])):
        h = max(s["y1"] - s["y0"], 1.0)
        if rows:
            r = rows[-1]
            overlap = min(r["y1"], s["y1"]) - max(r["y0"], s["y0"])
            if overlap > 0.3 * min(h, r["y1"] - r["y0"]):
                r["y0"], r["y1"] = min(r["y0"], s["y0"]), max(r["y1"], s["y1"])
                row_of[id(s)] = len(rows) - 1
                continue
        rows.append({"y0": s["y0"], "y1": s["y1"], "n": len(rows) + 1})
        row_of[id(s)] = len(rows) - 1
    return rows, row_of


def _cover_rows(s, rows):
    """一段文字压到了哪几行：和行的上下范围重叠超过行高的 30% 才算。"""
    hit = []
    for i, r in enumerate(rows):
        h = r["y1"] - r["y0"]
        if h <= 0:
            continue
        overlap = min(r["y1"], s["y1"]) - max(r["y0"], s["y0"])
        if overlap > 0.3 * h:
            hit.append(i)
    return hit


# ---------------- 4. 一格文字拆字段 ----------------

def parse_cell(text):
    """一个格子里的几行文字拆成 {name, teacher, location, weeks}。
    规矩：第一行算课程名；后面像地点的算地点，像人名的算教师，整行像周次的算周次；
    认不出的并进课程名，不丢信息。"""
    lines = [l.strip() for l in re.split(r"[\n;；|]+", text) if l.strip()]
    name_parts, teacher, location, weeks = [], "", "", ""
    for i, line in enumerate(lines):
        if _PERIOD_LINE.fullmatch(line):
            continue
        m = _TEACHER_PREFIX.match(line)
        if m:
            teacher = m.group(1).strip()
            continue
        m = _LOC_PREFIX.match(line)
        if m:
            location = m.group(1).strip()
            continue
        m = _WEEKS_TOKEN.search(line)
        if i > 0 and not m and _WEEKS_LINE.fullmatch(line):
            weeks = line.strip()                      # "周三晚"
            continue
        if m:
            rest = line.replace(m.group(0), "", 1).strip(" \t,，、-–()（）")
            if i > 0 and (not rest or _WEEKS_TAIL.match(line.replace(m.group(0), "", 1))):
                weeks = line.strip()                 # 整行就是周次："1-16周(单)""每周三晚"
                continue
            if i == 0 and rest and len(m.group(0)) >= 3:  # "高数 1-16周"：前半课程名，后半周次
                name_parts.append(rest)
                weeks = m.group(0).strip()
                continue
        if i > 0 and _STAFF_ID.fullmatch(line):       # "张三0012345"：人名加工号
            teacher = _person_core(line)
            continue
        if i > 0 and _is_location(line):
            location = line
            continue
        if i > 0 and _is_person(line):
            teacher = _person_core(line)
            continue
        if not name_parts:
            m = re.fullmatch(r"(.+?)[（(]([^()（）]{2,8})[)）]", line)
            if m:
                inner = m.group(2).strip()
                if _WEEKS_TOKEN.fullmatch(inner):        # "高数(单周)"
                    name_parts.append(m.group(1).strip())
                    weeks = inner
                    continue
                if _is_person(inner):                   # "高数(张三)"
                    name_parts.append(m.group(1).strip())
                    teacher = _person_core(inner)
                    continue
        name_parts.append(line)
    name = "\n".join(name_parts).strip() or "未命名"
    return {"name": name, "teacher": teacher, "location": location, "weeks": weeks}


def _person_core(line):
    """去掉括号里的注明、结尾的工号和"教授"这类称呼，只留人名："张三0012345" -> "张三"。"""
    core = re.sub(r"\d+$", "", re.sub(r"[（(].*?[)）]", "", line))
    return re.sub(r"(?:老师|教授|副教授|讲师)$", "", core).strip()


def _is_person(line):
    core = _person_core(line)
    if not core or _is_location(line) or _NOT_PERSON.search(core):
        return False
    return bool(_PERSON.fullmatch(core))


def _is_location(line):
    line = line.strip()
    if len(line) > 30 or _PERIOD_LINE.fullmatch(line):
        return False
    return bool(_LOC_KEYWORD.search(line) or _LOC_CODE.fullmatch(line))
