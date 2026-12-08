# 项目概况

每条信息标明来源；没有验证过的放进最后一节，不混在前面。

## 项目是什么

FractalClaw 是一个 Python 多 Agent 框架：Agent 可以在运行时动态创建子 Agent，子 Agent 还能继续创建子 Agent，形成自组织的执行树，并由确定性的委派治理规则约束深度、预算和重复工作。给开发者构建递归多 Agent 系统用。（来源：`README.md`、`pyproject.toml` 的 description、`CLAUDE.md`）

## 技术栈

| 类别 | 使用的技术与版本 | 依据（文件或命令） |
|---|---|---|
| 语言 | Python ≥ 3.10（测试环境为 3.12） | `pyproject.toml` `requires-python`；`python -m pytest` 输出的解释器路径 |
| 构建后端 | hatchling，源码目录 `src` | `pyproject.toml` `[build-system]`、`[tool.hatch.build.targets.wheel]` |
| 运行时依赖 | pydantic≥2、typer≥0.9、prompt-toolkit≥3、rich≥13、openai≥1、tavily-python≥0.3、websockets≥12、aiohttp≥3.9、pyyaml≥6、watchdog≥3、questionary≥2、python-dotenv≥1、typing-extensions≥4 | `pyproject.toml` `dependencies` |
| 开发依赖 | pytest≥7、pytest-asyncio≥0.21、hypothesis≥6、ruff≥0.1、mypy≥1 | `pyproject.toml` `[project.optional-dependencies] dev` |
| 前端（子项目） | Vue 3.5、Vite 6、TypeScript 5.6、Tailwind CSS 4、vue-tsc 2 | `cyberpunk-portfolio/package.json` |
| 静态检查配置 | ruff：行宽 100，规则 E/F/I/N/W；mypy：strict | `pyproject.toml` `[tool.ruff]`、`[tool.mypy]` |

## 目录与代码地图

| 路径 | 职责 | 入口或关键文件 |
|---|---|---|
| `src/fractalclaw/entry/` | CLI 与交互式 REPL，安装后的命令 `fractal` 指向这里 | `cli.py`（Typer：`config`、`run`、`task`、`list`、`monitor`、`workspace`）、`main.py`（`FractalClawApp`） |
| `src/fractalclaw/agent/` | Agent 抽象、Plan-ReAct 循环、委派治理、配置加载与生成 | `base.py`（`Agent`、`BaseAgent`，`run` 在 1654 行）、`execution.py`（`DelegationGovernance`、执行波次）、`tree.py`、`factory.py`、`loader.py`、`config_generator.py`、`config_validator.py` |
| `src/fractalclaw/scheduler/` | 任务调度与每个 Agent 的工作区隔离 | `scheduler.py`（`execute_task`）、`agent_workspace.py` |
| `src/fractalclaw/llm/` | LLM 调用、熔断、模型选择与路由、提供商池 | `engine.py`、`provider_pool.py`、`model_router.py`、`model_selector.py`、`task_classifier.py` |
| `src/fractalclaw/memory/` | 多层记忆：工作记忆、会话、日志、全局存储、父子共享 | `manager.py`、`sharing.py`、`store.py` |
| `src/fractalclaw/tools/` | 工具系统：内置工具、MCP 客户端、技能加载、权限 | `builtin/`（read、write、edit 类、bash、search、tavily_search、llm_generate）、`manager.py`、`permission.py`、`mcp/`、`skills/` |
| `src/fractalclaw/plan/` | 计划与任务模型，依赖跟踪 | `manager.py` |
| `src/fractalclaw/monitor/` | 事件系统与执行树可视化 | `events.py`、`fractal_tree.py` |
| `src/fractalclaw/content/` | 包内资源（mcp、skills、memory 目录） | `__init__.py` |
| `configs/` | 全局设置与模型注册表、预置 Agent 配置 | `settings.yaml`、`models.yaml`、`basic_agents/`（2 个 YAML） |
| `tests/` | pytest 测试（11 个文件，`conftest.py` 自动生成 fixture Agent YAML） | `conftest.py`、`test_factory.py`、`test_loader.py`、`test_recursive_execution.py` 等 |
| `cyberpunk-portfolio/` | 独立的 Vue 前端子项目，与 Python 包无代码依赖 | `package.json`、`src/`、`vite.config.ts` |
| `entry/`（仓库根） | 与 `src/fractalclaw/entry/` 同名的另一份代码，不是安装包的一部分，内容有差异 | 见“未验证事项” |
| `docs/SETUP.md` | 安装说明（`docs/` 目录其余内容被 `.gitignore` 忽略） | — |

## 运行、构建与测试

| 目的 | 命令 | 实际运行结果 |
|---|---|---|
| 安装（可编辑模式） | `pip install -e ".[dev]"` | 未在本次执行，来源：`CLAUDE.md` |
| 运行全部测试 | `python -m pytest tests/ -q` | 2026-12-08 实测：113 passed，耗时约 22 秒，有 pytest-asyncio 的 loop-scope 弃用警告 |
| 静态检查（仅供参考） | `ruff check .`、`mypy src/fractalclaw` | 2026-12-05 实测失败：ruff 1105 条、mypy 379 条（历史遗留，不作门禁）；2026-12-08 未重跑 |
| 前端构建 | `cd cyberpunk-portfolio && npm ci && npm run build` | 2026-12-08 实测：`npm ci` 与 `npm run build` 通过 |
| 命令行入口 | `fractal config`、`fractal run`、`fractal task "..."`、`fractal list`、`fractal monitor --server` / `--web` | 未运行；来源：`CLAUDE.md`、`cli.py` 中的命令定义 |
| 打包构建 | 项目未定义构建命令（`engineering.md` 中标为待确认） | 未验证 |

## 核心业务链路

每条链路按实际代码追踪：

1. **交互输入**：`fractal run` → `cli.py` 的 `run_agent` → `FractalClawApp.run()`（`src/fractalclaw/entry/main.py`）→ `process_user_input()` 先做输入分流（chitchat 或任务），闲聊直接 `_display_chitchat_reply`。
2. **任务意图**：`_analyze_intent_with_confirmation()` → `_analyze_intent()` → `_parse_intent_output()`，并经 `_confirm_intent()` 请用户确认。
3. **生成根 Agent 与工作区**：`_generate_root_agent()` 生成配置，`_create_workspace()` 建立工作区，`_build_root_task_text()` 组装任务文本。
4. **执行**：`_execute_root_agent()` → `scheduler.execute_task(task_id, agent_config=..., existing_config_path=...)`（`src/fractalclaw/scheduler/scheduler.py`）→ 根 Agent 的 `BaseAgent.run()`（`src/fractalclaw/agent/base.py`）。
5. **递归委派**：Agent 在 Plan 阶段决定是否委派（两阶段规划：LLM 决定是否委派与委派对象；代码构造完整计划）→ `DelegationGovernance`（`execution.py`）检查最大深度 5、委派预算 20、分支预算 6、指纹去重、无收益拆分 → 子 Agent 在隔离工作区中执行 → 结果经聚合回到父 Agent。（数值来源：`CLAUDE.md`；代码中的具体常量未逐一核对，见未验证事项）
6. **评估与重规划**：Evaluate → Reflect → Replan，最多 `max_replan_attempts` 轮。

`fractal task "..."` 走 `cli.py` 的 `execute_task`（`cli.py:251`），同样调用 `FractalClawApp`（`cli.py:270`）。

## 外部依赖

- **LLM 提供商**：OpenAI 兼容接口（除 Anthropic 外的所有提供商）；`.env` 中配置 `OPENAI_API_KEY`、`OPENAI_API_BASE`、`DEEPSEEK_API_KEY` 等，格式见 `.env.example`。（来源：`CLAUDE.md`、`pyproject.toml`）
- **搜索服务**：Tavily（`tavily-python`，工具 `tavily_search`）。
- **MCP 服务**：通过 `tools/mcp/` 客户端连接，配置见 `tools/mcp/config.py`。
- **文件系统**：`configs/agents/` 下运行时生成的 YAML（已被 `.gitignore` 忽略）；`workspace/`、`logs/`、`data/`、`output/` 为运行时目录，均被忽略。
- **WebSocket / Web 监控**：`fractal monitor --server` 与 `--web` 启动的本地服务。

## 未验证事项

- **根目录 `entry/` 与 `src/fractalclaw/entry/` 内容不同**：两者的 `cli.py`、`main.py`、`monitor*.py` 都有差异。安装包和测试只使用 `src/fractalclaw/entry/`（`cli.py` 第 247、270 行，`test_intent_recognition_flow_bug_condition.py` 第 54 行）。根目录 `entry/monitor_web.py:177` 仍用 `from entry.monitor_server import ...`，而 `src` 版已在提交 `601f374` 中改为包内绝对导入。根目录 `entry/` 是否为遗留副本、是否应删除，未确认。
- **`README.md` 指向的 `docs/ARCHITECTURE.md` 不在仓库中**（`docs/*` 被忽略，只保留了 `docs/SETUP.md`）。
- **根 Agent 的数值门禁**（深度 5、预算 20、分支 6）来自 `CLAUDE.md`，未逐一核对代码中的常量。
- **两阶段规划、波次并行、工作区冲突合并（requirements.txt、package.json）** 的实现细节只看了入口与类名，未逐行追踪。
- **`fractal` 命令的安装与可用性**未实测；`pip install -e` 未运行。
- **`ruff` 与 `mypy` 的基线**是 2026-12-05 的数字，2026-12-08 未重跑。
- **`cyberpunk-portfolio/` 与 Python 包的关系**：目录内没有引用 Python 代码，判断为独立子项目，未在代码中找到连接点。
- **`src/fractalclaw/content/` 的用途**（mcp、skills、memory 子目录）只看了 `__init__.py`，未确认其运行时作用。
