# Design

## Context

**代码现状**（已对照代码核实）

- 根节点的主循环是 `BaseAgent._run_loop`（`agent/base.py:1977`）：规划 → 执行 → 评估 → 反思 → 整体重规划。规划分两阶段：`_plan_phase1` 让模型只决定是否委派、派生哪些 Agent，`_plan_phase2_build` 用代码补全计划，结构字段是常量，没有依赖、产物和验收信息。
- 子节点由 `_create_subagent`（`base.py:498`）经 `AgentFactory.create_runtime_child` 生成：每个子节点先用模型生成一份配置，再按 `SmartModelSelector` 选模型。子节点的提供方直接沿用父节点的 `_provider`，一次运行只有一个提供方。工厂给节点注册工具走 `_configure_agent` / `_register_tools`（`factory.py:173`、`240`），按传入的工具定义列表注册；`ToolConfig` 本身没有工具白名单字段。
- `_plan` 不读 `enable_planning`；只有 `context.depth >= plan_config.max_depth` 时直接返回自己执行、不调用模型（`base.py:885`）。即便如此，`_run_loop` 之后还会调用模型做评估、反思，失败时整体重规划。
- 波次调度在 `PlanExecutionEngine.execute`（`agent/execution.py:319`），与 `DelegationGovernance` 的预算、指纹、无收益拆分规则耦合在一起。
- 聚合在 `_aggregate_child_outputs`（`base.py:2102`）：把子工作区的文件按时间取舍合并进父工作区，另有 `requirements.txt`、`package.json` 的合并逻辑。
- `LLMEngine` 有 `set_provider_pool`（`llm/engine.py:188`），但代码库里没有任何调用方；`LLMConfig.response_format` 是引擎级配置，会原样传给 OpenAI 兼容接口（`engine.py:634`），`chat` 不能按单次调用覆盖。`ProviderPool.get_provider(name)` 只按环境变量新建实例并缓存，没有注册接口。实验层的 `_make_provider`（`experiments/baseline.py:35`）每次构造根节点时新建一个池，只取一个提供方。
- 监控的 `EventCollector` 读 JSONL 时，不认识的 `event_type` 整行跳过（`monitor/events.py:270`）；`trace_cli` 按类型过滤。
- `_execute_self` 用完迭代次数时 `success=not has_failed_tools and loop_error is None`，`_LOOP_STOP_ERRORS` 不含 `max_iterations`（I-007）。
- 配置由 `agent/loader.py` 合并 `configs/settings.yaml`，已有 `planning` 等配置段的读取方式。依赖里已有 `pydantic>=2.0`。
- 实验层的验收条件（文件存在且匹配正则、在产物目录运行命令看退出码）在 `experiments/harness/taskset.py`。`experiments/` 在包外，包内代码不能依赖它。

**提供方的实际能力**（官方文档，2026-12-14 查阅）

- DeepSeek：`response_format.type` 只接受 `text` 和 `json_object`，不支持 `json_schema`；提示词里必须出现 "json" 并给出示例；非 JSON 的输出会被替换成空白，`content` 可能为空而 `finish_reason` 为 `stop`。文档没有说明 JSON 模式与思考模式能否同时使用。
- Ollama：`/v1/chat/completions` 支持 `response_format` 和 JSON 模式。本需求的执行者不需要结构化输出（见决策 3），所以不依赖它。
- CP1 中本机实测：qwen2.5-coder 系列在 Ollama 上不产生原生工具调用；qwen2.5 7B（`qwen2.5-32k:7b`）可以。

**归档经验**（`.viberigor/changes/archive/2026-12-11-small-model-delegation-harness/knowledge.md`，modules 含 agent、llm、experiments）

- 脚本化模型会忽略请求参数。本需求里“发给规划者的 `response_format`”“升级后的执行者对话里没有小模型的历史”“执行者拿到的工具集”都属于“发给模型什么”，测试一律断言请求内容，不只断言结果。
- 判断是否继续依据本轮回复本身，不依据会被后续写入改变的共享状态。`v2` 编排的状态（波次、尝试次数、通过的产物）放在编排对象自己的字段里，不复用 `_iteration`、`_replan_count` 这类被 `legacy` 循环改写的成员。
- 入口新增对可选成员的访问前先判空（`scheduler`、`workspace_manager` 可以为 `None`）。
- 需要真实模型的验收要在开工时确认密钥、模型和费用上限：DeepSeek 密钥、本机 Ollama 和 `qwen2.5-32k:7b` 已就绪，C 组费用上限在任务 9 开跑前请用户确认。

## Goals / Non-Goals

**Goals:**

- `harness.protocol: v2` 时，根节点用强模型产出带依赖、类型、产物、验收的计划，代码校验通过后按波次派发给按类型生成的执行者。
- 执行者按类型落在指定档位的模型上，同一次运行里强模型和小模型可以来自不同提供方。
- 子任务的结果由框架确定性地验收；不通过时按三级修复，任一级通过即停。
- 只合并通过验收、声明过的产物；上下游通过根工作区交接。
- `v2` 路径上节点如实报告用完迭代次数（I-007）。
- 追踪和实验汇总给出 CP2 需要的指标；实验层能跑 C 组。

**Non-Goals:**

- 不改 `legacy` 路径的任何行为，不拆分 `BaseAgent.run`。
- 不做模型判定的验收、修复后三级、合并型产物、深度 2 以上、授权对象与目录分区、记忆分层、全局调度、节点重放。
- 不把实验层的验收代码搬进包里；包内的验收是独立实现。
- 不处理 I-005、I-008，不处理 ruff、mypy 的历史失败。

## Impact Analysis

- **Direct changes**:
  - 新增包 `src/fractalclaw/orchestration/`（不叫 `harness`，避免与 `experiments/harness` 混淆）：`protocol.py`（三种结构和计划校验）、`catalog.py`（类型目录加载与选择）、`verify.py`（确定性验收）、`providers.py`（档位到模型、模型到提供方的解析器）、`orchestrator.py`（`v2` 编排：规划、波次、修复、聚合）。
  - `agent/base.py`，四处入口：`_run_loop` 开头按配置分流到 `v2` 编排（只对根节点，函数内延迟导入）；新增 `run_as_executor`（执行者的单步运行，见决策 4）；`_create_subagent` 对执行者拒绝派生并发出违规事件；`_execute_self` 结尾按新配置项处理 I-007。
  - `agent/base.py` 的 `AgentConfig` 新增两个字段：`harness_role`（`None` 或 `executor`，以及档位 `harness_tier`）和 `iteration_limit_is_failure`（默认 `False`）。
  - `agent/factory.py`：新增 `create_executor`，按类型定义构造执行者（配置、工具、模型、提供方、工作区），复用 `_configure_agent` 注册工具。
  - `agent/loader.py`：读取新的 `harness` 配置段。
  - `monitor/events.py`：新增事件类型；`v2` 节点的 `llm_call` 事件元数据带上 `harness_role` 和 `harness_tier`。
  - `configs/settings.yaml`：新增 `harness` 段；新增目录 `configs/agent_types/`（三个类型加通用执行者，四个 YAML）。
  - `experiments/harness/groups.py`、`runner.py`、`metrics.py`，`experiments/groups.yaml`（新增 C 组）。
- **Upstream / downstream and interfaces**:
  - 入口 `FractalClawApp`、调度器 `TaskScheduler`、CLI 不改；它们构造的根节点在 `harness.protocol` 为 `legacy` 时走原路径。
  - 监控事件 JSONL 只新增事件类型和字段。本版本的 `EventCollector` 认识新类型；旧版本读新文件会跳过这些行（现有行为），不报错。`trace_cli summary` 的用量合计按 `llm_call` 事件计算，`v2` 的执行者调用同样发出 `llm_call`，合计不受影响。
  - `ProviderPool` 接口不变，由新的解析器在一次运行内持有一个实例供多个节点共用。实验层 `v2` 组不再走 `_make_provider` 的单提供方，改由解析器按模型条目取提供方。
  - 实验结果 JSON 新增字段，旧结果文件缺字段时汇总按缺失处理。
- **Existing data and state**: 不迁移数据。新增的配置键都有默认值；`configs/agent_types/` 随仓库提交。CP1 的结果文件不改。

## Decisions

### 1. `v2` 编排放在独立的包里，从 `_run_loop` 入口分流

`harness.protocol` 为 `v2` 且当前节点是根节点（`context.parent_id is None`）时，`_run_loop` 在初始化记忆之后把控制交给 `orchestration.orchestrator.V2Orchestrator.run(agent, context)`，返回值就是根节点的 `AgentResult`。`legacy` 路径的代码一行不动。

依赖方向：`orchestration` 依赖 `agent`（使用 `BaseAgent`、`AgentFactory` 的公开方法），`agent/base.py` 只在 `_run_loop` 的分流处于函数内延迟导入 `orchestration.orchestrator`，模块加载时没有循环导入。

- **为什么**：`_run_loop` 的评估、反思、整体重规划和 `PlanExecutionEngine` 的治理规则都是 `legacy` 语义，`v2` 用验收和修复取代它们。在原循环里加分支会让两条路径互相牵连，`legacy` 的回归风险最大。
- **备选**：继承 `BaseAgent` 写 `V2Agent`。入口、调度器、工厂都按 `BaseAgent` 构造根节点，换类要改多处构造点，而且执行者仍是普通节点。不采用。

### 2. 计划由强模型用 JSON 模式给出，代码用 pydantic 校验

- 规划请求设 `response_format={"type": "json_object"}`，提示词包含 "json" 字样、计划的字段说明和一个完整示例、类型目录的类型清单、根工作区现有文件清单。
- 规划用一个单独的 `LLMEngine`：复制根节点的 `LLMConfig` 并加上 `response_format`，使用根节点的提供方和运行上下文（用量照常记入账本和追踪，节点标识为根节点）。每次规划尝试都是新对话（系统提示 + 任务与上一次的错误原因），不在两次尝试之间累积历史。根节点自己的引擎不带 `response_format`，所以计划退回后的自己执行不受 JSON 模式影响。
- 计划结构（`protocol_version: 1`）：`interface_contract`（字符串）和 `subtasks` 列表；每个子任务有 `id`、`type`、`goal`、`depends_on`、`outputs`（相对路径列表）、`checks`（验收条件列表）。
- 验收条件三种：`{"kind": "exists", "path"}`、`{"kind": "matches", "path", "pattern"}`（格式检查，正则）、`{"kind": "command", "command", "timeout"}`。
- 每个子任务的 `outputs` 至少一个，框架为每个输出自动加一条 `exists` 检查（这就是类型的 `default_checks`）；规划者写的 `checks` 至少要有一条 `matches` 或 `command`，只有 `exists` 的子任务判为不合法，避免验收流于形式。
- 校验（全部由代码做）：JSON 可解析且符合模式；`type` 在目录中；`depends_on` 引用存在且无环；没有依赖关系（直接或传递）的子任务之间 `outputs` 不重叠；检查数量满足上一条；每条 `checks` 可执行：路径是工作区内的相对路径、正则能编译、命令能被拆成参数列表且可执行文件在白名单内（`python`、`pytest`、`node`、`npm` 的测试类子命令，白名单放配置）。
- 不合法：把全部错误原因写进下一次规划请求重试一次；内容为空也算不合法。第二次仍不合法，发出现有的 `fallback` 事件（新增子类型常量 `plan_validation_failed`，与现有的 `FALLBACK_PLAN_PARSE_FAILED` 写法一致），根节点按 `legacy` 的自己执行（`_plan_self_execution` + `_execute_self`，`iteration_limit_is_failure=True`）完成任务。
- **为什么**：DeepSeek 不支持 `json_schema`，只能用 JSON 模式加代码校验；pydantic 已在依赖里。命令白名单限制规划者写出任意命令（见风险）。
- **备选**：让模型自由文本输出再抽取 JSON，失败率更高；用工具调用承载计划，DeepSeek 思考模式不允许强制指定工具（`tool_choice` 为具名工具时返回 400），无法保证一定产出计划。

### 3. 任务说明由代码渲染，节点报告由代码生成

- 任务说明 = 类型的固定模板 + 子任务字段的固定渲染（目标、要产出的文件、验收条件原文、接口约定、上游产物清单）。派生执行者不调用模型。
- 节点报告不让执行者写结构化输出，由框架在执行者结束后生成：状态（来自终止原因和 `success`）、产物清单（执行者工作区中声明路径的实际存在情况）、执行者的最终回复（作为结论）、受阻原因（终止原因不是“给出答案”时）。
- **为什么**：CP1 显示小模型连原生工具调用的格式都可能不稳；再要求它输出一份 JSON 报告会增加一个失败点，而报告里的事实（文件在不在、为什么结束）框架自己就知道。
- **备选**：执行者调用一个“提交报告”工具。属于设计中的“提交工具”，已推到 M3 以后。

### 4. 类型目录与模型档位

- `configs/agent_types/<type_id>.yaml`，每个文件一个类型：`id`、`version`、`protocol_version`、`prompt_template`、`tools`（工具名列表）、`tier`（`small` 或 `strong`）、`default_checks`、`max_iterations`。起步四个：
  - `code_write`：编写新文件；工具 `read`、`write`、`edit`、`bash`、`find_files`；档位 `small`。
  - `code_modify`：修改已有文件；工具同上；档位 `small`。
  - `research`：检索调研，产出文档或 JSON；工具 `read`、`write`、`search`、`find_files`；档位 `small`。
  - `generic`：通用执行者，模板通用；工具为上面的并集；档位 `strong`；每次使用发出 `generic_executor_used` 事件。
- 档位到模型：`harness.models.strong` 和 `harness.models.small`，值为 `configs/models.yaml` 的模型标识；未设置时 `strong` 取根节点的模型，`small` 取 `strong`（相当于全部用强模型），并在运行开始时发出一条配置事件说明。
- **提供方解析器**（`orchestration/providers.py` 的 `ProviderResolver`）：
  - 持有一个 `ProviderPool` 和一张“模型标识 → 提供方实例”的覆盖表。`resolve(model_id)` 先查覆盖表，再按 `models.yaml` 中该模型条目的 `provider` 字段从池中取。条目不存在或提供方不可用时报配置错误，运行以“失败”结束，不悄悄退回默认提供方。
  - 由谁创建：`V2Orchestrator` 构造时接受一个解析器；没有传入时自己用 `configs/models.yaml` 和新建的 `ProviderPool` 创建。根节点只有一个解析器，所有执行者共用。
  - 根节点（规划者）的提供方：保持入口交给它的提供方，并以根节点的模型标识登记进覆盖表，这样“升级”“接手”用到的强模型与规划者是同一个提供方实例。
  - 测试：用覆盖表注册两个脚本化提供方（分别对应强、弱两个模型标识），不经环境变量。实验层：`v2` 组的根节点提供方也按模型条目取（不读 `DEFAULT_PROVIDER`），执行者由同一个解析器解析。
- **执行者的构造**：`AgentFactory.create_executor(type_def, model_id, provider, workspace, brief)` 构造一个 `BaseAgent`：
  - `harness_role=executor`、`harness_tier` 为类型档位或升级后的档位、`iteration_limit_is_failure=True`、`max_iterations` 取类型的值（默认 20）；
  - `plan_config.max_depth=0`；
  - 工具只注册类型声明的工具（用工厂现有的 `_configure_agent` 按工具定义列表注册，不改 `ToolConfig`）；
  - 不调用配置生成，不经 `SmartModelSelector`。
- **执行者的运行**：编排调用新增的 `BaseAgent.run_as_executor(context, brief)`。它初始化记忆、设置类型模板为系统提示，把任务说明作为唯一一步交给 `_execute_self`，发出 `node_finished`，返回结果；不调用 `_plan`，不做评估、反思和重规划。不复用 `run()`：`run()` 即使在深度 0 下也会调用模型做评估和反思，失败时还会整体重规划，这些都与“框架验收、三级修复”冲突。
- **禁止派生**：`_create_subagent` 检查到 `harness_role == executor` 时不派生，发出 `protocol_violation` 事件并返回错误。执行者没有派生用的工具，`run_as_executor` 又不经过规划，正常运行走不到这里；这道检查防的是以后的改动绕过上面两条。验收条件 4 的测试直接对执行者调用 `_create_subagent`，并另测执行者运行一次后没有子节点、没有配置生成调用。
- **为什么**：执行者的模型由目录决定、不走 `SmartModelSelector` 和配置生成，结果才可统计、可复现；按模型条目取提供方是同一次运行混用 DeepSeek 与 Ollama 的最小改动。`max_iterations` 默认 20：CP1 中 10 次迭代是 A、L 组的主要瓶颈。
- **备选**：沿用 `create_runtime_child` 的配置生成。每个子节点多两次模型调用，输出空间不受控，正是 M2 要替换的东西。

### 5. 波次、验收与修复

- 波次：按依赖做拓扑分层，同层并行，并发数上限 `harness.max_parallel`（默认 2；本机小模型的实验设 1，避免 CPU 上互相拖慢）。依赖的上游最终未通过时，下游标为“上游失败”跳过，不派发。
- 工作区：每次尝试新建一个执行者工作区，把根工作区当时的全部文件（不含 `.monitor/` 等框架目录）复制进去，再写入 `interface_contract`（`CONTRACT.md`）。根工作区里有任务的原始文件，也有前面波次合并进来的上游产物，所以 `code_modify` 有东西可改，下游也拿得到上游的结果。同一子任务的每次尝试都从同一份根工作区快照开始（同一波次内根工作区不变），“升级时重置到任务开始时的状态”自然成立，不需要额外的快照机制。
- 验收（`orchestration/verify.py`）：在执行者工作区里依次执行子任务的 `checks`，命令检查用参数列表启动子进程（不经 shell），带超时，超时后结束整个进程树（复用 `bash` 工具已验证过的做法），子进程环境去掉名称匹配密钥模式的变量。全部通过才算通过。执行者自己的 `success` 不参与判定，但记进节点报告。
- 修复：
  1. 同模型重试，最多 `harness.retry_limit` 次（默认 1）。新工作区、新对话；任务说明末尾附上一次验收失败的检查项和输出摘要。
  2. 升级：同类型、换 `strong` 档位的模型。新工作区、新对话，不附小模型的任何历史和失败信息。
  3. 接手：`generic` 类型、强模型，任务说明附完整计划、接口约定和最近一次验收失败的信息。
  任一级通过即停止。三级都不通过，子任务最终失败。档位本来就是 `strong` 的子任务（如 `generic`）跳过第 2 级。
- **对“根节点接手”的解释**：提案写的是“根节点用强模型接手”。实现为以根节点的身份、根节点的模型和全部计划上下文新起一个节点来做（不在根节点自己的对话里继续，因为那段对话只有规划，接着做会让规划请求的 JSON 模式和工具调用混在一起，且工作区需要隔离以便验收）。它与第 2 级的区别是：通用模板、全部工具、看得到整份计划和失败原因。对强档位的子任务，第 1 级（同为强模型、只附失败信息）和第 3 级相近，区别仅在上下文，接受这一点。
- 每次尝试发出 `task_verified` 事件（子任务、第几级、通过与否、每条检查的结果）；进入第 2、3 级时发出 `repair_escalated` 事件。
- 所有尝试都受全树账本和硬上限约束，超限时按现有语义以“超出预算”结束整个运行。
- **为什么**：三级是用户划定的范围；“每次尝试一个新工作区”把重试、升级、接手统一成同一个动作，实现最简单，也满足设计里“强模型的轨迹不带小模型失败的上下文”。重试附失败信息、升级不附：重试是给同一个模型改正的机会，升级要得到强模型的独立轨迹（M3 以后用于对比和训练数据）。
- **备选**：在原工作区上继续修。工作区里残留小模型写坏的文件，升级的轨迹就不独立。不采用。

### 6. 聚合

- 一个波次全部结束后，对每个最终通过的子任务，把它声明的 `outputs` 从通过的那次尝试的工作区复制进根工作区；未声明的文件不复制；未通过的子任务什么都不复制。
- 同一波次内的子任务没有依赖关系，校验已保证路径不重叠，复制不会冲突；若仍出现同一路径（理论上不可达），记 `protocol_violation`，保留先完成的一个。跨波次时下游后复制，覆盖上游的同一路径，即“按依赖顺序覆盖”。
- 不调用 `_aggregate_child_outputs`，不做 `requirements.txt`、`package.json` 的片段合并（合并型产物推后）。
- 运行结果：所有子任务通过为成功；否则失败，`error` 写明失败的子任务。根节点的 `output` 为各子任务结论的拼接。

### 7. I-007 的修复方式

`_execute_self` 结尾：`iteration_limit_is_failure` 为真且终止原因是 `max_iterations` 时，`success=False`，`error` 写明“达到迭代上限”。`v2` 的执行者和根节点的自己执行（计划退回时）都设这个字段为真。默认 `False`，`legacy` 路径不受影响，`TestMainLoop::test_max_iterations` 不改。

- **为什么**：用户选择至少在 `v2` 上生效；用配置字段而不是判断 `harness.protocol`，测试可以直接构造节点验证，且以后要在 `legacy` 上启用只需改默认值。

### 8. 追踪事件与实验层

- 新增事件类型：`plan_validated`（是否通过、第几次、错误原因、子任务数）、`task_verified`、`repair_escalated`、`generic_executor_used`、`protocol_violation`。计划退回用现有的 `fallback` 类型加子类型（决策 2）。字段沿用现有事件的公共字段（`task_id`、`agent_id`、`depth`、`branch_path`）。
- `v2` 节点的 `llm_call` 事件元数据新增 `harness_role`（`planner` 表示根节点的规划调用，`executor`）和 `harness_tier`（`strong`、`small`）。规划者用单独的引擎（决策 2），它的调用标为 `planner`。
- 对照组新增可选字段：`protocol`（`legacy` 默认、`v2`）、`executor_model_role`（`v2` 时执行者 `small` 档位用的模型角色）、`max_parallel`。`model_role` 在 `v2` 下是规划者和 `strong` 档位的模型。`v2` 组不使用 `provider` 字段，提供方按模型条目解析。
- 新增 C 组：`protocol: v2`、`model_role: strong`、`executor_model_role: small`、`max_parallel: 1`，硬上限按“强模型部分”设 `max_cost`，时间上限 3600 秒（同 B 组，本机 CPU）。
- 汇总新增指标（只对有对应事件的运行计算，其他组显示为“-”）：
  - 小模型承担的 token 占比：`harness_tier == small` 的 `llm_call` 的输入加输出 token，除以全部 `llm_call` 的 token。升级后、接手时用强模型的调用都算强模型，不算给小模型。提案第 11 条已同步改为这个名称（总体设计的指标表也是这个名称）。
  - 升级触发率：进入第 2 级的子任务占全部派发子任务的比例；另列接手率（进入第 3 级）。
  - 通用执行者使用率、计划校验失败率（第一次规划不合法的运行占比）、违规数。

## Compatibility

- **默认不变**：`harness.protocol` 默认 `legacy`。不设置时没有任何代码路径进入 `orchestration/`。`AgentConfig` 的两个新字段默认值保持现有行为。
- **兼容窗口**：本需求起 `v2` 可以手动开启试用；`legacy` 保留，是默认值，也是实验对照组 L 和出问题时的回退路径。默认值何时切到 `v2` 由 M4 另行决定（总体设计 CP4），本需求不改。
- **迁移顺序**（对应 `tasks.md` 的分组）：
  1. 配置与开关、I-007 字段（不接任何新路径，`legacy` 全部测试通过）。
  2. 协议结构与计划校验、类型目录、档位解析（纯函数和加载代码，单独可测）。
  3. 编排：规划、派发执行者、验收、修复、聚合，接入 `_run_loop` 分流。
  4. 追踪事件。
  5. 实验层：对照组字段、C 组、指标；脚本化模型上的集成检查。
  6. 真实模型的 C 组试跑（人工验收）。
- **停止条件**（出现任一项即停下，回阶段 2 或询问用户）：
  - 第 1、3 步之后 `legacy` 路径有任何原有测试失败，且不能在不改 `legacy` 行为的前提下修好。
  - DeepSeek 的 JSON 模式在思考模式下不可用（空内容或报错），且关闭思考模式也不能稳定拿到合法计划。
  - 同一次运行混用两家提供方需要改动 `LLMEngine` 或 `ProviderPool` 的对外接口。
  - 真实模型试跑中，计划校验在多数任务上两次都失败（说明协议过重，对应 CP2 的“规划协议需要简化”）。
- **监控与实验结果**：只新增事件类型和字段；旧结果文件仍能被汇总和对比命令读取。

## Regression Scope

- `pytest tests/ -q` 全部（基线 381 passed）。重点：`test_agent_loop.py`（`_execute_self` 的改动）、委派与聚合相关测试（`legacy` 分流不受影响）、`test_experiments.py`（对照组加载与指标汇总，A、B、L 的配置写法）。
- 对 CP1 的三个结果文件运行汇总和对比命令，输出与改动前一致。
- 用脚本化模型分别以 `legacy` 和 `v2` 跑同一个小任务（总体设计的回归要求“M2 之后在两条路径上各跑一次同一任务”）。
- ruff、mypy 的失败数不高于基线（1077、374）。

## Rollback

- 运行时回退：把 `harness.protocol` 设回 `legacy`（或删掉该键），立即回到原路径，不需要改代码。
- 代码回退：本需求的提交只新增 `orchestration/` 包、配置、事件类型和工厂方法，并在 `base.py` 加四处入口与两个字段；按提交逆序 `git revert` 即可。不涉及数据库、生产数据或外部系统状态，没有需要备份恢复的数据。
- 实验结果在 gitignore 的 `experiments/results/` 下，回退不影响。

## Checkpoints

L4 任务在下列位置停下，请用户确认后再继续，每处留一个可恢复的提交：

1. **CK1：开关与 I-007**（迁移顺序第 1 步完成）。证据：`legacy` 全部测试通过；I-007 的新测试通过。
2. **CK2：协议与目录**（第 2 步完成）。证据：四条计划校验各一个测试；类型目录加载与档位解析的测试；请用户看一眼四个类型的提示词模板。
3. **CK3：编排可用**（第 3、4 步完成）。证据：脚本化模型上 `v2` 端到端测试（验收条件 2–10）通过；`legacy` 回归通过。
4. **CK4：真实模型试跑前**（第 5 步完成）。证据：C 组在脚本化模型上的集成检查通过。此处请用户确认 C 组的费用上限，再开跑。

## Risks / Trade-offs

- [规划者写的验收命令可以执行任意程序] → 命令可执行文件白名单、参数列表启动不经 shell、超时与进程树结束、子进程环境去掉密钥；命令只在执行者自己的工作区运行。残余风险与现有 `bash` 工具相当，沙箱在 M4。
- [DeepSeek JSON 模式与思考模式能否同时使用，文档没写] → 实现时先在脚本化模型上完成；任务 9 开跑前用一次真实规划调用确认（费用约 0.01 美元，包含在 C 组预算里）；不可用时按停止条件处理，备选是对规划请求关闭思考模式。
- [小模型在执行者模板下仍然大多失败，C 组成功率主要来自升级和接手] → 这正是 CP2 要看的数据；汇总里单列升级触发率和执行者 token 占比，避免把强模型的功劳算到小模型头上。
- [本机 CPU 上并行执行者互相拖慢，触发时间上限] → C 组 `max_parallel: 1`，时间上限 3600 秒，与 B 组一致。
- [同一次运行共用 `ProviderPool`，提供方实例在节点间共享] → `OpenAICompatibleProvider` 每次调用无状态（客户端可并发使用），熔断器在 `LLMEngine` 内按节点各自持有，不共享。
- [新包与 `base.py` 之间的耦合] → 编排只通过 `BaseAgent` 的公开方法（含新增的 `run_as_executor`）和工厂的 `create_executor` 使用节点；为此在 `base.py` 加的入口限定为分流、`run_as_executor`、违规检查、I-007 四处。
- [JSON 模式的空内容] → 算作计划不合法，走重试与退回，不会卡住。

## Open Questions

- 命令白名单的初始内容（是否包含 `node`、`npm test`）可在实现任务 2 时按 v2 任务集用到的命令确定，不影响规格和任务划分。
- `research` 类型的默认验收（JSON 可解析还是正则匹配）可在写类型文件时按 v2 任务集的调研题确定。
