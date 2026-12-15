# Design

## Context

legacy 路径的子 agent 由 `AgentFactory.create_runtime_child` 现场生成（`src/fractalclaw/agent/factory.py`）：`_build_runtime_child_config` 按规划者给出的 `SubAgentRequirement`（名称、类型、任务描述、`required_tools`）生成配置，写入子工作区的 `runtime_agent.yaml`，运行后即弃。规划者只能给出 `agent_type` 这类自由字符串，没有可选的固定列表。`_resolve_runtime_tools` 可以直接采用规划者请求的任意工具名，这就是“探索只能用内置工具”要收紧的地方。

v2 的类型目录（`configs/agent_types/`，`orchestration/catalog.py`）已经有加载校验、档位、命令级别、白名单和内置工具检查，转正直接复用它，不另写一套。受限命令执行和授权对象来自 m4-secure-defaults（`common/governance.py`、`tools/builtin/bash.py`），暂存 agent 直接复用。

## Goals / Non-Goals

**Goals:**
- legacy 探索生成的 agent 可暂存、可被索引选中、结果单独统计，并经人工标记和审核转正。
- 超期暂存配置可清理，元数据保留。
- 转正后的类型走现有 v2 类型目录，不改 v2 的任何行为。

**Non-Goals:**
- 自动转正、自动清理（都是显式命令）；常驻进程。
- legacy 的迁移或淘汰；v2 的改动；新工具；沙箱。

## Impact Analysis

- **Direct changes**:
  - 新增 `src/fractalclaw/staging/`：`store.py`（暂存目录与元数据索引的读写）、`lifecycle.py`（标记、转正门槛、清理、复用匹配）、`review.py`（待审核列表、批准写入）。
  - `src/fractalclaw/agent/factory.py`：`create_runtime_child` 之后写暂存；`_resolve_runtime_tools` 之前检查工具是否内置。
  - `src/fractalclaw/agent/base.py`：规划者的委派入口接入索引（见决策 3）。
  - `src/fractalclaw/orchestration/catalog.py`：`description` 字段必填；新增写入函数（与加载共用校验）。
  - `src/fractalclaw/tools/builtin/bash.py`：暂存 agent 的 `bash` 走受限执行（已有的授权路径，仅接入）。
  - `src/fractalclaw/entry/cli.py`：新增 `fractal staged` 子命令组（list、mark、submit、review、approve、clean）。这是外部契约的新增项，只增不改。
  - `experiments/harness/metrics.py`：按 `source`（builtin、promoted、staged）分组统计。
  - `.gitignore`：忽略 `configs/staged_agents/`。
- **Upstream / downstream and interfaces**:
  - 规划者提示词的索引块、计划校验的名称检查。
  - 事件：`agent_spawned` 的 metadata 增加 `source` 与 `type_hash`（只增字段）。
  - 类型目录：新文件的 `description` 变为必填；内置四个类型已有描述，需要确认。
- **Existing data and state**:
  - `configs/staged_agents/`：新目录，运行产物，忽略版本控制。
  - 类型目录 `configs/agent_types/`：审核批准时写入新文件。

## Decisions

1. **暂存位置与格式。** 每个 agent 一个 YAML（`configs/staged_agents/<id>.yaml`，id 由名称和内容哈希生成，保证唯一），元数据索引为同目录的 `index.json`（每项：id、名称、描述、创建时间、调用次数、最后调用时间、标记列表、状态 staged/submitted/approved/cleared、清除时间）。备选：元数据和配置放同一文件。不选的原因：清理时需要只删配置、保留元数据。
2. **生成后才暂存，而不是事先生成。** 探索生成的子 agent 在 `create_runtime_child` 完成后写入暂存。备选：只暂存成功的运行。不选的原因：失败的探索也是要人标记的信号，标记只在人看过之后才发生，所以暂存不依赖结果。
3. **规划者只看索引。** 规划者提示词增加索引块（每项一行：名称、描述、来源）。规划者在 `SubAgentRequirement` 里用名称指定要用的暂存或已转正 agent（新增可选字段 `stored_agent`，缺省时仍按现有方式生成）。选中后系统从暂存或类型文件取完整提示词和工具，覆盖规划者给出的提示词字段（忽略它）。备选：规划者直接写提示词。不选的原因：与“提示词由系统取”的要求冲突。
4. **标记与门槛。** `fractal staged mark <id> ok|bad` 记录一次人工标记（只接受这两个值，模型自评不走这条路径）。`submit` 检查 30 天窗口内 `ok` 的次数 ≥ 3，满足才进入待审核（状态 submitted）。时间由命令执行时的当前时间决定，测试通过注入时间。
5. **清理。** `fractal staged clean` 删除最后调用时间（从未调用则为创建时间）超过 30 天的暂存配置，索引保留元数据并记录清除时间。清理只在显式命令中进行。
6. **审核写入。** `fractal staged review` 列出 submitted 项；`fractal staged approve <id> [--tier] [--command-level] [--allowlist]` 在通过同一套加载校验后写入 `configs/agent_types/<id>.yaml`。写入先写临时文件、校验成功后改名，校验失败不落盘。未指定时档位 `small`、命令级别 `restricted`、白名单 `python`。
7. **复用。** 相似度用描述的字符二元组 Jaccard 系数，阈值 0.5（常量，可在测试中改）。匹配只在暂存和已转正的类型之间做，内置类型也参与匹配（作为来源标注）。备选：语义嵌入。不选的原因：需要额外模型调用，且结果不确定，不利于复现。
8. **工具限制。** 探索生成的配置中，工具名必须全部在 `builtin_tool_names()` 内，否则生成被拒绝并报错。转正时同样校验（catalog 已有此检查）。
9. **类型哈希。** 每次使用转正类型或暂存 agent 时，计算其配置文件内容的 SHA-256 前 12 位，写入 `agent_spawned` 事件的 `type_hash`；改进只覆盖类型文件，历史靠 git。
10. **受限执行接入。** 暂存 agent 的 `AgentConfig` 带上其审核级别和白名单，`ToolManager` 的授权对象用 `Authorization`（来自 m4）构造，`command_level` 取审核值。非暂存节点不带授权，行为不变。

## Compatibility

- 非暂存的 legacy 节点行为不变：生成、运行、委派治理都不变；新增的只有暂存写入和索引块。
- v2 路径不变：类型目录的读取与校验不变；新增的 `description` 字段由内置四个类型提供，已有类型文件要补上。
- `fractal` 命令组新增子命令，不改已有命令和参数。
- 事件只增字段。

## Regression Scope

- `tests/test_orchestration_catalog.py`（描述必填、写入校验）、`test_orchestration_executor.py`（v2 执行者不变）、`test_factory.py`、`test_loader.py`、`test_recursive_execution.py`（legacy 委派治理不变）、`test_access_audit.py`、`test_bash_restricted.py`（受限执行复用）、`test_experiments.py`（指标分组不改变原有输出）。
- 全量 `pytest tests/ -q`，ruff 不高于 1076，mypy 不高于 374。

## Rollback

- 暂存写入、索引块、受限接入各由一个开关控制，默认关闭则恢复原行为：`staging.enabled: false`（新增配置节，默认 false）。
- 已转正的类型文件可以用 git 删除（`configs/agent_types/<id>.yaml`），v2 目录恢复到转正前。
- 暂存目录 `configs/staged_agents/` 可整体删除，不影响任何代码路径（忽略版本控制）。

## Checkpoints

- **CK1（任务组 1 后）**：暂存目录、索引、标记、门槛、清理的单元测试通过；未接入运行时，行为无变化。
- **CK2（任务组 2 后）**：legacy 运行中生成的 agent 被暂存，索引被规划者看到，选中后取到完整配置；全量测试通过。
- **CK3（任务组 3 后）**：审核写入与校验；受限执行接入后，非暂存节点行为不变（回归测试）；全量通过。
- **CK4（开关默认值）**：`staging.enabled` 默认 false。翻转为 true 前，向用户确认。

## Risks / Trade-offs

- [规划者选中暂存 agent 时计划格式变化，影响计划校验] → 名称检查独立成函数，原有计划格式保持可解析；测试覆盖原格式。
- [索引让规划者的提示词变长] → 只列名称、描述和来源，每项一行；超过 50 项时只列最近调用的前 50 项（阈值写进配置）。
- [人工标记门槛被刷] → 门槛只计人工标记，且要求 30 天窗口；无法防止人为作弊，这不在范围内。
- [清理误删仍有用的配置] → 清理只删配置，元数据保留，可以按元数据从运行记录重新生成。
- [受限执行对暂存 agent 造成失败] → 审核时可以把级别提高（需要审核人显式指定），这是人的决定。

## Open Questions

None.
