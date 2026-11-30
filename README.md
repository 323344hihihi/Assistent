# Assistent

个人助理：课表、待办、日记，外加一个 arXiv 论文筛选器。命令行和本机网页界面两个入口，共用同一份 SQLite 数据。

- 主版本：`Assistentv1.0/`，所有功能开发以它为准。
- 多人开发用短分支或 `git worktree`，不再复制个人目录。

## 能做什么

- **待办 / 日记 / 课表**：命令行菜单和网页界面都能用，课表支持导入、编辑、导出 Excel。
- **论文筛选**：抓 arXiv → 三道门禁 → 外部信号 → 六维打分 → 短名单 → 下载 PDF / 导出 CSV。
- **课表识别**：截图（本地 Windows OCR 或云端视觉模型）、Excel、CSV、PDF，识别结果先预览再入库。
- **RAG 问答**：日记向量化后用 LLM 回答，属于可选能力，缺依赖不影响主流程。

## 快速开始

要求 Python 3.12+。基础功能只用标准库，不需要安装任何第三方包。

```powershell
cd Assistentv1.0
python main.py      # 命令行菜单
python gui.py       # 网页界面，默认 http://127.0.0.1:8765/
```

可选依赖按需安装：

```powershell
python -m pip install -r Assistentv1.0/requirements.txt
```

| 功能 | 需要装 |
|---|---|
| 课表 / 待办 / 日记、Excel / CSV 识别、导出 Excel | 无 |
| 截图识别（本地） | Windows 10/11 + 中文 OCR 语言包 |
| 截图识别（云端）、LLM 问答 | `openai` + 环境变量里的密钥 |
| RAG | `chromadb`、`sentence-transformers` |
| PDF 识别 / PDF 全文打分 | `PyMuPDF` / `pypdf` |

密钥只从环境变量读，不要写进代码或配置文件：

```powershell
$env:OPENAI_API_KEY = "你的密钥"      # 当前窗口有效
setx OPENAI_API_KEY "你的密钥"        # 新窗口有效
```

## 目录

```text
Assistent/
├── Assistentv1.0/     主版本
│   ├── main.py        CLI 入口（命令表）
│   ├── config.py      全部配置：路径、SQL、论文参数、LLM 参数
│   ├── core/          课表 / 待办 / 日记
│   ├── paper/         论文筛选管线
│   ├── recognize/     课表识别
│   ├── webui/         网页界面
│   ├── rag/           日记向量检索（可选）
│   ├── llm/           LLM 调用（可选）
│   ├── tests/         回归测试
│   └── data/          运行时数据，不提交
├── docs/              架构、管线、贡献、归属文档
└── .github/           CI 与 CODEOWNERS
```

## 文档

- [架构与依赖规则](docs/ARCHITECTURE.md)：分层、包边界、公共 API、数据契约。
- [论文筛选管线](docs/PAPER_PIPELINE.md)：每一步的输入输出、门禁、评分和状态机。
- [贡献指南](docs/CONTRIBUTING.md)：分支、PR、测试、代码风格。
- [代码归属与交接](docs/OWNERSHIP.md)：为什么按能力而不是按人分目录，CODEOWNERS 怎么用。

## 测试

```powershell
cd Assistentv1.0
python -m unittest discover -s tests -v
```

测试只用标准库，会把数据目录指到临时目录，不碰 `data/`，也不调用本机 OCR 和云端接口。CI 在 Ubuntu 和 Windows 上跑同一套测试。

## 贡献

从 `main` 拉短分支，一个 PR 只做一件事，不提交 `data/`、`__pycache__/` 和任何密钥。细节见 [贡献指南](docs/CONTRIBUTING.md)。

## 许可

仓库目前没有 LICENSE 文件；如果要对外开源，请先补一个。
