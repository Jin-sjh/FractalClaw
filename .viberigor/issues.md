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
