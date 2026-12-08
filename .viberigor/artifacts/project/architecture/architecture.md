# 架构

本文按 2026-12-08 的代码现状还原。每条结论附依据：文件中的 import 关系、类与函数定义、配置文件。无法从代码确认的标为“待确认”。

## 技术栈与选型

| 选择 | 理由 | 考虑过的其他方案 |
|---|---|---|
| Python ≥ 3.10，hatchling 打包，`src` 布局 | `pyproject.toml`；理由未在文档中说明 | 待确认 |
| LLM 接入：除 Anthropic 外统一用 OpenAI 兼容接口（`openai` 库） | `CLAUDE.md` 约定；`llm/provider_pool.py` 中 `anthropic` 有单独的默认地址 | 待确认 |
| CLI：Typer + prompt-toolkit + rich + questionary | `pyproject.toml` 依赖；`src/fractalclaw/entry/cli.py`、`main.py` | 待确认 |
| 配置：YAML（`configs/`）+ `.env` | `configs/settings.yaml`、`configs/models.yaml`；`.env.example` | 待确认 |
| 监控：WebSocket 服务 + 单页 Web 界面 | `src/fractalclaw/entry/monitor_server.py`、`monitor_web.py`；`monitor/events.py` 的 JSONL 事件 | 待确认 |
| 前端子项目：Vue 3 + Vite + Tailwind 4 | `cyberpunk-portfolio/package.json`；与 Python 包无代码依赖 | 待确认 |

## 模块

包的根是 `src/fractalclaw/`。下表的依赖按顶层子包的 import 语句统计（含相对导入），括号内为语句数。

| 模块 | 职责 | 依赖 | 对外提供 |
|---|---|---|---|
| `common` | 跨模块共享的枚举（`TaskPriority`、`TaskStatus`、`TaskComplexity`、`TaskStructure`） | 无 | 类型定义 |
| `llm` | LLM 引擎（熔断、重试）、提供商池、模型路由与选择、任务分类、响应解析 | `common`(2) | `LLMEngine`、`LLMConfig`、`ModelSelector`、`SmartModelSelector`、`TaskProfile` |
| `memory` | 分层记忆：工作记忆、会话、每日日志、全局存储、父子共享 | 无（叶子模块） | `MemoryManager`、`MemoryConfig`、`MemoryType` |
| `plan` | 计划与任务模型、依赖跟踪 | `common`(2) | `Plan`、`PlanManager`、`Task` |
| `tools` | 工具注册与执行、权限、内置工具、MCP 客户端、技能加载 | `llm`(1)，包内 | `ToolManager`、`ToolCall`、`ToolConfig`、`BaseTool`、`get_builtin_tools` |
| `monitor` | 事件采集（`EventCollector`）、事件类型、执行树 | `agent`(1)，仅在函数内延迟导入（`events.py:133`） | `EventCollector`、`FractalEvent`、`emit_event`、`emit_agent_event`、`FractalTree` |
| `agent` | Agent 抽象与 Plan-ReAct 循环、委派治理、执行波次、Agent 树、工厂、配置加载与校验、配置生成 | `llm`(19)、`tools`(10)、`plan`(3)、`common`(3)、`monitor`(2)、`memory`(2)、`scheduler`(2，均在函数内） | `Agent`、`BaseAgent`、`AgentConfig`、`AgentFactory`、`AgentTree`、`DelegationGovernance`、`PlanExecutionEngine` |
| `scheduler` | 任务生命周期（创建、状态、执行入口）、每个 Agent 的工作区隔离与文档 | `agent`(4)、`monitor`、`memory`、`llm`、`plan`、`tools`、`common` | `Scheduler.execute_task`、`AgentWorkspaceManager`、`WorkDocument` |
| `entry` | CLI 命令（`fractal config/run/task/list/monitor/workspace`）、交互式应用 `FractalClawApp`、监控服务启动 | `agent`(6)、`llm`(6)、`scheduler`(2)、包内 | 命令行 |
| `content` | 包内资源（mcp、skills、memory 目录） | 无 | 待确认 |
| `utils` | 空包（`__init__.py`） | 无 | 无 |

依赖方向：`common` 与 `memory` 处于最底层；`llm`、`plan` 只依赖 `common`；`tools` 依赖 `llm`；`agent` 位于中间，依赖上面几层；`scheduler` 依赖 `agent`；`entry` 在最顶层。`agent` 与 `scheduler` 之间有相互引用（`agent` 在函数内引用 `scheduler`；`scheduler` 在模块级引用 `agent`），`monitor` 与 `agent` 之间也有相互引用，其中一处是延迟导入。这两组循环依赖目前靠延迟导入避开，见“兼容约束”。

## 数据流

1. **输入**：用户在 REPL 中输入，或 `fractal task` 传入任务文本。`FractalClawApp` 先分类输入（闲聊或任务），再做意图分析并请用户确认（`src/fractalclaw/entry/main.py`）。
2. **根 Agent 配置**：`config_generator` 生成 YAML，写入工作区（`configs/agents/` 为运行时目录，已被忽略）。
3. **调度**：`Scheduler.execute_task` 创建事件采集器（`EventCollector`）、记录任务状态、实例化 Agent，交给 `BaseAgent.run`。
4. **Agent 循环**：Plan（LLM 决定是否委派）→ 代码构造计划 → 按执行波次并行执行（`PlanExecutionEngine`）→ 每个子任务经 `ToolManager` 调工具、经 `LLMEngine` 调模型 → Evaluate → Reflect → Replan。
5. **委派**：`DelegationGovernance` 决定是否允许新的子 Agent（深度、预算、指纹去重、无收益拆分），`AgentFactory` 创建子 Agent，子 Agent 在自己的工作区执行。
6. **聚合**：子 Agent 的输出回到父 Agent；冲突合并（如 `requirements.txt`、`package.json`）由 `scheduler/agent_workspace.py` 或 Agent 侧完成，具体位置待确认。
7. **记忆**：`MemoryManager` 在工作记忆、会话、每日日志和全局存储之间读写；父子 Agent 之间经 `memory/sharing.py` 共享。
8. **事件与监控**：各层通过 `emit_event`、`emit_agent_event` 写事件，`EventCollector` 按任务写 JSONL；`monitor_server` 读取并经 WebSocket 推送，`monitor_web` 展示执行树。

## 实体与关系

- **Agent**（`agent/base.py`）：有 `AgentRole`（ROOT、COORDINATOR、WORKER、SPECIALIST）和 `AgentState`（IDLE、PLANNING、THINKING、EXECUTING、DELEGATING、ERROR、STOPPED）。
- **AgentTree**（`agent/tree.py`）：父子关系树。一个 Agent 有零或多个子 Agent，子 Agent 只有一个父。
- **AgentConfig**（`agent/base.py`）：Agent 的静态配置（名称、角色、模型、工具、限制），由 `loader.py` 从 YAML 读取，子配置继承父配置合并。
- **Plan / Task**（`plan/`）：一个 Plan 含多个 Task，Task 之间有依赖；`ExecutionWavePlan` 把无依赖冲突的 Task 放进同一波次（`agent/execution.py`）。
- **DelegationContext**（`agent/base.py`）：一次委派的上下文，记录深度、分支路径、指纹。
- **Workspace / WorkDocument**（`scheduler/agent_workspace.py`）：每个 Agent 一个隔离工作区，WorkDocument 是工作区内的文档。
- **MemoryType**（`memory/models.py`）与 `MemoryManager`：记忆按层存放。
- **FractalEvent / EventCollector**（`monitor/events.py`）：事件与采集器。

## 接口契约

| 接口 | 形式 | 说明 | 是否被外部依赖 |
|---|---|---|---|
| `fractal config` | 命令行 | 交互式配置向导 | 是（用户文档 `README.md`） |
| `fractal run` | 命令行 | 交互式 REPL | 是 |
| `fractal task "<text>"` | 命令行 | 单次执行；失败时以退出码 1 结束（`cli.py:235, 241, 245, 265`） | 是 |
| `fractal list` | 命令行 | 列出可用 Agent | 是 |
| `fractal monitor --server --port 8765` / `--web --web-port 8080` | 命令行 + WebSocket / HTTP | 监控服务 | 是 |
| `fractal workspace` | 命令行 | 显示工作区信息 | 是 |
| `configs/settings.yaml`、`configs/models.yaml` | YAML 文件 | 全局设置与模型注册表；`max_depth: 5` 等键被代码读取 | 是（用户可编辑） |
| `configs/basic_agents/*.yaml`、运行时 `configs/agents/*.yaml` | YAML 文件 | Agent 配置，格式由 `loader.py`、`config_validator.py` 校验 | 是 |
| `.env` 变量 | 环境变量 | `OPENAI_API_KEY`、`OPENAI_API_BASE`、`MODEL_*` 等（`model_router.py`） | 是 |
| 监控事件 | JSONL 文件 + WebSocket | `FractalEvent.to_jsonl()`；`monitor_server` 推送 | 是（Web 界面依赖） |
| MCP 工具 | MCP 协议 | 经 `tools/mcp/client.py` 连接外部服务 | 是 |

上表的 CLI 退出码只确认了 `cli.py` 中的 `typer.Exit(1)`，其他退出码未逐一核对。

## 工程约定

- 目录结构：`src/fractalclaw/` 为包；`tests/` 为测试；`configs/` 为配置。根目录的旧副本 `entry/` 已于 2026-12-08 删除。
- 构建与测试命令：见 `.viberigor/artifacts/project/context/overview.md`。
- 代码风格：ruff（行宽 100，规则 E/F/I/N/W）与 mypy strict 配置在 `pyproject.toml`；当前基线失败较多，不作门禁。
- 代码注释与界面文案混用中英文（`CLAUDE.md`）。

## 测试策略

- 单元与集成测试：`tests/` 下 11 个文件，pytest + pytest-asyncio（`asyncio_mode = "auto"`）。
- 测试前由 `conftest.py` 生成 4 个 fixture Agent YAML，结束后清理。
- 已覆盖的主题（从文件名推断）：工厂、加载器、配置生成与校验、递归执行、输出聚合、意图识别流程、任务结构。文件名中的 `bug_condition` 与 `preservation` 指向一种“复现缺陷 / 保持行为”的测试方法，具体断言待确认。
- 没有 CI，没有 Hook；测试只能手动运行。
- 监控界面、Web 页面、真实 LLM 调用未由自动测试覆盖，靠手动运行。

## 兼容约束与已确认的决策

- **必须保持的行为**：
  - `max_depth`（`configs/settings.yaml`，值 5）是委派深度上限。
  - 配置文件的键名与 YAML 结构被 `loader.py` 与 `config_validator.py` 读取，改动需同步校验。
  - 监控事件的 JSONL 字段被 `monitor_web` 使用。
  - `fractal` 命令入口指向 `fractalclaw.entry.cli:main`（`pyproject.toml`）。
- **委派预算与分支预算**：默认值 20 与 6 定义在 `plan/manager.py` 的 `PlanConfig`（174–175 行）。`agent/factory.py` 从 `planning` 配置段读取 `max_total_delegations` 与 `max_branch_delegations`，`configs/settings.yaml` 未列出这两项，因此使用默认值。`agent/base.py` 的 `DelegationContext` 也有同名默认值（212–213 行），用于没有 `plan_config` 的情况。
- **循环依赖**：`agent` ↔ `scheduler`、`agent` ↔ `monitor` 存在相互引用，目前靠延迟导入避开。改动这些导入时需要确认不会引入循环。
- **根目录 `entry/` 旧副本**：已于 2026-12-08 删除。
- **ADR**：未找到可确认的重要历史决策，本阶段不写 ADR。
