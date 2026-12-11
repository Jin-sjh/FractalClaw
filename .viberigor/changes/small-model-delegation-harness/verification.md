# 验证记录：small-model-delegation-harness

任务起点提交：6265d0c

开始前基线：`pytest tests/ -q` 147 passed。

## 任务验证

每个任务完成时追加一行。只有这里有通过记录的任务才能在 `tasks.md` 里打勾。

| 任务 | 运行的命令或检查 | 结果 | 备注 |
|---|---|---|---|
| 1.1 | `pytest tests/test_fakes.py -q`；`pytest tests/ -q` | 4 passed；151 passed | 测试替身自身的冒烟测试 |
| 1.2 | `pytest tests/test_run_context.py -q`；`pytest tests/ -q` | 15 passed；166 passed | 实现前测试因模块不存在收集失败；依赖检查改为静态分析 import，因包根 `fractalclaw/__init__.py` 会导入全部子包 |
| 1.3 | `pytest tests/test_paths.py -q`；`pytest tests/ -q` | 9 passed；175 passed | 实现前测试因模块不存在收集失败；Windows 无权创建符号链接时改用目录联接验证符号链接场景 |
| 1.4 | `pytest tests/test_redact.py -q`；`pytest tests/ -q` | 6 passed；181 passed | 实现前测试因模块不存在收集失败 |
| 2.1 | `pytest tests/test_llm_engine.py -q`；`pytest tests/ -q` | 5 passed；186 passed | 测试与实现一起写，实现前没有单独运行测试看到它失败；`chat` 改为追加用户消息后调用 `continue_chat`，行为不变 |
| 2.2 | `pytest tests/test_agent_loop.py -q`；`pytest tests/ -q` | 6 passed；192 passed | 实现前 5 个失败：三轮工具调用只执行 1 轮（`assert 1 == 3`），复现循环缺陷 |
| 2.3 | `pytest tests/test_agent_loop.py -q`；`pytest tests/ -q` | 9 passed；195 passed | 实现前 2 个失败：步骤提示每轮重发（用户消息 4 条、工作流 3 条）。工作流步骤的输出改取工具循环结束后的最后一次回复（此前取的是要求工具调用的那次回复，内容为空） |
| 2.4 | `pytest tests/test_agent_loop.py -q`；`pytest tests/test_tools_read_characterization.py -q`；`pytest tests/ -q` | 15 passed；全量 201 passed（含读工具特征测试） | 实现前 3 个失败：不存在的工具抛出 `ToolNotFoundError` 终止（2 个），非法 JSON 被当作空参数执行（1 个）。参数不合模式和工具异常两个场景在 2.2 之后已通过。`ToolManager` 只新增 `metadata["error_kind"]` 标记，接口和抛出行为不变 |
| 2.5 | `pytest tests/test_agent_loop.py tests/test_factory.py tests/test_loader.py tests/test_config_validator.py -q`；`pytest tests/ -q` | 全量 209 passed（含 4 个指定文件） | 实现前 6 个失败（无上限时一直调用到脚本用完；配置字段不存在）。`config_validator` 的 `BEHAVIOR_FIELDS` 未加新键：它只用于提示缺失字段，加入会让未写这两项的现有配置多出警告 |
| 3.1 | `pytest tests/test_tool_timeout.py tests/test_tools_read_characterization.py -q`；`pytest tests/ -q` | 全量 217 passed（含指定文件） | 实现前 5 个失败（无超时、无 `get_timeout`）。bash 总超时 = 命令超时 + 10 秒；`llm_generate` 声明 300 秒（60 秒 × 4 次尝试另加余量）；`tavily_search` 120 秒；其余用 `tools.default_timeout`（30 秒）。同步实现的工具不受超时约束。"bash 命令运行 40 秒不被截断"的场景以超时取值的断言代替，没有实际运行 40 秒 |
| 3.2 | `pytest tests/test_access_audit.py tests/test_tools_read_characterization.py -q`；`pytest tests/ -q` | 全量 228 passed（含指定文件） | 实现前 11 个全部失败（`set_audit_callback` 不存在）。写测试时发现规格的补记有误：`list_directory` 不按工作区解析相对路径，而是以进程当前目录为基准；已更正 `specs/access-control/spec.md`，`list_directory` 按实际访问的路径判定 |
| 4.1 | `pytest tests/test_llm_engine.py -q`；`pytest tests/ -q` | 14 passed；237 passed | 实现前 8 个失败。流式用量经 ContextVar 传回引擎，并行任务互不干扰。测试中绕过提供方的构造函数，原因见 `.viberigor/issues.md` I-001（当前环境下构造真实提供方会抛出 TypeError，改动前即如此）。`_stream_and_collect` 的分块列表在重试之间不清空（已有问题，在本任务改动的函数里），留待阶段小结由用户决定 |
| 4.2 | `pytest tests/test_run_lifecycle.py -q`；`pytest tests/ -q` | 4 passed；241 passed | 实现前 4 个失败。另发现并修复：Windows 上 bash 命令超时只杀 shell，孙进程继续占用输出管道，命令超时实际不生效（测试中 2 秒的命令超时拖到 12 秒的外层超时才结束）。改为终止整个进程树；`taskkill` 本机耗时约 2.3 秒，超过规格的 2 秒，Windows 上改用进程快照加 `TerminateProcess`（按创建时间排除 PID 复用），失败时退回 `taskkill`。POSIX 上使用新会话加 `killpg`，本机未验证 |
| 4.3 | `pytest tests/test_access_audit.py -q`；`pytest tests/ -q` | 14 passed；244 passed | 实现前 2 个失败（“没有密钥”场景在实现前已通过，属于反向断言）。去重放在 `ToolManager._emit_audit`：审计信息带 `once_key` 时，有运行上下文用 `first_time`，否则按管理器去重；同时给所有审计信息补上 `node_id`（规格要求的“所属节点”，3.2 时缺） |
| 4.4 | `pytest tests/test_run_lifecycle.py tests/test_recursive_execution.py -q`；`pytest tests/ -q` | 25 passed；254 passed | 实现前：取消场景卡住（测试本身也有错：假工具参数不合规导致工具从未执行，已改正），时长上限、父节点随子节点停止等失败。`BaseAgent.run` 改为外层包装（原主体改名为 `_run_loop`），单独处理 `RunStopped`；`base.py` 中所有 `except Exception` 前加 `except RunStopped: raise`。结束状态用英文常量 completed/failed/cancelled/budget_exceeded，与 Scheduler 的任务状态对应。连续跑 10 次中有 1 次失败未能复现，出现在机器负载较高的那次（14 秒，平时约 10 秒），疑似计时断言（取消 2 秒内结束、时长上限）在负载下不稳，记入未解决 |
| 4.5 | `pytest tests/test_run_lifecycle.py tests/test_recursive_execution.py -q`；`pytest tests/ -q` | 28 passed；257 passed | 实现前 2 个（默认与快速失败两种模式）失败，停止信号照常上抛的测试实现前已通过。异常在 `_execute_task` 内转成失败结果，后续沿用原有的失败处理（计划中记为 FAILED）。停止异常经 `gather` 上抛时同批其他任务不被主动取消，它们在下一个检查点自行结束 |
| 4.6 | `pytest tests/test_run_lifecycle.py -q`；`pytest tests/ -q` | 21 passed（-k TestScheduler 4 passed）；261 passed | 实现前 3 个失败（完成状态的测试实现前已通过）。`SchedulerConfig` 新增 `budget` 和 `models_config_path`，`entry/main.py` 从 settings.yaml 传入；价格表按模型的 id 和 name 登记。根节点的 `AgentContext.task_id` 现在设为任务标识（原为空，仅用作运行标识，已确认没有其他读取处）。`cancel_task` 原有的立即置为 cancelled 和 `agent.stop()` 保留 |
| 5.1 | `pytest tests/test_trace.py tests/test_monitor_events_characterization.py -q`；`pytest tests/ -q` | 17 passed；265 passed | 实现前 4 个全部失败。`test_monitor_events_characterization.py` 未改动。另让 `read_events` 忽略不认识的字段，较新的事件文件在旧读取方上也不会整行丢弃 |
| 5.2 | `pytest tests/test_trace.py -q`；`pytest tests/ -q` | 10 passed；271 passed | 实现前 6 个失败。新增事件和工具事件都带 `task_id`（取运行标识）和 `span_id`；工具的调用与结果两条事件共用一个步骤标识，结果事件补上耗时和状态。`llm_call` 事件的元数据不含完整消息，完整内容留给 5.3 的内容存储。成本未知时 `cost` 为空、`cost_known` 为假 |
| 5.3 | `pytest tests/test_trace.py -q`；`pytest tests/ -q` | 17 passed；276 passed | 实现前 2 个失败（“没有追踪目录”的测试实现前已通过）。`RunContext` 新增 `trace_dir`、`store_content`、`trace_failures`；`Scheduler` 把追踪目录设为 `<workspace_root>/.monitor/<task_id>`，`trace.store_content` 经 `SchedulerConfig.trace` 从 settings.yaml 传入。内容写入失败计入 `trace_failures`，供 5.5 使用。另修复 4.2 的计时不稳：命令超时测试的 2 秒在负载下不够 Python 启动（pid 文件未写出），改为 6 秒，连跑 3 次通过；4.4 记录的那次偶发失败应是同一原因 |
| 5.4 | `pytest tests/test_trace.py -q`；`pytest tests/ -q` | 18 passed；279 passed | 实现前 3 个全部失败。快照写在 `<trace_dir>/config_snapshot.json`，含生效设置（`SchedulerConfig.settings`，`entry/main.py` 传入 settings.yaml 内容）、根节点配置、根节点实际使用的模型引擎配置、模型标识和上限。脱敏两层：环境变量中的密钥值替换，名称像密钥的字段的字符串值也替换（数值字段如 `max_tokens` 不受影响）。`run_finished` 在 `finally` 中发出，异常路径状态为 failed，带合计、各节点用量和已用时长 |
| 5.5 | `pytest tests/test_trace.py tests/test_monitor_events_characterization.py -q`；`pytest tests/ -q` | 34 passed；282 passed | 实现前 2 个失败（“追踪完整时不标明”的测试实现前已通过）。`EventCollector` 分别计数写入失败（按批次）和回调异常，回调异常不再静默而是记警告日志；`Scheduler` 把事件计数与内容存储、配置快照的失败（`RunContext.trace_failures`）相加后写入结果。`run_finished` 本身写入失败时已无法反映到结果中，这一点由 5.6 的补发处理 |
| 5.6 | `pytest tests/test_fallback_events.py tests/test_config_generator.py tests/test_factory.py -q`；`pytest tests/ -q` | 27 passed；289 passed | 实现前 7 个全部失败。六个兜底点代码：plan_parse_failed、config_generation_fallback（未设提供方和模型分析失败两处）、tool_args_invalid_json、output_fallback、unknown_tool_skipped、trace_write_failed。公共函数 `monitor.events.emit_fallback`。追踪写入失败的那一处：失败时计数并记下丢失的事件数，下一次写入成功时在同一批之前补写一条 fallback 事件。各处兜底行为本身未改 |
| 5.7 | `pytest tests/test_trace_cli.py -q`；`pytest tests/ -q`；手动：用脚本化模型跑根节点 1 次、子节点 3 次调用，生成事件文件后执行 `python -m fractalclaw.monitor.trace_cli summary demo --workspace-root <目录>` | 5 passed；294 passed；手动输出可读：Root 1 次、Child 3 次、合计 4 次，token 与成本合计等于两行之和 | 实现前因模块不存在而收集报错。参数是 `.jsonl` 路径或现存文件时直接读，否则当作 task_id 在 `<workspace_root>/.monitor/` 下找。成本部分未知时注明次数，全部未知时显示“未知”。在 Git Bash 中输出中文需 `PYTHONIOENCODING=utf-8`（控制台编码问题，PowerShell 下正常未核实）；表头含中文时列对齐略有偏差 |
| 6.1 | 文档检查：文件存在，六篇各有出处链接和“与本设计的关系” | 通过 | 六篇的 arXiv 摘要页和 HTML 全文都已打开，但多数只逐字读到正文前段，后段来自自动摘要，文件开头逐篇写明覆盖范围。最重要的待核实项：2512.08296 图 4 的异构团队结果（弱编排、强子 Agent 更好），与本设计的前提方向相反 |
| 7.1 | `pytest tests/ -q`；`ruff check .`；`mypy src/fractalclaw`；基线测试节点标识对照 | 294 passed；ruff 1046（≤1105）；mypy 375（≤379）；原有 147 个测试全部存在 | 验收条件 1 到 12、15 逐条对应测试，写在本文件“验收条件”表中；13 已产出待 CP0 确认，14 留给任务 10.1 |
| 8.1 | `pytest tests/test_experiments.py -q`；`pytest tests/ -q` | 12 passed；307 passed | 实现前因模块不存在而收集报错。格式错误（缺 id、id 重复、split 不合法、缺任务文本、缺验收条件、验收条件既无 file 也无 command、正则非法）都在加载时报错，信息含任务标识；缺 id 时用序号 #n。命令型验收在产物目录中以 shell 运行，默认超时 120 秒 |
| 8.2 | `pytest tests/test_experiments.py -q`；`pytest tests/ -q` | 22 passed；317 passed | 实现前因模块不存在而收集报错。不允许委派的组经 `apply_group` 把 `planning.max_depth` 设为 0。运行器为每组每任务建独立工作区根，经 `Scheduler` 执行，组配置写入配置快照的 `settings.experiment`；成败只看验收条件，异常、超出预算、取消计为失败；用量取自追踪中的 `run_finished`。`groups.yaml` 的 strong、small 模型留空，待用户确定（design.md Open Questions）。写测试时一处设计有误（首次调用即超限导致文件未写出），已改为每次 600 token |
| 8.3 | `pytest tests/test_experiments.py -q`；`pytest tests/ -q` | 27 passed；322 passed | 实现前因模块不存在而收集报错。指标按组汇总六项（另带 token 合计和价格未知的调用次数，后者大于 0 时表中成本加星号）；每次成功的成本在没有成功时为空。`python -m experiments.baseline` 默认跑 A、B、L 的开发集，结果写入 `experiments/results/<时间戳>.json`，各次运行的工作区放在 `experiments/results/runs/<时间戳>/`，整个目录已加入 `.gitignore`。真实模型的构造函数 `build_real_agent` 只测了未配置模型时报错，真实调用留给任务 10.2 |
| 8.4 | `python -c "from experiments.harness.taskset import load_taskset; load_taskset(...)"`；`pytest tests/test_experiments.py -q`；`pytest tests/ -q` | 加载成功；40 passed；335 passed | 草案：12 个任务（dev 8、holdout 4；项目类 9、调研类 3，调研材料写在任务文本里，不需要网络），数量与难度于 2026-12-11 经用户确认。比要求的抽查更严：每个任务都对空目录判定失败、对手工准备的正确产物判定通过。命令型验收调用 PATH 上的 python |
| 9.1 | `pytest tests/test_trace_cli.py -q`；`pytest tests/test_trace.py -q`；`pytest tests/ -q` | 15 passed；23 passed；342 passed | 实现前 7 个新测试失败。原追踪没有节点的终止原因，新增事件类型 `node_finished`（`BaseAgent.run` 结束时发出：成败、结束状态、终止原因、错误信息；停止时终止原因取 cancelled 或 budget_exceeded），规格要求的“每一环的终止原因”依赖它，归档时把该事件补进 execution-trace 规格。`chain` 取最早失败的叶节点（自身失败且没有失败子节点）沿父节点到根；没有结束记录的祖先仍列出、原因为“未记录”。`diff` 优先取 `run_finished` 的合计和耗时，没有时由 llm_call 汇总，都没有时显示未知。节点经重规划后的最终错误是重规划的汇总信息，不一定含循环终止的原文，终止原因字段不受影响。ruff 1058、mypy 374 |

## 规格一致性

2026-12-11 用规格一致性检查（vr-spec-verify），由不带本会话上下文的子 agent 只读完成，对照 `tasks.md`、7 个能力的规格变更、`design.md` 与代码；只看测试是否存在，不运行测试。

| 维度 | 状态 |
|---|---|
| 完整性 | 任务 31/33 完成；10.1、10.2 由用户于 2026-12-10 决定暂缓。7 个能力共 39 条需求，均为 ADDED，全部在代码中找到实现 |
| 正确性 | 39 条中 38 条与规格一致，1 条偏离（见 WARNING，已修）；全部场景都有对应测试，其中 2 个只覆盖到工具层或只断言超时取值 |
| 一致性 | M0、M1 的设计决策基本遵守（依赖方向、RunContext 传递、停止异常单独捕获、事件字段只增不改、实验层放在包外、不新增 `fractal` 子命令） |

### CRITICAL

无。

### WARNING

| 问题 | 处理 |
|---|---|
| 节点因取消或超出预算停止时，结果 `metadata` 没有 `termination_reason`（agent-loop「终止原因可见」）；`_stopped_result` 只写了 `run_status` | 已修（02497c4）：按停止类型写入 cancelled 或 budget_exceeded；`TestBudget::test_token_limit`、`TestCancelDuringRun::test_cancel_during_second_tool_call` 各加一条断言，修复前失败 |

### SUGGESTION

| 建议 | 处理 |
|---|---|
| 工作流步骤调用模型时不传工具定义（变更前即如此） | 未改，已记为范围外问题 I-002 |
| 工作流步内续接循环没有显式检查点 | 未改：模型引擎和工具管理器的检查点已覆盖，行为等价 |
| 失败的模型调用计入 `trace_cli summary` 的调用次数，但不计入账本，两处的调用次数可能不一致 | 未改，待用户决定口径，见“未覆盖的范围” |
| 「取消时终止子进程」只测到工具管理器一层；「bash 命令超时不被提前截断」只断言超时取值 | 未改：取消的端到端由 `TestCancelDuringRun`、`TestScheduler::test_cancel_task_stops_agent_tree` 覆盖 |
| 同步实现的工具不受统一超时约束 | 未改：内置工具和注册生成的工具都是协程，规格目前成立 |
| 设计子系统 12 要求实验中关闭项目记忆和长期记忆，实验层没有处理 | 已修（10.2 的准备）：`build_real_agent` 给根节点和工厂派生的子节点都用 `isolated_memory_config`，关闭项目记忆、会话、日志和工作记忆，全局记忆放在本次运行独有的临时目录；`MemoryManager` 改为遵守此前未生效的 `MemoryConfig.global_memory_path`。测试 `TestRealAgentMemory`、`TestGlobalMemoryPath`，修复前失败；全量 377 passed，ruff 1077、mypy 374 |

### 结论

无 CRITICAL，唯一的 WARNING 已修复。规格一致性检查不能代替验收，验收证据见下文。

## 回归验证

失败项逐个对照测试基线，标明是新增还是历史遗留。HEAD 为 02497c4。

| 类别 | 命令 | 结果 | 新增失败 | 历史遗留 |
|---|---|---|---|---|
| 静态检查 | `ruff check .`；`mypy src/fractalclaw` | 1075 个；374 个 | 无（基线 1105、379） | 均为存量问题，数量低于基线 |
| 单元与集成 | `pytest tests/ -q` | 375 passed | 无 | 无 |
| 兼容性回归 | `git archive 6265d0c tests` 后对两边分别 `--collect-only`，按节点标识对照 | 基线 147 个测试全部存在，并在全量中通过 | 无 | 无 |
| 端到端 | 脚本化模型经真实 `Scheduler` 运行基线命令，再对产生的事件文件运行 `trace_cli`（见 QA）；真实模型的端到端是任务 10.1，暂缓 | 通过 | 无 | — |
| 性能 | `pytest tests/ -q --durations=5` | 全量 46.7 秒；最慢 6.9 秒，是两个 bash 超时测试，按设计要等到超时 | 无 | — |
| 安全 | `git ls-files` 确认 `.env`、`configs/agents/*.yaml`、`experiments/results/` 未入库；扫描 6265d0c..HEAD 的新增行，查常见密钥格式；验收命令的环境去掉密钥变量、输出脱敏（`TestChecks`） | 无发现 | 无 | — |
| Hook 与 CI | 项目未配置 Git Hook 和 CI | 不适用 | — | — |

## 审查

| 意见 | 来源 | 处理 |
|---|---|---|
| bash 工具超时或取消时只在 shell 仍存活时杀进程树，后台子进程（`cmd &`、`start /b`）存活 | 组 1–9 审查（工具层） | 已修：无论 shell 是否退出都终止进程树；Windows 上 shell 已退出时不杀根 PID、只杀命令启动后创建的子进程。测试 test_timeout_kills_background_child_after_shell_exits |
| 提供方 OpenAICompatibleProvider.stream 在已交出内容后遇 429 仍自行重试，回复文本重复（如 HelHello）；早于本变更 | 组 1–9 审查（LLM 层） | 已修（f07263e）：已交出内容后不在提供方内重试，交给引擎整体重试（引擎重试会丢弃部分分块）。测试 TestProviderStreamRetry |
| 实验验收命令用 shell=True 运行：Windows 上超时只结束 shell，孙进程占着输出管道使整批卡住；产物目录中的 python.bat 可顶替解释器；命令继承模型凭据、输出未脱敏；stdin 未关闭；timeout 格式错误时报错不点名任务 | 组 1–9 审查（实验层） | 已修：命令按 POSIX 规则拆参、不经 shell，开头的 python 换成当前解释器；独立进程组，超时结束整棵树；stdin 为 DEVNULL；环境去掉密钥名变量，输出按密钥值脱敏；timeout 校验点名任务。测试 TestChecks 新增 5 条、test_malformed_tasks 新增 1 条 |
| trace_cli 的 parents.setdefault 记下第一次见到的父节点；工厂在挂接子节点前发出的事件 parent_agent_id 为空，chain 停在子节点，summarize 同样 | 组 1–9 审查（追踪层） | 已修：只取非空的 parent_agent_id。测试 test_event_before_attach_does_not_cut_chain |
| trace_cli diff 在有价格未知的调用时把成本显示为 0 或部分和 | 组 1–9 审查（追踪层，Optional） | 已修：合计里有 unknown_cost_calls 时成本按未知显示，差值也为未知。测试 test_unknown_price_is_not_zero |
| 并行批次（gather 与 fail-fast 两条路径）在子任务抛出 RunStopped 时立即向上抛出，兄弟任务在 RUN_FINISHED 之后继续运行，合计偏低、事件丢失或写错文件 | 组 1–9 审查（Agent 运行时） | 已修：先等同批全部子任务结束再抛出第一个停止信号（_gather_all）。测试 test_stop_waits_for_running_siblings（两种模式） |
| 配置生成的兜底事件（config_generator 807、886 行）没有 task_id，且在调度器建立追踪之前发出：丢失或写进上一个任务的事件文件 | 组 1–9 审查（Agent 运行时） | 已修：main.py 在生成配置前用 open_task_trace 为本任务建立收集器；收集器给没有 task_id 的事件补上本任务。测试 TestPreRunEvents |
| 工作流路径 _run_workflow 不看调用错误和空转上限：总是 success=True、没有 termination_reason，_loop_stop_reason 带进后续步骤 | 组 1–9 审查（Agent 运行时） | 已修：达到上限时结束工作流、不再执行后续步骤；结果按终止原因给出 success、error 和 termination_reason（answered、max_iterations、tool_error_limit、idle）。测试 TestWorkflowLoop 新增 3 条 |
| run_one 在 try 之外出错（验收、读事件文件）会中断整批；load_events 遇到不完整的 UTF-8 字节抛错 | 组 1–9 审查（实验层，Optional） | 已修：run 逐个任务兜底，出错记为该任务失败；load_events 用 errors=replace 读取并跳过坏行。测试 test_error_outside_execution_does_not_stop_batch、test_load_events_tolerates_broken_bytes |
| 引擎重试之间不检查取消和预算：已取消的运行仍会发起重试调用 | 组 1–9 审查（LLM 层，Optional） | 已修：complete 与流式两条路径在每次重试等待后调用 _checkpoint。测试 test_cancel_during_retry_wait_stops_next_attempt |
| 提供方返回字段齐全但全为 0 的用量时记为 0 token，不估算 | 组 1–9 审查（LLM 层，Optional） | 已修：输入、输出 token 都为 0 时按文本估算并标记 usage_estimated。测试 test_zero_usage_is_estimated |
| 基线任务集的验收条件能放过错误答案：决策记录推荐方案 A 也通过；天数取绝对值通过；peek、空栈/空队列 IndexError、remove 的 KeyError、至少三个测试未检查；表格正则过宽 | 组 1–9 审查（实验层，Optional） | 已修：只加严验收条件，任务文本不变（已确认的任务集内容不变）。推荐段按否定词排除方案 A；加反向天数、周日；加 peek 与异常检查；数测试函数；表格要求分隔行且三种策略各占一行。测试 test_wrong_answer_fails（6 种错误答案） |

## QA

产品是命令行工具和 Python 库，没有 Web 界面，未做浏览器验证。在 PowerShell 中实际运行命令，检查输出和退出码。

| 路径 | 做法 | 结果 |
|---|---|---|
| `python -m experiments.baseline --help` | 直接运行 | 退出码 0，中文帮助正常显示。Git Bash 管道里显示为乱码，那是该终端的编码问题，PowerShell 中正常 |
| 未配置模型时运行基线 | `--tasks experiments/tasks/baseline.yaml`，`groups.yaml` 保持 strong、small 为空 | **修复前**：12 个任务全部记为失败，退出码 0，并写出结果文件，看起来像一次真实的 0% 基线。**修复后**（25bd6fc）：运行任何任务之前报出缺模型的对照组，退出码 2，不写结果文件 |
| 任务集文件不存在、对照组未定义 | `--tasks no_such.yaml`；`--groups Z` | **修复前**：打印 Python 调用栈。**修复后**：一行错误信息，退出码 2 |
| 基线命令的正常路径 | 临时脚本：两个任务（一个写出正确文件，一个连续调用不存在的工具）× A、B 两组，脚本化模型，经真实 `Scheduler` | 退出码 0，指标表和结果文件正确：A 组失败的任务为 failed，B 组（1000 token 上限）为 budget_exceeded；每条结果的事件文件都存在 |
| `trace_cli summary`、`chain`、`diff` | 对上面产生的事件文件运行，另对一个不存在的文件运行 `summary` | 前三者退出码 0：`chain` 给出终止原因“调用错误次数用尽”，成功的运行输出“运行没有失败的节点”，`diff` 中未定价的成本显示为未知。文件不存在时退出码 1，并给出一行提示 |
| 指标表的成本标记 | 同上 | **修复前**：价格未知时“每次成功成本”显示 0.0000 且不带星号。**修复后**（387a006）：两列成本都带星号 |

QA 中还看到：连续调用错误达到上限的节点仍会重规划，失败任务用了 22 次模型调用，上限是 3 轮。这是审查时列出的可选项，没有修，见“未覆盖的范围”。

## 验收条件

对应 `proposal.md` 的验收条件，逐条给出证据。

| 验收条件 | 证据（测试名、命令输出或可观察结果） | 结论 |
|---|---|---|
| 1 循环 | `test_agent_loop.py::TestMainLoop::test_three_tool_rounds_then_answer`、`test_task_text_sent_once`；`TestStepLoop::test_tool_rounds_within_a_step`；`TestWorkflowLoop::test_tool_rounds_within_a_workflow_step`；工作流节点的循环上限与终止原因：`TestWorkflowLoop::test_call_error_limit_ends_workflow`、`test_idle_limit_ends_workflow`、`test_answered_workflow_records_reason`（审查后补） | 通过 |
| 2 调用错误 | `TestToolCallErrors` 全部（未知工具、参数不合法、JSON 不合法、工具异常）；`TestLoopLimits::test_three_rounds_of_call_errors_end_node`、`test_correct_call_resets_error_count` | 通过 |
| 3 超时 | `test_tool_timeout.py::TestTimeout` 全部；`TestBuiltinTimeouts` 全部 | 通过 |
| 4 空转 | `TestLoopLimits::test_repeated_identical_calls_are_idle`、`test_different_arguments_are_not_idle`、`test_limits_are_configurable` | 通过 |
| 5 取消 | `test_run_lifecycle.py::TestCancelDuringRun::test_cancel_during_second_tool_call`、`TestBashCancellation::test_cancel_kills_running_command`、`TestToolCheckpoints::test_cancelled_run_does_not_execute_tool`、`TestScheduler::test_cancel_task_stops_agent_tree`、`test_llm_engine.py::TestCheckpoints::test_cancelled_run_does_not_call_provider`；审查后补：`TestBashCancellation::test_timeout_kills_background_child_after_shell_exits`、`TestRetryAndUsage::test_cancel_during_retry_wait_stops_next_attempt`；停止时的终止原因见 `test_cancel_during_second_tool_call` 的断言 | 通过 |
| 6 预算 | `TestBudget` 全部（token、时长、不设上限、并行子节点、共享账本）；`TestScheduler::test_budget_section_sets_limits`；`TestCheckpoints::test_exceeded_budget_does_not_call_provider`；`test_token_limit` 断言终止原因为 budget_exceeded（规格一致性检查后补） | 通过 |
| 7 并行异常 | `TestParallelIsolation::test_one_task_raises[False]`、`[True]`、`test_stop_signal_still_propagates`、`test_stop_waits_for_running_siblings[False]`、`[True]`（审查后补） | 通过 |
| 8 用量与汇总 | `test_trace.py::TestLLMCallEvents` 全部、`TestSpans` 全部；`test_llm_engine.py::TestMetering`、`TestOpenAIStreamingUsage`；`test_trace_cli.py::TestSummary::test_nodes_and_totals` 及手动运行（见 5.7 行） | 通过 |
| 9 快照与内容存储 | `TestSnapshotAndRunFinished::test_config_snapshot`；`TestContentStore::test_secret_not_stored_in_plaintext`、`test_disabled_store_writes_nothing` | 通过 |
| 10 追踪不完整 | `TestTraceIncomplete` 全部 | 通过 |
| 11 审计 | `test_access_audit.py::TestPathAudit` 全部、`TestSecretInheritanceAudit` 全部；`test_trace.py::TestAuditEvents::test_path_audit_emitted` | 通过 |
| 12 六处兜底 | `test_fallback_events.py` 的 7 个测试（配置生成兜底有两个触发点） | 通过 |
| 13 论文对照 | `research/papers-diff.md`（人工验收，CP0 汇报） | 已产出，待 CP0 确认 |
| 14 真实模型端到端 | 任务 10.1，2026-12-10 用户决定暂缓（尚无真实模型的 API Key）；需要用户选定模型并同意费用；范围外问题 I-001（真实提供方无法构造）已于 acae21f 修复 | 未进行 |
| 15 回归 | 阶段 5 收尾（HEAD 02497c4）：`pytest tests/ -q` 375 passed；基线 147 个测试按节点标识逐一比对全部存在（`git archive 6265d0c tests` 后 `--collect-only` 对照）；`ruff check .` 1075 个（基线 1105）；`mypy src/fractalclaw` 374 个（基线 379）。详见“回归验证” | 通过 |
| 16 批量运行与指标 | `test_experiments.py::TestMetrics::test_two_groups_three_tasks`（两组三任务，六项指标、六条结果、每条结果的事件文件存在）；`TestRunner::test_agent_claims_success_but_checks_fail`、`test_one_task_error_does_not_stop_batch`、`test_budget_exceeded_counts_as_failure` | 通过（脚本化模型） |
| 17 一条命令跑三组 | `TestBaselineCommand::test_runs_three_groups_and_writes_results`（脚本化模型，输出 A、B、L 并写出结果文件）。真实模型上的运行是任务 10.2，随 10.1 暂缓；`experiments/groups.yaml` 的 strong、small 模型待用户确定；基线任务集 `experiments/tasks/baseline.yaml` 的数量与难度已于 2026-12-11 经用户确认 | 自动化部分通过；人工验收待 CP1 |
| 18 归因链与运行对比 | `test_trace_cli.py::TestChain` 全部（子节点调用错误次数用尽后根节点失败、最早失败的叶节点、成功运行无链路）；`TestDiff` 全部；`test_trace.py::TestNodeFinished`（节点结束事件记录终止原因）。提案写的是“成功率、成本、耗时的差异”，单次运行的 diff 输出结束状态（成败）、调用次数、token、成本、耗时；成功率的差异由第 17 条的基线结果文件按组给出 | 通过 |
| 19 默认硬上限 | `TestGroups::test_default_budget_and_override`、`test_shipped_groups_have_limits`；`TestRunner::test_default_budget_in_snapshot`（配置快照中有默认上限） | 通过 |

## 未覆盖的范围

- **真实模型**：任务 10.1、10.2 暂缓。所有验证都用脚本化模型。真实提供方只验证了能构造、能对关闭的端口报网络错误（I-001）；流式用量、`stream_options` 兼容性、真实费用都没有在真实模型上验证。
- **实验中的记忆隔离**：已处理（见规格一致性的 SUGGESTION 表），只用脚本化替身验证了配置，未在真实运行中验证。
- **调用次数的两种口径**：失败的模型调用计入 `trace_cli summary`，不计入账本和 `run_finished` 合计，模型调用失败时两处的数字会不一致。需要用户决定口径，并写进 execution-trace 规格。
- **循环上限之后仍重规划**：调用错误或空转达到上限时，节点仍按普通失败重规划，终止原因保留，但模型调用次数会成倍增加。
- **审查中未修的可选项**：事件文件预览未脱敏（部分早已存在）；`models.yaml` 格式错误时任务停在 RUNNING；`on_call` 回调失败可能触发重试并重复计数；不认 `stream_options` 的提供方每次调用多一次请求；Windows 进程树终止中的 PID 复用竞争；`allow_delegation: "false"` 字符串被当作真；启动时读三次全局设置；名称含 TOKEN 的设置（如 `tokenizer`）在快照中被遮盖。
- **范围外问题**：I-002 至 I-004 已记入 `.viberigor/issues.md`，状态为待提交。
- **节点结束事件的规格**：已在阶段 6 补进 execution-trace 的规格变更（需求“节点结束事件”），并随同步进入正式规格；证据 `test_trace.py::TestNodeFinished`、`test_trace_cli.py::TestChain`。

## 交付

交付时的提交：见本节所在的提交；代码与 985e6c7 相同。交付前门禁（2026-12-11）：`pytest tests/ -q` 377 passed；`ruff check .` 1077 个（基线 1105）；`mypy src/fractalclaw` 374 个（基线 379）。

交付范围与 `tasks.md` 的差异：33 个任务完成 31 个。任务 10.1、10.2（真实模型）没有做，用户于 2026-12-11 决定先交付、之后补做；验收条件第 14 条未进行，第 17 条只有自动化部分通过。正式规格里的行为都只在脚本化模型上验证过。

变更说明（项目没有 CHANGELOG，按流程写在这里）：

- **工具循环修复**：模型连续多轮要求调用工具时，循环会一直执行到模型给出回答；此前只执行第一轮。同一条任务不再在后续轮次重复发送。
- **调用错误不再中断运行**：未知工具名、参数不合法、JSON 不合法、工具抛异常，都作为结果返回给模型让它改正。连续 3 轮调用错误，或连续 3 轮完全相同的调用，节点以对应的终止原因结束（次数可在 `configs/settings.yaml` 调整）。
- **工具超时**：每次工具调用都有超时，默认 30 秒；`bash`、`llm_generate`、`tavily_search` 声明了更长的超时，行为与此前一致。超时或取消时 `bash` 会结束整个进程树。
- **取消与预算**：取消任务会真正停止整棵 Agent 树。新增整棵树共享的 token、成本、时长上限，默认不设上限；在 `settings.yaml` 的 `budget` 一节开启。运行有四种结束状态：完成、失败、已取消、超出预算。
- **并行批次**：一个子任务抛异常不再拖垮同批的其他子任务。
- **追踪**：每次运行在 `workspace/.monitor/` 下记录模型调用的用量、节点与步骤的跨度、配置快照（密钥已遮盖）、兜底事件和审计事件；完整的提示与回复单独存放并脱敏。原有的监控事件保持兼容。
- **新命令**：`python -m fractalclaw.monitor.trace_cli summary|chain|diff`，分别给出用量汇总、失败归因链、两次运行的对比。价格未知的模型成本显示为未知，不记为 0。
- **实验层**（仓库根的 `experiments/`）：任务集与验收条件、A/B/L 三个对照组、批量运行与指标汇总，`python -m experiments.baseline --tasks experiments/tasks/baseline.yaml` 一条命令跑三组。实验默认每次运行上限 30 万 token、1200 秒，记忆互相隔离。
- **使用前要做的事**：跑真实模型的基线前，要在 `experiments/groups.yaml` 填强模型和小模型，并核对 `configs/models.yaml` 里它们的价格；没填时命令以退出码 2 报错，不产生结果文件。
- **已知限制**：见“未覆盖的范围”。其中对使用影响最大的两条：所有行为尚未在真实模型上验证；节点达到循环上限后仍会重规划，模型调用次数会成倍增加。

| 步骤 | 状态 | 链接或说明 |
|---|---|---|
| 规格同步 | 已做 | 7 个能力的规格变更合并进 `.viberigor/specs/`（此前没有正式规格，全部为新增），共 39 条需求；其中“节点结束事件”是本阶段补进 execution-trace 的 |
| 提交 | 已做（本地） | `main` 分支，6265d0c 之后的提交 |
| 推送 | 已做 | 2026-12-11 经用户同意，`main` 直接推送到 `origin`（29630da..7384ac0，61 个提交） |
| PR | 未做 | 用户选择直接推送 `main`，不走 PR |
| CI 与审批 | 未做 | 没有走 PR |
| 合并 | 不适用 | 直接推送 `main` |
| 发布及发布后验证 | 不适用 | 本项目是本地使用的框架，没有发布步骤 |

本任务记下的范围外问题：

- I-001（`OpenAICompatibleProvider` 在当前环境中构造失败）：已于 acae21f 修复。
- I-002（工作流步骤不向模型发送工具定义）、I-003（未执行的工具调用留在对话历史里）、I-004（`read_events` 遇到缺少 `event_type` 的行时丢弃其后的事件）：待提交。用户于 2026-12-11 决定暂缓，保持待提交，下一个任务的阶段 6 再问；问题清单的提交方式和提交位置尚未设置。
