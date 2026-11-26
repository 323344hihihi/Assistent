assistant/
├── main.py                 # 入口：菜单 + 输入输出
├── config.py               # 配置：路径、模板、LLM 参数
├── requirements.txt
│
├── core/
│   ├── __init__.py
│   ├── db.py               # SQLite 连接与建表
│   ├── classtable.py       # 课表（长表版，重写）
│   ├── todo.py             # 待办（从 record.py 拆出，职责单一）
│   └── diary.py            # 日记：Markdown 为主存储 + DB 做索引
│
├── llm/                    # 新增：LLM 调用层
│   ├── __init__.py
│   ├── client.py           # 原理说明 + 统一调用接口
│   └── prompts.py          # 提示词模板集中管理
│
└── rag/
    ├── __init__.py
    └── retriever.py        # 检索 + 组装 prompt