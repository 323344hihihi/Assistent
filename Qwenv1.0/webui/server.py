"""网页界面的后端：只用标准库 http.server，在本机起一个服务，提供 JSON 接口和页面。

启动方式：python gui.py，或命令行菜单里选 g。

安全上的几条：
  - 只监听 127.0.0.1，局域网里别的机器访问不到。
  - 改数据的请求必须是同源（看 Origin / Host），且 Content-Type 是 JSON，
    这样别的网页没法偷偷让你的浏览器往这里发请求。
  - 没有任何密钥经过这里：云端识别要用的密钥由启动程序的环境变量提供。
"""
import base64
import json
import re
import threading
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import config

from core import classtable as ct
from core import diary, todo
from core.db import connect, init_db
from recognize import RecognizeError, recognize, status

STATIC_DIR = Path(__file__).resolve().parent / "static"
_MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
         ".png": "image/png", ".ico": "image/x-icon"}
_DATE = r"(\d{4}-\d{2}-\d{2})"


class ApiError(Exception):
    """接口层的错误。status 是 HTTP 状态码，message 会原样给到页面显示。"""

    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


# ---------------- 接口函数：self 是 Handler，其余是 URL 里匹配出来的参数 ----------------

def api_state(h, query):
    return {"schedules": ct.list_schedules(), "engines": status(),
            "today": date.today().isoformat(),
            "default_periods": config.SCHEDULE_MAX_PERIODS}


def api_schedules(h, query):
    return ct.list_schedules()


def api_create_schedule(h, query):
    name = (h.body.get("name") or "").strip()
    if not name:
        raise ApiError(400, "课表名不能为空。")
    if not ct.create(name):
        raise ApiError(409, "已经有一张叫「%s」的课表。" % name)
    return {"ok": True, "name": name}


def api_rename(h, query):
    if not ct.rename(h.body.get("name"), h.body.get("new_name")):
        raise ApiError(409, "改名失败：原课表不存在，或者新名字已经被占用。")
    return {"ok": True}


def api_delete_schedule(h, query):
    if not ct.drop(h.body.get("name")):
        raise ApiError(404, "课表不存在。")
    return {"ok": True}


def api_get_schedule(h, query, name):
    data = ct.get(name)
    if not data["exists"]:
        raise ApiError(404, "课表「%s」不存在。" % name)
    return data


def api_replace_schedule(h, query, name):
    return {"ok": True, "count": ct.replace(name, h.body.get("entries") or []),
            "data": ct.get(name)}


def api_add_entry(h, query, name):
    try:
        return {"ok": True, "id": ct.add_entry(name, h.body.get("entry") or {})}
    except KeyError as e:
        raise ApiError(404, str(e.args[0]) if e.args else "课表不存在。")


def api_update_entry(h, query, entry_id):
    if not ct.update_entry(int(entry_id), h.body.get("entry") or {}):
        raise ApiError(404, "这条课已经不存在了，刷新一下页面。")
    return {"ok": True}


def api_delete_entry(h, query, entry_id):
    return {"ok": bool(ct.delete_entry(int(entry_id)))}


def api_xlsx(h, query, name):
    """生成 Excel 并直接下载。文件同时留在 config.EXPORT_DIR 下。"""
    path = ct.export_xlsx(name)
    h.export_file = (Path(path), Path(path).name)
    return None


def api_diary_days(h, query):
    return diary.list_days()


def api_diary_search(h, query):
    q = (query.get("q") or [""])[0]
    hits = diary.search(q)
    return hits[:100]


def api_diary_get(h, query, day):
    return {"date": day, "entries": diary.list_entries(day)}


def api_diary_add(h, query, day):
    index = diary.add_entry(day, h.body.get("title") or "", h.body.get("content") or "")
    return {"ok": True, "index": index}


def api_diary_update(h, query, day, index):
    if not diary.update_entry(day, int(index), h.body.get("title") or "", h.body.get("content") or ""):
        raise ApiError(404, "这条日记不存在了，刷新一下页面。")
    return {"ok": True}


def api_diary_delete(h, query, day, index):
    return {"ok": bool(diary.delete_entry(day, int(index)))}


def api_todos(h, query):
    days = (query.get("urgent") or [""])[0]
    if days.isdigit():
        rows, _ = todo.urgent(int(days))
    else:
        rows = todo.list_all()
    today = date.today()
    return [_todo_json(r, today) for r in rows]


def _todo_json(row, today):
    left = todo._days_left(row["date"], today)
    return {"id": row["id"], "title": row["title"], "date": row["date"],
            "content": row["content"], "done": bool(row["done"]), "left": left}


def api_todo_add(h, query):
    body = h.body
    try:
        new_id = todo.add(body.get("title") or "", body.get("date") or "", body.get("content") or "")
    except ValueError as e:
        raise ApiError(400, "日期格式不对（要 YYYY-MM-DD 或者 MM-DD）：%s" % e)
    return {"ok": True, "id": new_id}


def api_todo_update(h, query, todo_id):
    done = 1 if h.body.get("done") else 0
    with connect() as conn:
        cur = conn.execute("UPDATE todos SET done = ? WHERE id = ?", (done, int(todo_id)))
        if not cur.rowcount:
            raise ApiError(404, "这条待办已经不存在了，刷新一下页面。")
    return {"ok": True}


def api_todo_delete(h, query, todo_id):
    return {"ok": bool(todo.delete(int(todo_id)))}


def api_recognize(h, query):
    """body: {kind, data_b64, filename, engine}。kind 取 image / xlsx / csv / pdf。"""
    body = h.body
    try:
        data = base64.b64decode(body.get("data_b64") or "", validate=False)
    except Exception:
        raise ApiError(400, "文件内容不是有效的 base64。")
    if not data:
        raise ApiError(400, "没有收到文件内容。")
    kind = (body.get("kind") or _kind_from_name(body.get("filename") or "") or "").lower()
    if kind == "xls":
        raise ApiError(400, "老的 .xls 格式读不了，请在 Excel 里另存为 .xlsx 再传。")
    try:
        result = recognize(kind, data, body.get("engine") or "auto")
    except RecognizeError as e:
        raise ApiError(400, str(e))
    result["filename"] = body.get("filename") or ""
    return result


def _kind_from_name(name):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return {"png": "image", "jpg": "image", "jpeg": "image", "bmp": "image", "gif": "image",
            "webp": "image", "xlsx": "xlsx", "xls": "xlsx", "csv": "csv", "pdf": "pdf"}.get(ext, "")


ROUTES = [
    ("GET", r"^/api/state$", api_state),
    ("GET", r"^/api/schedules$", api_schedules),
    ("POST", r"^/api/schedules$", api_create_schedule),
    ("POST", r"^/api/schedules/rename$", api_rename),
    ("POST", r"^/api/schedules/delete$", api_delete_schedule),
    ("GET", r"^/api/schedules/([^/]+)$", api_get_schedule),
    ("PUT", r"^/api/schedules/([^/]+)$", api_replace_schedule),
    ("POST", r"^/api/schedules/([^/]+)/entries$", api_add_entry),
    ("GET", r"^/api/schedules/([^/]+)/xlsx$", api_xlsx),
    ("PUT", r"^/api/entries/(\d+)$", api_update_entry),
    ("DELETE", r"^/api/entries/(\d+)$", api_delete_entry),
    ("GET", r"^/api/diary/days$", api_diary_days),
    ("GET", r"^/api/diary/search$", api_diary_search),
    ("GET", r"^/api/diary/" + _DATE + r"$", api_diary_get),
    ("POST", r"^/api/diary/" + _DATE + r"$", api_diary_add),
    ("PUT", r"^/api/diary/" + _DATE + r"/(\d+)$", api_diary_update),
    ("DELETE", r"^/api/diary/" + _DATE + r"/(\d+)$", api_diary_delete),
    ("GET", r"^/api/todos$", api_todos),
    ("POST", r"^/api/todos$", api_todo_add),
    ("PUT", r"^/api/todos/(\d+)$", api_todo_update),
    ("DELETE", r"^/api/todos/(\d+)$", api_todo_delete),
    ("POST", r"^/api/recognize$", api_recognize),
]


class Handler(BaseHTTPRequestHandler):
    server_version = "AssistentWebUI/1.0"
    body = None
    export_file = None

    def log_message(self, fmt, *args):
        pass                                # 页面里的静态文件请求很多，不刷屏

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")

    def _handle(self, method):
        self.body, self.export_file = None, None
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            self._check_request(method)
            if path.startswith("/api/"):
                self._api(method, path, parse_qs(parsed.query))
            elif method == "GET":
                self._static(path)
            else:
                raise ApiError(405, "这里只接受 GET。")
        except ApiError as e:
            self._json({"error": e.message}, e.status)
        except RecognizeError as e:
            self._json({"error": str(e)}, 400)
        except (ValueError, KeyError) as e:
            self._json({"error": str(e.args[0]) if e.args else str(e)}, 400)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass                                # 浏览器中途关了页面，不算错
        except Exception as e:
            self.log_error("%s: %s", type(e).__name__, e)
            self._json({"error": "服务器出错了：%s: %s" % (type(e).__name__, e)}, 500)

    def _check_request(self, method):
        """只接受本机、同源的请求。"""
        host = self.headers.get("Host", "")
        if not re.match(r"^(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$", host):
            raise ApiError(403, "只接受从本机访问。")
        if method in ("GET", "HEAD"):
            return
        origin = self.headers.get("Origin")
        if origin and origin not in ("http://" + host, "https://" + host):
            raise ApiError(403, "拒绝别的网页发来的请求。")
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if method != "DELETE" and ctype != "application/json":
            raise ApiError(415, "接口只接受 JSON。")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > config.WEBUI_UPLOAD_LIMIT:
            raise ApiError(413, "内容太大（上限 %d MB）。" % (config.WEBUI_UPLOAD_LIMIT // 1048576))
        raw = self.rfile.read(length) if length else b""
        try:
            self.body = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            raise ApiError(400, "请求内容不是合法的 JSON。")
        if not isinstance(self.body, dict):
            raise ApiError(400, "请求内容应该是一个 JSON 对象。")

    def _api(self, method, path, query):
        for verb, pattern, fn in ROUTES:
            if verb != method:
                continue
            m = re.match(pattern, path)
            if m:
                result = fn(self, query, *m.groups())
                if self.export_file:
                    self._file(*self.export_file)
                else:
                    self._json(result if result is not None else {"ok": True})
                return
        raise ApiError(404, "没有这个接口：%s" % path)

    def _json(self, payload, status=200):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _file(self, path, download_name=None):
        data = path.read_bytes()              # 先把内容和响应头都准备好，再开始发，免得发一半出错
        headers = [("Content-Length", str(len(data))), ("Cache-Control", "no-store")]
        if download_name:
            # 文件名可能带中文：filename 用占位的英文名兜底，filename* 才是真实文件名
            headers += [
                ("Content-Type",
                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                ("Content-Disposition",
                 "attachment; filename=\"schedule.xlsx\"; filename*=UTF-8''%s"
                 % quote(str(download_name), safe="")),
            ]
        else:
            headers.append(("Content-Type", _MIME.get(path.suffix.lower(), "application/octet-stream")))
        self.send_response(200)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _static(self, path):
        if path in ("/", "/index.html"):
            target = STATIC_DIR / "index.html"
        else:
            target = (STATIC_DIR / path.lstrip("/")).resolve()
            if STATIC_DIR.resolve() not in target.parents:
                raise ApiError(404, "没有这个文件。")
        if not target.is_file():
            raise ApiError(404, "没有这个文件。")
        self._file(target)


def make_server():
    """建好服务。配置的端口被占了就自动换一个空闲端口。"""
    try:
        server = ThreadingHTTPServer((config.WEBUI_HOST, config.WEBUI_PORT), Handler)
    except OSError:
        server = ThreadingHTTPServer((config.WEBUI_HOST, 0), Handler)
    server.daemon_threads = True
    return server


def launch(open_browser=True, block=True):
    """启动网页界面。block=True 时一直运行到按 Ctrl+C（命令行启动用）；
    block=False 时放在后台线程里跑，返回 (server, url)。"""
    init_db()
    server = make_server()
    url = "http://%s:%d/" % server.server_address[:2]
    if open_browser:
        threading.Timer(0.6, webbrowser.open, args=(url,)).start()
    if not block:
        threading.Thread(target=server.serve_forever, daemon=True, name="webui").start()
        return server, url
    print("网页界面已启动：%s" % url)
    print("浏览器没有自动打开的话，把上面这个地址复制进去。按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n网页界面已关闭。")
    finally:
        server.server_close()
    return None, url
