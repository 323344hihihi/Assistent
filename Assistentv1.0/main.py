#!/usr/bin/env python3
"""个人助理 CLI 入口。

本文件只做三件事：读输入、调用各包的公共 API、打印结果。业务逻辑不写在这里。
所有命令集中在 COMMANDS 表里：新增一个功能 = 加一个处理函数 + 加一行 Command，
菜单文字自动生成，不需要同时改两处。

论文功能作为顶层包直接调用：from paper import triage。
RAG / LLM 是可选依赖，缺了不影响课表/待办/日记与论文筛选主流程。
"""
import sys
import unicodedata
from dataclasses import dataclass
from typing import Callable

import config
from core import classtable, diary, init_db, todo
from paper import triage          # 顶层 paper 包，main 直接调用

try:
    from rag import RAGStore, AVAILABLE as RAG_OK, missing_hint as rag_hint
except Exception:
    RAGStore, RAG_OK, rag_hint = None, False, lambda: 'RAG 不可用'

try:
    from llm import LLMClient, check_ready as llm_check
except Exception:
    LLMClient = None
    llm_check = None


class _State:
    """跨菜单循环保留的状态。RAGStore 整个进程只加载一次。"""

    def __init__(self):
        self.rag = None
        self.running = True


_state = _State()


# ==================== 待办 ====================

def _todo_add():
    title = input('标题：').strip()
    d = input('日期(回车=今天)：').strip()
    content = input('内容(可空)：').strip()
    print('已添加 id=%s' % todo.add(title, d, content))


def _todo_list():
    rows = todo.list_all()
    print('暂无待办。' if not rows else
          '\n'.join(todo.format_row(r) for r in rows))


def _todo_done():
    print('已标记。' if todo.mark_done(int(input('id：').strip())) else '未找到。')


def _todo_delete():
    print('已删除。' if todo.delete(int(input('id：').strip())) else '未找到。')


def _todo_urgent():
    n = int(input('几天内(默认7)：').strip() or '7')
    rows, today = todo.urgent(n)
    print('无紧急待办。' if not rows else
          '\n'.join(todo.format_row(r, today) for r in rows))


# ==================== 日记 ====================

def _diary_write():
    title = input('标题：').strip() or '未命名'
    d = input('日期(回车=今天)：').strip()
    print('输入正文，单行 . 结束：')
    lines = []
    while True:
        line = input()
        if line.strip() == '.':
            break
        lines.append(line)
    print('已保存到', diary.append(title, d, '\n'.join(lines)))


def _diary_read():
    print(diary.read(input('日期(回车=今天)：').strip()) or '这天没有日记。')


def _diary_list():
    print('还没有日记。' if not diary.list_files()
          else '\n'.join(diary.list_files()))


def _diary_scan():
    print('索引已重建，共 %d 篇。' % diary.scan())


# ==================== 课表 ====================

def _class_create():
    print('已创建。' if classtable.create(input('课表名：').strip()) else '已存在。')


def _class_edit():
    name = input('课表名：')
    weekday = input('星期：')
    period = input('时段：')
    course = input('课程(回车清空)：')
    print(classtable.edit(name, weekday, period, course))


def _class_show():
    print(classtable.show(input('课表名：').strip()))


def _class_drop():
    print('已删除。' if classtable.drop(input('课表名：').strip()) else '不存在。')


def _class_list():
    print('暂无课表。' if not classtable.list_names()
          else '课表：' + ', '.join(classtable.list_names()))


# ==================== 网页界面 ====================

def _open_webui():
    from webui import launch
    launch()


# ==================== RAG / LLM ====================

def _ensure_rag():
    """返回可用的 RAGStore；依赖缺失时返回 None。整个进程只加载一次。"""
    if not RAG_OK:
        print(rag_hint())
        return None
    if _state.rag is None:
        print('加载嵌入模型中...')
        _state.rag = RAGStore()
    return _state.rag


def _ensure_llm():
    if LLMClient is None:
        print('pip install openai')
        return None
    ok, msg = llm_check()
    if not ok:
        print(msg)
        return None
    return LLMClient()


def _rag_rebuild():
    if not RAG_OK:
        print(rag_hint())
        return
    _state.rag = _state.rag or RAGStore()
    print('向量库已重建，%d 块。' % _state.rag.rebuild(diary.all_entries()))


def _rag_ask():
    rag, llm = _ensure_rag(), _ensure_llm()
    if rag and llm:
        q = input('问题：')
        ctx = '\n---\n'.join(rag.search(q))
        print(llm.ask_with_context(q, ctx) if ctx else '先执行15建库。')


def _llm_check():
    ok, msg = llm_check() if llm_check else (False, 'llm 未加载')
    print(('[OK] ' if ok else '[X] ') + msg)


# ==================== 论文筛选器 ====================

def _paper_run():
    triage.run()


def _paper_shortlist():
    rows = triage.shortlist()
    print('短名单为空。' if not rows else
          '\n'.join('[%s] %.1f  %s' % (r['arxiv_id'], r['score'], r['title'][:40])
                    for r in rows))


def _paper_rejected():
    rows = triage.rejected()
    print('暂无淘汰记录。' if not rows else
          '\n'.join('%-22s %s' % (r['gate_reason'], r['title'][:40])
                    for r in rows))


def _paper_download():
    got = triage.download()
    print('下载完成 %d 篇，存于 %s' % (len(got), config.PAPER_DIR))


def _paper_export():
    print('已导出', triage.export())


def _paper_counts():
    print(triage.counts())


def _paper_llm_rescore():
    changed = triage.llm_rescore()
    print('LLM 重打分完成，%d 篇更新。' % len(changed)
          if changed else '无更新（LLM 不可用或无短名单论文）。')


# ==================== 命令表 ====================

def _quit():
    print('再见。')
    _state.running = False


@dataclass(frozen=True)
class Command:
    """一条菜单命令。row 相同的命令排在同一行，section 变化时插入分节标题。"""

    key: str
    label: str
    handler: Callable[[], None]
    row: int
    section: str = ''


COMMANDS = (
    Command('1', '新增待办', _todo_add, row=1),
    Command('2', '列出待办', _todo_list, row=1),
    Command('3', '完成待办', _todo_done, row=1),
    Command('4', '删除待办', _todo_delete, row=2),
    Command('5', 'n天内紧急待办', _todo_urgent, row=2),
    Command('6', '写日记', _diary_write, row=3),
    Command('7', '读某天日记', _diary_read, row=3),
    Command('8', '列出日记', _diary_list, row=3),
    Command('9', '重建日记索引', _diary_scan, row=3),
    Command('10', '创建课表', _class_create, row=4),
    Command('11', '编辑课表', _class_edit, row=4),
    Command('12', '打印课表', _class_show, row=4),
    Command('13', '删除课表', _class_drop, row=5),
    Command('14', '列出课表', _class_list, row=5),
    Command('g', '打开网页版界面(课表/日记/待办；能导入课表截图、Excel，导出 Excel)',
            _open_webui, row=6),
    Command('15', '重建向量库', _rag_rebuild, row=7),
    Command('16', 'RAG问答(检索+LLM)', _rag_ask, row=7),
    Command('17', '检查LLM配置', _llm_check, row=7),
    Command('18', '抓取并筛选论文(run)', _paper_run, row=8,
            section='---- 论文筛选器 (paper/) ----'),
    Command('19', '短名单(shortlist)', _paper_shortlist, row=8),
    Command('20', '淘汰审计(rejected)', _paper_rejected, row=9),
    Command('21', '下载短名单PDF(download)', _paper_download, row=9),
    Command('22', '导出计分卡CSV(export)', _paper_export, row=10),
    Command('23', '各状态计数(counts)', _paper_counts, row=10),
    Command('24', 'LLM全文重打分', _paper_llm_rescore, row=10),
    Command('0', '退出', _quit, row=11),
)

_HANDLERS = {cmd.key: cmd.handler for cmd in COMMANDS}


def _display_width(text):
    """按终端显示宽度算：中日韩全角字符占 2 列。"""
    return sum(2 if unicodedata.east_asian_width(ch) in 'WF' else 1 for ch in text)


def _pad(text, width):
    return text + ' ' * max(0, width - _display_width(text))


def render_menu():
    """从 COMMANDS 生成菜单文字，保证菜单和实际可执行的命令永远一致。"""
    lines = ['================ 个人助理 ================']
    row_no = None
    section = ''
    cells = []

    def flush_row():
        if not cells:
            return
        width = max(_display_width(c) for c in cells) + 3
        lines.append(''.join(_pad(c, width) for c in cells).rstrip())
        cells.clear()

    for cmd in COMMANDS:
        if cmd.section and cmd.section != section:
            flush_row()
            section = cmd.section
            lines.append(section)
        if row_no is not None and cmd.row != row_no:
            flush_row()
        row_no = cmd.row
        cells.append('%2s %s' % (cmd.key, cmd.label))
    flush_row()
    lines.append('=' * 42)
    return '\n'.join(lines)


MENU = render_menu()


def _pause():
    """暂停：提示轻触任意键返回菜单，避免输出被菜单立刻淹没。

    非交互环境（管道/重定向）直接跳过，避免脚本卡住。
    """
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return
    except (AttributeError, ValueError):
        return

    print('\n—— 轻触任意键返回菜单 ——', end='', flush=True)
    try:
        import msvcrt              # Windows：任意键立即返回
        msvcrt.getch()
    except ImportError:            # macOS / Linux：退回按回车
        try:
            input()
        except (EOFError, KeyboardInterrupt):
            pass
    print()


def main():
    init_db()
    print('个人助理已启动。数据目录：', config.DATA_DIR)

    _state.running = True
    _state.rag = None
    while _state.running:
        print(MENU)
        key = input('请选择：').strip()
        try:
            handler = _HANDLERS.get(key)
            if handler is None:
                print('无效选项。')
            else:
                handler()
        except ValueError as e:
            print('输入有误：', e)
        except Exception as e:
            print('出错了：%s: %s' % (type(e).__name__, e))

        if _state.running:
            _pause()   # 等用户看清输出再重绘菜单


if __name__ == '__main__':
    main()
