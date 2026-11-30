# 架构与依赖规则

本文只讲 `Assistentv1.0/` 主版本。目标是一页看懂：代码放哪、谁能依赖谁、改一个功能要动哪些文件。

## 1. 设计目标

1. **主流程零依赖**：课表、待办、日记、论文筛选只用标准库；RAG、LLM、PDF、截图识别缺依赖时只降级，不让程序起不来。
2. **包边界稳定**：按能力分包，不按人分包。每个包用 `__init__.py` 声明公共 API，外部只认这个接口。
3. **单向依赖**：上层调用下层，下层不反向 import 上层。
4. **配置单点**：所有可调参数在 `config.py`，模块里 `import config` 后读 `config.XXX`。

## 2. 目录

```text
Assistentv1.0/
├── main.py          CLI 入口：命令表 + 读输入/打印，不含业务逻辑
├── gui.py           网页界面入口，只有两行
├── config.py        路径、建表 SQL、论文参数、评分权重、LLM/RAG 参数
├── core/            课表 / 待办 / 日记（只用标准库）
├── paper/           论文筛选管线
├── recognize/       课表识别（截图 / Excel / CSV / PDF）
├── webui/           网页界面后端 + static/
├── rag/             日记向量检索（可选）
├── llm/             LLM 调用（可选）
├── tests/           回归测试 + fixtures/
└── data/            运行时数据，不提交 Git
```

## 3. 依赖方向

```text
main.py ──> core ──> config
        ──> paper ──> core（db / net）、config
        │           └─(懒加载)─> llm
        ──> rag ──> config、llm.prompts
        ──> llm ──> config
        └─(g 键懒加载)─> webui

gui.py ──> webui ──> core、recognize
                     recognize ──> core.classtable、core.net、core.xlsx_io
```

规则：

- **默认只从包的 `__init__.py` 导入公共 API**，例如 `from core import todo`、`from paper import triage`。
- **不要跨包 import 内部文件**，例如 `from paper.fetch import _parse_atom_feed`。需要复用就先把它提升为公共 API。
- **可选依赖只允许懒加载或 `AVAILABLE` 兜底**：`rag`、`llm`、`PDF`、`pypdf` 都属于这一类。
- **`config` 必须 `import config` 后读属性**，不要 `from config import XXX`。`paper/triage.py` 的 `_confirm_params()` 会在运行时改 `config.PAPER_*`，`from ... import` 拿到的是旧值副本。
- **`data/` 只由运行时写入**，代码里不出现数据库路径拼接；统一走 `config.DATA_DIR`。

业务代码已经全部走包级导入。唯一的例外是测试：

| 位置 | 说明 |
|---|---|
| `tests/test_schedule.py` | 白盒测试直接 import `recognize.cloud`、`recognize.layout` 等内部模块，分别测试版面推断和云端解析 |

测试可以白盒，业务代码不允许。

## 4. 包的职责与公共 API

| 包 | 职责 | `__init__.py` 导出 |
|---|---|---|
| `core` | 课表、待办、日记、SQLite、网络基础 | `connect`、`init_db`、`stats`、`classtable`、`diary`、`net`、`todo`、`xlsx_io` |
| `paper` | 论文抓取、门禁、评分、入库、下载、导出 | `triage`、`Paper`、`Signals` |
| `recognize` | 课表识别，所有来源共用的版面推断 | `recognize`、`recognize_image`、`status`、`RecognizeError` |
| `webui` | 网页界面后端与静态页面 | `launch`、`make_server`、`ApiError` |
| `rag` | 日记向量检索（可选） | `RAGStore`、`AVAILABLE`、`IMPORT_ERROR`、`missing_hint` |
| `llm` | OpenAI 兼容接口调用（可选） | `LLMClient`、`AVAILABLE`、`check_ready`、`prompts` |

内部文件划分可以自由调整，只要不改变 `__init__.py` 暴露的名字。

## 5. 跨模块数据契约

论文管线各阶段传的是同一个字典，字段固定在 `paper/contract.py`：

| 字段 | 出现阶段 | 说明 |
|---|---|---|
| `arxiv_id`、`title`、`abstract`、`published`、`pdf_url` | 抓取 | 必有 |
| `categories`、`updated`、`authors`、`link`、`comment` | 抓取 | 不入库，但打分/审计会读 |
| `sig` | 外部信号 | `Signals`：`influential`、`github`、`hf_upvotes`、`age_days` |
| `score`、`dims` | 打分 | `dims` 是 JSON 字符串，含每维的 `score` 和 `why` |
| `gate_reason` | 门禁 | 只出现在被淘汰的论文 |
| `status`、`pdf_path` | 入库/下载 | 状态机见论文管线文档 |

改字段名要全链路一起改：`fetch → gate → signals → score → store → pdfdl`，以及 `report.export()` 的表头。

## 6. 数据流

### CLI

`main.py` 用一张 `COMMANDS` 表描述所有命令（键、菜单文字、处理函数、所在行）。`render_menu()` 从同一张表生成菜单，新增功能只需要加一个处理函数和一行 `Command`，不需要改 if/elif 链。处理函数只做“读输入 → 调包 → 打印”。

### 论文筛选

`main.py` 只调 `paper.triage` 的六个入口；完整步骤、门禁、评分规则见 [PAPER_PIPELINE.md](PAPER_PIPELINE.md)。

### 网页界面与识别

`gui.py` → `webui.launch()` 启动 `http.server`（默认 `127.0.0.1:8765`，端口占用会自动换）。网页只监听本机；改数据的请求校验同源，请求体必须是 JSON。

识别统一走 `recognize.recognize(kind, data, engine)`：截图在 `auto` 模式下先试云端、失败退回本地 OCR；Excel/CSV 直接读单元格；PDF 先抽文字，扫描版转图片再走图片识别。所有来源最后都进同一个 `layout.infer()` 做版面推断。识别结果先回前端预览，用户确认后才写入课表。

### RAG / LLM

菜单 15 把 `diary.all_entries()` 切块后写入向量库；菜单 16 先检索、再把结果拼进 prompt 调 LLM。`RAGStore` 在进程内只创建一次（`main.py` 的 `_State.rag`）。论文全文重打分是另一条独立的懒加载链路，见 `paper/llmscore.py`。

## 7. 关键设计决策

| 决策 | 原因 |
|---|---|
| `main.py` 用命令表而不是 if/elif | 菜单和可执行命令来自同一份数据，新增功能不会漏改其中一处 |
| `config.py` 单点配置 | 运行时需要临时改参数（`_confirm_params()`），模块读 `config.XXX` 才能看到新值 |
| 可选依赖 `AVAILABLE` 软降级 | 没装 `chromadb` / `openai` 的人也能用课表和论文主流程 |
| 数据目录走 `ASSISTENT_DATA_DIR` | 测试、多套数据、多人本机调试互不污染 |
| `paper/contract.py` 固定字段 | 管线跨 6 个模块传字典，字段写错在运行时才暴露；契约让改动有对照 |

## 8. 已知边界与技术债

- **没有评测集**：论文门禁和评分的好坏只能靠人工抽查，优先人工标 100 篇做回归基准。
- **入库后不能重打分**：`triage.run()` 会跳过已入库的论文；改门禁/评分后旧数据不会更新。
- **网络基础设施已统一到 `core/net.py`**：`paper.net` 保留 `ssl_context` 别名兼容旧代码。
- **论文管线的细节规则**（门禁正则、评分维度、S2/HF 信号）集中在 [PAPER_PIPELINE.md](PAPER_PIPELINE.md)，改之前先看那张表。
- **没有打包配置**：项目按应用运行（`python main.py`），不通过 `pip install` 分发；新增顶层模块时注意从 `Assistentv1.0/` 目录启动。

## 9. 改哪里

| 想改的东西 | 主要文件 |
|---|---|
| 加一个菜单功能 | `main.py` 的 `COMMANDS` + 对应包的处理函数 |
| 课表字段 / 数据库结构 | `config.py` 的 `*_TABLE_SQL`、`core/db.py` 的 `init_db()` |
| 论文抓取条件 | `config.py` 的 `PAPER_CATEGORIES`、`PAPER_KEYWORDS`、`PAPER_MAX_RESULTS` |
| 门禁规则 | `paper/gate.py` |
| 评分维度 / 权重 | `paper/score.py`、`config.PAPER_WEIGHTS`、`paper/pdfdl.py` 的 `_DIM_NAMES`、`paper/report.py` 的表头 |
| 课表识别 | `recognize/layout.py`（版面）、`recognize/engine.py`（选引擎） |
| 网页接口 | `webui/server.py` + `webui/static/app.js` |
| 运行时参数 | `config.py` |

## 10. 测试

```powershell
cd Assistentv1.0
python -m unittest discover -s tests -v
```

`tests/test_schedule.py` 把 `ASSISTENT_DATA_DIR` 指到临时目录，不碰真实数据库，也不调本机 OCR 和云端接口。论文管线和 RAG 目前没有自动化测试，改动后需要手工验证，方法见 [PAPER_PIPELINE.md](PAPER_PIPELINE.md#手工验证)。
