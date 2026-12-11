# Tasks

本清单覆盖 M0（第 1 到 7 组）和 M1（第 8、9 组）。第 10 组是需要真实模型的集成检查。检查点 CP0 在第 7 组和任务 10.1 完成后，CP1 在任务 10.2 完成后。

全部验证都以 `pytest tests/ -q` 全量通过收尾（现有 147 个测试无一删除或跳过）；下面的 `Verify` 只写本任务特有的命令。改 `src/fractalclaw/agent/` 前读 `.viberigor/rules/scopes/agent.md`，改 `src/fractalclaw/llm/` 前读 `.viberigor/rules/scopes/llm.md`。新增的代码遵守依赖方向：`common` 不导入任何上层包，`llm` 和 `tools` 通过回调上报事件，不导入 `monitor` 和 `agent`。

实现上的几项约定（规格之外、跨任务共用）：

- **运行上下文**：`common` 中新增 `RunContext`，一次运行一个，持有运行标识、取消令牌、资源账本、模型价格表和"本运行已记录过的审计项"。根节点从 `Scheduler` 得到它（没有时在 `run` 开始处新建），经 `AgentContext.metadata["run_context"]` 传给子节点。`LLMEngine` 和 `ToolManager` 各通过一个 `set_run_context(run_context, node_id)` 方法拿到它。
- **停止信号**：取消和超出预算分别以 `RunCancelled`、`BudgetExceeded` 两个异常（定义在 `common`）从检查点抛出，`BaseAgent.run` 单独捕获，不进入重规划，也不被通用的 `except Exception` 吞成普通失败。
- **新增配置键**（`configs/settings.yaml`，都有默认值，默认行为不变）：`behavior.max_tool_error_rounds: 3`、`behavior.idle_repeat_rounds: 3`、`budget.max_tokens`、`budget.max_cost`、`budget.max_seconds`（默认都为空，即不设）、`trace.store_content: true`。
- **追踪目录**：`<workspace_root>/.monitor/<task_id>/`，放内容存储（`content/`）和配置快照。`workspace_root` 默认是仓库下的 `workspace/`，已被 `.gitignore` 忽略。现有的 `<workspace_root>/.monitor/<task_id>_events.jsonl` 位置不变。
- **测试替身**：脚本化模型提供方按预设顺序返回回复（文本、工具调用、用量），并记录每次收到的消息；假工具可以设定执行时长、返回值或抛出的异常。

## 1. 测试替身与公共基础（common）

- [x] 1.1 脚本化模型提供方和假工具
  - Files: `tests/fakes.py`（新增）、`tests/test_fakes.py`（新增）
  - Steps: 实现 `ScriptedProvider`（实现 `LLMProvider` 的 `complete` 和 `stream`，按预设顺序返回 `LLMResponse`，记录每次调用收到的消息列表，脚本用完时抛出明确的错误）和 `FakeTool`（`BaseTool` 子类，可设定名称、执行时长、返回的 `ToolResult` 或要抛出的异常、声明的超时）；写一个冒烟测试：用 `ScriptedProvider` 构造 `LLMEngine` 调用一次 `chat`，用 `ToolManager` 执行一次 `FakeTool`。
  - Verify: `pytest tests/test_fakes.py -q`
- [x] 1.2 取消令牌、停止异常、资源账本与运行上下文
  - Files: `src/fractalclaw/common/run_context.py`（新增）、`src/fractalclaw/common/__init__.py`、`tests/test_run_context.py`（新增）
  - Steps: 先写测试：账本按节点累计调用次数、token、成本（成本未知时单独计数，不当作 0）并给出合计；未设上限时 `check()` 永不抛出；设了 token、成本、时长任一上限且已超过时 `check()` 抛出 `BudgetExceeded`，异常带超出项和当时用量；取消令牌 `cancel()` 后 `check()` 抛出 `RunCancelled`，同时 `is_cancelled()` 为真；"本运行只记一次"的审计项登记接口第二次返回假。再实现。
  - Verify: `pytest tests/test_run_context.py -q`；`python -c "import fractalclaw.common.run_context"` 不导入 `fractalclaw` 的其他子包（测试中检查 `sys.modules`）
- [x] 1.3 路径判定函数
  - Files: `src/fractalclaw/common/paths.py`（新增）、`tests/test_paths.py`（新增）
  - Steps: 先写测试，覆盖 `access-control` 规格中"单一的路径判定"的三个场景，另加：工作区自身、相对路径、绝对路径在工作区内。符号链接的场景在 Windows 上创建链接失败时跳过并注明原因。再实现：返回规范化的绝对路径和是否在工作区内，用解析后的路径做比较，不用字符串前缀。
  - Verify: `pytest tests/test_paths.py -q`
- [x] 1.4 密钥脱敏
  - Files: `src/fractalclaw/common/redact.py`（新增）、`tests/test_redact.py`（新增）
  - Steps: 先写测试：名称匹配密钥模式（含 `KEY`、`TOKEN`、`SECRET`、`PASSWORD`，不区分大小写）、值长度不少于 8 的环境变量，其值在文本和嵌套的字典、列表中都被替换为占位符；不匹配的变量和短值不替换；名称匹配判定函数可单独调用（任务 4.3 复用）。再实现。
  - Verify: `pytest tests/test_redact.py -q`

## 2. 运行循环（agent-loop）

- [x] 2.1 `LLMEngine` 的续接调用
  - Files: `src/fractalclaw/llm/engine.py`、`tests/test_llm_engine.py`（新增）
  - Steps: 先写测试：`continue_chat(tools=...)` 把现有对话原样发给提供方，不追加用户消息，回复照常加入对话历史；带工具时走非流式，不带工具时按 `config.stream` 选择，与 `chat` 一致。再实现，`chat` 的行为不变。
  - Verify: `pytest tests/test_llm_engine.py -q`
  - Depends on: 1.1
- [x] 2.2 修复主循环，并以输出文本回灌工具结果
  - Files: `src/fractalclaw/agent/base.py`（`_should_continue`、`_think`、`_act`、`_execute_self` 的主循环部分）、`tests/test_agent_loop.py`（新增）
  - Steps: 先写会失败的测试（提案验收条件第 1 条）：脚本化模型三轮工具调用后给出文本，断言执行三轮工具、模型调用四次、输出为第四次回复、对话中任务文本只出现一次；断言工具消息内容是 `ToolResult.output`。再实现：`_should_continue` 改为依据"本轮是否执行了工具调用"和迭代上限，不读对话末尾；首轮用 `chat`，后续用 `continue_chat`；`_act` 回灌 `result.output`，调用失败时回灌错误文本。节点结果的 `metadata["termination_reason"]` 写入终止原因；兜底拼接的输出在 `metadata["output_fallback"]` 标明。
  - Verify: `pytest tests/test_agent_loop.py -q`
  - Depends on: 2.1
- [x] 2.3 修复按步骤执行的循环和工作流路径
  - Files: `src/fractalclaw/agent/base.py`（`_execute_self` 的步骤循环、`_run_workflow`）、`tests/test_agent_loop.py`
  - Steps: 先写会失败的测试：`agent-loop` 规格"循环在模型要求工具调用时继续"中按步骤执行和工作流的两个场景，并断言每一步的步骤提示只发送一次。再实现：两处循环在步骤内的后续轮次改用 `continue_chat`。工作流路径中"上下文过长即清空"的现有行为不动。
  - Verify: `pytest tests/test_agent_loop.py -q`
  - Depends on: 2.2
- [x] 2.4 工具调用错误作为结果返回
  - Files: `src/fractalclaw/agent/base.py`（`_act`、成功判定）、`tests/test_agent_loop.py`
  - Steps: 先写测试，覆盖 `agent-loop` 规格"工具调用错误作为结果返回给模型"的四个场景和"已纠正的调用错误不判节点失败"的两个场景。再实现：在 `_act` 中捕获 `ToolNotFoundError`，回灌"工具不存在"和可用工具名；参数 JSON 解析失败时不执行工具，回灌原因和原始字符串的前 200 个字符；参数校验失败（`ToolManager` 返回失败记录）时回灌出错字段；工具异常回灌异常文本。这三类调用错误在调用记录上做标记，`_execute_self` 的成功判定跳过带标记的记录。`ToolManager.execute` 的接口和抛出行为不变。
  - Verify: `pytest tests/test_agent_loop.py -q`；`pytest tests/test_tools_read_characterization.py -q`
  - Depends on: 2.2
- [x] 2.5 连续调用错误上限与空转检测
  - Files: `src/fractalclaw/agent/base.py`、`src/fractalclaw/agent/factory.py`、`src/fractalclaw/agent/loader.py`、`src/fractalclaw/agent/config_validator.py`（如校验未知键）、`configs/settings.yaml`、`tests/test_agent_loop.py`
  - Steps: 先写测试，覆盖 `agent-loop` 规格"连续调用错误的上限"和"空转检测"的四个场景，以及两个配置键可以改小。再实现：`AgentConfig` 新增 `max_tool_error_rounds`、`idle_repeat_rounds`，从 `behavior` 段读取，默认 3；空转按"工具名加规范化后的参数"比较。两种结束都使节点结果为失败，并写入终止原因。
  - Verify: `pytest tests/test_agent_loop.py tests/test_factory.py tests/test_loader.py tests/test_config_validator.py -q`
  - Depends on: 2.4

## 3. 工具（tool-contract、access-control）

- [x] 3.1 统一超时
  - Files: `src/fractalclaw/tools/base.py`、`src/fractalclaw/tools/manager.py`、`src/fractalclaw/tools/builtin/bash.py`、`src/fractalclaw/tools/builtin/llm_generate.py`、`src/fractalclaw/tools/builtin/tavily_search.py`、`tests/test_tool_timeout.py`（新增）
  - Steps: 先写测试，覆盖 `tool-contract` 规格的全部场景（补记现有行为的两个场景、假工具超时、未声明超时、bash 命令超时不被截断、内置工具都有超时）。再实现：`BaseTool` 新增可选的类属性 `timeout`；`ToolManager.execute` 用 `asyncio.wait_for` 包住执行，超时值取工具声明，否则取 `ToolConfig.default_timeout`（工厂已从 `tools.default_timeout` 读入 30 秒）；超时时状态为 `TIMEOUT`，结果为说明超时秒数的错误结果。`bash` 的有效超时为本次参数中的命令超时加 10 秒余量；`llm_generate` 声明不短于其模型超时乘以重试次数加一；`tavily_search` 声明 120 秒；其余内置工具用默认值。
  - Verify: `pytest tests/test_tool_timeout.py tests/test_tools_read_characterization.py -q`
  - Depends on: 1.1
- [x] 3.2 文件类工具的路径判定与越界审计
  - Files: `src/fractalclaw/tools/context.py`、`src/fractalclaw/tools/manager.py`、`src/fractalclaw/tools/builtin/read.py`、`write.py`、`write_chunked.py`、`search.py`、`bash.py`（`list_directory`）、`tests/test_access_audit.py`（新增）
  - Steps: 先写测试，覆盖 `access-control` 规格"文件类工具的路径解析"和"路径越界的审计事件"的全部场景：用一个记录型回调接收审计信息。再实现：`ToolContext` 新增 `check_path(path, access)`，内部用 `common.paths` 判定，越界时调用 `ToolManager` 上设置的审计回调；各文件类工具在 `resolve_path` 之后调用它。`resolve_path` 的返回值不变，操作不拦截。
  - Verify: `pytest tests/test_access_audit.py tests/test_tools_read_characterization.py -q`
  - Depends on: 1.3

## 4. 运行生命周期与资源账本（run-lifecycle、resource-budget）

- [x] 4.1 模型调用的检查点、计量与回调
  - Files: `src/fractalclaw/llm/engine.py`、`tests/test_llm_engine.py`
  - Steps: 先写测试：设置运行上下文后，每次调用前执行取消和预算检查，已取消或已超限时不调用提供方并抛出对应异常；每次调用结束后把 token、成本、耗时记入账本并调用 `on_call` 回调，回调收到节点标识、模型标识、用量、成本、耗时、是否成功、错误类别、是否流式、用量是否估算、完整输入消息和回复；重试后仍失败也触发回调；流式调用在提供方给出用量时用它，否则按文本长度估算并标明。再实现：`LLMEngine.set_run_context`、`set_callbacks` 新增 `on_call`；`OpenAICompatibleProvider.stream` 请求中带上包含用量的选项，把最后一块的用量存在提供方实例上供引擎读取；提供方拒绝该选项时去掉它重试一次。没有运行上下文时引擎行为与现在一致。
  - Verify: `pytest tests/test_llm_engine.py -q`
  - Depends on: 1.2、2.1
- [x] 4.2 工具调用的检查点与取消时终止子进程
  - Files: `src/fractalclaw/tools/manager.py`、`src/fractalclaw/tools/context.py`、`src/fractalclaw/tools/builtin/bash.py`、`tests/test_run_lifecycle.py`（新增）
  - Steps: 先写测试：已取消或已超限时 `ToolManager.execute` 不执行工具并抛出对应异常；`bash` 运行一个持续 30 秒的命令（用 `python -c "import time; time.sleep(30)"`，跨平台）时发出取消，子进程在 2 秒内被终止。再实现：`ToolManager.set_run_context`；工具上下文的 `abort_handler` 接到取消令牌；`bash` 等待子进程时同时等待取消信号，取消时终止进程并以取消结果返回。
  - Verify: `pytest tests/test_run_lifecycle.py -q`
  - Depends on: 1.2、3.1
- [x] 4.3 命令子进程继承密钥的审计
  - Files: `src/fractalclaw/tools/builtin/bash.py`、`tests/test_access_audit.py`
  - Steps: 先写测试，覆盖 `access-control` 规格"子进程继承密钥的审计事件"的两个场景，并断言审计信息中不含变量的值、子进程仍能读到该变量。再实现：`bash` 在启动子进程前用 `common.redact` 的名称判定检查环境，经运行上下文的"只记一次"登记后调用审计回调。没有运行上下文时每个 `ToolManager` 只记一次。
  - Verify: `pytest tests/test_access_audit.py -q`
  - Depends on: 1.4、3.2、4.2
- [x] 4.4 Agent 树的运行上下文、结束状态与停止
  - Files: `src/fractalclaw/agent/base.py`（`run`、子 Agent 创建处、`_execute_self`）、`tests/test_run_lifecycle.py`
  - Steps: 先写测试，覆盖 `run-lifecycle` 规格"运行的四种结束状态"中根节点结果部分、"取消真正停止执行"的运行中取消场景，以及 `resource-budget` 规格的全部场景（含并行子节点同时超限，用两个假子任务模拟）。再实现：`run` 开始时取得或新建运行上下文，设置给本节点的 `LLMEngine` 和 `ToolManager`，子节点创建时沿用同一个；每轮循环开始检查；单独捕获 `RunCancelled`、`BudgetExceeded`，不重规划，结果 `metadata["run_status"]` 写入"已取消"或"超出预算"及超出项，正常路径写入"完成"或"失败"；子节点因停止而结束时父节点也停止。
  - Verify: `pytest tests/test_run_lifecycle.py tests/test_recursive_execution.py -q`
  - Depends on: 2.2、4.1、4.2
- [x] 4.5 并行批次的异常隔离
  - Files: `src/fractalclaw/agent/execution.py`、`tests/test_run_lifecycle.py`
  - Steps: 先写会失败的测试，覆盖 `run-lifecycle` 规格"并行批次中的异常隔离"的两个场景（让 `_execute_subtask` 对其中一个任务抛出异常）。再实现：`_execute_task` 捕获异常并返回带 `task_id` 和异常信息的失败结果，计划中该任务记为失败；`RunCancelled`、`BudgetExceeded` 照常向上抛出。
  - Verify: `pytest tests/test_run_lifecycle.py tests/test_recursive_execution.py -q`
  - Depends on: 4.4
- [x] 4.6 `Scheduler` 的预算设置、状态对应与取消
  - Files: `src/fractalclaw/scheduler/scheduler.py`、`configs/settings.yaml`、`src/fractalclaw/agent/loader.py`（读取 `budget` 段的默认值）、`tests/test_run_lifecycle.py`
  - Steps: 先写测试：`execute_task` 按 `budget` 段建立带上限的运行上下文；结果为超出预算时任务状态为 `failed`、错误信息含"超出预算"；运行中调用 `cancel_task` 后 Agent 树停止、任务状态为 `cancelled`（脚本化模型加一个持续执行的假工具）。再实现：`execute_task` 创建运行上下文（运行标识用 `task_id`，价格表从 `configs/models.yaml` 的 `pricing` 读取，读不到的模型价格为未知）并放入根节点的 `AgentContext`；保存运行上下文以便 `cancel_task` 调用其取消令牌；按 `run_status` 设置任务状态。
  - Verify: `pytest tests/test_run_lifecycle.py -q`
  - Depends on: 4.4

## 5. 追踪（execution-trace）

- [x] 5.1 事件模型的扩展
  - Files: `src/fractalclaw/monitor/events.py`、`tests/test_trace.py`（新增）
  - Steps: 先写测试：新增事件类型 `llm_call`、`run_finished`、`fallback`、`audit`；`FractalEvent` 新增可选字段 `span_id`、`content_ref`；含新字段的事件文件能被 `read_events` 读回，缺少新字段的旧事件行也能读回；`tests/test_monitor_events_characterization.py` 不改动并通过。再实现。
  - Verify: `pytest tests/test_trace.py tests/test_monitor_events_characterization.py -q`
- [x] 5.2 模型调用、工具调用和审计的事件
  - Files: `src/fractalclaw/agent/base.py`（接 `on_call` 和审计回调、工具事件带 `span_id`）、`tests/test_trace.py`
  - Steps: 先写测试，覆盖 `execution-trace` 规格"三级跨度"和"每次模型调用都有用量记录"的全部场景，以及审计信息以 `audit` 事件发出。再实现：Agent 在设置运行上下文时把 `LLMEngine` 的 `on_call` 和 `ToolManager` 的审计回调接到事件发送；每次模型调用和工具调用生成步骤标识；成本按运行上下文的价格表计算，未知时为空并标明。
  - Verify: `pytest tests/test_trace.py -q`
  - Depends on: 3.2、4.3、4.4、5.1
- [x] 5.3 内容存储与脱敏
  - Files: `src/fractalclaw/monitor/content_store.py`（新增）、`src/fractalclaw/agent/base.py`、`configs/settings.yaml`、`tests/test_trace.py`
  - Steps: 先写测试，覆盖 `execution-trace` 规格"完整内容单独存放并脱敏"的两个场景。再实现：每个步骤的完整内容经 `common.redact` 脱敏后写入 `<workspace_root>/.monitor/<task_id>/content/<span_id>.json`，事件的 `content_ref` 指向它；`trace.store_content` 为假时不写。没有工作区根时不写内容。
  - Verify: `pytest tests/test_trace.py -q`
  - Depends on: 1.4、5.2
- [x] 5.4 配置快照与运行结束事件
  - Files: `src/fractalclaw/scheduler/scheduler.py`、`tests/test_trace.py`
  - Steps: 先写测试，覆盖 `execution-trace` 规格"配置快照"和"运行结束事件"的场景。再实现：`execute_task` 开始时把生效的设置、根节点配置、模型标识和上限脱敏后写入追踪目录；结束时（含异常路径）发出 `run_finished` 事件，带结束状态和账本合计。
  - Verify: `pytest tests/test_trace.py -q`
  - Depends on: 4.6、5.1
- [x] 5.5 追踪写入失败时标明不完整
  - Files: `src/fractalclaw/monitor/events.py`、`src/fractalclaw/scheduler/scheduler.py`、`tests/test_trace.py`
  - Steps: 先写测试，覆盖 `execution-trace` 规格"追踪写入失败不中断运行"：让事件写入抛出异常，运行照常结束，结果 `metadata` 中有 `trace_incomplete` 和失败次数。再实现：`EventCollector` 对写入和回调的异常计数（回调异常不再静默），`Scheduler` 在运行结束时把计数写入结果。
  - Verify: `pytest tests/test_trace.py tests/test_monitor_events_characterization.py -q`
  - Depends on: 5.4
- [x] 5.6 六处兜底事件
  - Files: `src/fractalclaw/agent/base.py`（规划第一阶段解析、兜底拼接、参数解析）、`src/fractalclaw/agent/config_generator.py`（退回关键词分析）、`src/fractalclaw/agent/factory.py`（未知工具名）、`src/fractalclaw/monitor/events.py`（追踪写入失败）、`tests/test_fallback_events.py`（新增）
  - Steps: 先写测试，每处一个，覆盖 `execution-trace` 规格"兜底事件"的场景，断言兜底点代码和原因。追踪写入失败的那一处，因事件本身可能写不出，断言它计入失败次数并在恢复写入后补发。再实现：各处在现有兜底逻辑旁发出 `fallback` 事件，兜底行为本身不变。
  - Verify: `pytest tests/test_fallback_events.py tests/test_config_generator.py tests/test_factory.py -q`
  - Depends on: 5.1、5.5
- [x] 5.7 用量汇总命令
  - Files: `src/fractalclaw/monitor/trace_cli.py`（新增）、`tests/test_trace_cli.py`（新增）
  - Steps: 先写测试，覆盖 `execution-trace` 规格"用量汇总命令"的两个场景（用构造好的事件文件）。再实现：`python -m fractalclaw.monitor.trace_cli summary <task_id 或事件文件路径>`，按节点和合计输出调用次数、token、成本、耗时。不增加 `fractal` 子命令。
  - Verify: `pytest tests/test_trace_cli.py -q`；对任务 5.2 测试产生的事件文件手动运行一次命令，输出可读
  - Depends on: 5.2

## 6. 外部证据核对

- [x] 6.1 论文原文与本设计的差异对照
  - Files: `.viberigor/changes/small-model-delegation-harness/research/papers-diff.md`（新增）
  - Steps: 阅读 `design.md`"外部证据"列出的每篇论文的原文；逐篇记录核实后的数字、与摘要不一致之处、与本设计五个研究问题的关系；结论写明哪些研究问题已有答案、是否建议在 CP0 缩小研究范围。
  - Verify: 文件存在，每篇论文都有出处链接和"与本设计的关系"一段；在 CP0 汇报
  - No test needed: 文档任务，不改变行为

## 7. M0 收尾

- [x] 7.1 M0 的回归与基线对照
  - Files: `.viberigor/changes/small-model-delegation-harness/verification.md`
  - Steps: 运行全量测试、ruff、mypy，与基线对照；把提案验收条件第 1 到 12、15 条逐条对应到测试名并记入验证记录。
  - Verify: `pytest tests/ -q` 全部通过且原有 147 个测试都在；`ruff check .` 失败数不高于 1105；`mypy src/fractalclaw` 失败数不高于 379
  - No test needed: 只做验证与记录
  - Depends on: 5.7、6.1

## 8. 实验层（experiment-harness）

- [x] 8.1 任务集与验收条件
  - Files: `experiments/__init__.py`、`experiments/harness/__init__.py`、`experiments/harness/taskset.py`（新增）、`tests/test_experiments.py`（新增）
  - Steps: 先写测试，覆盖 `experiment-harness` 规格"任务集"：合法任务集的加载、缺少验收条件时报错并含任务标识、两种验收条件（文件存在且内容匹配、命令退出码为 0）在临时目录上的判定、开发集与留出集的筛选。再实现，任务集用 YAML。
  - Verify: `pytest tests/test_experiments.py -q`
  - Depends on: 1.1
- [x] 8.2 对照组与批量运行器
  - Files: `experiments/harness/groups.py`、`experiments/harness/runner.py`（新增）、`experiments/groups.yaml`（新增）、`tests/test_experiments.py`
  - Steps: 先写测试，覆盖 `experiment-harness` 规格"对照组""成功只由验收条件判定"的场景，以及"批量运行与指标汇总"中单个任务出错的场景，用脚本化模型。再实现：组配置指定模型、是否允许委派（不允许时把 `planning.max_depth` 设为 0，根节点直接自己执行）、硬上限；实验默认上限写在 `groups.yaml`；运行器为每个任务建独立的工作区根，通过 `Scheduler` 执行，结束后按验收条件判定成败，记录运行标识。
  - Verify: `pytest tests/test_experiments.py -q`
  - Depends on: 4.6、8.1
- [x] 8.3 指标汇总与基线命令
  - Files: `experiments/harness/metrics.py`、`experiments/baseline.py`（新增）、`.gitignore`（忽略 `experiments/results/`）、`tests/test_experiments.py`
  - Steps: 先写测试，覆盖"批量运行与指标汇总"的脚本化场景（两组三任务，六项指标和六条结果）和"一条命令跑三组基线"（脚本化模型，断言输出 A、B、L 三组并写出结果文件）。再实现：`python -m experiments.baseline --tasks <文件> [--groups A,B,L]`，成本取自各运行的账本合计，结果写入 `experiments/results/<时间戳>.json`。
  - Verify: `pytest tests/test_experiments.py -q`
  - Depends on: 8.2
- [x] 8.4 基线任务集
  - Files: `experiments/tasks/baseline.yaml`（新增）
  - Steps: 编写基线任务集：以生成多文件项目为主，另加少量调研类任务；每个任务的验收条件是确定性的，不依赖网络；按开发集和留出集划分，留出集不参与之后的提示词和默认值调优。任务数量和难度在 CP0 时与用户确认。
  - Verify: `python -c "from experiments.harness.taskset import load_taskset; load_taskset('experiments/tasks/baseline.yaml')"` 成功；每个任务的验收条件对一个空目录判定为失败、对手工准备的正确产物判定为通过（在测试中各抽查一个）
  - Depends on: 8.1

## 9. 追踪的分析视图（execution-trace，M1）

- [x] 9.1 失败归因链与运行对比
  - Files: `src/fractalclaw/monitor/trace_cli.py`、`tests/test_trace_cli.py`
  - Steps: 先写测试，覆盖 `execution-trace` 规格"失败归因链"和"两次运行的对比"的场景（用构造好的事件文件）。再实现 `trace_cli chain <task_id>` 和 `trace_cli diff <task_id_a> <task_id_b>`。
  - Verify: `pytest tests/test_trace_cli.py -q`
  - Depends on: 5.7

## 10. 集成检查（需要真实模型）

- [ ] 10.1 真实模型的端到端运行（CP0）
  - Status: 暂缓（2026-12-10，用户决定；2026-12-11 用户再次决定先交付、交付后补做）：尚未准备真实模型的 API Key。修复前的代码（6265d0c）可用 `git archive` 解到临时目录后运行。阻塞它的 I-001 已修复（acae21f）。有 Key 后补做，提案验收条件第 14 条在此之前不能判定通过
  - Files: `.viberigor/changes/small-model-delegation-harness/verification.md`
  - Steps: 在修复前的提交和当前提交上，用同一个真实模型、同一条任务各跑一次 `fractal task`；用 `trace_cli summary` 和 `trace_cli diff` 记录模型调用次数、token、成本的变化；确认追踪完整、内容存储中没有密钥明文、配置快照存在。模型和本次费用由用户在开始前确定。
  - Verify: 两次运行都正常结束；验证记录中有两次的汇总和差值（提案验收条件第 14 条）
  - Depends on: 7.1
- [ ] 10.2 三组基线（CP1）
  - Status: 依赖 10.1 和真实模型，随 10.1 一起暂缓（2026-12-11 用户决定先交付、交付后补做）；强模型、小模型、价格和费用上限仍待用户确定
  - Files: `.viberigor/changes/small-model-delegation-harness/verification.md`
  - Steps: 用户确定实验所用的强模型、小模型和费用上限后，补充 `configs/models.yaml` 的条目，运行 `python -m experiments.baseline --tasks experiments/tasks/baseline.yaml`；把指标表和结果文件路径记入验证记录，在 CP1 汇报。
  - Verify: 输出 A、B、L 三组的指标表，结果文件存在（提案验收条件第 17 条）
  - Depends on: 8.3、8.4、9.1、10.1
