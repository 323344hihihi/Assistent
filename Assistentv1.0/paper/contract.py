"""论文管线的公共数据契约。

`fetch -> gate -> signals -> score -> store -> pdfdl` 之间传的是同一个字典。
字段名改动必须全链路一起改，所以在这里把字段固定下来：

- 新成员看这一个文件就知道每个阶段能读到什么。
- 类型检查工具（mypy / pyright）可以拿它做提示。
- 改字段时先改这里，再改各模块，避免只改一半。

注意：`TypedDict` 只在开发期起作用，运行时不校验；从数据库读出来的
`sqlite3.Row` 也能按同样的键取值，所以这些类型同样适用。
"""
from typing import TypedDict


class Signals(TypedDict, total=False):
    """外部信号，由 `paper/signals.py` 的 `enrich()` 写入。取不到时为 None。"""

    influential: int | None      # Semantic Scholar 的 influentialCitationCount
    github: str | None           # Hugging Face 或摘要里找到的代码仓库
    hf_upvotes: int | None       # Hugging Face Papers 的点赞数（评分暂未使用）
    age_days: int | None         # 发表到今天的天数


class Paper(TypedDict, total=False):
    """一篇论文在各阶段流转时的字典。除前五项外，其余字段按阶段出现。"""

    # 抓取阶段（paper/fetch.py）一定有
    arxiv_id: str
    title: str
    abstract: str
    published: str
    pdf_url: str

    # 抓取阶段的附加信息，不入库但打分/审计会读
    categories: list[str]
    updated: str
    authors: list[str]
    link: str
    comment: str

    # 后续阶段逐步加上
    sig: Signals
    score: float
    dims: str                    # 评分明细的 JSON 字符串
    gate_reason: str             # 仅被淘汰的论文有
    status: str                  # scored / shortlisted / downloaded / gated_out
    pdf_path: str | None


__all__ = ['Paper', 'Signals']
