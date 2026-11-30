# 贡献指南

先读 [架构与依赖规则](ARCHITECTURE.md)，再动手。本文只讲流程和约定。

## 1. 环境

- Python 3.12+。基础功能只用标准库。
- 本地跑测试：

```powershell
cd Assistentv1.0
python -m unittest discover -s tests -v
```

- 可选依赖需要时再装：`python -m pip install -r Assistentv1.0/requirements.txt`。
- 截图识别想用本地模式，需要 Windows 10/11 和中文 OCR 语言包；其他系统请用云端或 Excel/CSV。

## 2. 分支与 PR

1. 从 `main` 拉短分支：`feat/...` 或 `fix/...`，不要长期保留个人分支。
2. 一个 PR 只做一件事。顺手看到的问题另开 issue 或另开 PR。
3. PR 描述写四项：
   - 改了什么；
   - 为什么改；
   - 怎么验证的（命令、输入输出、截图）；
   - 动到了哪些公共 API / 数据字段。
4. 公共 API（各包 `__init__.py` 导出的名字）或 `paper/contract.py` 字段有变化时，必须在描述里单独标出来，并请调用方负责人评审。
5. 不要提交 `Assistentv1.0/data/`、`__pycache__/`、`*.db`、密钥、个人邮箱。

## 3. 本地验证

提交前至少做这三件事：

```powershell
cd Assistentv1.0
python -m unittest discover -s tests -v
python -c "import main; assert main.COMMANDS"
python main.py
```

- 改了 `core/`、`recognize/`、`webui/server.py`：跑单元测试。
- 改了 `paper/`：用具体 `arxiv_id` 或输入手工验证，把输入和输出贴进 PR。
- 改了 `main.py`：用管道输入跑一遍，确认菜单、退出、无效选项都正常：

```powershell
@('2','0') | python main.py
```

- 改了 `recognize/layout.py`：跑 `tests/fixtures/` 下的样张用例（`LayoutInfer`）。

CI 会在 Ubuntu 和 Windows 上跑同一套单元测试；没有 CI 覆盖的部分仍需手工验证。

## 4. 代码风格

### 配置

所有可调参数放 `config.py`。模块里写 `import config`，然后用 `config.XXX` 读。不要 `from config import XXX`：`paper/triage.py` 的 `_confirm_params()` 会在运行时改 `config.PAPER_*`，`from ... import` 拿到的是旧值副本。

### 入口

`main.py` 用 `COMMANDS` 命令表。新增功能：

1. 在对应包写处理函数，返回数据或直接打印；
2. 在 `main.py` 加一个 `Command`；
3. 菜单文字会自动生成，不要手写第二份菜单。

业务逻辑不写在 `main.py`；业务函数返回数据，由 `main.py` 负责打印（`triage` 的六个入口就是这么做的）。管线进度可以打印，统一带方括号前缀：`[fetch] ...`、`[signals] ...`。

### 包边界

- 只从包的 `__init__.py` 导入公共 API，例如 `from core import todo`。
- 不跨包导入内部文件；需要复用先提升为公共 API。
- 新代码只从包 `__init__` 导入；测试允许白盒导入内部模块。
- 可选依赖用 `try` 导入 + `AVAILABLE` 标记，或在函数内懒加载；缺依赖时主流程必须能跑。

### 数据库

- 只通过 `core.db.connect()`（或 `from core import connect`）拿连接，不要自己 `sqlite3.connect()`。
- SQL 的值一律用 `?` 占位。
- 建表 SQL 放 `config.py` 的 `*_TABLE_SQL`；加新表时在 `core/db.py` 的 `init_db()` 执行，并加进 `stats()`。
- 测试和本地调试用 `ASSISTENT_DATA_DIR` 指到临时目录，不要写真实 `data/assistant.db`。

### 网络

- 请求统一走 `paper/net.open_url()`。
- 外部接口失败要软降级，不能让整批中断。
- 请求间隔用 `config.PAPER_MIN_INTERVAL`、`PAPER_SIGNAL_INTERVAL`。

### 论文管线

- 字段定义在 `paper/contract.py`；改字段要全链路一起改。
- 新增评分维度要同步四处：`paper/score.py` 的 `score_one()`、`config.PAPER_WEIGHTS`、`paper/pdfdl.py` 的 `_DIM_NAMES`、`paper/report.py` 的 `export()` 表头。

### 注释与命名

- 文件 UTF-8，注释和 docstring 用简体中文，解释“为什么”而不是复述代码。
- 函数名、变量名 `snake_case`；模块内部使用的加 `_` 前缀。
- 代码里的字符串用 ASCII 直引号；弯引号只出现在中文正文。
- 不要顺手全文格式化无关文件。现有代码有双倍行距的历史遗留，单独开格式 PR 处理。

## 5. 提交前清单

- [ ] `python -m unittest discover -s tests -v` 通过
- [ ] 改了 `main.py`：`@('2','0') | python main.py` 能正常退出
- [ ] 改了 `paper/`：贴了具体输入/输出或 `arxiv_id`
- [ ] 没有写死的绝对路径，路径都在 `config.py`
- [ ] 没有密钥、个人邮箱、Token
- [ ] 新依赖写进了 `requirements.txt`，并说明必装还是可选
- [ ] 新函数有一行说明用途的 docstring
- [ ] 没有改 `data/` 下的任何文件
- [ ] 动了公共 API 或 `Paper` 字段：同步更新了 `docs/ARCHITECTURE.md` 或 `docs/PAPER_PIPELINE.md`

## 6. 可以领的任务

下面这些规模都不大，适合第一次提交。认领前先在 issue 里说一声。

1. **GitHub 链接兜底正则吃掉句末标点**：`paper/signals.py` 的 `enrich()` 会把链接后面的 `.` 当成链接的一部分（已出现在 `data/papers/.../README.md`）。期望：去掉末尾 `.` 和 `/`；`.git` 结尾保留还是去掉，在 PR 里说明选择。
2. **`fetched_at` 列从来没有值**：`config.py` 建了列，但 `paper/store.py` 的 `upsert()` 没写。期望：新行写入 ISO 时间，`ON CONFLICT` 更新时保留第一次抓取时间；不要批量改旧数据。
3. **CSV 导出内容和名字不符**：`paper/report.py` 的 `export()` 不传参会导出全部 1161 行（含 906 条淘汰记录），`why` 只写 `code` 一个维度，加分/扣分完全没导。期望：只导已打分的论文，每个有分的维度各一列理由。
4. **`gate2_report_only` 是死代码**：`paper/gate.py` 的 `run_gates()` 条件里 `not CONTRIB.search(text)` 永远为假。决定删掉还是改对。
5. **`requirements.txt` 缺 `certifi`**：`paper/fetch.py` 和 `paper/net.py` 都在用。补上并说明是可选依赖。
6. **`config.py` 的 `KeyError` 注释与实际不符**：权重键名不一致不会 `KeyError`，多出来的键会被静默忽略。改成正确说明。
7. **`core/todo.py` 的 `add()` 没写 `created_at`**：补上。
8. **双倍行距格式 PR**：`main.py`、`core/`、`rag/`、`llm/` 每两行代码之间多一个空行；单独开一个只改格式的 PR。

已完成（不要再提）：清理 `triage.py` 的 5 个无调用方旧入口、菜单 16 重复加载 `RAGStore`、补 `.gitignore`、把 `paper/store.py` / `webui/server.py` / `recognize` 的包内导入收口到公共 API。

## 7. 密钥

- 只从环境变量读：`os.environ`。
- 不写进代码、配置文件、commit、issue、截图。
- 需要时在 PowerShell 里临时设置：

```powershell
$env:OPENAI_API_KEY = "你的密钥"
```

## 8. 文档

- 改依赖方向、公共 API、数据契约：更新 [ARCHITECTURE.md](ARCHITECTURE.md)。
- 改门禁、评分、状态机：更新 [PAPER_PIPELINE.md](PAPER_PIPELINE.md)。
- 改归属或交接方式：更新 [OWNERSHIP.md](OWNERSHIP.md)。
- 文档和代码在同一个 PR 里改，不要等“以后补”。
