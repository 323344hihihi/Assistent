"""
论文筛选管线入口：抓取前先确认方向与关键词，再执行全流程。
"""
import config
from . import fetch, gate, signals, score, store, pdfdl, report, llmscore


def _confirm_params():
    """
    抓取前让用户确认或临时修改参数。
    通过 config.PAPER_XXX = ... 修改模块级变量，同进程内 fetch 等模块读到新值。
    注意：必须用 config.XXX = ... 而非 from config import XXX 后赋值，
    后者只改局部引用，不影响原模块（Python导入机制决定）。
    """
    print(f"\n当前论文筛选配置：")
    print(f"  分类：{', '.join(config.PAPER_CATEGORIES)}")
    print(f"  关键词：{', '.join(config.PAPER_KEYWORDS)}")
    print(f"  最大结果数：{config.PAPER_MAX_RESULTS}")
    print(f"  短名单阈值：{config.PAPER_SHORTLIST_THRESHOLD}")

    choice = input("\n直接抓取(Y) / 修改参数(m) / 取消(q)：").strip().lower()
    if choice == "q":
        print("已取消。")
        return False
    if choice == "m":
        cats = input(
            f"分类（逗号分隔，回车保持 {','.join(config.PAPER_CATEGORIES)}）："
        ).strip()
        kws = input(
            f"关键词（逗号分隔，回车保持 {','.join(config.PAPER_KEYWORDS)}）："
        ).strip()
        n = input(f"最大结果数（回车保持 {config.PAPER_MAX_RESULTS}）：").strip()
        t = input(f"短名单阈值（回车保持 {config.PAPER_SHORTLIST_THRESHOLD}）：").strip()

        if cats:
            config.PAPER_CATEGORIES = [c.strip() for c in cats.split(",") if c.strip()]
        if kws:
            config.PAPER_KEYWORDS = [k.strip() for k in kws.split(",") if k.strip()]
        if n and n.isdigit():
            config.PAPER_MAX_RESULTS = int(n)
        if t and t.isdigit():
            config.PAPER_SHORTLIST_THRESHOLD = int(t)

        print(f"\n本次使用：")
        print(f"  分类={config.PAPER_CATEGORIES}")
        print(f"  关键词={config.PAPER_KEYWORDS}")
        print(f"  数量={config.PAPER_MAX_RESULTS}")
        print(f"  阈值={config.PAPER_SHORTLIST_THRESHOLD}")
    return True


def run():
    """抓取并筛选完整管线"""
    if not _confirm_params():
        return

    print("\n[1/5] 抓取 arXiv ...")
    papers = fetch.fetch_and_sleep(max_results=config.PAPER_MAX_RESULTS)
    print(f"  获取 {len(papers)} 篇")

    # 去重：已入库的论文不再重复过门禁/查外部信号（保留原有状态与分数）
    fresh = [p for p in papers if not store.exists(p['arxiv_id'])]
    if len(fresh) < len(papers):
        print(f"  跳过已入库 {len(papers) - len(fresh)} 篇")
    papers = fresh

    print("[2/5] 门禁过滤 ...")
    passed, rejected = [], []
    for p in papers:
        ok, reason = gate.run_gates(p)
        if ok:
            passed.append(p)
        else:
            rp = dict(p)
            rp['gate_reason'] = reason
            rejected.append(rp)
    print(f"  通过 {len(passed)}，淘汰 {len(rejected)}")

    print("[3/5] 补充外部信号 ...")
    signals.reset()          # 熔断与缓存只在本次运行内有效
    for p in passed:
        p['sig'] = signals.enrich(p)

    print("[4/5] 打分排序 ...")
    scored = score.rank(passed)
    shortlist = [p for p in scored if p["score"] >= config.PAPER_SHORTLIST_THRESHOLD]
    print(f"  短名单 {len(shortlist)} 篇（阈值 {config.PAPER_SHORTLIST_THRESHOLD}）")

    print("[5/5] 入库 ...")
    store.save_all(scored, shortlist, rejected)
    print(f"\n✅ 完成。短名单 {len(shortlist)} 篇，淘汰 {len(rejected)} 篇")

    # 自动保存短名单 PDF 到本次运行的新文件夹（含 README 说明入选理由）
    if shortlist:
        print("下载短名单 PDF ...")
        got, folder = pdfdl.download()
        print(f"  已保存 {len(got)} 篇 PDF 到 {folder}")

        # 可选：用 LLM 对短名单做全文打分（需配置可用的云端/本地 LLM）
        if folder and getattr(config, 'PAPER_LLM_SCORING', True):
            print("LLM 全文打分 ...")
            changed = llmscore.rescore(arxiv_ids=[p['arxiv_id'] for p in shortlist])
            if changed:
                pdfdl.write_readme(folder)   # 分数变了，刷新 README
                print(f"  LLM 重打分 {len(changed)} 篇，README 已更新")
            else:
                print("  LLM 不可用或无变化，保留摘要打分结果（不影响流程）。")


def show_shortlist():
    """查看当前短名单"""
    from .store import get_shortlist
    papers = get_shortlist()
    if not papers:
        print("短名单为空。")
        return
    print(f"\n=== 短名单（{len(papers)} 篇）===")
    for p in papers:
        print(f"[{p['score']:.0f}] {p['title']}")
        print(f"     {p['arxiv_id']} | {p['published'][:10]} | {p['status']}")


def show_rejected_audit():
    """查看淘汰审计"""
    from .store import get_rejected
    papers = get_rejected()
    if not papers:
        print("无淘汰记录。")
        return
    print(f"\n=== 淘汰审计（{len(papers)} 篇）===")
    for p in papers[:20]:
        print(f"[{p.get('score', '?')}] {p['title']}")
        print(f"     原因：{p.get('gate_reason', '未知')}")
    if len(papers) > 20:
        print(f"... 还有 {len(papers) - 20} 篇，导出CSV可查看完整列表")


def download_shortlist_pdfs():
    """下载短名单PDF"""
    from .store import get_shortlist
    papers = get_shortlist()
    if not papers:
        print("短名单为空，无可下载。")
        return
    pdfdl.download(papers)


def export_csv():
    """导出计分卡CSV"""
    from .store import get_all_scored
    papers = get_all_scored()
    if not papers:
        print("无数据可导出。")
        return
    path = report.export(papers)
    print(f"✅ 已导出至 {path}")


def status_count():
    """各状态论文计数"""
    from .store import count_by_status
    counts = count_by_status()
    print("\n=== 论文状态统计 ===")
    for status, n in counts.items():
        print(f"  {status}: {n}")


# ---------------- 与 main.py 菜单对齐的入口：返回数据，由 main.py 负责打印 ----------------

def shortlist():
    """返回短名单（list[dict]），供 main.py 打印。"""
    from .store import get_shortlist
    return [dict(r) for r in get_shortlist()]


def rejected():
    """返回淘汰记录（list[dict]），供 main.py 打印。"""
    from .store import get_rejected
    return [dict(r) for r in get_rejected()]


def download():
    """下载短名单 PDF 到新文件夹（含 README），返回 [(arxiv_id, 路径), ...]。"""
    from . import pdfdl
    got, folder = pdfdl.download()
    if folder:
        print(f"存放目录：{folder}")
    return got


def llm_rescore():
    """对已入库的短名单/已下载论文用 LLM 全文重打分（不重新抓取）。

    返回 [(arxiv_id, old_score, new_score), ...]；LLM 不可用时返回空列表。
    """
    return llmscore.rescore()


def export():
    """导出计分卡 CSV，返回文件路径（无数据返回空串）。"""
    from .store import get_all_scored
    if not get_all_scored():
        return ''
    return report.export()


def counts():
    """返回各状态计数的可读字符串，供 main.py 打印。"""
    from .store import count_by_status
    c = count_by_status()
    if not c:
        return '暂无论文记录。'
    return '论文状态：' + '，'.join('%s %d' % (k, v) for k, v in c.items())