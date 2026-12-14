# Tasks

分组对应 `design.md` 的迁移顺序和检查点。每组最后一个任务是检查点：停下请用户确认，确认后再进入下一组。测试一律用 `tests/fakes.py` 的脚本化模型、假工具和临时目录；凡是“发给模型什么”的行为，断言请求内容（消息、工具定义、`response_format`），不只断言结果。

## 1. 开关与 I-007（检查点 CK1）

- [x] 1.1 脚本化提供方记录每次调用的配置
  - Files: `tests/fakes.py`、`tests/test_fakes.py`
  - Steps: 先在 `tests/test_fakes.py` 写失败的测试：调用后能读到每次调用的 `LLMConfig`（含 `response_format`、`model`）→ 在 `ScriptedProvider` 增加 `configs_seen` 列表，`complete` 和 `stream` 都记录 → 跑测试
  - Verify: `pytest tests/test_fakes.py -q` 通过；`pytest tests/ -q` 仍为 381 passed 以上
  - No test needed: 测试辅助代码，不改产品行为；它自己的测试即验证

- [x] 1.2 `harness` 配置段与执行路径开关
  - Files: `configs/settings.yaml`、`src/fractalclaw/agent/loader.py`（及其设置数据类）、`tests/test_loader.py`
  - Steps: 先写失败的测试：未设置时 `protocol` 为 `legacy`、`max_parallel` 为 2、`retry_limit` 为 1、`models.strong/small` 为空、命令白名单有默认值；`protocol: v3` 报配置错误并列出合法取值 → 在 `settings.yaml` 加 `harness` 段（`protocol: legacy`）→ loader 读取并校验 → 跑测试
  - Verify: `pytest tests/test_loader.py -q` 通过，新测试覆盖 planning-protocol“执行路径开关”的“非法取值”场景

- [x] 1.3 用完迭代次数可以判为未完成（I-007）
  - Files: `src/fractalclaw/agent/base.py`（`AgentConfig`、`_execute_self` 结尾）、`tests/test_agent_loop.py`
  - Steps: 先写两个测试：开关打开、`max_iterations=2`、工具都成功时结果不是成功、错误为“达到迭代上限”、终止原因为 `max_iterations`；开关关闭时与现有行为一致 → 第一个测试失败后，在 `AgentConfig` 加 `iteration_limit_is_failure: bool = False`，`_execute_self` 结尾按它判定 → 跑测试
  - Verify: `pytest tests/test_agent_loop.py -q` 通过；`TestMainLoop::test_max_iterations` 未修改且通过
  - Depends on: 1.1

- [x] 1.4 检查点 CK1
  - Files: `.viberigor/changes/planner-executor-path/verification.md`、`.viberigor/state/workflow-state.md`
  - Steps: 跑全量测试和参考检查 → 记录结果 → 停下请用户确认
  - Verify: `pytest tests/ -q` 全部通过（原有测试无删除、跳过）；`ruff check .` 不高于 1077，`mypy src/fractalclaw` 不高于 374
  - No test needed: 检查点，不改代码
  - Depends on: 1.2、1.3

## 2. 协议、目录、提供方与验收（检查点 CK2）

- [x] 2.1 计划结构与代码校验
  - Files: `src/fractalclaw/orchestration/__init__.py`、`src/fractalclaw/orchestration/protocol.py`、`tests/test_orchestration_protocol.py`
  - Steps: 先写测试：合法计划通过；空内容、非 JSON、缺字段各判不合法；未知类型、依赖成环、引用不存在的依赖、无依赖子任务产物重叠（直接与传递依赖各一例）、有依赖子任务同路径允许、只有存在性检查、路径越出工作区、正则不可编译、命令不在白名单各判不合法，原因文本指出对象 → 用 pydantic 定义计划、子任务、三种验收条件，实现 `parse_and_validate(text, catalog_types, allowlist)` 返回计划或错误列表；为每个输出自动附加存在性检查 → 跑测试
  - Verify: `pytest tests/test_orchestration_protocol.py -q` 通过，planning-protocol“计划由代码校验”的六个场景各有对应测试
  - Depends on: 1.2

- [x] 2.2 类型目录
  - Files: `configs/agent_types/code_write.yaml`、`code_modify.yaml`、`research.yaml`、`generic.yaml`、`src/fractalclaw/orchestration/catalog.py`、`tests/test_orchestration_catalog.py`
  - Steps: 先写测试：加载得到四个类型及其工具、档位、迭代上限（默认 20）；缺必填字段、未知工具名、档位不合法各报配置错误 → 写四个类型文件（提示词模板按 `design.md` 决策 4，`research` 的默认验收按 v2 任务集的调研题确定）→ 实现加载与校验 → 跑测试
  - Verify: `pytest tests/test_orchestration_catalog.py -q` 通过
  - Depends on: 2.1

- [x] 2.3 提供方解析器
  - Files: `src/fractalclaw/orchestration/providers.py`、`tests/test_orchestration_providers.py`
  - Steps: 先写测试：`strong/small` 未设置时 `strong` 取根节点模型、`small` 取 `strong`；覆盖表注册的模型直接返回对应实例；未覆盖的模型按 `models.yaml` 的 `provider` 字段从 `ProviderPool` 取（用 monkeypatch 的池验证传入的提供方名）；模型未登记报配置错误且不退回默认提供方 → 实现 `ProviderResolver` → 跑测试
  - Verify: `pytest tests/test_orchestration_providers.py -q` 通过
  - Depends on: 1.2

- [x] 2.4 确定性验收
  - Files: `src/fractalclaw/orchestration/verify.py`、`tests/test_orchestration_verify.py`
  - Steps: 先写测试：产物存在、缺失；匹配、不匹配；命令退出码 0 与 1（`python -c` 构造）；命令超时（`python -c` 睡眠并启动一个子进程，超时后父子进程都已结束）；环境中设置 `DEEPSEEK_API_KEY` 时命令看不到它；命令以参数列表启动（含 shell 元字符的参数不被解释）→ 实现 `verify(checks, workdir)`，复用 `bash` 工具结束进程树的做法 → 跑测试
  - Verify: `pytest tests/test_orchestration_verify.py -q` 通过
  - Depends on: 2.1

- [x] 2.5 检查点 CK2
  - Files: `.viberigor/changes/planner-executor-path/verification.md`、`.viberigor/state/workflow-state.md`
  - Steps: 跑全量测试 → 记录结果 → 停下请用户确认，并请用户看四个类型的提示词模板
  - Verify: `pytest tests/ -q` 全部通过
  - No test needed: 检查点，不改代码
  - Depends on: 2.2、2.3、2.4

## 3. 编排（检查点 CK3）

- [x] 3.1 v2 事件类型与模型调用的角色、档位
  - Files: `src/fractalclaw/monitor/events.py`、`src/fractalclaw/llm/engine.py`（调用上报处）、`tests/test_trace.py`
  - Steps: 先写测试：新事件类型 `plan_validated`、`task_verified`、`repair_escalated`、`generic_executor_used`、`protocol_violation` 能写入并被 `EventCollector` 读回；`fallback` 新子类型 `plan_validation_failed`；给引擎设置角色和档位后，`llm_call` 事件元数据带 `harness_role`、`harness_tier`，未设置时不带（现有事件不变）→ 实现 → 跑测试
  - Verify: `pytest tests/test_trace.py tests/test_monitor_events_characterization.py tests/test_fallback_events.py -q` 通过
  - Depends on: 2.5

- [x] 3.2 执行者的构造、运行与禁止派生
  - Files: `src/fractalclaw/agent/base.py`（`AgentConfig` 加 `harness_role`、`harness_tier`；新增 `run_as_executor`；`_create_subagent` 检查）、`src/fractalclaw/agent/factory.py`（`create_executor`）、`tests/test_orchestration_executor.py`
  - Steps: 先写测试：`create_executor` 生成的节点发给模型的工具定义恰好是类型声明的工具；构造过程没有配置生成的模型调用；`run_as_executor` 只调用 `_execute_self` 一步，脚本只给执行所需的回复即可跑完（没有评估、反思调用），第一条用户消息为任务说明；执行者用完迭代次数时结果不是成功；对执行者直接调用 `_create_subagent` 时不产生子节点、返回错误、发出 `protocol_violation` 事件；`workspace_manager`、`scheduler` 为 `None` 时不报错 → 实现 → 跑测试
  - Verify: `pytest tests/test_orchestration_executor.py tests/test_factory.py tests/test_agent_loop.py -q` 通过
  - Depends on: 2.2、3.1

- [x] 3.3 规划：JSON 请求、校验、重试与退回
  - Files: `src/fractalclaw/orchestration/orchestrator.py`、`tests/test_orchestration_planning.py`
  - Steps: 先写测试：规划请求的 `response_format` 为 `{"type": "json_object"}`，提示词含 "json"、字段说明、示例、类型清单和根工作区文件清单；根节点自己的引擎配置没有 `response_format`；第一次不合法时第二次请求含错误原因、不含第一次回复；两次都不合法时发出两条计划校验事件和 `plan_validation_failed` 兜底事件，根节点自己执行且 `iteration_limit_is_failure` 为真；规划调用的 `llm_call` 角色为规划者 → 实现 `V2Orchestrator` 的规划部分 → 跑测试
  - Verify: `pytest tests/test_orchestration_planning.py -q` 通过
  - Depends on: 2.1、2.3、3.1

- [x] 3.4 波次、工作区与派发
  - Files: `src/fractalclaw/orchestration/orchestrator.py`、`tests/test_orchestration_waves.py`
  - Steps: 先写测试：按依赖分层，下游的工作区里有上游已通过的产物；`max_parallel=1` 时同层两个执行者不同时运行（用带延时的脚本化提供方记录时间区间）；每次尝试的工作区含根工作区全部文件（不含 `.monitor/`）和 `CONTRACT.md`；任务说明含目标、产物路径、验收条件原文和接口约定，派发时无额外模型调用；上游最终失败时下游不派发并标为跳过；节点报告的状态反映终止原因 → 实现 → 跑测试
  - Verify: `pytest tests/test_orchestration_waves.py -q` 通过
  - Depends on: 3.2、3.3

- [x] 3.5 验收与三级修复
  - Files: `src/fractalclaw/orchestration/orchestrator.py`、`tests/test_orchestration_repair.py`
  - Steps: 先写测试（强、弱两个脚本化提供方，经解析器覆盖表注入）：执行者报告成功但产物缺失判不通过；重试请求含上次失败的条件；升级后的请求发往强模型，对话不含小模型任何消息和失败信息，工作区不含上次尝试的文件；接手请求含完整计划和最近一次失败信息，使用 `generic` 模板；任一级通过即停；强档位子任务跳过升级；已通过的兄弟不重跑；每次尝试一条 `task_verified` 事件，升级和接手各一条 `repair_escalated`；设置费用上限后修复中超限，运行以“超出预算”结束且不再开始新尝试 → 实现 → 跑测试
  - Verify: `pytest tests/test_orchestration_repair.py -q` 通过
  - Depends on: 2.4、3.4

- [x] 3.6 聚合与运行结果
  - Files: `src/fractalclaw/orchestration/orchestrator.py`、`tests/test_orchestration_aggregation.py`
  - Steps: 先写测试：根工作区只出现通过的子任务声明的产物；未声明的文件、未通过的子任务的文件不出现；取通过的那次尝试的版本；有依赖的同路径产物取下游版本；同一波次同路径（绕过校验构造）发出 `protocol_violation` 并保留先完成者；全部通过时结果成功，有失败时错误列出失败和跳过的子任务；`_aggregate_child_outputs` 未被调用 → 实现 → 跑测试
  - Verify: `pytest tests/test_orchestration_aggregation.py -q` 通过
  - Depends on: 3.5

- [x] 3.7 根节点分流到 v2 路径
  - Files: `src/fractalclaw/agent/base.py`（`_run_loop` 开头，函数内延迟导入）、`tests/test_orchestration_e2e.py`
  - Steps: 先写测试：`harness.protocol: v2` 的根节点经 `run()` 走 `V2Orchestrator`，两个子任务分属 `code_write`（小档位）和 `generic`（强档位），规划与执行者请求分别发往两个脚本化提供方，`llm_call` 的模型标识与档位一致，`generic_executor_used` 事件一条；同一任务在 `legacy` 下的调用序列和事件类型与改动前一致；子节点（`parent_id` 不为空）不分流；`import fractalclaw.agent.base` 不导入 `orchestration` → 实现 → 跑测试
  - Verify: `pytest tests/test_orchestration_e2e.py -q` 通过；`pytest tests/ -q` 全部通过
  - Depends on: 3.6

- [x] 3.8 检查点 CK3
  - Files: `.viberigor/changes/planner-executor-path/verification.md`、`.viberigor/state/workflow-state.md`
  - Steps: 跑全量测试和参考检查 → 记录结果 → 停下请用户确认
  - Verify: `pytest tests/ -q` 全部通过；`ruff check .` 不高于 1077，`mypy src/fractalclaw` 不高于 374
  - No test needed: 检查点，不改代码
  - Depends on: 3.7

## 4. 实验层

- [x] 4.1 对照组的执行路径与执行者模型，C 组
  - Files: `experiments/harness/groups.py`、`experiments/harness/runner.py`、`experiments/baseline.py`、`experiments/groups.yaml`、`tests/test_experiments.py`
  - Steps: 先写测试：现有 A、B、L 配置加载结果不变；新字段 `protocol`、`executor_model_role`、`max_parallel` 被读取，`executor_model_role` 不在 `models` 中时报错；`v2` 组的根节点配置为 `harness.protocol: v2`、`harness.models` 按组设定；`v2` 组的提供方由解析器按模型条目取，不读 `DEFAULT_PROVIDER` → 实现 → 在 `groups.yaml` 加 C 组（`protocol: v2`、`model_role: strong`、`executor_model_role: small`、`max_parallel: 1`、`max_seconds: 3600`，`max_cost` 留待 CK4 与用户确认）→ 跑测试
  - Verify: `pytest tests/test_experiments.py -q` 通过
  - Depends on: 3.7

- [x] 4.2 v2 路径的指标
  - Files: `experiments/harness/metrics.py`、`experiments/harness/runner.py`（从事件文件收集）、`tests/test_experiments.py`
  - Steps: 先写测试：从构造的事件文件算出小模型 token 占比（升级后的强模型调用不计入）、升级触发率、接手率、通用执行者使用率、计划校验失败率、违规数；没有这些事件的组显示空缺；缺少新字段的旧结果文件能汇总 → 实现 → 对 CP1 的三个结果文件跑汇总，对比改动前的输出 → 跑测试
  - Verify: `pytest tests/test_experiments.py -q` 通过；`experiments/results/v2/20261211-214817.json`、`v2-rerun/20261212-084205.json`、`v2-qwen7b/20261213-211607.json` 的汇总输出与改动前一致
  - Depends on: 4.1

## 5. 集成检查

- [x] 5.1 C 组在脚本化模型上跑通（验收条件 11）
  - Files: `tests/test_experiments.py`
  - Steps: 写集成测试：两个任务的小任务集，C 组用强、弱两个脚本化提供方批量运行，其中一个子任务发生升级 → 输出六项指标和 `v2` 指标，结果文件含运行标识 → 跑测试
  - Verify: `pytest tests/test_experiments.py -k CGroupIntegration -q` 通过
  - Depends on: 4.2

- [x] 5.2 两条路径各跑一次同一任务
  - Files: `tests/test_orchestration_e2e.py`
  - Steps: 写测试：同一个任务分别以 `legacy` 和 `v2` 用脚本化模型运行，两次都端到端完成，`legacy` 一次不出现任何 `v2` 事件
  - Verify: `pytest tests/test_orchestration_e2e.py -q` 通过
  - Depends on: 3.7

- [x] 5.3 检查点 CK4：真实模型试跑前
  - Files: `.viberigor/changes/planner-executor-path/verification.md`、`.viberigor/state/workflow-state.md`、`experiments/groups.yaml`
  - Steps: 跑全量测试 → 核对 DeepSeek 密钥（只看长度）、本机 Ollama 与 `qwen2.5-32k:7b` 可用 → 停下请用户确认 C 组每次运行的费用上限和总上限，写入 `groups.yaml`
  - Verify: `pytest tests/ -q` 全部通过；用户在对话中确认了费用上限
  - No test needed: 检查点
  - Depends on: 5.1、5.2

- [x] 5.4 确认 DeepSeek 的 JSON 模式在思考模式下可用
  - Files: `.viberigor/changes/planner-executor-path/verification.md`
  - Steps: 用 C 组的规划者配置，对 v2 开发集的一个任务只发一次规划请求，检查返回非空且通过校验；不可用时按 `design.md` 的停止条件处理（关闭规划请求的思考模式再试一次，仍不行则停下询问用户）
  - Verify: `verification.md` 记录这次调用的结果、用量和费用
  - No test needed: 真实模型的人工验收
  - Depends on: 5.3

- [x] 5.5 真实模型上的 C 组试跑（验收条件 12）
  - Files: `experiments/results/`（gitignore）、`.viberigor/changes/planner-executor-path/verification.md`
  - Steps: 开启保持唤醒 → `python -m experiments.baseline --tasks experiments/tasks/baseline_v2.yaml --groups C --output-dir experiments/results/v2-c` → 用 `trace_cli` 抽查计划校验、验收和升级事件 → 汇总 C 组与 A、B、L 的指标
  - Verify: 运行端到端完成；结果文件中每个任务都有运行标识；`verification.md` 记录成功率、成本、耗时和 `v2` 指标，与 A、B、L 并列
  - No test needed: 真实模型的人工验收
  - Depends on: 5.4
