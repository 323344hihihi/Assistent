# 论文筛选管线

入口只有 `paper/triage.py`，`main.py` 只调它的六个函数。本文说明每一步的输入输出、规则和验证方法。

## 1. 对外入口

| 菜单 | 调用 | 返回 |
|---|---|---|
| 18 | `triage.run()` | 无返回值，自己打印进度 |
| 19 | `triage.shortlist()` | `list[Paper]` |
| 20 | `triage.rejected()` | `list[Paper]` |
| 21 | `triage.download()` | `[(arxiv_id, 路径), ...]` |
| 22 | `triage.export()` | CSV 路径，无数据返回空串 |
| 23 | `triage.counts()` | 可读字符串 |
| 24 | `triage.llm_rescore()` | `[(arxiv_id, 旧分, 新分), ...]`，LLM 不可用返回空列表 |

## 2. 完整流程

`triage.run()` 先让用户确认参数（`_confirm_params()`），然后按顺序执行：

| 步 | 函数 | 输入 | 输出 | 出错时 |
|---|---|---|---|---|
| 1 | `fetch.fetch_and_sleep()` → `fetch_papers()` → `_request_with_retry()` → `_parse_atom_feed()` | 分类、关键词、数量 | 论文字典列表 | 4xx 立刻抛出；5xx/网络错误重试 3 次；XML 解析失败返回空列表 |
| 2 | `store.exists()` | 每篇的 `arxiv_id` | 过滤掉已入库的 | — |
| 3 | `gate.run_gates(p)` | 一篇论文 | `(是否通过, 原因)` | 不抛异常 |
| 4 | `signals.reset()` + 每篇 `signals.enrich(p)` | 通过门禁的论文 | 写入 `p['sig']` | 任何失败降级为 `None` |
| 5 | `score.rank(passed)` → `score_one(p, sig)` | 带 `sig` 的列表 | 按 `score` 降序，多出 `score`、`dims` | 不抛异常 |
| 6 | `store.save_all()` → `upsert()` | `scored`、`shortlist`、`rejected` | 写入 `papers` 表 | 抛出则整批不入库 |
| 7 | `pdfdl.download()` | 库里 `shortlisted` 的行 | `([(id, 路径)], 文件夹)` | 单篇失败记进 README，不中断 |
| — | `report.export()`（菜单 22） | `papers` 表 | `data/triage_scorecard.csv` | — |

第 1 步的查询串是 `(all:"关键词1" OR all:"关键词2") AND (cat:cs.CL OR ...)`，有关键词按相关度排序，否则按提交时间倒序；`start` 固定为 0，所以同一组配置每次抓到的是同一批。

字段定义见 `paper/contract.py`。`comment`、`authors`、`categories`、`link` 不入库，但 `score_one()` 会读 `comment`。

## 3. 三道门禁

文本是 `title + '. ' + abstract`，按顺序判断：

| 门禁 | 规则 | 淘汰原因 |
|---|---|---|
| 1 相关性 | 装了 `sentence-transformers` 时，算与关键词拼接文本的余弦相似度，≥ `PAPER_SIM_THRESHOLD`（0.35）通过；没装则降级为“包含任一关键词” | `gate1_offtopic` |
| 2 有贡献 | 正则 `CONTRIB` 命中（主要匹配 “we propose” 这类主动语态） | `gate2_no_contribution` |
| 2 报告型 | 正则 `REPORT` 命中且 `CONTRIB` 不命中 | `gate2_report_only`（当前永远不会触发） |
| 3 可证伪 | 正则 `EVIDENCE` 命中 | `gate3_not_falsifiable` |

## 4. 外部信号

`signals.enrich()` 对每篇论文依次做：

1. `_s2_influential()`：Semantic Scholar 的 `influentialCitationCount`。404 视为未收录返回 `None`；429 且没配 key 时等 2 秒重试一次；其他失败会在本次运行里关闭这个源。
2. 两个源都还开着时，等待 `PAPER_SIGNAL_INTERVAL`（1 秒）。
3. `_hf_signal()`：Hugging Face Papers 的 `githubRepo` 和 `upvotes`。
4. 没拿到仓库时，用正则在 `abstract + comment` 里找 `github.com` / `huggingface.co` 链接兜底。
5. `age_days()` 算发表到今天的天数。

`sig` 有四个键：`influential`、`github`、`hf_upvotes`、`age_days`；`hf_upvotes` 取了但评分暂未使用。

## 5. 评分

总分 = 各维度 `score × 权重` 之和 + 奖励 − 扣分，保留一位小数。维度分只取 `0`、`0.5`、`1.0`。

| 维度 | 权重 | 规则 |
|---|---|---|
| `code` | 20 | `sig['github']` 有值 = 1.0；摘要或 comment 写了 “code available” = 0.5；其余 0 |
| `impact_speed` | 15 | S2 没取到 = 0；influential ≥ 5 且发表不到 180 天 = 1.0；influential > 0 = 0.5；其余 0 |
| `credibility` | 20 | 提到 ablation = 1.0；提到 baseline / outperform / SOTA = 0.5；其余 0 |
| `affiliation`、`novelty`、`presentation` | 0 | 恒 0，理由写 “manual / TODO” |

奖励各 +5：出现精确版本号或 `temperature=`；出现 “negative result / fails to / does not improve”；正文里有 `github.com`。扣分 −10：用了 gpt-4 或 chatgpt 且没有任何奖励分。

可自动打分的满分是 55，加奖励 15 是 70；`score ≥ PAPER_SHORTLIST_THRESHOLD`（默认 25）进短名单。

## 6. 状态机

```text
new ──> scored ──> shortlisted ──> downloaded
  └──> gated_out（被淘汰，带 gate_reason）
```

`shortlisted` 只在第 5 步到第 7 步之间存在；`pdfdl.download()` 成功一篇就改成 `downloaded`。所以正常跑完后库里没有 `shortlisted`，菜单 21 会显示“下载完成 0 篇”。

## 7. LLM 全文重打分（可选）

`paper/llmscore.py` 把短名单论文的 PDF 全文 + `paper/scoring_criteria.txt` 发给 LLM，让模型按六维打分。任何一步失败都保留原分，不中断主流程：

- LLM 不可用 / 没密钥 → 跳过；
- PDF 提取失败 → 用摘要 + 准则打分；
- 返回无法解析 → 跳过该篇。

这条链路是懒加载 `llm` 包的，关闭开关是 `config.PAPER_LLM_SCORING = False`。

## 手工验证

没有网络和密钥时，用数据库里的现成记录验证：

```powershell
cd Assistentv1.0
python -c "import sqlite3,sys; c=sqlite3.connect('file:data/assistant.db?mode=ro',uri=True); c.row_factory=sqlite3.Row; print(dict(c.execute('select * from papers where arxiv_id=?',(sys.argv[1],)).fetchone()))" 2501.15228
```

改了门禁/评分后：跑一次菜单 18（需要网络），再跑 19、20、22，人工抽查短名单和淘汰原因。纯函数（正则、评分计算、字符串处理）欢迎补 `tests/` 下的 `unittest` 用例。

## 已知问题

1. **没有评测集**：阈值、正则、权重都无法衡量好坏。建议先人工标 100 篇“想读 / 不想读”做基准。
2. **S2 信号整体丢失**：203 篇 scored 里 201 篇的 `impact_speed` 是 0，理由都是 “S2 unavailable”；404 未收录和接口失败都返回 `None`，分不清原因。
3. **“取不到”被当成 0 分**：`impact_speed` 和 `code` 都把信号缺失记 0，和“真的没有”混在一起。
4. **入库后不能重打分**：`store.exists()` 会跳过已入库的论文，门禁/评分改好后旧数据不会更新；`fetched_at` 也从未写入。
5. **门禁 2 只认主动语态**：`is proposed`、`this paper presents` 会被淘汰。
6. **门禁 3 和 `credibility` 口径不一致**：门禁接受 `improve`、`accuracy`、`N%`，评分不认。
7. **`gate2_report_only` 是死代码**：条件里的 `not CONTRIB.search(text)` 永远为假。
8. **三个维度恒 0**：`affiliation`、`novelty`、`presentation` 需要解析 PDF 全文或 LLM。
