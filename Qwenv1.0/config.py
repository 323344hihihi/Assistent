"""
全局配置：路径、SQL、论文筛选参数、LLM/RAG 参数。
所有业务模块只从这里读配置，不硬编码。
"""
import os
from pathlib import Path

# ==================== 路径 ====================
BASE_DIR = Path(__file__).resolve().parent
# 设了环境变量 ASSISTENT_DATA_DIR 就把数据放到别处（比如 U 盘、多套数据分开），没设就用代码目录下的 data/
DATA_DIR = Path(os.environ.get("ASSISTENT_DATA_DIR") or (BASE_DIR / "data")).resolve()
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
    course   TEXT    NOT NULL DEFAULT '',
    end_period INTEGER,                  -- 结束节次；空表示只占 period 这一节
    teacher   TEXT    NOT NULL DEFAULT '',
    location  TEXT    NOT NULL DEFAULT '',
    weeks     TEXT    NOT NULL DEFAULT '', -- 周次，如 "1-16周(单)"
    source    TEXT    NOT NULL DEFAULT ''  -- 来源：manual / cloud / ocr / xlsx / csv / pdf
)
"""
# 老库升级：core/db.py 的 init_db() 会检查列是否存在，缺哪列补哪列。
CLASS_TABLE_MIGRATIONS = [
    ("end_period", "INTEGER"),
    ("teacher", "TEXT NOT NULL DEFAULT ''"),
    ("location", "TEXT NOT NULL DEFAULT ''"),
    ("weeks", "TEXT NOT NULL DEFAULT ''"),
    ("source", "TEXT NOT NULL DEFAULT ''"),
]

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
# 六维权重之和 = 85，加上奖惩分上限 15，满分约 100。
# 纯摘要打分时 affiliation/novelty/presentation 恒为 0（见 score.py）；
# 开启 LLM 全文打分（PAPER_LLM_SCORING）后，这三维由 LLM 给出，权重才真正生效。
PAPER_WEIGHTS = {
    "code": 15,
    "impact_speed": 15,
    "credibility": 15,
    "affiliation": 10,
    "novelty": 20,
    "presentation": 10,
}

# LLM 全文打分（可选）。把已下载短名单论文的 PDF 全文 + 评分准则发给 LLM，
# 由 LLM 按准则给六维打分。准则保存在 txt 文件中，可永久编辑。
PAPER_LLM_SCORING = True
PAPER_LLM_CRITERIA_FILE = BASE_DIR / "paper" / "scoring_criteria.txt"
PAPER_LLM_MAX_CHARS = 18000   # 发给 LLM 的全文截断长度（控制 token 与耗时）
PAPER_LLM_TEMPERATURE = 0.2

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
    fetched_at  TEXT,
    pdf_path    TEXT
)
"""

# ==================== RAG（可选）====================
RAG_COLLECTION = "diary_entries"
RAG_TOP_K = 5

# ==================== LLM（可选，OpenAI 兼容接口）====================
# LLM_MODE 区分云端与本地：
#   cloud -> 需要 API key（从 LLM_API_KEY_ENV 指定的环境变量读取）
#   local -> 本地 Ollama 等，不需要 key（内部用占位符），base_url 指向本地
# 两者都走 OpenAI 兼容协议，只改 base_url / model 即可切换服务商。
LLM_MODE = "cloud"
LLM_API_KEY_ENV = "OPENAI_API_KEY"   # 云端模式下读取该环境变量作为密钥
LLM_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
LLM_MODEL = "qwen-plus"
LLM_TIMEOUT = 60
LLM_TEMPERATURE = 0.3
LLM_MAX_TOKENS = 1024

# 本地模式示例（把上面三行换成下面的即可接入 Ollama）：
# LLM_MODE = "local"
# LLM_BASE_URL = "http://localhost:11434/v1"
# LLM_MODEL = "qwen2.5:7b"

# 课表截图识别用的视觉模型（同一个兼容接口）。密钥按顺序读下面几个环境变量。
LLM_VISION_MODEL = "qwen3-vl-plus"   # 也可换成 qwen-vl-plus / qwen-vl-max
LLM_VISION_TIMEOUT = 90
LLM_API_KEY_ENVS = ("DASHSCOPE_API_KEY", "OPENAI_API_KEY")

# ==================== 课表识别 ====================
SCHEDULE_MAX_PERIODS = 12            # 网格默认显示到第几节
OCR_LANG = "zh-Hans-CN"              # Windows 自带 OCR 的语言

# ==================== 网页界面 ====================
WEBUI_HOST = "127.0.0.1"             # 只监听本机
WEBUI_PORT = 8765                    # 被占用时自动换一个空闲端口
WEBUI_UPLOAD_LIMIT = 20 * 1024 * 1024
EXPORT_DIR = DATA_DIR / "exports"    # 导出的 Excel 存放目录
