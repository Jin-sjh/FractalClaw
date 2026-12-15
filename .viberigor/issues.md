# 范围外问题

提交方式：未设置
提交位置：未设置

## I-001 OpenAICompatibleProvider：在当前开发环境中构造时抛出 TypeError，无法调用真实模型

- 状态：已修复（acae21f，small-model-delegation-harness）
- 严重程度：高
- 发现于：2026-12-10，small-model-delegation-harness，阶段 4（任务 4.1），提交 8117788
- 位置：src/fractalclaw/llm/engine.py:449（`AsyncOpenAI(..., timeout=httpx.Timeout(...))`）
- 现象：`OpenAICompatibleProvider(api_key='x', base_url='http://localhost:1')` 抛出 `TypeError: Invalid timeout: expected a number, None, a tuple or httpx2.Timeout, got <class 'httpx.Timeout'>`，并在析构时另报 `AttributeError: 'AsyncHttpxClientWrapper' object has no attribute '_state'`。环境中 `openai` 为 3.65.0，它改用 `httpx2`；`httpx` 为 0.29.0。在本任务改动之前的代码上（`git stash` 后）同样复现。
- 预期：能构造提供方并发起调用。`pyproject.toml` 的依赖约束应排除不兼容的 `openai` 版本，或者传入新版能接受的超时对象。
- 复现：`python -c "from fractalclaw.llm.engine import OpenAICompatibleProvider; OpenAICompatibleProvider(api_key='x', base_url='http://localhost:1')"`
- 影响：在装了 `openai` 3.x 的环境里，所有真实模型调用都不可用（`fractal task`、`fractal run` 等）。`pytest` 不受影响，因为测试不构造真实提供方。本需求的任务 10.1、10.2（真实模型的端到端运行和基线）在修复之前无法执行。
- 范围外的原因：依赖版本与现有代码的兼容问题，与本需求的改动无关；本需求在 M0 的自动化验收中不使用真实提供方。是否修、何时修需要用户决定。
- 补充：2026-12-10 修复（acae21f）：改用 `openai.Timeout`，它在 openai 1.x 中就是 `httpx.Timeout`，在 3.x 中是 httpx2 的对应类型；`engine.py` 不再直接导入 `httpx`。新增测试 `tests/test_llm_engine.py::TestOpenAIProviderConstruction`，修复前失败、修复后通过。手动向关闭的本地端口发送一次请求，返回 `NETWORK_ERROR`，不再在构造时报错。未用真实模型验证。

## I-002 工作流步骤不向模型发送工具定义

- 状态：已修复（执行段 3，L1 任务）
- 严重程度：中
- 发现于：2026-12-11，small-model-delegation-harness，阶段 5（审查第 1–9 组），提交 fb6a94c
- 位置：src/fractalclaw/agent/base.py:2378（`_run_workflow` 中的 `await self._llm.chat(step_prompt)`），以及其后的 `continue_chat()`
- 现象：工作流每一步调用模型时都不传 `tools`，模型在接口层面拿不到任何工具定义；配置了工具的工作流 Agent 实际上只能输出文本。对比 `_execute_self`，它传入 `self._tools.get_tool_schemas()`。
- 预期：工作流步骤与普通执行一样传入可用工具的定义。
- 复现：读代码可见；测试中的脚本化模型不看 `tools` 参数，所以现有测试照样能触发工具调用。真实模型下的表现未核实。
- 影响：使用 `workflow` 配置的 Agent 无法通过标准的函数调用使用工具。
- 范围外的原因：早于本变更；本变更只给工作流路径加了循环上限和终止原因。
- 补充：2026-12-11 核实：脚本化模型记录到工作流两次调用的 `tools` 都是 None，普通执行都带工具定义。修复：`_run_workflow` 取一次 `get_tool_schemas()`，在每步的 `chat` 和续接的 `continue_chat` 中传入；没有工具时传 None，与普通执行一致。新增 `tests/test_agent_loop.py::TestWorkflowLoop::test_workflow_steps_send_tool_definitions`（修复前失败、修复后通过）和 `test_workflow_without_tools_sends_none`。随项目提供的 Agent 中只有 `agent_search_tool` 是带工具的工作流，它的 3 个工具从此能被模型调用；`agent_intent_recognition` 没有工具，不受影响。未用真实模型验证。

## I-003 工作流步骤因迭代上限结束时，未执行的工具调用留在对话历史里

- 状态：已放弃（无法复现，2026-12-11 用户同意）
- 严重程度：中
- 发现于：2026-12-11，small-model-delegation-harness，阶段 5（审查第 1–9 组），提交 fb6a94c
- 位置：src/fractalclaw/agent/base.py:2383–2391（`_run_workflow` 的步内工具循环）
- 现象：步内循环因 `max_iterations` 退出时，最后一条模型回复带着工具调用但没有执行；进入下一步时直接追加新的用户消息，历史中这条带工具调用的助手消息没有对应的工具结果。
- 预期：退出前不留下没有结果的工具调用，或者在进入下一步前补上“未执行”的工具结果。
- 复现：工作流配置 `max_iterations` 很小、模型持续返回工具调用、步骤数大于 1。OpenAI 兼容接口是否因此拒绝下一次请求：未核实。
- 影响：后续步骤的请求可能被提供方拒绝，或模型看到不完整的历史。
- 范围外的原因：早于本变更。
- 补充：2026-12-11 核实不成立。步内循环先执行每条回复的工具调用、写入工具结果，再检查迭代上限，所以退出时最后一条带工具调用的回复已有结果。用脚本化模型跑了三种结束方式（迭代上限 `max_iterations=2`、调用错误上限、空转上限），两步工作流并开启反思，检查发给模型的每一次请求，没有一次带着缺少工具结果的工具调用。条目原来的描述是读代码时的误判。

## I-004 EventCollector.read_events 遇到缺少 event_type 的行时静默丢弃其后的全部事件

- 状态：已修复（执行段 3，L1 任务）
- 严重程度：低
- 发现于：2026-12-11，small-model-delegation-harness，阶段 5（审查第 1–9 组），提交 fb6a94c
- 位置：src/fractalclaw/monitor/events.py:268–277（`read_events`）
- 现象：内层只捕获 `JSONDecodeError` 和 `ValueError`；一行合法 JSON 但没有 `event_type` 键时抛出 `KeyError`，被外层的 `except Exception: pass` 吞掉，读取在这一行中止，之后的事件全部丢失且没有任何提示。
- 预期：跳过这一行，继续读后面的事件。
- 复现：事件文件写入 `{"task_id": "t"}` 一行，其后再写一条正常事件；`read_events` 返回的列表里没有后面那条。未运行验证。
- 影响：监控界面和依赖 `read_events` 的地方看到的事件不完整。`trace_cli` 用自己的 `load_events`，不受影响。
- 范围外的原因：早于本变更。
- 补充：2026-12-11 运行验证：一条正常事件、一行 `{"task_id": "t"}`、再一条正常事件，`read_events` 只返回 1 条。不是对象的 JSON 行（如 `[1, 2]`）会抛 `TypeError`，同样中止读取。修复：内层改为捕获 `ValueError`、`KeyError`、`TypeError`（`JSONDecodeError` 是 `ValueError` 的子类），坏行只跳过这一行。新增 `tests/test_monitor_events_characterization.py::TestEventCollectorPersistence::test_read_events_skips_malformed_lines_and_keeps_reading`（修复前失败、修复后通过）。`src/` 里目前没有调用 `read_events` 的地方，实际影响很小。

## I-005 `fractal task` 在没有 Windows 控制台的环境中崩溃，且需要人工确认意图

- 状态：已修复（执行段 5 之后的 L1 任务）
- 严重程度：中
- 发现于：2026-12-11，执行段 4（任务 10.1），提交 705e1e3
- 位置：src/fractalclaw/entry/main.py:125（`cprint` 用 prompt_toolkit 的 `print_formatted_text`），main.py:618 起（`_confirm_intent`）
- 现象：在 Git Bash 等非 Windows 控制台（`TERM=xterm-256color`）里运行 `fractal task "..."`，意图分析的模型调用完成后，显示意图结果时抛出 `NoConsoleScreenBufferError`，退出码 1。即使能显示，随后的 `_confirm_intent` 还要等人输入确认，`fractal task` 不能无人值守运行。
- 预期：`fractal task` 作为单次命令可以在脚本、CI 和非 Windows 控制台中运行；输出在没有控制台时退回普通打印，确认步骤可以跳过（例如加选项或在非交互时默认确认）。
- 复现：Git Bash 中执行 `fractal task "创建 calc 包"`，输出重定向到文件。已运行验证（2026-12-11）。
- 影响：单任务命令不能用于自动化；10.1 改用实验命令（`python -m experiments.baseline`，一条任务、A 组）完成端到端运行。
- 范围外的原因：早于本任务；本任务只跑实验，不改业务代码。
- 补充：2026-12-14 用户决定另立任务修复：无控制台时 `cprint` 退回普通打印，并增加跳过意图确认的选项。
- 修复：2026-12-14，`cprint` 在 prompt_toolkit 输出出错时退回去掉颜色码的普通打印；`FractalClawApp.auto_confirm`（默认 False）为 True 时 `_confirm_intent`、`_confirm_execution` 直接确认，`fractal task` 把它打开。新增 `tests/test_entry_noninteractive.py`（6 个，修复前全部失败、修复后通过）；输出重定向到文件时 `cprint` 实测正常。没有用真实模型跑 `fractal task`，交互式 `fractal run` 行为不变。

## I-006 自己执行多步计划时，迭代次数用完后下一步的工具调用不执行，留在历史里导致提供方拒绝请求

- 状态：已修复（执行段 4，L1 任务）
- 严重程度：高
- 发现于：2026-12-11，执行段 4（任务 10.2，L 组），提交 bf443a6
- 位置：src/fractalclaw/agent/base.py `_execute_self`（约 2461–2486 行）
- 现象：`self._iteration` 在各步之间共用。某一步执行期间迭代次数达到 `max_iterations` 后，后面每一步仍会先发一次 `chat`；回复里的工具调用不进入 `while` 循环，既不执行，也不补工具结果。下一步的 `chat` 把新的用户消息接在这条带工具调用的助手消息后面，DeepSeek 返回 400：“An assistant message with 'tool_calls' must be followed by tool messages responding to each 'tool_call_id'”。
- 证据：基线 `experiments/results/20261211-205716.json` 中 L 组 config-loader、inventory-package、csv-report 三次运行都以这个 400 结束（`trace_cli chain`）。config-loader 最后一次请求的消息顺序末尾为 `user, assistant[tool_calls], user`，第 3 步的 `write` 调用没有执行，第 4 步随即开始。
- 预期：迭代次数用完时停止后续各步，并记终止原因 `max_iterations`；或者在进入下一步前为未执行的工具调用补上“未执行”的工具结果。
- 影响：所有走 `_execute_self` 多步计划的节点（L 组根节点等）在步骤较多时会直接失败；L 组基线因此偏低，不能作为现有规划方式的真实水平。
- 范围外的原因：早于本任务；本任务只跑实验，不改业务代码。
- 补充：I-003 当时只核实了 `_run_workflow`，结论（不成立）对它仍然成立；同类问题实际出现在 `_execute_self`。
- 修复：2026-12-11，`_execute_self` 每一步开始前检查迭代次数，已用完就不再开始新的步骤，终止原因按原逻辑记为 `max_iterations`。新增 `tests/test_agent_loop.py::TestStepLoop::test_iteration_limit_stops_remaining_steps`：三步计划、`max_iterations=2`，断言发给模型的每次请求里没有缺少工具结果的工具调用，且第 2 步不再开始；修复前失败、修复后通过。重规划时 `_iteration` 会清零，不影响下一轮计划。未在真实模型上重跑。

## I-007 节点用完迭代次数时仍报告成功，未完成的产物被当作完成

- 状态：v2 路径已修复（planner-executor-path，iteration_limit_is_failure）；legacy 路径保持旧行为（用户 2026-12-14 决定暂缓）
- 严重程度：中
- 发现于：2026-12-12，执行段 4（任务集 v2 基线，L 组），提交 ff83859
- 位置：src/fractalclaw/agent/base.py `_execute_self` 末尾（`success=not has_failed_tools and loop_error is None`；`_LOOP_STOP_ERRORS` 不含 `max_iterations`）
- 现象：终止原因为 `max_iterations` 时，节点结果 `success=True`，运行状态为 completed。v2 基线中 L 组 semver 的根节点在第 10 次迭代时停下，semver.py 只写了 `is_valid`，没有 `compare`、`satisfies`，运行仍记为 completed；只是任务验收没过才被判失败。
- 预期：用完迭代次数而工作未完成时，节点不应报告成功；至少把终止原因如实传给父节点和评估环节，由它们决定是否重规划。
- 影响：父节点和运行结果会把半成品当作完成；配合 `max_iterations` 默认 10、且在计划各步之间共用，较难的任务容易被截断。
- 范围外的原因：早于本任务；I-006 修复后，原来以 400 失败的情况会改为走到这里。
- 补充：是否把 `max_iterations` 视为失败会影响现有行为（`TestMainLoop::test_max_iterations` 只断言终止原因），需要用户决定。
- 补充：2026-12-14 v2 路径的执行者用完迭代次数时返回失败（`HarnessConfig` 打开 `iteration_limit_is_failure`，测试 `tests/test_agent_loop.py` 和 `test_orchestration_executor.py::test_iteration_limit_is_failure`）。`legacy` 路径按用户决定不变，`TestMainLoop::test_max_iterations` 的行为保留。

## I-008 Ollama 提供方的默认地址缺少 /v1，按默认配置无法调用

- 状态：已修复（执行段 5 之后的 L1 任务）
- 严重程度：低
- 发现于：2026-12-12，执行段 4（CP1 换本机小模型），提交 24fd1f7
- 位置：src/fractalclaw/llm/provider_pool.py `PROVIDER_CONFIG["ollama"]["default_base_url"]`；`.env.example` 第 79 行
- 现象：默认地址为 `http://localhost:11434`。所有提供方都走 OpenAI 兼容客户端，请求会发到 `/chat/completions`，而 Ollama 的 OpenAI 兼容接口在 `/v1/chat/completions`。另外 `models.yaml` 里条目的 `api_config.base_url` 不被 `ProviderPool` 使用，只看环境变量和默认值。
- 预期：默认地址为 `http://localhost:11434/v1`，`.env.example` 同步。
- 影响：不设 `OLLAMA_BASE_URL`、或按示例照抄时，本机模型调用失败。
- 范围外的原因：早于本任务；本任务在 `.env` 中设 `OLLAMA_BASE_URL=http://localhost:11434/v1` 绕过，不改代码。
- 补充：2026-12-14 默认地址和 `.env.example` 改为带 `/v1`；新增 `tests/test_provider_pool_defaults.py`（修复前失败、修复后通过）。`models.yaml` 里 `api_config.base_url` 不被 `ProviderPool` 使用这一点没有改。

## I-009 规划者生成的验收命令含 Python 语法错误，校验不拦截，执行者的每次尝试都会因此失败

- 状态：已修复（计划校验编译 `python -c` 的代码，见本次提交）
- 严重程度：高
- 发现于：2026-12-15，gate-pool-20 基线运行（20261215-124933），C2 组 slugify 任务
- 位置：src/fractalclaw/orchestration/protocol.py `_check_checks`（只校验命令的程序名，不校验 `python -c` 的代码）
- 现象：规划者为 slugify 生成的验收命令包含单行的 `try: ...; raise AssertionError(...); except ValueError: pass`。这在 Python 中是语法错误（`SyntaxError: invalid syntax`），与产物是否正确无关。三次尝试（initial、escalate、takeover）都因此验收失败，takeover 的产物经单独运行检查通过。
- 预期：计划校验时拦截语法错误，把错误指出来交给规划者重新规划，而不是把它交给执行者运行后才发现。
- 复现：`python -c "try: print(1); raise AssertionError('x'); except ValueError: pass"` 返回 SyntaxError。
- 影响：规划者生成的验收命令有语法错误时，v2 路径对该子任务的所有尝试都会误判为失败，直接拉低 C2 组成功率与 CP2、CP3 的判断。基线 20261215-124933 中 C2 slugify 因此失败。
- 范围外的原因：验收命令的生成与校验属于 v2 路径，与本次任务集修正分开处理。
- 补充：修复方式是在计划校验中对 `python -c` 的代码做编译检查（只编译不执行），语法错误作为计划错误返回规划者。新增 `tests/test_orchestration_protocol.py::TestPythonSnippetSyntax`：单行 try/except 被拒绝（去掉修复前失败）、多行与合法单行通过、非 python 命令不编译、空字节不抛异常。未用真实模型验证。

## I-010 操作系统层面的进程失败（0xC0000142）被当作产物失败，触发升级与接手，耗尽预算，并污染基线

- 状态：已修复（本次提交，环境错误不再进入修复阶段，评测时作废）
- 严重程度：高
- 发现于：2026-12-15，gate-pool-20 的 C2 运行（20261215-143054）。14:55 起 139 条验收命令中 50 条以 0xC0000142（DLL 初始化失败）结束，此前的 A+C2 运行（20261215-124933）为 0 条。
- 位置：src/fractalclaw/orchestration/verify.py（命令退出码直接判定为失败）；orchestrator.py（修复阶段）；experiments/harness/taskset.py（评测）
- 现象：验收命令本身没有问题，单独运行通过，但被判为失败，v2 路径依次升级到强模型、接手，最终 6 个任务因预算用尽而结束。
- 原因：未确定。运行期间内存余量约 2.6 GB；同一批命令在运行结束后立即恢复正常（150 次连续调用全部成功，应用日志无相关错误）。触发条件未找到。
- 预期：NTSTATUS 错误码（0xC0000000 及以上）不说明产物有问题：验收阶段不把它判为产物失败，修复阶段立即停止，评测时该运行作废，不计入成功率，相应的组不能用于门槛判断。
- 影响：该运行的 C2 结果（6/20）不可用，不能据此判断 C2。
- 修复：common/environment.py 识别 NTSTATUS 错误码；验收结果带 environment 标记；修复阶段遇到环境错误立即停止；评测结果 environment_error 为真则 success 为 False；指标增加 environment_errors 计数；门槛在相应组有环境错误时返回 insufficient。
- 未做：没有找到 0xC0000142 的触发原因。

