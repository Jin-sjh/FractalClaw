# 验证记录：planner-executor-path

任务起点提交：9d41a18

## 任务验证

每个任务完成时追加一行。只有这里有通过记录的任务才能在 `tasks.md` 里打勾。

| 任务 | 运行的命令或检查 | 结果 | 备注 |
|---|---|---|---|
| 1.1 | `pytest tests/test_fakes.py -q`；`pytest tests/ -q` | 新测试先失败（缺 `configs_seen`），实现后 5 passed；全量 382 passed | 测试辅助代码，不改产品行为 |
| 1.2 | `pytest tests/test_loader.py tests/test_factory.py -q`；`pytest tests/ -q` | 7 个新测试先以断言失败（建了空的 `HarnessConfig` 导出），实现后 25 passed；全量 389 passed | 命令白名单初始为 `python`、`pytest`（v2 任务集的验收全是 `python -c`），解决了 design.md 的一个未决问题；不合法配置在加载时报错且不缓存 |
| 1.3 | `pytest tests/test_agent_loop.py tests/test_factory.py -q`；`pytest tests/ -q` | 先加字段使测试以断言失败（`test_flag_on_reports_failure`），实现后 37 passed；全量 393 passed | `TestMainLoop::test_max_iterations` 未修改且通过；开关关闭的测试在实现前就通过（约束类测试，符合预期）；`create_from_config` 同步传递该字段 |
| 1.4 CK1 | `pytest tests/ -q`；`ruff check .`；`mypy src/fractalclaw` | 393 passed（起点 381 + 新增 12，原有测试无删除、跳过）；ruff 先是 1081（高于基线 1077，新增 5 条均为本任务的超长行、另有 1 条历史失败随 loader 改动消失），修正后 1076；mypy 374（与基线相同） | 发现：项目规则 `.viberigor/rules/scopes/agent.md` 写着“结构字段由代码构造，不让 LLM 生成”，v2 路径按已确认的方案改为“模型填写、代码校验”，`legacy` 不变；规则正文需在阶段 7 提请用户更新 |
| 2.1 | `pytest tests/test_orchestration_protocol.py -q` | 先建空导出，25 个以断言失败；实现后 35 passed；ruff、mypy 对新文件无错误 | “计划由代码校验”六个场景的对应测试：未知类型 `test_unknown_type`；依赖成环 `test_dependency_cycle`；无依赖产物重叠 `test_independent_outputs_overlap`、`test_siblings_under_common_parent_overlap`；有依赖同路径 `test_dependent_subtasks_may_share_output`、`test_transitive_dependency_may_share_output`；验收不可执行 `test_command_not_in_allowlist`、`test_bad_regex`；只有存在性检查 `test_only_exists_checks`。另：接受 ```json 代码块包裹的回复；产物路径统一规范化后再比较 |
| 2.2 | `pytest tests/test_orchestration_catalog.py -q` | 先建空导出，9 个失败；实现后 13 passed；ruff、mypy 对新文件无错误；另实际运行 research 的默认检查：合法 JSON 退出码 0，非法 JSON 退出码 1 | `default_checks` 采用模板形式（`when_suffix` + `{output}`），research 对 `.json` 产物加“能解析为 JSON”的检查（v2 任务集两道调研题的产物都是 JSON）；类型 id 必须与文件名一致；工具名按内置工具类的 `name` 校验 |
| 2.3 | `pytest tests/test_orchestration_providers.py -q` | 先建空类，10 个失败；实现后 10 passed；ruff、mypy 对新文件无错误 | 解析结果带 `api_model`（登记表的 `name`，发给接口用）和 `provider_name`；按标识查不到时再按 `name` 查。ProviderPool 中 Ollama 的默认地址缺 `/v1`（I-008，范围外），本机已在 `.env` 设置 `OLLAMA_BASE_URL`，不影响 |
| 2.4 | `pytest tests/test_orchestration_verify.py -q` | 先建空函数，12 个失败；实现后 12 passed（超时用例 3 秒超时后确认孙进程已结束）；ruff、mypy 对新文件无错误 | 异步实现，复用 `bash` 工具的 `_kill_process_tree`、`_new_process_group_kwargs`；开头的 `python` 换成当前解释器（工作区里的 `python.bat` 无法顶替）；输出中的密钥值遮盖。实验层 `experiments/harness/taskset.py` 有一份同步版的同类逻辑，本任务不合并，记为后续可简化之处 |
| 2.5 CK2 | `pytest tests/ -q`；`ruff check .`；`mypy src/fractalclaw` | 463 passed（CK1 的 393 + 第 2 组新增 70）；ruff 1076、mypy 374，均不高于基线 | 待用户确认，并请用户看 `configs/agent_types/` 四个类型的提示词模板 |
| 3.1 | `pytest tests/test_trace.py tests/test_monitor_events_characterization.py tests/test_fallback_events.py -q` | 新事件类型和带标签的 llm_call 两项先失败；实现后 50 passed；改动文件的 ruff 条数不变 | 标签设在引擎上（`LLMEngine.set_harness_labels`），随 `on_call` 上报，由节点的 `_on_llm_call` 并入元数据；规划者用独立引擎时同样适用。未设置时元数据不含这两个键 |
| 3.2 | `pytest tests/test_orchestration_executor.py tests/test_factory.py tests/test_agent_loop.py -q` | 先加字段和异常类，9 个失败；实现后 46 passed；ruff 改动文件条数不变，mypy 374 | 执行者请求派生时抛 `ProtocolViolationError` 并发出 `protocol_violation` 事件。`set_workspace` 在不传管理器时不把记忆绑定到工作区，因为执行者的工作区没有记忆目录（原有调用都会传管理器，行为不变）。测试中迭代上限用例的脚本改用成功的 `find_files` 调用，否则会先触发“连续工具错误”退出 |
| 3.3 | `pytest tests/test_orchestration_planning.py -q` | 先建空类，7 个失败；实现后 9 passed（另加一条：提示词里的示例本身能通过校验）；ruff、mypy 对新文件无错误 | 规划用每次新建的独立引擎（根节点配置加 JSON 模式、根节点的提供方和运行上下文），`llm_call` 标为 planner/strong、节点为根节点。退回时只在本次运行内打开 `iteration_limit_is_failure`，运行后恢复。根工作区的框架目录（`.monitor`、`.harness`、`memory`、`agents`）不列给规划者。提示词中的长行用 `noqa: E501` 豁免 |
| 3.4 | `pytest tests/test_orchestration_waves.py -q` | 实现前 8 个全部失败；实现后 8 passed（规划测试一并通过，共 17）；ruff、mypy 对新文件无错误 | 尝试工作区放在根工作区的 `.harness/<运行>/<子任务>/<序号>-<级别>/`，便于事后检查，`.harness` 属框架目录，不复制、不列出。为让“下游看到上游产物”可测，本任务一并实现了按完成顺序的聚合和 `task_verified` 事件，3.6 补齐聚合的其余场景测试；修复（3.5）尚未实现，本任务每个子任务只尝试一次。档位模型未设置时发出 `audit` 事件（kind `harness_tier_defaults`）作为说明事件；模型解析失败时运行以失败结束。测试共用构造放在 `tests/v2_helpers.py`，其中 `RoutedProvider` 按任务说明里的标记分派回复，供并发执行者共用 |
| 3.5 | `pytest tests/test_orchestration_repair.py -q` | 实现前 7 个失败（2 个约束类用例已通过：执行者自称成功但产物缺失判不通过、首次即通过不修复）；实现后 9 passed；编排测试合计 26 passed；ruff、mypy 无错误 | 失败信息含未通过的检查、输出末尾（800 字）和受阻原因；接手附完整计划 JSON。超限时 `BudgetExceeded` 从编排抛出，由根节点的 `run()` 按现有语义转成“超出预算”（3.7 接入后验证）；测试确认超限后不再开始新尝试 |
| 3.6 | `pytest tests/test_orchestration_aggregation.py -q` | 8 passed；ruff 无错误 | 聚合与运行结果的代码已在 3.4 随派发一并实现（见 3.4 说明），本任务的测试写在实现之后，属于对已有行为的确认，未经历“先失败”。覆盖：未声明文件不合并、未通过不合并、取通过的那次（升级版本）、下游覆盖上游、同波次同路径保留先完成者并发出违规事件（直接调用 `_aggregate` 构造，绕过校验）、结果的成功与错误文本、`_aggregate_child_outputs` 未被调用 |
| 3.7 | `pytest tests/test_orchestration_e2e.py -q`；`pytest tests/ -q` | 接入前 2 个失败（v2 根节点、超预算），3 个约束类用例已通过（legacy 与未设置一致且不碰 v2、子节点不分流、导入 base 不加载 orchestration）；接入后 5 passed；全量 515 passed | 分流点在 `_run_loop` 初始化记忆、设置系统提示之后，`workflow` 判断之前，只对 `parent_id` 为空的根节点。端到端用例中规划、通用执行者发往强模型提供方，`code_write` 执行者发往小模型提供方，`llm_call` 的（角色、档位、模型）恰为三种组合；超预算时根节点结果为 `budget_exceeded`。legacy 用例比较的是“未设置”与“legacy”两次运行的调用序列和事件类型，不是与改动前的代码比较 |
| 3.8 CK3 | `pytest tests/ -q`；`ruff check .`；`mypy src/fractalclaw` | 515 passed（CK2 的 463 + 第 3 组新增 52）；ruff 1076、mypy 374，均不高于基线 | 待用户确认 |
| 4.1 | `pytest tests/test_experiments.py -q` | 先写 7 个测试全部失败；实现后 65 passed；ruff 无新增 | A、B、L 的 `to_dict` 与改动前逐项一致（只多出默认值的新字段）。`test_shipped_groups_have_limits` 原断言组列表恰为 A、B、L，改为 A、B、L、C（C 组是本需求新增，A、B、L 的断言不变）。C 组 `max_cost` 暂填 0.30（沿用 A、L），**真实运行前须由用户在 CK4 确认**；`max_seconds` 3600、`max_parallel` 1。v2 组的根节点提供方由 `_make_v2_provider` 按模型条目取，测试确认只请求了登记表指定的提供方、没有用 `DEFAULT_PROVIDER` |
| 4.2 | `pytest tests/test_experiments.py -q`；对 CP1 三个结果文件重算汇总并与改动前逐字比较 | 先写 8 个测试全部失败；实现后 73 passed；三个结果文件（`v2/20261211-214817.json`、`v2-rerun/20261212-084205.json`、`v2-qwen7b/20261213-211607.json`）的汇总输出与改动前完全一致（diff 无差异）；ruff 无新增 | 仓库里没有单独的“对比命令”（任务清单和规格里提到的对比命令不存在），汇总只有 `summarize_groups` 与 `format_table`，旧文件按这两者验证。没有 v2 数据的组，v2 指标为 None、表中为“-”；整张 v2 表只在有 v2 数据时才输出，旧输出不变。小模型 token 占比按 `harness_tier == small` 的 `llm_call` 计，升级和接手的强模型调用算强模型 |
| 5.1 | `pytest tests/test_experiments.py -k CGroupIntegration -q`（任务清单写的是 `-k c_group`，该选择串会同时命中 `test_shipped_c_group`，故改用类名） | 1 passed；ruff 无新增 | 用 `run_baseline` 命令跑 C 组，任务集两个任务，强、弱两个脚本化提供方：t1 小模型直接通过，t2 小模型初次与重试都不产出文件、升级到强模型后通过。结果文件两个任务都有运行标识且成功；C 组含六项指标；升级触发率 0.5、接手率 0、小模型 token 占比在 0 与 1 之间；输出含“v2 指标”表。这个测试是对已实现行为的确认，没有经历先失败 |
| 5.2 | `pytest tests/test_orchestration_e2e.py -q` | 6 passed；ruff 无错误 | 同一任务（写 a.py）分别以 legacy 和 v2 用脚本化模型端到端运行：两次都成功、文件内容相同；v2 的结果标为 `execution_mode: v2` 并有计划校验和验收事件，legacy 节点没有任何 v2 事件类型。这个测试是对已实现行为的确认，没有经历先失败。`tests/v2_helpers.make_root` 增加了可选的 `tools` 参数 |
| 5.3 CK4 | `pytest tests/ -q`；`ruff check .`；`mypy src/fractalclaw`；核对密钥长度、Ollama 模型列表 | 532 passed（CK3 的 515 + 第 4、5 组新增 17）；ruff 1076、mypy 374，均不高于基线；`.env` 中 DeepSeek 密钥已填（长度 35，未显示内容）、`DEFAULT_PROVIDER=deepseek`、`OLLAMA_BASE_URL` 指向本机 `/v1`；本机 Ollama 在运行，`qwen2.5-32k:7b` 可用 | 待用户确认 C 组每次运行与总的费用上限后，才做 5.4、5.5（真实模型）。`groups.yaml` 中 C 组 `max_cost` 现为 0.30（沿用 A、L），未经用户确认前不开跑 |
| 5.4 | 真实调用：C 组规划者配置（`deepseek-v4-pro`，默认思考模式），开发集任务 `build-order`，只发规划请求 | **JSON 模式在思考模式下可用，但默认 `max_tokens` 4096 不够**：① 第一次（4096）两次尝试都得到空内容，每次 4096 个输出 token 全被思考用完，共 2 次调用、输出 8192 token、0.0357 美元；② 单次诊断（4096）内容为空，0.0178 美元；③ 单次诊断（16384）得到完整合法 JSON，输出 9353 token（几乎全是思考）、0.0386 美元；④ 修复后经真实 `request_plan` 一次通过校验（1 个子任务 `deps`，类型 `code_write`），输出 8356 token、91 秒、0.0347 美元 | 修复：规划引擎的 `max_tokens` 取根节点配置与 16384 中的较大者（新增测试 `test_planner_gets_room_for_thinking_tokens`，先失败后通过；根节点自己的配置不变）。这不属于 design.md 的停止条件（JSON 模式没有不可用，不需要关闭思考模式）。5.4 合计花费约 0.128 美元，计入总上限 3 美元。观察：规划一次约 90 秒、0.035 美元，8 个任务的规划部分约 0.3 美元 |
| 5.5 | `python -m experiments.baseline --tasks experiments/tasks/baseline_v2.yaml --groups C --output-dir experiments/results/v2-c`（真实模型：规划与升级用 deepseek-v4-pro，执行者用本机 `qwen2.5-32k:7b`） | 跑完，退出码 0，结果文件 `experiments/results/v2-c/20261214-101311.json`。**8 个任务通过 4 个（50%）**，总花费 0.985 美元（低于总上限 3 美元，5.4 另花约 0.13），每次成功 0.246 美元，总耗时 22199 秒（约 6.2 小时）。v2 指标：小模型 token 占比 20.7%，升级率 62.5%（5/8），接手率 12.5%（1/8），通用执行者 12.5%，计划校验失败 0%，违规 0 | 通过：free-slots、build-order、cjk-table、upgrade-impact。失败 4 个：expr-eval、semver、ledger-fix 是**超时**（单次 3600 秒上限，实际 4325–5415 秒，花费只有 0.02–0.05 美元，几乎全耗在本机 CPU 上的 7B 执行者，没有触发升级就到了时限）；ttl-lru-cache 是**超费用**（0.304 > 0.30，已升级并接手）。所有计划都一次通过校验，没有协议违规。对照：CP1 中 A 组（强模型单跑）成功率 75%，B 组（qwen2.5 7B 单跑）0/8；本次 C 组 50%，小模型 token 只占约 21%，因为通过的任务几乎都经历了升级，由强模型完成。**结论：验收条件 12 的“跑通并产出指标”满足；“省钱且不降成功率”的目标本次没有达成**（成功率低于 A，花费 0.98 与 A 同量级），需要用户在阶段 7 判断。超时是限制 `max_seconds` 3600 加慢速本机模型的结果，不一定说明方法不行 |

## 规格一致性

<`vr-spec-verify` 的汇总表、问题清单和结论。CRITICAL 写明如何修复；WARNING 写明已修复或留待用户确认的理由。检查不可用而改为手工检查时在这里注明。>

## 回归验证

失败项逐个对照测试基线，标明是新增还是历史遗留。

| 类别 | 命令 | 结果 | 新增失败 | 历史遗留 |
|---|---|---|---|---|
| 静态检查 | | | | |
| 单元 | | | | |
| 集成 | | | | |
| 兼容性回归 | | | | |
| 端到端 | | | | |
| 性能与安全 | | | | |

没有运行的类别写明原因。

## 审查

| 意见 | 来源 | 处理 |
|---|---|---|

## QA

<实测的路径和结果。没有浏览器工具时写“未做真实浏览器验证”，并写明用什么代替。>

## 验收条件

对应 `proposal.md` 的验收条件，逐条给出证据。

| 验收条件 | 证据（测试名、命令输出或可观察结果） | 结论 |
|---|---|---|

## 未覆盖的范围

<没有验证到的行为、环境或数据，以及原因。>

## 交付

变更说明：<项目没有 CHANGELOG 时写在这里；有的话写“见 CHANGELOG”。>

| 步骤 | 状态 | 链接或说明 |
|---|---|---|
| 正式规格已同步 | | |
| PR | | |
| 合并 | | |
| 发布 | | |
| 发布后验证 | | |

本任务记下的范围外问题：<问题清单里的编号和当前状态；没有时写“无”。>
