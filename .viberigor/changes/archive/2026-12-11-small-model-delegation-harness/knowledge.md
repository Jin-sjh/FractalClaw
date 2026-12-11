---
modules: [agent, llm, tools, monitor, scheduler, memory, experiments]
tags: [工具循环, 取消, 预算, 追踪, 进程树, 流式重试, 脚本化模型, 实验隔离, 真实模型未验证]
problem_type: 缺陷
---

# 经验记录：small-model-delegation-harness

本需求归档时任务 10.1、10.2（真实模型的端到端运行和三组基线）没有做，下面的经验都只在脚本化模型上验证过。

## 现象

1. 模型连续多轮要求调用工具时，只有第一轮被执行，节点随即结束。
2. 流式调用重试后，输出里出现重复的片段（测试复现为 `Hello woHello world`）。
3. `bash` 超时后，shell 已退出但它启动的后台子进程还在运行。
4. 并行批次中一个子任务被取消或超出预算时，同批的其他子任务还在后台继续跑。
5. 未配置模型时，`python -m experiments.baseline` 把整批记为失败，输出一张成功率 0% 的指标表并以 0 退出。
6. 实验的各次运行共用包目录里的一份全局记忆，前一个任务的内容会进入后一个任务。
7. `open_task_trace` 加进入口后，12 个意图流程的测试失败。

## 根因

1. `_should_continue` 读的是对话历史的末尾；工具结果写入后末尾不再是带工具调用的回复，于是判定为不需要继续（原 `agent/base.py:1578`）。
2. 两层都有问题：`_stream_and_collect` 的分块列表建在重试循环之外；提供方的 `stream` 在已经产出内容之后还会重试。
3. Windows 上按根进程的 PID 结束进程树，根进程已退出时找不到它的子进程。
4. 快速失败的路径直接重新抛出停止信号，没有等同批正在运行的任务结束。
5. 配置错误没有在运行前检查，被当成每个任务各自的失败。
6. `MemoryManager` 没有使用配置里已有的 `global_memory_path`，始终写包目录。
7. 这些测试以 `scheduler=None` 运行，新代码无条件读取 `self.scheduler.config`。

## 失败的尝试

- 用 shell 的 heredoc 和 `sed` 改含反斜杠或 `|` 的 Markdown、Python 文件：`\n`、`\|` 被折叠，文件被改坏。改用文件编辑工具或在脚本里用 `chr(92)`。
- 只靠读代码判断测试有没有保护力：脚本化模型不看 `tools` 参数，所以“工作流步骤不发送工具定义”（I-002）在测试里看不出来。

## 有效的方案

1. 循环按“本轮回复是否要求工具调用”决定是否继续，不再看历史末尾；续接轮次不重复发送任务。
2. 每次尝试从空的分块列表开始；提供方在已产出内容后不再重试。
3. 记录命令的启动时间；根进程已退出时，只结束启动时间之后创建的子进程（留 1 秒余量）。每个命令在自己的进程组里运行。
4. 新增 `_gather_all`，先等同批任务全部结束，再抛出停止信号。
5. 运行前校验任务集、对照组和模型配置，出错时以退出码 2 结束，不写结果文件。
6. `MemoryManager` 遵守 `global_memory_path`；实验为每次运行建临时的全局记忆目录，并关闭项目记忆、会话、日志和工作记忆。
7. 入口处先判断 `self.scheduler is not None`。

## 验证证据

- `pytest tests/ -q`：377 passed（任务前 147 个，全部保留）。`ruff check .` 1077（任务前 1105），`mypy src/fractalclaw` 374（任务前 379）。
- 各条对应的测试：`test_agent_loop.py::TestMainLoop::test_three_tool_rounds_then_answer`；`test_llm_engine.py::TestStreamRetry`、`TestProviderStreamRetry`；`test_run_lifecycle.py::TestBashCancellation::test_timeout_kills_background_child_after_shell_exits`；`TestParallelIsolation::test_stop_waits_for_running_siblings`；`test_experiments.py::TestBaselineCommandErrors`、`TestRealAgentMemory`；`test_memory_characterization.py::TestGlobalMemoryPath`。
- 第 5 条和成本列缺少未知价格标记的问题，是在 QA 阶段实际运行命令时发现的，自动化测试此前全部通过。

## 预防

- 判断循环是否继续时，依据本轮模型回复本身，不依据会被后续写入改变的共享状态。
- 重试只能包住没有副作用的部分；已经向调用方产出内容或触发回调之后不再重试。
- 新增命令行入口后，要实际运行一遍正常和配置错误两种情况，不只看单元测试。
- 测试用的脚本化模型会忽略请求参数。涉及“发给模型什么”的行为，要在测试里断言请求内容，或在真实模型上验证。
- 入口代码里新增对 `scheduler` 等可选成员的访问时，先判空；现有测试会以 `scheduler=None` 构造应用。
- 需要真实模型的验收，在任务开始时就确认密钥、模型和费用上限是否就绪；本需求因此带着两个未完成的任务归档。
