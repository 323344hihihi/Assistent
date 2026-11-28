#!/usr/bin/env python3
"""个人助理 CLI 入口。只做读输入 -> 调 core/paper/rag/llm -> 打印，不含业务逻辑。

论文功能作为顶层包直接调用：from paper import triage。
RAG / LLM 是可选依赖，缺了不影响课表/待办/日记与论文筛选主流程。
"""
import sys
from datetime import date

import config
from core import classtable, diary, init_db, todo
from paper import triage          # 顶层 paper 包，main 直接调用

try:
    from rag import RAGStore, AVAILABLE as RAG_OK, missing_hint as rag_hint
except Exception:
    RAGStore, RAG_OK, rag_hint = None, False, lambda: 'RAG 不可用'

try:
    from llm import LLMClient
    from llm.client import check_ready as llm_check
except Exception:
    LLMClient = None
    llm_check = None


MENU = """
================ 个人助理 ================
 1 新增待办       2 列出待办     3 完成待办
 4 删除待办       5 n天内紧急待办
 6 写日记         7 读某天日记   8 列出日记   9 重建日记索引
10 创建课表      11 编辑课表    12 打印课表
13 删除课表      14 列出课表
 g 打开网页版界面(课表/日记/待办；能导入课表截图、Excel，导出 Excel)
15 重建向量库    16 RAG问答(检索+LLM)   17 检查LLM配置
---- 论文筛选器 (paper/) ----
18 抓取并筛选论文(run)      19 短名单(shortlist)
20 淘汰审计(rejected)       21 下载短名单PDF(download)
22 导出计分卡CSV(export)    23 各状态计数(counts)    24 LLM全文重打分
 0 退出
=========================================="""


def main():
    init_db()
    print('个人助理已启动。数据目录：', config.DATA_DIR)

    rag = None
    while True:
        print(MENU)
        c = input('请选择：').strip()
        try:
            # ---- 网页界面 ----
            if c == 'g':
                from webui import launch
                launch()
            # ---- 待办 ----
            elif c == '0':
                print('再见。'); return
            elif c == '1':
                t = input('标题：').strip()
                d = input('日期(回车=今天)：').strip()
                ct = input('内容(可空)：').strip()
                print('已添加 id=%s' % todo.add(t, d, ct))
            elif c == '2':
                rows = todo.list_all()
                print('暂无待办。' if not rows else
                      '\n'.join(todo.format_row(r) for r in rows))
            elif c == '3':
                print('已标记。' if todo.mark_done(int(input('id：').strip())) else '未找到。')
            elif c == '4':
                print('已删除。' if todo.delete(int(input('id：').strip())) else '未找到。')
            elif c == '5':
                n = int(input('几天内(默认7)：').strip() or '7')
                rows, today = todo.urgent(n)
                print('无紧急待办。' if not rows else
                      '\n'.join(todo.format_row(r, today) for r in rows))
            # ---- 日记 ----
            elif c == '6':
                t = input('标题：').strip() or '未命名'
                d = input('日期(回车=今天)：').strip()
                print('输入正文，单行 . 结束：')
                lines = []
                while True:
                    ln = input()
                    if ln.strip() == '.':
                        break
                    lines.append(ln)
                print('已保存到', diary.append(t, d, '\n'.join(lines)))
            elif c == '7':
                print(diary.read(input('日期(回车=今天)：').strip()) or '这天没有日记。')
            elif c == '8':
                print('还没有日记。' if not diary.list_files()
                      else '\n'.join(diary.list_files()))
            elif c == '9':
                print('索引已重建，共 %d 篇。' % diary.scan())
            # ---- 课表 ----
            elif c == '10':
                nm = input('课表名：').strip()
                print('已创建。' if classtable.create(nm) else '已存在。')
            elif c == '11':
                nm = input('课表名：'); d = input('星期：'); p = input('时段：')
                cs = input('课程(回车清空)：')
                print(classtable.edit(nm, d, p, cs))
            elif c == '12':
                print(classtable.show(input('课表名：').strip()))
            elif c == '13':
                print('已删除。' if classtable.drop(input('课表名：').strip()) else '不存在。')
            elif c == '14':
                print('暂无课表。' if not classtable.list_names()
                      else '课表：' + ', '.join(classtable.list_names()))
            # ---- RAG / LLM ----
            elif c == '15':
                if not RAG_OK:
                    print(rag_hint())
                else:
                    rag = rag or RAGStore()
                    print('向量库已重建，%d 块。' % rag.rebuild(diary.all_entries()))
            elif c == '16':
                rag2, llm = _ensure_rag(rag), _ensure_llm()
                if rag2 and llm:
                    q = input('问题：')
                    ctx = '\n---\n'.join(rag2.search(q))
                    print(llm.ask_with_context(q, ctx) if ctx else '先执行15建库。')
            elif c == '17':
                ok, msg = llm_check() if llm_check else (False, 'llm 未加载')
                print(('[OK] ' if ok else '[X] ') + msg)
            # ---- 论文筛选器（顶层包直调） ----
            elif c == '18':
                triage.run()
            elif c == '19':
                rows = triage.shortlist()
                print('短名单为空。' if not rows else
                      '\n'.join('[%s] %.1f  %s' % (r['arxiv_id'], r['score'],
                                                    r['title'][:40]) for r in rows))
            elif c == '20':
                rows = triage.rejected()
                print('暂无淘汰记录。' if not rows else
                      '\n'.join('%-22s %s' % (r['gate_reason'], r['title'][:40])
                                for r in rows))
            elif c == '21':
                got = triage.download()
                print('下载完成 %d 篇，存于 %s' % (len(got), config.PAPER_DIR))
            elif c == '22':
                print('已导出', triage.export())
            elif c == '23':
                print(triage.counts())
            elif c == '24':
                changed = triage.llm_rescore()
                print('LLM 重打分完成，%d 篇更新。' % len(changed)
                      if changed else '无更新（LLM 不可用或无短名单论文）。')
            else:
                print('无效选项。')
        except ValueError as e:
            print('输入有误：', e)
        except Exception as e:
            print('出错了：%s: %s' % (type(e).__name__, e))

        _pause()   # 等用户看清输出再重绘菜单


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


def _ensure_rag(rag):
    if not RAG_OK:
        print(rag_hint()); return None
    if rag is None:
        print('加载嵌入模型中...'); rag = RAGStore()
    return rag


def _ensure_llm():
    if LLMClient is None:
        print('pip install openai'); return None
    ok, msg = llm_check()
    if not ok:
        print(msg); return None
    return LLMClient()


if __name__ == '__main__':
    main()
