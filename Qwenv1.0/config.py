"""
全局配置：路径、SQL、论文筛选参数、LLM/RAG 参数。
所有业务模块只从这里读配置，不硬编码。
"""
from pathlib import Path

# ==================== 路径 ====================
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DIARY_DIR = DATA_DIR / "diary"
DB_PATH = DATA_DIR / "assistant.db"
PAPER_DIR = DATA_DIR / "papers"          # 下载的 PDF 存放目录
PAPER_CSV = DATA_DIR / "triage_scorecard.csv"  # 计分卡导出路径

# ==================== 课表（长表，按 name 区分多张课表）====================
CLASS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS class_tables (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT    NOT NULL,
    weekday  TEXT    NOT NULL,
    period   TEXT    NOT NULL,
    course   TEXT    NOT NULL DEFAULT ''
)
"""

# ==================== 待办 ====================
TODO_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS todos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT    NOT NULL,
    date       TEXT    NOT NULL,
    content    TEXT    NOT NULL DEFAULT '',
    done       INTEGER NOT NULL DEFAULT 0,
    created_at TEXT
)
"""

# ==================== 日记索引 ====================
DIARY_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS diary_index (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    date       TEXT    NOT NULL UNIQUE,
    title      TEXT    NOT NULL,
    file       TEXT    NOT NULL,
    updated_at TEXT
)
"""

# ==================== 论文筛选器 ====================
PAPER_CATEGORIES = ["cs.CL", "cs.AI", "cs.LG"]
PAPER_KEYWORDS = ["large language model", "retrieval augmented generation", "agent"]
PAPER_MAX_RESULTS = 100
PAPER_SHORTLIST_THRESHOLD = 25

# arXiv 官方 API（https，避免 http 跳转）
ARXIV_API = "https://export.arxiv.org/api/query"
PAPER_USER_AGENT = "QwenAssistant/1.0 (academic paper triage; philipcomputerscience@gmail.com)"
PAPER_MIN_INTERVAL = 3.0        # arXiv 请求间隔（秒）
PAPER_SIGNAL_INTERVAL = 1.0     # 外部信号（Semantic Scholar / HF）请求间隔（秒）

# gate.py 所需配置
EMBED_MODEL = "all-MiniLM-L6-v2"
PAPER_SIM_THRESHOLD = 0.35      # MiniLM 余弦相似度，0.3~0.4 为常规相关区间

# 评分维度权重：键名必须与 paper/score.py 中 dims 的键一致，否则会 KeyError。
PAPER_WEIGHTS = {
    "code": 20,
    "impact_speed": 15,
    "credibility": 20,
    "affiliation": 0,
    "novelty": 0,
    "presentation": 0,
}

PAPER_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS papers (
    arxiv_id    TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    abstract    TEXT,
    published   TEXT,
    pdf_url     TEXT,
    status      TEXT NOT NULL DEFAULT 'new',
    score       REAL,
    gate_reason TEXT,
    dims        TEXT,
    fetched_at  TEXT
)
"""

# ==================== RAG（可选）====================
RAG_COLLECTION = "diary_entries"
RAG_TOP_K = 5

# ==================== LLM（可选，OpenAI 兼容接口）====================
# 默认为通义千问兼容模式；可改 base_url / model 切换 DeepSeek、本地 Ollama 等。
LLM_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
LLM_MODEL = "qwen-plus"
LLM_TIMEOUT = 60
LLM_TEMPERATURE = 0.3
LLM_MAX_TOKENS = 1024
