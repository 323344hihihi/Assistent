# Assistent 开发文档

本文只覆盖主版本 `Qwenv1.0/`。根目录下的 `assistent.py`、`path.txt`、`v1.0/` 是早期版本，已被 `Qwenv1.0/` 取代，本文不讨论。

## 1. 一句话定位与当前规模

**定位**：一个个人助理，管课表、待办、日记，并把 arXiv 论文按"值不值得读"自动筛一遍、下载短名单 PDF。入口有两个：命令行菜单（`main.py`）和本机网页界面（`gui.py`，课表 / 日记 / 待办）。

**当前数据**（`Qwenv1.0/data/`，截至 2026-11-27）：

| 内容 | 数量 | 说明 |
|---|---|---|
| `papers` 表 | 1161 行 | downloaded 52、gated_out 906、scored 203、shortlisted 0 |
| PDF 文件 | 52 个 | 36 个在 `data/papers/2026-11-26_093424/`，16 个直接放在 `data/papers/` 下 |
| `todos` 表 | 1 行 | |
| `diary_index` 表 | 1 行 | 正文是 `data/diary/2026-11-26.md` |
| `class_tables` 表 | 5 行 | 3 张课表 |
| `assistant.db` | 约 2.3 MB | SQLite |
| Git 提交 | 0 | `.git` 存在但没有提交，没有 `.gitignore` 和 `LICENSE` |

`data/chroma/` 和 `data/triage_scorecard.csv` 都不存在，说明菜单 15 和菜单 22 在这台机器上还没成功跑过。

需要先知道的一件事：论文打分实际只靠两个信号——摘要里有没有 GitHub 链接、摘要里有没有 ablation/baseline 字样。其余维度要么恒 0，要么取不到数，详见第 6 节。

## 2. 目录结构

```
Qwenv1.0/
├── main.py              CLI 入口：数字菜单加一项 g（打开网页界面），只做读输入、调函数、打印
├── gui.py               网页界面入口：只有两行，调 webui.launch()
├── config.py            全部配置：路径、建表 SQL、论文参数、评分权重、LLM/RAG 参数
├── requirements.txt     可选依赖（核心功能只用标准库）
├── core/                课表 / 待办 / 日记，只用标准库
│   ├── db.py            SQLite 连接与建表
│   ├── todo.py          待办
│   ├── diary.py         日记（Markdown 为主存储，数据库只做索引）
│   ├── classtable.py    课表。前半是旧的时段接口，后半是网格模型（增删改查、导出 Excel）
│   └── xlsx_io.py       最小的 .xlsx 读写（zipfile + XML，不用 openpyxl）
├── recognize/           课表识别：截图 / 云端、Windows OCR、Excel、CSV、PDF
│   ├── engine.py        总入口 recognize()、status()，决定走哪套
│   ├── cloud.py         云端视觉模型（OpenAI 兼容接口）
│   ├── winocr.py        Windows 自带 OCR（PowerShell 调 WinRT）
│   ├── excel.py         .xlsx / .csv 的单元格变成带坐标的文字
│   ├── pdf.py           PDF（可选依赖 PyMuPDF）
│   ├── layout.py        版面推断：只知道文字和位置，推出星期几、第几节、课程/教师/地点/周次
│   └── common.py        RecognizeError、图片格式判断、文字整理、JSON 抽取
├── webui/               网页界面后端 + 静态页面，只用标准库 http.server
│   ├── server.py        JSON 接口、同源检查、静态文件、Excel 下载
│   └── static/          index.html、style.css、app.js（没有用框架）
├── tests/               回归测试：python -m unittest discover -s tests
│   └── fixtures/        样张：一张课表截图，和它的 Windows OCR 输出
├── paper/               论文筛选管线
│   ├── triage.py        管线编排，对 main.py 暴露 6 个入口
│   ├── fetch.py         抓 arXiv
│   ├── gate.py          三道门禁
│   ├── signals.py       Semantic Scholar / Hugging Face 外部信号
│   ├── score.py         六维评分卡
│   ├── store.py         papers 表读写
│   ├── pdfdl.py         下载短名单 PDF，写 README
│   ├── report.py        导出 CSV
│   └── net.py           公共 HTTPS 请求
├── rag/                 日记向量检索（可选依赖）
│   ├── __init__.py      把"依赖是否可用"变成 AVAILABLE 标记
│   └── retriever.py     RAGStore
├── llm/                 LLM 调用（可选依赖）
│   ├── __init__.py
│   ├── client.py        LLMClient、check_ready
│   └── prompts.py       提示词模板
└── data/                运行时数据，不应提交 Git
    ├── assistant.db
    ├── diary/*.md
    ├── exports/*.xlsx   网页界面导出的课表
    └── papers/<运行时间>/*.pdf + README.md
```

`Qwenv1.0/` 下还有三份 `.docx` 说明文档，其中两份文件名只差一个 `(1)`。

## 3. 四个核心模块

依赖方向是单向的：

```
main.py ──> core ──> core.db ──> config
        ──> paper ──> core.db（store、report 用 connect）──> config
        ──> rag ──> config、llm.prompts
        ──> llm ──> config
gui.py ──> webui.server ──> core（classtable、diary、todo）──> config
                        ──> recognize ──> core.classtable（normalize_entry）、config
                                        ──> paper.net（ssl_context，云端请求用）
```

paper 不依赖 rag 和 llm，所以论文管线里没有任何 LLM 调用。网页界面不依赖 rag、llm、paper 的业务代码，云端识别只复用了 `paper/net.py` 的 `ssl_context()`。

### 3.1 core

| 文件 | 函数 | 干什么 |
|---|---|---|
| `core/db.py` | `connect()` | 上下文管理器：正常结束 commit，异常 rollback，最后 close。结果行可按列名取值 |
| | `init_db()` | 建 4 张表和 3 个索引，幂等，`main()` 启动时调一次 |
| | `stats()` | 返回各表行数。没有调用方 |
| `core/todo.py` | `add` / `list_all` / `urgent` / `mark_done` / `delete` / `format_row` | 待办增删查改，`urgent(days)` 返回 N 天内到期和已逾期的 |
| `core/diary.py` | `append` / `read` / `list_files` / `all_entries` / `scan` | 日记。正文在 `data/diary/<日期>.md`，一天一个文件，一篇一块，用 `---` 分隔；`scan()` 可从文件重建索引 |
| | `add_entry` / `list_entries` / `update_entry` / `delete_entry` / `list_days` / `search` | 网页界面用的增删改查和搜索。`index` 是当天的第几篇（0 起） |
| `core/classtable.py` | `create` / `list_names` / `edit` / `drop` / `show` | 旧的时段接口，命令行菜单在用。`edit_schedule` / `show_schedule` 没有入口 |
| | `normalize_entry` / `list_schedules` / `get` / `replace` / `add_entry` / `update_entry` / `delete_entry` / `rename` / `export_xlsx` | 网格模型：一条课 = 星期几 + 起止节 + 课程/教师/地点/周次 + 来源。网页界面和识别都走这一套 |
| `core/xlsx_io.py` | `Sheet` / `write_xlsx` / `read_workbook` | 写：文字、合并、列宽行高、冻结、6 种样式。读：每个单元格的文字和合并范围。读不了公式和日期 |

表结构全部写在 `config.py` 的四个 `*_TABLE_SQL` 常量里。`class_tables` 多了 5 列（`end_period`、`teacher`、`location`、`weeks`、`source`），`init_db()` 启动时按 `config.CLASS_TABLE_MIGRATIONS` 自动补列，老数据库不用手动迁移。原来那棵唯一索引已经删掉，同一个格子可以放两条课（单双周各一门）。

`update_entry(id, entry)` 只改传进来的字段，其余保持原样。

### 3.5 recognize（课表识别）

入口只有两个：`recognize.recognize(kind, data, engine)` 和 `recognize.status()`。

| 来源 | `kind` | 走哪里 | 需要什么 |
|---|---|---|---|
| 截图、图片 | `image` | `engine.recognize_image()`：`auto` 时有密钥先云端，失败退回本地 | 云端要密钥；本地只要 Windows |
| Excel | `xlsx` | `excel.from_xlsx()` → `layout.infer()` | 无 |
| CSV | `csv` | `excel.from_csv()` → `layout.infer()` | 无 |
| PDF | `pdf` | `pdf.recognize()`：文字版直接抽词，扫描版转成图片再走 `image` | PyMuPDF |

**云端**（`cloud.recognize`）：把图转成 base64 发给 `config.LLM_BASE_URL` 的 `/chat/completions`，模型是 `config.LLM_VISION_MODEL`（默认 `qwen3-vl-plus`），让它直接输出 JSON。`build_request()` 只拼请求体，可以单独测试。

**本地**（`winocr.recognize`）：PowerShell 调 Windows 自带的 `Windows.Media.Ocr`，返回每行、每个词的坐标。实测截图上的字只有十来个像素高时直接认错字很多，所以 `recognize()` 会按图片短边自动放大（目标 1400 像素，最多 3 倍，三次插值）。

**版面推断**（`layout.infer`）是所有来源共用的，输入只有"哪段文字在什么位置"：

1. `_find_header`：同一行出现两个以上"周一…周日"就当表头；只找到一列星期时，左边得有节次/时间列才算。
2. `_fill_header`：表头漏认了几个星期时，按"各列等宽"和下面有没有内容把缺的列补出来，并给出警告让人核对。
3. `_rows_from_time_column`：最左列写了"1-2节""08:00"时，一行一格；OCR 把一格拆成几行的，先由 `_join_time_cells` 并回去。
4. `_blocks`：OCR 一行一段，上下挨着的行串成同一个格子；Excel 一个格子本来就是一段，不串。
5. `parse_cell`：一格文字拆成课程名、教师、地点、周次；认不出的留在课程名里，不丢信息。

**识别结果一律先给人看一遍再入库**：网页界面的导入窗口里每条都能改。

**已知限制**（都是实测看到的）：

- Windows OCR 在样张上漏认了表头的"周一、周二、周三"，靠 `_fill_header` 补回来；如果只认出 0 个或 1 个星期就补不了，会提示"没找到表头"。这种情况换云端，或者把截图裁到只剩表格再试。
- 表格线看不到。上下两节课挨得特别近（间距不到一个字高）时，本地 OCR 的结果可能把两节并成一节。
- 老的 `.xls` 读不了，要先另存为 `.xlsx`。
- PDF 这条路代码写好了，但 PyMuPDF 在这台机器上没装上，**没有跑过**。

### 3.2 paper

`paper/triage.py` 是唯一对外入口，`main.py` 只 `from paper import triage`：

| 菜单 | 调用 | 返回 |
|---|---|---|
| 18 | `triage.run()` | 无返回，自己打印进度 |
| 19 | `triage.shortlist()` | `list[dict]` |
| 20 | `triage.rejected()` | `list[dict]` |
| 21 | `triage.download()` | `list[(arxiv_id, 路径)]` |
| 22 | `triage.export()` | CSV 路径，无数据返回空串 |
| 23 | `triage.counts()` | 字符串 |

完整链路见第 4 节。

### 3.3 rag

| 位置 | 干什么 |
|---|---|
| `rag/__init__.py` | 导入 `retriever`，失败时吞掉异常并置 `AVAILABLE = False`，`missing_hint()` 返回安装提示 |
| `RAGStore.__init__` | 打开 `data/chroma/`，取集合 `diary_entries`，加载嵌入模型 `all-MiniLM-L6-v2` |
| `RAGStore.rebuild(docs)` | 删掉旧集合重建，`docs` 是 `[(id, 文本), ...]`，返回写入条数 |
| `RAGStore.search(question, top_k)` | 返回最相近的 `top_k` 段原文（`config.RAG_TOP_K`，默认 5） |
| `RAGStore.build_prompt` | 检索并拼 prompt，不调 LLM。没有调用方 |

数据流（菜单 15）：`main.py` → `diary.all_entries()` 按 `---` 切块 → `RAGStore.rebuild()` → `data/chroma/`。
**目前只有日记进了向量库**，待办、课表、论文都没有。

### 3.4 llm

| 位置 | 干什么 |
|---|---|
| `llm/client.py` 顶部 | 尝试导入 `openai`，失败则 `AVAILABLE = False` |
| `check_ready()` | 检查包是否安装、环境变量 `OPENAI_API_KEY` 是否设置。只查不连 |
| `LLMClient.chat(messages, temperature, max_tokens)` | 唯一真正发请求的函数，返回回答文本 |
| `LLMClient.ask(question, system)` | 单轮问答。没有调用方 |
| `LLMClient.ask_with_context(question, context)` | 把资料填进 `RAG_TEMPLATE` 再调 `chat` |
| `llm/prompts.py` | `SYSTEM_ASSISTANT`、`RAG_TEMPLATE`、`DIARY_SUMMARY_TEMPLATE`（最后一个没有调用方） |

数据流（菜单 16）：`main.py` → `_ensure_rag()` 拿到 `RAGStore`，`_ensure_llm()` 拿到 `LLMClient` → `RAGStore.search(q)` 的结果用 `---` 拼成上下文 → `ask_with_context(q, ctx)` → OpenAI 兼容接口。

接口地址和模型在 `config.py`：`LLM_BASE_URL` 默认是阿里云 DashScope 的兼容模式，`LLM_MODEL` 默认 `qwen-plus`。

### 3.6 webui（网页界面）

`webui/server.py` 用标准库 `http.server` 在 `127.0.0.1:8765` 起服务（端口被占就自动换），前端是 `static/` 下的一个单页，没有用框架。

| 接口 | 干什么 |
|---|---|
| `GET /api/state` | 启动时拉一次：课表列表、哪几套识别可用、今天日期 |
| `GET/POST /api/schedules`、`POST /api/schedules/rename`、`POST /api/schedules/delete` | 课表的列表、新建、改名、删除 |
| `GET/PUT /api/schedules/<名字>` | 读一张课表；整张替换（`entries` 数组） |
| `POST /api/schedules/<名字>/entries`、`PUT/DELETE /api/entries/<id>` | 一条课的增、改、删 |
| `GET /api/schedules/<名字>/xlsx` | 导出 Excel：直接下载，同时在 `data/exports/` 留一份 |
| `GET /api/diary/days`、`GET /api/diary/search`、`GET/POST /api/diary/<日期>`、`PUT/DELETE /api/diary/<日期>/<序号>` | 日记 |
| `GET/POST /api/todos`、`PUT/DELETE /api/todos/<id>` | 待办 |
| `POST /api/recognize` | 识别。请求体 `{kind, data_b64, filename, engine}` |

安全上只做了三件事：只监听本机；改数据的请求必须同源（检查 `Host` 和 `Origin`）；请求体必须是 JSON。密钥不经过网页，云端识别要的密钥由启动程序的环境变量提供。

前端 `app.js` 里所有文字都用 `textContent` 放进页面，日记里写了 HTML 也不会被执行。

### 3.7 tests

```
cd Qwenv1.0
python -m unittest discover -s tests -v
```

`tests/test_schedule.py` 把 `ASSISTENT_DATA_DIR` 指到临时目录，所以不碰真实数据库；也不调本机 OCR 和云端接口。覆盖的是：文字整理、一格文字拆字段、版面推断（用一份真实的 Windows OCR 输出做样张）、Excel / CSV 识别、云端回答的解析、课表和日记的增删改查、Excel 导出再读回来。

## 4. 论文筛选完整链路

入口是 `paper/triage.py` 的 `run()`，一共五步加一次自动下载。

| 步 | 函数 | 输入 | 输出 | 出错时 |
|---|---|---|---|---|
| 0 | `triage._confirm_params()` | 键盘输入 | `True` / `False`，并直接改 `config.PAPER_*`（只在内存里，不落盘） | 选 `q` 取消 |
| 1 | `fetch.fetch_and_sleep()` → `fetch_papers()` → `_request_with_retry()` → `_parse_atom_feed()` | `config.PAPER_CATEGORIES`、`PAPER_KEYWORDS`、`PAPER_MAX_RESULTS` | 论文字典列表，字段见下 | 4xx 立刻抛出；5xx 和网络错误重试 3 次（间隔 3 秒、6 秒）；XML 解析失败返回空列表 |
| 2 | `store.exists()` | 每篇的 `arxiv_id` | 过滤掉已入库的 | — |
| 3 | `gate.run_gates(p)` | 一篇论文 | `(是否通过, 原因字符串)` | 不抛异常 |
| 4 | `signals.reset()`，然后每篇 `signals.enrich(p)` | 通过门禁的论文 | 写入 `p['sig']` | 任何失败都软降级为 `None` |
| 5 | `score.rank(passed)` → `score_one(p, sig)` | 带 `sig` 的论文列表 | 按 `score` 降序的列表，每篇多出 `score` 和 `dims` | 不抛异常 |
| 6 | `store.save_all(scored, shortlist, rejected)` → `upsert()` | 三组论文 | 写入 `papers` 表 | 抛出则整批不入库 |
| 7 | `pdfdl.download()` | 库里 `shortlisted` 的行 | `([(arxiv_id, 路径)], 文件夹)` | 单篇失败记进 README，不中断 |
| — | `report.export()`（菜单 22） | `papers` 表 | `data/triage_scorecard.csv` | — |

### 步骤 1 的查询与字段

查询串是 `(all:"关键词1" OR all:"关键词2") AND (cat:cs.CL OR ...)`，有关键词时按相关度排序，否则按提交时间倒序。`start` 固定为 0，所以同一组配置每次抓到的都是同一批。

论文字典的字段，后面每一步都靠它传递：

| 字段 | 来源 |
|---|---|
| `arxiv_id` | 已去掉版本号（`v1`、`v2`） |
| `title`、`abstract` | 换行和多余空白已压成单个空格 |
| `categories`、`published`、`updated`、`authors`、`link`、`comment` | 原样来自 Atom Feed |
| `pdf_url` | `title="pdf"` 的那个链接 |
| `sig` | 步骤 4 加上 |
| `score`、`dims` | 步骤 5 加上，`dims` 是 JSON 字符串 |
| `gate_reason` | 被淘汰的论文才有 |

`comment`、`authors`、`categories`、`link` 都不入库，但 `score_one()` 会读 `comment`。

### 步骤 3 的三道门禁

文本是 `title + '. ' + abstract`，按顺序判：

| 门禁 | 规则 | 淘汰原因 |
|---|---|---|
| 1 相关性 | `_similar()`：装了 `sentence-transformers` 时算与关键词拼接文本的余弦相似度，≥ `PAPER_SIM_THRESHOLD`（0.35）通过；没装则降级为"包含任一关键词" | `gate1_offtopic` |
| 2 有贡献 | 正则 `CONTRIB` 命中 | `gate2_no_contribution` |
| 2 报告型 | 正则 `REPORT` 命中且 `CONTRIB` 不命中 | `gate2_report_only`，**永远不会触发**，见第 6 节 |
| 3 可证伪 | 正则 `EVIDENCE` 命中 | `gate3_not_falsifiable` |

### 步骤 4 的外部信号

`enrich()` 对每篇论文按顺序做：

1. `_s2_influential()`：请求 Semantic Scholar，取 `influentialCitationCount`。404 当作未收录返回 `None`；429 且没配 key 时等 2 秒重试一次；其他任何失败就把这个源在本次运行里关掉。
2. 两个源都还开着时等 `PAPER_SIGNAL_INTERVAL`（1 秒）。
3. `_hf_signal()`：请求 Hugging Face Papers，取 `githubRepo` 和 `upvotes`。
4. 没拿到仓库时，用正则在 `abstract + comment` 里找 github.com 或 huggingface.co 链接兜底。
5. `age_days()` 算发表到今天的天数。

得到的 `sig` 有四个键：`influential`、`github`、`hf_upvotes`、`age_days`。`hf_upvotes` 取了但 `score.py` 不用。

### 步骤 5 的评分规则

总分 = 各维度 `score × 权重` 之和 + 奖励 − 扣分，保留一位小数。`score` 只取 0、0.5、1.0。

| 维度 | 权重 | 规则 |
|---|---|---|
| `code` | 20 | `sig['github']` 有值 = 1.0；摘要或 comment 写了 "code available" = 0.5；其余 0 |
| `impact_speed` | 15 | S2 没取到 = 0；influential ≥ 5 且发表不到 180 天 = 1.0；influential > 0 = 0.5；其余 0 |
| `credibility` | 20 | 提到 ablation = 1.0；提到 baseline / outperform / state-of-the-art / SOTA = 0.5；其余 0 |
| `affiliation`、`novelty`、`presentation` | 0 | 恒 0，理由写 "manual / TODO" |

奖励各 +5：出现精确版本号或 `temperature=`；出现 "negative result / fails to / does not improve"；正文里有 `github.com`。
扣分 −10：用了 gpt-4 或 chatgpt 且没有任何奖励分。

可自动打分的满分是 55，加奖励 15 是 70。`score ≥ PAPER_SHORTLIST_THRESHOLD`（默认 25）进短名单。

### 步骤 6 的状态机

`new`（建表默认值，没用过）→ `scored` 或 `shortlisted` → `downloaded`；被淘汰的是 `gated_out`。`store.py` 文件头注释里的 `fetched` 状态在代码里不存在。

`shortlisted` 只在步骤 5 到步骤 7 之间存在，`pdfdl.download()` 成功一篇就改成 `downloaded`。所以正常跑完后库里没有 `shortlisted`，菜单 21 会显示"下载完成 0 篇"。

## 5. 本地运行

### 5.1 启动

命令行菜单：

```
cd Qwenv1.0
python main.py
```

网页界面（课表 / 日记 / 待办，能导入课表、导出 Excel）：

```
cd Qwenv1.0
python gui.py          # 自动打开浏览器，默认地址 http://127.0.0.1:8765/
```

或者在命令行菜单里选 `g`。两个入口改的是同一份数据。必须在命令行里跑，不能双击。3.12 和 3.13 都跑过，更低版本没验证过。

网页界面的用法：

- **课表**：左边选课表，点空格子加课，点已有的课改或删。
- **识别并导入**：在弹窗里按 Ctrl+V 粘贴课表截图，或者把图片 / `.xlsx` / `.csv` / `.pdf` 拖进去。识别完先出现一张可改的表（星期、起止节、课程、教师、地点、周次都能改），确认没问题再点「填入课表」。
- **导出 Excel**：文件同时下载到浏览器和 `data/exports/`。
- **日记 / 待办**：增删改查、按内容搜日记、只看 7 天内到期的待办。

### 5.2 依赖

| 用到的功能 | 需要安装 | 不装的后果 |
|---|---|---|
| 1–14、19、20、22、23、网页界面、Excel / CSV 识别、导出 Excel | 无，只用标准库 | — |
| 截图识别（本地） | 无。要 Windows 10/11，且系统装了中文 OCR 语言包（`config.OCR_LANG`，默认 `zh-Hans-CN`） | 没有密钥又不能本地识别时，截图识别不可用；Excel / CSV 不受影响 |
| 截图识别（云端） | 无，但要密钥，见 5.3 | 自动退回本地 |
| PDF 识别 | `PyMuPDF` | 传 PDF 会提示先安装 |
| 18、21 | 无。`certifi` 可选 | 没装 `certifi` 时用系统证书，Windows 上可能报 `CERTIFICATE_VERIFY_FAILED` |
| 18（门禁 1 的语义模式） | `sentence-transformers` | 门禁 1 降级成关键词命中，**结果会不一样** |
| 15、16 | `chromadb`、`sentence-transformers` | 提示安装 |
| 16、17 | `openai` | 提示安装 |

装可选依赖：

```
python -m pip install -r requirements.txt
```

两个已知问题：`requirements.txt` 里没列 `certifi`；嵌入模型 `all-MiniLM-L6-v2` 第一次运行需要联网下载。

### 5.3 环境变量

| 变量 | 必需 | 用途 |
|---|---|---|
| `OPENAI_API_KEY` | 菜单 16、17 必需 | 默认接的是 DashScope 兼容模式，所以这里填的是阿里云的密钥。换服务商改 `config.LLM_BASE_URL` 和 `config.LLM_MODEL` |
| `DASHSCOPE_API_KEY` | 截图识别想用云端时需要 | 识别模块按 `config.LLM_API_KEY_ENVS` 的顺序找第一个设了的：先 `DASHSCOPE_API_KEY`，再 `OPENAI_API_KEY`。模型是 `config.LLM_VISION_MODEL` |
| `ASSISTENT_DATA_DIR` | 可选 | 把数据目录指到别的地方（默认是代码目录下的 `data/`）。测试和想分几套数据时用 |
| `S2_API_KEY` | 可选 | Semantic Scholar 的 key，有则请求头带 `x-api-key` |

设置方法（PowerShell）：

```powershell
$env:OPENAI_API_KEY = "你的密钥"      # 只在当前窗口有效
setx OPENAI_API_KEY "你的密钥"       # 对新窗口有效
```

**密钥只走环境变量。** 代码里不写、不提交 Git、不贴进 issue 和截图。`LLMClient.__init__` 在没有密钥时会用占位串 `EMPTY`，但 `check_ready()` 会拦住，所以菜单 16 在没有密钥时不会真的发请求。

### 5.4 现在跑菜单 18 会发生什么

- 同一组分类和关键词抓到的是同一批，已入库的会被 `exists()` 跳过，所以结果基本是"跳过已入库 100 篇"。想抓新论文要换关键词。
- 跑完会自动下载短名单 PDF 到 `data/papers/<运行时间>/`，每篇间隔 3 秒。
- 已经是 `gated_out` 或 `scored` 的论文不会再过门禁、不会再打分，目前没有重打分的办法。

## 6. 已知优化点（按优先级）

### P0：影响结果对不对

1. **没有评测集。** 阈值、正则、权重都没有办法衡量好坏。建议从现有 1161 篇里人工标 100 篇左右"想读 / 不想读"，之后的改动都拿它对比。
2. **S2 信号整体丢失。** 203 篇 scored 里 201 篇的影响力速度是 0，理由都是 "S2 unavailable"。`signals.py` 里 404 未收录和接口失败都返回 `None`，分不清原因；而且任何一次失败就把这个源在整轮运行里关掉。
3. **"取不到"被当成 0 分。** `score.py` 的 `impact_speed` 和 `code` 都把信号缺失记 0，和"真的没有"混在一起。
4. **入库后不能重打分。** `triage.run()` 用 `store.exists()` 跳过已入库的行，门禁或评分改好后旧数据不会更新。`store.upsert()` 也从不写 `fetched_at`（1161 行全 NULL），库里不存每篇是用什么配置抓的。

### P1：门禁质量

5. **门禁 2 只认主动语态。** `gate.py` 的 `CONTRIB` 只匹配 "we propose" 这类写法，"is proposed"、"this paper presents" 都会被淘汰。按一条被动语态正则复算，906 篇淘汰里约 197 篇属于这种情况，其中 102 篇摘要带开源或代码字样，本来能拿 20 分以上。
6. **门禁 3 和 `credibility` 口径不一致。** 门禁 3 接受 `improve`、`accuracy`、`N%` 等，评分不认，所以有 95 篇通过了"可证伪"门禁却拿 0 分。
7. **门禁 1 几乎不淘汰。** 906 篇淘汰里 `gate1_offtopic` 只有 1 篇。库里也不记录当时跑的是语义模式还是关键词降级模式。
8. **`gate2_report_only` 是死代码。** `run_gates()` 第 73 行的条件里 `not CONTRIB.search(text)` 永远为假。
9. **没用上 LLM。** `llm/client.py` 已经能调通，但论文管线完全靠正则。在评测集之后可以试着用它判断摘要相关性。

### P2：功能缺口

10. `affiliation`、`novelty`、`presentation` 三维恒 0，需要解析 PDF 全文。下载的 52 篇 PDF 目前没有任何模块读取。
11. `hf_upvotes` 在 `signals.enrich()` 里取了，评分不用。
12. RAG 只索引日记（`main.py` 第 217 行），待办、课表、论文都没接。
13. `main.py` 第 221 行 `_ensure_rag(rag)` 新建的 `RAGStore` 没有写回 `rag`，每次问答都重新加载模型。
14. `signals.py` 第 119 行的兜底正则会把句末的句号带进链接（如 `…/gsw-memory.`）。
15. `triage.py` 第 102–157 行有 5 个没有调用方的旧入口，其中 `download_shortlist_pdfs()` 一调就报 `TypeError`。
16. `report.export()` 不传参时导出全部 1161 行（含 906 条淘汰记录），`why` 列只有 `code` 一个维度。
17. `config.py` 第 65 行注释说权重键名不一致会 `KeyError`，实际不会，多出来的键只会被静默忽略。

### P3：工程卫生

18. 测试只有 `tests/test_schedule.py` 一个文件（25 个用例），只覆盖课表、日记、识别这一块；论文管线和 RAG 没有测试，也没有 CI。
19. `.git` 没有提交，没有 `.gitignore` 和 `LICENSE`。`data/` 里有数据库和 52 篇 PDF，不应该提交。
20. `config.py` 第 57 行的 `PAPER_USER_AGENT` 里写着个人邮箱。
21. `main.py`、`core/`、`rag/`、`llm/` 每两行代码之间多一个空行，`config.py` 和 `paper/` 是正常的。
22. `todo.py` 的 `add()` 没写 `created_at`。
23. `README.md` 只有一棵目录树，没有安装和运行说明；`Qwenv1.0/README.txt` 是一段英文欢迎语。
