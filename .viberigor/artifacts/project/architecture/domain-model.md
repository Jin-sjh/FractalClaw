# 术语表

本表按代码中的命名整理。定义以代码为准，括号内为主要出处。与代码或 `README.md` 不一致的用法记在“易混淆的用法”。

## 核心术语

| 术语 | 定义 | 出处 |
|---|---|---|
| Agent | 树中的一个节点，运行 Plan-ReAct 循环（计划、执行、评估、反思、重规划）。每个节点都是完整的 `BaseAgent`。 | `agent/base.py` |
| 根 Agent（Root） | 执行树的顶层 Agent，由 `FractalClawApp` 生成配置并启动。 | `AgentRole.ROOT`；`src/fractalclaw/entry/main.py` 的 `_generate_root_agent` |
| 子 Agent（Child） | 由父 Agent 通过委派创建的 Agent。 | `agent/tree.py`；`agent/factory.py` |
| 角色（AgentRole） | Agent 的职能分类：ROOT、COORDINATOR（协调子任务）、WORKER（执行原子任务）、SPECIALIST（领域专家）。 | `agent/base.py` 的 `AgentRole`；`CLAUDE.md` 的说明 |
| 状态（AgentState） | Agent 的运行时状态：IDLE、PLANNING、THINKING、EXECUTING、DELEGATING、ERROR、STOPPED。 | `agent/base.py` 的 `AgentState` |
| Agent 树（AgentTree） | 所有 Agent 之间的父子关系。 | `agent/tree.py` |
| 委派（Delegation） | 父 Agent 为子任务创建子 Agent 的过程，受治理规则约束。 | `agent/execution.py` 的 `DelegationGovernance` |
| 委派上下文（DelegationContext） | 一次委派的深度、分支路径与指纹。 | `agent/base.py` |
| 委派治理（DelegationGovernance） | 决定一次委派是否允许的确定性规则：最大深度、预算、指纹去重、无收益拆分。 | `agent/execution.py` |
| 指纹（Fingerprint） | 对一次委派内容的标识，用于识别重复委派。 | `agent/execution.py` |
| 执行波次（Wave） | 一组无依赖冲突的子任务，同一波次内并行执行。 | `agent/execution.py` 的 `ExecutionWavePlan`、`PlanExecutionEngine` |
| 计划（Plan） | 一个 Agent 的任务集合，含依赖关系。 | `plan/` 的 `Plan`、`PlanManager` |
| 任务（Task） | 计划中的一个步骤，有优先级与状态。 | `plan/` 的 `Task`；`common/types.py` 的 `TaskPriority`、`TaskStatus` |
| 任务复杂度（TaskComplexity） | 任务的复杂度分级，用于选择模型。 | `common/types.py` |
| 任务结构（TaskStructure） | 任务的结构化描述，由代码构造，不由 LLM 生成。 | `common/types.py` |
| 两阶段规划 | 第一阶段由 LLM 决定是否委派与委派对象；第二阶段由代码构造完整计划。 | `README.md`；`CLAUDE.md` |
| Agent 配置（AgentConfig） | Agent 的静态配置：名称、角色、模型、工具、限制。子配置可继承父配置。 | `agent/base.py`；`agent/loader.py` |
| 配置文件（Agent YAML） | 保存 AgentConfig 的 YAML 文件，分为预置（`configs/basic_agents/`）和运行时生成（`configs/agents/`）。 | `configs/`；`agent/config_generator.py` |
| 工作区（Workspace） | 每个 Agent 的隔离目录，子 Agent 的输出回到父工作区。 | `scheduler/agent_workspace.py` |
| 工作文档（WorkDocument） | 工作区中的一份文档。 | `scheduler/agent_workspace.py` |
| 调度器（Scheduler） | 管理任务生命周期（创建、状态、执行）并实例化 Agent。 | `scheduler/scheduler.py` |
| 任务（Scheduler 中的 Task） | 调度器管理的顶层任务，与 Plan 中的 Task 不同。 | `scheduler/scheduler.py` |
| 模型路由（Model Router） | 按任务类型（推理、代码等）把请求映射到模型，由环境变量配置。 | `llm/model_router.py`；`.env.example` |
| 模型选择（Model Selector） | 按能力与价格从模型注册表中选模型。 | `llm/model_selector.py`；`configs/models.yaml` |
| 提供商（Provider） | 一个 LLM 服务的接入方式。除 Anthropic 外都走 OpenAI 兼容接口。 | `llm/provider_pool.py` |
| 熔断（Circuit Breaker） | LLM 引擎在连续失败后暂停调用的机制。 | `llm/engine.py` |
| 工具（Tool） | Agent 可以调用的能力，如读写文件、执行命令、搜索。 | `tools/base.py`；`tools/builtin/` |
| 工具调用（ToolCall） | 一次工具的调用请求与结果。 | `tools/` |
| 权限（Permission） | 决定某个工具在某个 Agent 下能否执行。 | `tools/permission.py` |
| 技能（Skill） | 可复用的 Agent 能力包，从目录加载。 | `tools/skills/` |
| MCP | Model Context Protocol，外部工具服务的协议。 | `tools/mcp/` |
| 记忆（Memory） | 按层存放的信息，层级见下。 | `memory/` |
| 工作记忆（Working Memory） | 当前任务中的短期信息。 | `memory/working_memory.py` |
| 会话记忆（Session） | 一次会话内的信息。 | `memory/session.py` |
| 每日日志（Daily Log） | 按天记录的 Markdown 日志。 | `memory/daily_log.py` |
| 全局存储（Global Store） | 跨会话保存的信息。 | `memory/global_store.py` |
| 记忆共享（Sharing） | 父子 Agent 之间共享记忆的机制。 | `memory/sharing.py` |
| 事件（FractalEvent） | 执行过程中的一条记录，写成 JSONL。 | `monitor/events.py` |
| 事件采集器（EventCollector） | 按任务收集事件并写入磁盘。 | `monitor/events.py` |
| 执行树（FractalTree） | 监控界面展示的 Agent 树结构。 | `monitor/fractal_tree.py` |

## 易混淆的用法

- **Task**：`plan/` 中的 Task 是 Agent 内部计划的步骤；`scheduler/` 中的 task 是调度器管理的顶层任务。两者不是同一个对象。
- **角色与状态**：`AgentRole` 描述 Agent 的职能（分类，不随运行变化）；`AgentState` 描述运行时状态（会变化）。
- **Plan 与 Wave**：Plan 是整个计划；Wave 是计划执行时的一个并行批次。
- **Workspace 与 Memory**：Workspace 是文件隔离目录，Memory 是信息存储层。两者都与 Agent 相关，但职责不同。
- **Agent 配置与 Agent 实例**：AgentConfig 是静态配置，Agent 是运行时实例。同一配置可能生成多个实例（待确认）。

## 待确认

- “Agent 配置可被多次实例化”的使用方式，未在本阶段逐一核对。
- `content/` 包中 skills、mcp、memory 子目录的运行时作用。
- 工作区冲突合并（`requirements.txt`、`package.json`）的实现位置。
