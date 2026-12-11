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

- 状态：待提交
- 严重程度：中
- 发现于：2026-12-11，small-model-delegation-harness，阶段 5（审查第 1–9 组），提交 fb6a94c
- 位置：src/fractalclaw/agent/base.py:2378（`_run_workflow` 中的 `await self._llm.chat(step_prompt)`），以及其后的 `continue_chat()`
- 现象：工作流每一步调用模型时都不传 `tools`，模型在接口层面拿不到任何工具定义；配置了工具的工作流 Agent 实际上只能输出文本。对比 `_execute_self`，它传入 `self._tools.get_tool_schemas()`。
- 预期：工作流步骤与普通执行一样传入可用工具的定义。
- 复现：读代码可见；测试中的脚本化模型不看 `tools` 参数，所以现有测试照样能触发工具调用。真实模型下的表现未核实。
- 影响：使用 `workflow` 配置的 Agent 无法通过标准的函数调用使用工具。
- 范围外的原因：早于本变更；本变更只给工作流路径加了循环上限和终止原因。

## I-003 工作流步骤因迭代上限结束时，未执行的工具调用留在对话历史里

- 状态：待提交
- 严重程度：中
- 发现于：2026-12-11，small-model-delegation-harness，阶段 5（审查第 1–9 组），提交 fb6a94c
- 位置：src/fractalclaw/agent/base.py:2383–2391（`_run_workflow` 的步内工具循环）
- 现象：步内循环因 `max_iterations` 退出时，最后一条模型回复带着工具调用但没有执行；进入下一步时直接追加新的用户消息，历史中这条带工具调用的助手消息没有对应的工具结果。
- 预期：退出前不留下没有结果的工具调用，或者在进入下一步前补上“未执行”的工具结果。
- 复现：工作流配置 `max_iterations` 很小、模型持续返回工具调用、步骤数大于 1。OpenAI 兼容接口是否因此拒绝下一次请求：未核实。
- 影响：后续步骤的请求可能被提供方拒绝，或模型看到不完整的历史。
- 范围外的原因：早于本变更。

## I-004 EventCollector.read_events 遇到缺少 event_type 的行时静默丢弃其后的全部事件

- 状态：待提交
- 严重程度：低
- 发现于：2026-12-11，small-model-delegation-harness，阶段 5（审查第 1–9 组），提交 fb6a94c
- 位置：src/fractalclaw/monitor/events.py:268–277（`read_events`）
- 现象：内层只捕获 `JSONDecodeError` 和 `ValueError`；一行合法 JSON 但没有 `event_type` 键时抛出 `KeyError`，被外层的 `except Exception: pass` 吞掉，读取在这一行中止，之后的事件全部丢失且没有任何提示。
- 预期：跳过这一行，继续读后面的事件。
- 复现：事件文件写入 `{"task_id": "t"}` 一行，其后再写一条正常事件；`read_events` 返回的列表里没有后面那条。未运行验证。
- 影响：监控界面和依赖 `read_events` 的地方看到的事件不完整。`trace_cli` 用自己的 `load_events`，不受影响。
- 范围外的原因：早于本变更。
