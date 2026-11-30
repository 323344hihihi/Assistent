# 代码归属与交接

## 1. 原则

**代码按能力模块归属，人通过 CODEOWNERS 映射。** 不要用 `Max/`、`Micle/` 这样的个人目录当 Python 包。

原因很实际：

- `from Max.paper import triage` 让调用方依赖“Max 这个人”。人换组、休假、退出，路径就得全改。
- 个人目录会让共享逻辑到处复制：`core/db.py`、`config.py`、`paper/contract.py` 谁都能改，最后没人负责。
- 目录名不承载职责，新人接手时不知道该改哪里。

正确做法是：目录继续用 `core/ paper/ recognize/ webui/ rag/ llm/`，人的归属写在 [`.github/CODEOWNERS`](../.github/CODEOWNERS) 和本文的表格里。交接只改一行配置，不动代码。

## 2. 当前归属（模板，按实际成员替换）

| 路径 | 负责内容 | CODEOWNERS |
|---|---|---|
| `Assistentv1.0/core/` | 课表、待办、日记、SQLite | @323344hihihi |
| `Assistentv1.0/paper/` | 论文抓取、门禁、评分、下载、导出 | @323344hihihi |
| `Assistentv1.0/recognize/` | 课表识别、版面推断 | @max666520 |
| `Assistentv1.0/webui/` | 网页界面后端与前端 | @max666520 |
| `Assistentv1.0/rag/` | 日记向量检索 | @323344hihihi |
| `Assistentv1.0/llm/` | LLM 客户端与提示词 | @323344hihihi |
| `Assistentv1.0/main.py` | CLI 命令表 | @323344hihihi |
| `Assistentv1.0/config.py` | 全局配置 | @323344hihihi |
| `docs/` | 架构、管线、贡献、归属文档 | @323344hihihi |

> 上表是模板。把 `@用户名` 换成真实 GitHub 账号；没人认领的模块先指向维护者，认领后改这一行即可。

## 3. 共享层

下面这些文件被多个模块依赖，改动影响面最大，必须由负责人 + 至少一个调用方评审：

| 文件 | 为什么敏感 |
|---|---|
| `Assistentv1.0/config.py` | 所有模块读它；运行时还会被 `triage._confirm_params()` 改 |
| `Assistentv1.0/main.py` 的 `COMMANDS` | 菜单和命令的唯一来源 |
| `Assistentv1.0/core/db.py` | 所有 SQLite 访问的入口 |
| `Assistentv1.0/paper/contract.py` | 论文管线跨 6 个模块的字段契约 |
| 各包 `__init__.py` | 公共 API 的门面 |

加一个菜单命令只动 `main.py` 的 `COMMANDS` 一行，风险低；改公共 API、`Paper` 字段、`config.PAPER_*` 语义，必须走评审。

## 4. 并行开发

- 每人从 `main` 拉短分支或 `git worktree`，通过 PR 合并；不要长期保留个人目录当分支。
- 本地调试用独立数据目录，避免抢 SQLite：

```powershell
$env:ASSISTENT_DATA_DIR = "$env:TEMP\assistent-$env:USERNAME"
```

- 不提交 `Assistentv1.0/data/`、`__pycache__/`、`*.db`；`.gitignore` 已经覆盖。
- 冲突集中在 `main.py`、`config.py`、`requirements.txt`。约定：先合入的人不改别人正在改的公共 API；需要新增命令时只加 `Command`，不重排已有行。

## 5. 交接流程

1. 原负责人提 PR，修改 `.github/CODEOWNERS` 和本文第 2 节表格。
2. 新负责人在 PR 里确认已读 [ARCHITECTURE.md](ARCHITECTURE.md) 和对应模块文档。
3. 合并后，GitHub 自动把该目录的评审请求转给新负责人。
4. **不修改任何 import 路径。** 如果交接需要改代码，说明当初的分包方式错了。

## 6. 公共 API 变更

公共 API = 各包 `__init__.py` 的 `__all__` + `paper/contract.py` 的字段。

变更步骤：

1. 先改 `__init__.py` 或 `contract.py`，并在 PR 描述里列出受影响的调用方。
2. 同一 PR 内改完所有调用方，不留半套。
3. 更新 [ARCHITECTURE.md](ARCHITECTURE.md) 的 API 表和 [PAPER_PIPELINE.md](PAPER_PIPELINE.md) 的字段表。
4. 如果暂时不能一次改完，加一层兼容包装并在 issue 里登记删除时间；不要静默保留两套接口。

## 7. 评审规则

- 目录负责人是默认 reviewer；跨模块改动再拉一个调用方负责人。
- 一个 PR 只做一件事；格式调整和逻辑改动分开。
- 评审重点：依赖方向有没有被打破、公共 API 是否被无意修改、可选依赖是否仍然软降级、`data/` 是否被碰。
- 没有 CI 覆盖的模块（`paper/`、`rag/`）必须在 PR 里贴手工验证记录。

## 8. 新成员上手清单

- [ ] 读 [README](../README.md) 和 [ARCHITECTURE.md](ARCHITECTURE.md)
- [ ] `cd Assistentv1.0 && python main.py` 能启动
- [ ] `python -m unittest discover -s tests -v` 通过
- [ ] 认领 [CONTRIBUTING](CONTRIBUTING.md#6-可以领的任务) 里的一个任务
- [ ] 确认自己的 GitHub 账号已写进 `.github/CODEOWNERS`
