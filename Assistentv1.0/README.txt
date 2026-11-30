个人助理 + 论文筛选器
================================================================

一个本地运行的命令行个人助理：课表 / 待办 / 日记，外加一个 arXiv 论文
自动筛选器（抓取 → 门禁 → 打分 → 下载 PDF → LLM 全文评审）。

核心功能（课表/待办/日记）只用 Python 标准库，装完 Python 即可运行。
RAG、LLM、PDF 解析都是可选增强，缺失时自动降级，不会中断主流程。

运行环境：Python 3.10+（开发环境 3.12），Windows / macOS / Linux。


一、快速开始
----------------------------------------------------------------
    python main.py

启动后按菜单输入数字即可。第一次运行会自动创建 data/ 目录和数据库。

    python main.py
    >>> 1        # 新增待办
    标题：交实验报告
    日期(回车=今天)：2026-11-30
    内容(可空)：

    >>> 0        # 退出


二、目录结构
----------------------------------------------------------------
    Assistentv1.0/
    ├── main.py                  入口：菜单 + 输入输出（不含业务逻辑）
    ├── config.py                全局配置：路径、建表 SQL、论文参数、LLM 参数
    ├── requirements.txt         可选依赖清单
    ├── README.txt               本文件
    │
    ├── core/                    核心业务
    │   ├── db.py                SQLite 连接、建表、老库自动迁移
    │   ├── classtable.py        课表（多张表，行=星期+时段）
    │   ├── todo.py              待办
    │   └── diary.py             日记（Markdown 文件为主，DB 建索引）
    │
    ├── llm/                     LLM 调用层（OpenAI 兼容协议）
    │   ├── client.py            LLMClient / chat / chat_json / check_ready
    │   └── prompts.py           提示词模板
    │
    ├── rag/                     RAG 检索（可选：chromadb + 向量模型）
    │   └── retriever.py
    │
    ├── paper/                   论文筛选器
    │   ├── triage.py            管线入口 + 菜单各功能
    │   ├── fetch.py             arXiv 抓取（关键词 + 分类）
    │   ├── gate.py              三道门禁：相关 / 有贡献 / 可证伪
    │   ├── signals.py           外部信号：Semantic Scholar、Hugging Face（含熔断）
    │   ├── score.py             六维加权打分 + 奖惩
    │   ├── llmscore.py          LLM 按评分准则给全文打分
    │   ├── pdftext.py           离线提取 PDF 全文（可选依赖，带 txt 缓存）
    │   ├── pdfdl.py             下载 PDF 到批次文件夹 + 生成 README/manifest
    │   ├── store.py             papers 表读写
    │   ├── report.py            计分卡 CSV 导出
    │   ├── scoring_criteria.txt 评分准则（可永久编辑，LLM 打分时读取）
    │   └── net.py               统一 HTTP 请求（证书、User-Agent、自定义头）
    │
    └── data/                    运行时生成
        ├── assistant.db         SQLite：课表/待办/日记索引/论文
        ├── diary/               日记 Markdown 文件
        └── papers/              下载的论文
            └── 2026-11-28_093424/
                ├── 2025-10-25_045_论文标题.pdf
                ├── README.md   本批次入选理由与分数
                └── manifest.json


三、菜单
----------------------------------------------------------------
 1 新增待办              2 列出待办            3 完成待办
 4 删除待办              5 n 天内紧急待办
 6 写日记                7 读某天日记          8 列出日记
 9 重建日记索引
10 创建课表             11 编辑课表           12 打印课表
13 删除课表             14 列出课表
15 重建向量库           16 RAG 问答(检索+LLM) 17 检查 LLM 配置
---- 论文筛选器 ----
18 抓取并筛选论文        19 短名单
20 淘汰审计             21 下载短名单 PDF
22 导出计分卡 CSV       23 各状态计数         24 LLM 全文重打分
 0 退出


四、数据存放
----------------------------------------------------------------
课表 / 待办 / 日记索引 / 论文元数据 -> data/assistant.db（SQLite 单文件）
日记正文                            -> data/diary/*.md
论文 PDF                            -> data/papers/<批次时间戳>/*.pdf
批次说明                            -> 同目录 README.md（入选理由、各维得分）
批次清单                            -> 同目录 manifest.json

papers 表关键字段：
    arxiv_id     主键（去掉版本号，如 2402.11651）
    title/abstract/published/pdf_url
    status       gated_out(门禁淘汰) / scored(未达阈值) / shortlisted / downloaded
    score        总分
    dims         各维度得分与理由（JSON 字符串）
    gate_reason  淘汰原因
    pdf_path     本地 PDF 相对路径（下载后写入）

同一篇论文按 arxiv_id 去重，重复抓取只更新、不新增行。


五、论文筛选管线（菜单 18）
----------------------------------------------------------------
 1. 抓取     arXiv API，查询式 = (关键词 OR ...) AND (分类 OR ...)
              有关键词时按相关度排序；抓取间隔 PAPER_MIN_INTERVAL 秒
 2. 去重     已入库的论文直接跳过（保留原分数与状态）
 3. 门禁     ① 与研究方向相关 ② 有实质贡献 ③ 结论可证伪
              不通过则入库为 gated_out，便于审计假阴性
 4. 外部信号 Semantic Scholar 的 influential 引用数、Hugging Face 的代码仓库
              任一失败自动熔断，本次运行内不再请求（避免逐篇等超时）
 5. 评分     六维加权：code/impact_speed/credibility/affiliation/novelty/presentation
              另有奖惩：给出具体版本号、报告负面结果、仓库链接各 +5
 6. 入库     达到阈值的标记 shortlisted，其余 scored
 7. 下载     短名单 PDF 存入 data/papers/<时间戳>/，并生成 README
 8. LLM 评审 若 LLM 可用：PDF 全文 + paper/scoring_criteria.txt → 六维重新打分
              分数写回数据库，README 随之刷新（含 LLM 总评）

降级：LLM 不可用 / 没装 PDF 库 / 单篇解析失败，都会保留摘要分数继续跑，
不会中断整批。


六、常用配置（config.py）
----------------------------------------------------------------
路径
  DATA_DIR / DB_PATH / PAPER_DIR / PAPER_CSV   数据与导出位置

论文筛选
  PAPER_CATEGORIES          arXiv 分类，默认 cs.CL / cs.AI / cs.LG
  PAPER_KEYWORDS            检索关键词
  PAPER_MAX_RESULTS         每次最多抓取篇数（默认 100）
  PAPER_SHORTLIST_THRESHOLD 短名单阈值（默认 25）
  PAPER_WEIGHTS             六维权重（和 = 85，加上奖惩满分约 100）
  PAPER_MIN_INTERVAL        arXiv 请求间隔（秒）
  PAPER_SIGNAL_INTERVAL     外部信号请求间隔（秒）
  PAPER_SIM_THRESHOLD       门禁1 语义相似度阈值（默认 0.35）

LLM 全文评分
  PAPER_LLM_SCORING         是否启用（True/False）
  PAPER_LLM_CRITERIA_FILE   评分准则 txt 路径
  PAPER_LLM_MAX_CHARS       发给 LLM 的全文截断长度（默认 18000 字符）
  PAPER_LLM_TEMPERATURE     打分随机性（默认 0.2，建议保持低值）

修改分类/关键词/数量/阈值也可以在菜单 18 运行时临时输入，不必改文件。


七、启用本地 Ollama（离线 LLM）
----------------------------------------------------------------
前提：安装一次 openai 包（纯 Python 的 HTTP 客户端，安装时需联网，
之后的所有推理都在本地 Ollama 完成）
    pip install openai

1. 安装并启动 Ollama
   从 https://ollama.com 下载安装（Windows 安装后会自动常驻后台）。
   若未常驻，手动执行：
       ollama serve

2. 拉取模型（只需一次，之后完全离线）
       ollama pull qwen2.5:7b
   显卡显存不足可换更小的：
       ollama pull qwen2.5:3b
   验证：
       ollama list

3. 修改 config.py 的 LLM 段（第 104 行附近），把云端三行改成：

       LLM_MODE = "local"
       LLM_API_KEY_ENV = "OPENAI_API_KEY"      # 本地模式不使用，保留即可
       LLM_BASE_URL = "http://localhost:11434/v1"
       LLM_MODEL = "qwen2.5:7b"

   要点：
     - base_url 必须以 /v1 结尾（Ollama 的 OpenAI 兼容接口路径）
     - 本地模式不需要 API key，程序内部用占位符，无需设置环境变量
     - 只需改这三行，其它代码不用动

4. 验证
       python main.py
       >>> 17       应显示：[OK] 本地模式（http://localhost:11434/v1）...
       >>> 24       对已有短名单做一次全文重打分

5. 切回云端
   把三行改回原值，并设置环境变量：
       $env:OPENAI_API_KEY="sk-xxx"        # PowerShell
       export OPENAI_API_KEY="sk-xxx"      # bash
   云端默认走通义兼容模式（dashscope），也可改成 DeepSeek 等任意
   OpenAI 兼容服务，只需换 LLM_BASE_URL 与 LLM_MODEL。

Ollama 注意事项
  - 7B 模型对 JSON 格式的遵循度一般；解析失败会自动跳过该篇并保留原分，
    不会污染数据。若经常失败，可换 qwen2.5:14b 或调小 PAPER_LLM_MAX_CHARS。
  - 全文越长越慢。默认截断 18000 字符（约 6k~9k token），显存/内存有限时
    可降到 8000。
  - 首次运行某篇论文会提取 PDF 文本并缓存为同名 .txt，之后直接读缓存。
  - 整条打分链路（除 arXiv 抓 PDF）都在本地完成，可断网使用。


八、评分准则（paper/scoring_criteria.txt）
----------------------------------------------------------------
这是一个纯文本文件，直接编辑即可永久生效，无需改代码。
它定义了六个维度各自 0~1 分的判定标准和输出 JSON 格式。

建议保持：
  - 明确要求「只输出 JSON」
  - 键名与 config.PAPER_WEIGHTS 一致（code / impact_speed / credibility /
    affiliation / novelty / presentation）
  - 保留「拿不准给 0，不要同情分」这类约束，避免模型普遍打高分

改完后对已有论文执行菜单 24 即可按新准则重新打分。


九、可选依赖
----------------------------------------------------------------
    pip install openai             # LLM 调用（云端或本地 Ollama）
    pip install pypdf              # PDF 全文提取（四选一）
    pip install pdfplumber         #   同上，表格更准但更慢
    pip install PyMuPDF            #   同上，速度最快（import 名是 fitz）
    pip install chromadb sentence-transformers   # RAG（菜单 15/16）

PDF 库优先级：pypdf > PyPDF2 > pdfplumber > pymupdf，装任意一个即可。
一个都没装时，LLM 打分退回「摘要 + 准则」。


十、常见问题
----------------------------------------------------------------
Q: 提示「未安装 openai 包」
   pip install openai。它是纯 HTTP 客户端，本地 Ollama 也用它。

Q: 提示「未设置 API 密钥」
   只有 LLM_MODE = "cloud" 才需要。要么设环境变量，要么切换本地模式。

Q: Semantic Scholar 提示 429 / Hugging Face 超时
   两者都是外部服务，失败会自动熔断并在本次运行内停用，不影响筛选。
   S2 想提高额度可注册 API key 后设置环境变量 S2_API_KEY。
   Hugging Face 在部分网络下不可达，程序会用摘要中的仓库链接兜底。

Q: 分数普遍偏低 / 短名单为空
   没有外部信号时，impact_speed 与 code 会按 0 计。可降低
   PAPER_SHORTLIST_THRESHOLD，或启用 LLM 全文打分（它能补齐
   affiliation/novelty/presentation 三维）。

Q: PDF 下载失败
   可能是 PDF 链接被重定向或限流；失败的论文会记入批次 README 的
   「PDF：下载失败」并保留 shortlisted 状态，下次菜单 21 可重试。

Q: 论文 PDF 在哪
   见批次目录；数据库 papers.pdf_path 字段也记录了具体路径。

Q: 想换研究方向
   改 PAPER_CATEGORIES / PAPER_KEYWORDS（或菜单 18 输入 m 临时改），
   并同步调整 paper/scoring_criteria.txt 里的维度描述。
