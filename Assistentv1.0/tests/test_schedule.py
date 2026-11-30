"""课表 / 日记 / 待办网页版的回归测试。只用标准库，在 Assistentv1.0 目录下运行：

    python -m unittest discover -s tests -v

不会碰真实的数据库（数据目录通过 ASSISTENT_DATA_DIR 指到临时目录），也不会调用本机 OCR 或云端接口。
"""
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_TMP = tempfile.mkdtemp(prefix="assist_test_")
os.environ["ASSISTENT_DATA_DIR"] = _TMP
os.environ.pop("DASHSCOPE_API_KEY", None)
os.environ.pop("OPENAI_API_KEY", None)
sys.path.insert(0, str(ROOT))

import config  # noqa: E402

from core import classtable, db, diary, xlsx_io  # noqa: E402
from recognize import cloud, engine, excel, layout  # noqa: E402
from recognize.common import RecognizeError, tidy_text  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _xlsx_bytes(rows, merges=()):
    sheet = xlsx_io.Sheet()
    for ref, text in rows:
        sheet.set(*xlsx_io._split_ref(ref), text)
    for a, b in merges:
        r1, c1 = xlsx_io._split_ref(a)
        r2, c2 = xlsx_io._split_ref(b)
        sheet.merge(r1, c1, r2, c2)
    buf = io.BytesIO()
    xlsx_io.write_xlsx(buf, [("课表", sheet)])
    return buf.getvalue()


SAMPLE = [  # (单元格, 文字)，仿教务系统导出：表头 + 三行，节次列有合并和"上午"分隔行
    ("A1", "节次"), ("B1", "周一"), ("C1", "周二"), ("D1", "周三"), ("E1", "周四"), ("F1", "周五"),
    ("A2", "1-2"), ("B2", "高等数学\n张三0012345\n南教D-301\n1-16周(单)"),
    ("D2", "大学英语\nTeacher: 李四\n文理楼305\n1-16周"), ("F2", "程序设计基础\n王五 教授\n教1-101\n1-16周"),
    ("A3", "3-4"), ("B3", "体育\n每周三晚"), ("C3", "大学物理\n赵六\n实验楼201\n1-16周"),
    ("A4", "上午"), ("A5", "5-6"), ("C5", "离散数学\n孙八\n教2-205\n1-8周"), ("F5", "军事理论\n待定\n2-8周"),
]


class TidyText(unittest.TestCase):
    def test_dash_and_spaces(self):
        self.assertEqual(tidy_text("1 一 16 周 （ 单 ）"), "1-16周（单）")
        self.assertEqual(tidy_text("南 教 D 一 301"), "南教D-301")
        self.assertEqual(tidy_text("张 三 0012345"), "张三0012345")
        self.assertEqual(tidy_text("1-1 6周"), "1-16周")

    def test_english_keeps_spaces(self):
        self.assertEqual(tidy_text("College  English"), "College English")
        self.assertEqual(tidy_text("Python 3.11"), "Python 3.11")


class ParseCell(unittest.TestCase):
    def check(self, text, **want):
        got = layout.parse_cell(text)
        for key, value in want.items():
            self.assertEqual(got[key], value, "%s 解析 %r 的 %s" % (text, key, key))

    def test_common_forms(self):
        self.check("高数 1-16周(单)", name="高数", weeks="1-16周(单)")
        self.check("高数(单周)", name="高数", weeks="单周", teacher="")
        self.check("大学物理\n张三0012345\n教1-301", name="大学物理", teacher="张三", location="教1-301")
        self.check("思政课\n每周三晚", name="思政课", weeks="每周三晚", teacher="")
        self.check("大学英语\nTeacher: 李四\nRoom: 教1-301\n1-16周",
                   name="大学英语", teacher="李四", location="教1-301", weeks="1-16周")
        self.check("高数(张三)", name="高数", teacher="张三")
        self.check("离散数学\n王五 教授\n教1-101", name="离散数学", teacher="王五", location="教1-101")

    def test_unknown_text_stays_in_name(self):
        self.assertEqual(layout.parse_cell("选修课")["name"], "选修课")


class LayoutInfer(unittest.TestCase):
    def _items(self):
        data = json.loads((FIXTURES / "ocr_sample_3x.json").read_text(encoding="utf-8"))
        return data["lines"]

    def test_ocr_sample(self):
        res = layout.infer(self._items(), "ocr")
        self.assertEqual(res["method"], "time_column")
        self.assertEqual(res["periods"], 6)
        got = sorted((r["weekday"], r["start"], r["end"], r["course"]) for r in res["records"])
        self.assertEqual(got, [
            (1, 1, 2, "高等数学（上）"), (1, 3, 4, "体育"), (2, 3, 4, "大字物理"), (2, 5, 6, "离散数学"),
            (3, 1, 2, "大学英语"), (4, 3, 4, "思想道德与法氵台"),
            (5, 1, 2, "程孛设计基础"), (5, 5, 6, "军事理论")])
        self.assertTrue(any("周四、周五" in w for w in res["warnings"]), res["warnings"])
        first = res["records"][0]
        self.assertEqual((first["teacher"], first["location"], first["weeks"]), ("张三", "南教D-301", "1-16周（单）"))

    def test_no_header(self):
        res = layout.infer([{"text": "张三", "x0": 0, "y0": 0, "x1": 50, "y1": 20}] * 5, "ocr")
        self.assertEqual(res["records"], [])
        self.assertTrue(res["warnings"])

    def test_header_fill_needs_even_spacing_and_content(self):
        items = self._items()
        # 把周一到周三列下面的内容全删掉：没有内容就不该补列
        kept = [it for it in items if not (400 < (it["x0"] + it["x1"]) / 2 < 2100)]
        res = layout.infer(kept, "ocr")
        self.assertTrue(all(r["weekday"] in (4, 5) for r in res["records"]))


class ExcelRecognize(unittest.TestCase):
    def setUp(self):
        db.init_db()

    def test_xlsx_roundtrip(self):
        res = engine.recognize("xlsx", _xlsx_bytes(SAMPLE))
        self.assertEqual(res["engine"], "xlsx")
        got = sorted((r["weekday"], r["start"], r["end"], r["course"]) for r in res["records"])
        self.assertEqual(got, [
            (1, 1, 2, "高等数学"), (1, 3, 4, "体育"), (2, 3, 4, "大学物理"), (2, 5, 6, "离散数学"),
            (3, 1, 2, "大学英语"), (5, 1, 2, "程序设计基础"), (5, 5, 6, "军事理论")])
        self.assertTrue(any("上午" in w for w in res["warnings"]), res["warnings"])

    def test_csv(self):
        text = "节次,周一,周二,周三\n1-2,高数,,英语\n3-4,,体育,\n"
        res = engine.recognize("csv", text.encode("utf-8-sig"))
        self.assertEqual(sorted((r["weekday"], r["start"], r["course"]) for r in res["records"]),
                         [(1, 1, "高数"), (2, 3, "体育"), (3, 1, "英语")])

    def test_gbk_csv(self):
        text = "节次,周一,周二\n1-2,高等数学,英语\n"
        res = engine.recognize("csv", text.encode("gb18030"))
        self.assertEqual([r["course"] for r in res["records"]], ["高等数学", "英语"])

    def test_single_day_table(self):
        text = "时间,周三\n08:00-08:45,高数\n09:00-09:45,体育\n"
        res = engine.recognize("csv", text.encode("utf-8"))
        self.assertEqual([(r["weekday"], r["start"], r["course"]) for r in res["records"]],
                         [(3, 1, "高数"), (3, 2, "体育")])

    def test_error_message_carries_reason(self):
        text = "姓名,备注\n张三,周五开会\n"
        with self.assertRaises(RecognizeError) as ctx:
            engine.recognize("csv", text.encode("utf-8"))
        self.assertIn("表头", str(ctx.exception))

    def test_unknown_kind(self):
        with self.assertRaises(RecognizeError):
            engine.recognize("docx", b"x")


class CloudParse(unittest.TestCase):
    def test_parse_answer(self):
        text = '```json\n{"records": [{"weekday": 2, "start": 3, "end": 4, "name": "体育", "weeks": "1-16周"},' \
               ' {"weekday": "x"}, "垃圾"]}\n```'
        res = cloud.parse_answer(text)
        self.assertEqual([(r["weekday"], r["start"], r["end"], r["course"], r["source"]) for r in res["records"]],
                         [(2, 3, 4, "体育", "cloud")])
        self.assertTrue(any("2 条" in w for w in res["warnings"]))

    def test_not_json(self):
        with self.assertRaises(RecognizeError):
            cloud.parse_answer("我看不清")

    def test_request_body(self):
        # 只测请求体的拼法，不发请求、不碰密钥
        body = cloud.build_request(b"\x89PNG\r\n\x1a\n" + b"0" * 20, "image/png")
        self.assertEqual(body["model"], config.LLM_VISION_MODEL)
        image, text = body["messages"][0]["content"]
        self.assertTrue(image["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertIn("records", text["text"])
        with self.assertRaises(RecognizeError):
            cloud.build_request(b"0" * 32, "image/tiff")
        with self.assertRaises(RecognizeError):
            cloud.build_request(b"0" * (cloud.MAX_IMAGE_BYTES + 1), "image/png")

    def test_no_key(self):
        self.assertFalse(cloud.available())
        with self.assertRaises(RecognizeError) as ctx:
            cloud.recognize(b"\x89PNG\r\n\x1a\n" + b"0" * 20, "image/png")
        self.assertIn("密钥", str(ctx.exception))

    def test_auto_needs_an_engine(self):
        with self.assertRaises(RecognizeError):
            engine.recognize_image(b"\xff\xd8\xff" + b"0" * 20, "cloud")
        with self.assertRaises(RecognizeError):
            engine.recognize_image(b"GIF8" + b"0" * 20, "nope")


class ImageSniff(unittest.TestCase):
    def test_headers(self):
        from recognize.common import sniff_image
        png = (FIXTURES / "sample_schedule.png").read_bytes()
        self.assertEqual(sniff_image(png), ("image/png", "png"))
        self.assertEqual(sniff_image(b"\xff\xd8\xff\xe0" + b"0" * 8), ("image/jpeg", "jpg"))
        self.assertEqual(sniff_image(b"RIFFxxxxWEBP" + b"0" * 8), ("image/webp", "webp"))
        self.assertEqual(sniff_image(b"RIFFxxxxWAVE" + b"0" * 8), None)
        self.assertEqual(sniff_image(b"not an image"), None)

    def test_no_key_no_cloud(self):
        st = engine.status()
        self.assertEqual(st["cloud"], False)
        self.assertEqual(set(st), {"cloud", "cloud_model", "local", "pdf"})


class ScheduleStore(unittest.TestCase):
    def setUp(self):
        db.init_db()
        with db.connect() as conn:
            conn.execute("DELETE FROM class_tables")

    def test_replace_get_export(self):
        res = engine.recognize("xlsx", _xlsx_bytes(SAMPLE))
        classtable.replace("测试课表", res["records"])
        got = classtable.get("测试课表")
        self.assertEqual(len(got["entries"]), 7)
        self.assertEqual(got["max_period"], 6)
        math = next(e for e in got["entries"] if e["course"] == "高等数学")
        self.assertEqual((math["weekday"], math["start"], math["end"], math["teacher"], math["weeks"]),
                         (1, 1, 2, "张三", "1-16周(单)"))
        path = classtable.export_xlsx("测试课表", str(Path(_TMP) / "out.xlsx"))
        sheets = xlsx_io.read_workbook(path)
        self.assertEqual(sheets[0]["name"], "测试课表")
        text = " ".join(c["text"] for c in sheets[0]["cells"])
        for word in ("高等数学", "周一", "张三"):
            self.assertIn(word, text)
        self.assertTrue(any(c["r2"] > c["r"] for c in sheets[0]["cells"]), "连着的节次要合并单元格")

    def test_edit_operations(self):
        classtable.replace("编辑", [])
        self.assertEqual([s["name"] for s in classtable.list_schedules()], ["编辑"])
        entry_id = classtable.add_entry("编辑", {"weekday": 1, "start": 1, "end": 2, "course": "高数"})
        self.assertTrue(classtable.update_entry(entry_id, {"course": "高数(上)", "weekday": 2}))
        self.assertFalse(classtable.update_entry(999999, {"course": "x"}))
        classtable.rename("编辑", "改名后")
        self.assertEqual([e["course"] for e in classtable.get("改名后")["entries"]], ["高数(上)"])
        self.assertTrue(classtable.delete_entry(entry_id))
        self.assertEqual(classtable.get("改名后")["entries"], [])
        self.assertFalse(classtable.get("不存在")["exists"])
        self.assertTrue(classtable.drop("改名后"))

    def test_same_slot_two_entries(self):
        classtable.replace("单双周", [
            {"weekday": 1, "start": 1, "end": 2, "course": "高数", "weeks": "单周"},
            {"weekday": 1, "start": 1, "end": 2, "course": "线代", "weeks": "双周"}])
        self.assertEqual(len(classtable.get("单双周")["entries"]), 2)


class DiaryStore(unittest.TestCase):
    def setUp(self):
        db.init_db()

    def test_add_update_delete(self):
        day = "2099-01-02"
        index = diary.add_entry(day, "测试", "今天写了回归测试。")
        self.assertIsInstance(index, int)
        self.assertIn(day, [d["date"] for d in diary.list_days()])
        self.assertTrue(any("回归测试" in hit["snippet"] for hit in diary.search("回归测试")))
        self.assertTrue(diary.update_entry(day, index, "改过的标题", "内容也改了"))
        entries = diary.list_entries(day)
        self.assertEqual(entries[index]["title"], "改过的标题")
        self.assertTrue(diary.delete_entry(day, index))
        self.assertFalse(diary.delete_entry(day, index))

    def test_separator_in_content(self):
        day = "2099-01-03"
        diary.add_entry(day, "分隔线", "第一行\n---\n第二行")
        content = diary.list_entries(day)[0]["content"]
        self.assertIn("第一行", content)
        self.assertIn("第二行", content)
        self.assertEqual(len(diary.list_entries(day)), 1)


if __name__ == "__main__":
    unittest.main()
