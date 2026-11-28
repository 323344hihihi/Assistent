# 贡献指南

先说清楚现状：项目只有一组回归测试（`Qwenv1.0/tests/`，覆盖课表、日记、课表识别），没有 CI，维护者只有一个人。所以这份指南里"怎么验证"这一块大部分要靠提交者自己手工做，做之前请读完。

## 先读什么

- 开发文档：`DEVELOPMENT.md`，目录结构、函数职责、论文筛选链路都在里面。
- 主版本代码在 `Qwenv1.0/`，根目录的 `assistent.py` 和 `v1.0/` 是旧版，不要往那里提改动。

## 提 Issue

三种情况用三种写法。

### 报 Bug

必须带上：

- 选的菜单号，以及输入了什么
- 完整报错，从 `Traceback` 最后一行往上至少 20 行
- Python 版本（`python --version`）
- 是否装了 `sentence-transformers`。这个决定门禁 1 走语义模式还是关键词降级模式，结果不一样
- 和某篇论文有关时，给它的 `arxiv_id`

查某一篇在库里的记录：

```
python -c "import sqlite3,sys; c=sqlite3.connect('file:Qwenv1.0/data/assistant.db?mode=ro',uri=True); c.row_factory=sqlite3.Row; print(dict(c.execute('select * from papers where arxiv_id=?',(sys.argv[1],)).fetchone()))" 2501.15228
```

### 结果不对

比如"这篇明显该入选却被淘汰了"。必须带上：

- `arxiv_id`
- 它在库里的 `status` 和 `gate_reason`（用上面的命令查）
- 你觉得应该是什么结果，一句话说理由

这类 issue 对调门禁和评分最有用，欢迎多提。

### 功能建议

说清三件事：解决什么问题、大概涉及哪个模块的哪个函数、做完之后用户能多做什么。不用写实现方案。

### 认领

想做的 issue 在下面留言认领。两周没有动静的话，维护者会把它放回待认领，别人可以接手。

## 提 PR

1. 从主分支拉新分支，名字用 `fix/...` 或 `feat/...`。
2. 一个 PR 只做一件事。顺手看到的别的问题另开 issue 或另开 PR。
3. 标题用中文或英文都行，写"改了哪个文件的什么"，例如 `fix: 菜单 16 每次重新加载嵌入模型`。
4. 描述里写四项：改了什么、为什么、怎么验证的、动到了哪些函数。
5. 不要提交 `Qwenv1.0/data/`、`__pycache__/`、`*.db`、`*.pdf`、`*.docx`。

### 提交前自查

没有 CI 帮你跑，所以这几条请自己过一遍，并在 PR 描述里写明结果：

- [ ] `cd Qwenv1.0 && python main.py` 能启动并退出
- [ ] 改了 `paper/` 的：用具体的输入或 `arxiv_id` 手工验证过，并把输入和输出贴在 PR 里
- [ ] 没有写死的绝对路径，路径都放在 `config.py`
- [ ] 没有密钥，没有个人邮箱、Token
- [ ] 新增的第三方包写进了 `requirements.txt`，并在 PR 里说明是必装还是可选
- [ ] 新函数有一行说明它干什么的 docstring
- [ ] 没有改到 `data/` 下的任何文件

### 关于测试

```
cd Qwenv1.0
python -m unittest discover -s tests -v
```

`tests/` 下的用例只用标准库 `unittest`，会把数据目录指到临时目录，不碰 `data/`，也不调本机 OCR 和云端接口。改了 `core/`、`recognize/`、`webui/server.py` 的话先跑一遍。

如果你的改动是纯函数逻辑（正则、评分计算、字符串处理），欢迎顺手加一个用例。论文管线和 RAG 目前没有测试。暂时不要引入 `pytest`。

课表识别对错最要紧的是样张：`tests/fixtures/sample_schedule.png` 是一张课表截图，`ocr_sample_3x.json` 是 Windows OCR 对它的真实输出（含漏认的表头）。改了 `recognize/layout.py` 就跑一遍，看 `LayoutInfer` 那几个用例。

## 代码风格

现有代码已经有一套固定写法，照着来，不要另起一套。

### 配置

所有可调的东西放 `config.py`。模块里写 `import config` 然后用 `config.XXX` 读，不要 `from config import XXX`。原因是 `paper/triage.py` 的 `_confirm_params()` 会在运行时改 `config.PAPER_*`，`from ... import` 拿到的是旧值的副本，改了不生效。

### main.py 只管输入输出

`main.py` 的每个菜单分支都是"读输入、调一个函数、打印"。业务逻辑不写在 `main.py` 里。模块函数返回数据，不直接打印，例如 `triage.shortlist()` 返回列表，由 `main.py` 负责打印。

管线里的进度信息可以打印，但带方括号前缀，和现有写法一致：`[fetch] ...`、`[signals] ...`、`[download 失败] ...`。

### 数据库

- 只通过 `core/db.py` 的 `connect()` 上下文管理器拿连接，不要自己 `sqlite3.connect()`。
- SQL 的值一律用 `?` 占位，不拼字符串。
- 建表 SQL 放 `config.py` 的 `*_TABLE_SQL` 常量。
- 加新表时，在 `core/db.py` 的 `init_db()` 里执行它，并加进 `stats()` 的表名列表。

### 可选依赖

不是人人都装了 `chromadb`、`sentence-transformers`、`openai`。新功能用到第三方包时，照 `rag/__init__.py` 和 `llm/client.py` 的写法：`try` 导入，失败就置一个 `AVAILABLE = False`，核心功能和论文管线要能照常跑。

### 外部请求

- 网络请求统一走 `paper/net.py` 的 `open_url()`。
- 外部接口失败要软降级，不能让整批中断，参考 `signals.enrich()`。
- 请求间隔用 `config.py` 里已有的 `PAPER_MIN_INTERVAL`、`PAPER_SIGNAL_INTERVAL`，不要自己写数字。

### 论文字典的字段

`fetch → gate → signals → score → store → pdfdl` 之间传的是同一个字典，字段名在 `DEVELOPMENT.md` 第 4 节列了。改字段名要全链路一起改。

新增一个评分维度要同步四处，少一处就不一致：`paper/score.py` 的 `score_one()`、`config.PAPER_WEIGHTS`、`paper/pdfdl.py` 的 `_DIM_NAMES`、`paper/report.py` 的 `export()` 表头。

### 注释和格式

- 文件 UTF-8，注释和 docstring 用简体中文。
- 现有注释是写给零基础读者看的，会解释"为什么这么设计"，新注释保持这个风格。
- 正常的单倍行距。`main.py`、`core/`、`rag/`、`llm/` 里每两行代码之间多一个空行是历史遗留，不要照着写，也不要在无关的 PR 里顺手全文改格式。
- 函数名、变量名 `snake_case`，模块内部用的加 `_` 前缀。
- 代码里的字符串用 ASCII 直引号（`'` 和 `"`），不要用弯引号；弯引号只出现在中文正文里。

### 密钥

密钥只从环境变量读（`os.environ`）。不写进代码，不写进配置文件，不出现在 commit、issue、截图里。目前仓库没有任何提交，所以历史是干净的，请保持。

## Good first issue

下面五个都只涉及一两个文件，不需要联网，不需要装可选依赖。

### 1. 清理 `triage.py` 里没有调用方的旧入口

**问题**：`paper/triage.py` 第 102–157 行有 5 个函数没人调用：`show_shortlist`、`show_rejected_audit`、`download_shortlist_pdfs`、`export_csv`、`status_count`。`main.py` 用的是同文件后半段的 `shortlist`、`rejected`、`download`、`export`、`counts`。其中 `download_shortlist_pdfs()` 调的是 `pdfdl.download(papers)`，而 `pdfdl.download()` 不接收任何参数，一调用就 `TypeError`。

**涉及文件**：`paper/triage.py`

**期望结果**：删掉这 5 个函数。如果觉得其中某个功能值得留，先在 issue 里说，不要直接接到 `main.py` 的菜单上。

**怎么验证**：`cd Qwenv1.0 && python -c "from paper import triage"` 不报错；全局搜索这 5 个名字没有残留。

### 2. GitHub 链接兜底正则会把句末标点吃进去

**问题**：`paper/signals.py` 的 `enrich()` 里，兜底用的正则 `https?://(?:github\.com|huggingface\.co)/[\w./-]+` 会把紧跟在链接后面的 `.` 当成链接的一部分。已经出现在 `data/papers/2026-11-26_093424/README.md` 里：`https://github.com/roychowdhuryresearch/gsw-memory.`、`https://github.com/MCCodeAI/HAM-RAG.git.`。

**涉及文件**：`paper/signals.py` 的 `enrich()`

**期望结果**：匹配到的链接去掉末尾的 `.` 和 `/`。`HAM-RAG.git` 这种 `.git` 结尾的保留还是去掉，在 PR 里说明你的选择。

**怎么验证**：至少用三个样例测：句末带句号的、后面紧跟逗号的、链接后面直接是空格的。建议加一个 `tests/` 下的 `unittest` 用例。

### 3. 菜单 16 每次问答都重新加载嵌入模型

**问题**：`main.py` 第 221 行写的是 `rag2, llm = _ensure_rag(rag), _ensure_llm()`。`_ensure_rag()` 在 `rag` 为 `None` 时会新建一个 `RAGStore`，但这个新对象没有写回 `main()` 里的 `rag` 变量，所以每次进菜单 16 都重新加载 `SentenceTransformer` 和 Chroma，要等好几秒。

**涉及文件**：`main.py` 的 `main()` 和 `_ensure_rag()`

**期望结果**：一个进程里 `RAGStore` 只创建一次，菜单 15 和菜单 16 共用。

**怎么验证**：需要装 `chromadb` 和 `sentence-transformers`。直接选 16 两次，第二次不应该再出现"加载嵌入模型中..."。

### 4. `fetched_at` 列从来没有值

**问题**：`config.py` 的 `PAPER_TABLE_SQL` 建了 `fetched_at` 列，但 `paper/store.py` 的 `upsert()` 的 `INSERT` 语句里没有它，所以 1161 行全是 `NULL`。有了这个时间才能知道每篇是哪一轮抓的。

**涉及文件**：`paper/store.py` 的 `upsert()`，可能需要动 `config.py`

**期望结果**：新插入的行写入 ISO 格式时间。`ON CONFLICT` 更新已有行时不覆盖第一次抓取的时间。不要去批量改已有的 1161 行数据。

**怎么验证**：造一条论文字典调 `upsert()`，查库确认 `fetched_at` 有值；再对同一个 `arxiv_id` 调一次，确认时间没变。测试时不要写进 `data/assistant.db`，另开一个临时库。

### 5. CSV 导出的内容和名字不符

**问题**：`paper/report.py` 的 `export()` 有三个毛病。一是不传 `papers` 时查的是 `SELECT * FROM papers ORDER BY score DESC`，会把 906 条淘汰记录和它们的空分数一起导出。二是 `why` 列只写了 `code` 一个维度的理由，`impact_speed` 和 `credibility` 有分没理由。三是加分、扣分（`dims` 里的 `bonus`、`penalty`）完全没导。

**涉及文件**：`paper/report.py` 的 `export()`；可以复用 `paper/store.py` 的 `get_all_scored()` 和 `parse_dims()`

**期望结果**：只导出已打分的论文（`scored`、`shortlisted`、`downloaded`）；每个有分的维度各有一列理由；加分和扣分各一列。保留 `utf-8-sig` 编码，否则 Excel 打开乱码。

**怎么验证**：在现有数据库上跑一次菜单 22，打开 `data/triage_scorecard.csv`，行数应该是 255（52 + 203）而不是 1161。

## 还有这些可以领

上面五个被认领完了，可以看看下面这些，规模差不多：

- `paper/gate.py` 的 `gate2_report_only` 分支永远不会触发（`run_gates()` 第 73 行），决定是删掉还是改对。
- `requirements.txt` 补上 `certifi`（`paper/fetch.py` 和 `paper/net.py` 都在用）。
- 加 `.gitignore`，至少排除 `Qwenv1.0/data/`、`__pycache__/`、`*.db`。
- `config.py` 第 65 行关于 `KeyError` 的注释和实际行为不符，改成正确的说明。
- `core/todo.py` 的 `add()` 没写 `created_at`。
- `main.py`、`core/`、`rag/`、`llm/` 的双倍行距，单独开一个只改格式的 PR。
