# Tasks

## 1. 暂存存储与生命周期（未接入运行时）

- [x] 1.1 暂存存储与元数据索引
  - Files: `src/fractalclaw/staging/store.py`（新）、`src/fractalclaw/staging/__init__.py`（新）、`tests/test_staging_store.py`（新）、`.gitignore`
  - Steps: 先写测试（写入配置、索引登记、读取、调用次数与最后调用时间更新、清除后仅保留元数据）→ 实现 → 忽略 `configs/staged_agents/`
  - Verify: `pytest tests/test_staging_store.py -q` 通过
- [x] 1.2 人工标记与转正门槛
  - Files: `src/fractalclaw/staging/lifecycle.py`（新）、`tests/test_staging_lifecycle.py`（新）
  - Steps: 测试（只接受 ok、bad；模型自评不计入；30 天窗口；不足 3 次拒绝；超窗口不计；时间可注入）→ 实现 mark、submit
  - Verify: `pytest tests/test_staging_lifecycle.py -q` 通过
  - Depends on: 1.1
- [x] 1.3 超期清理
  - Files: `src/fractalclaw/staging/lifecycle.py`、`tests/test_staging_lifecycle.py`
  - Steps: 测试（31 天删配置留元数据并记清除时间；29 天保留；从未调用按创建时间算）→ 实现 clean
  - Verify: `pytest tests/test_staging_lifecycle.py -q` 通过
  - Depends on: 1.2
- [x] 1.4 描述必填与复用匹配
  - Files: `src/fractalclaw/orchestration/catalog.py`、`src/fractalclaw/staging/match.py`（新）、`configs/agent_types/*.yaml`（补 description 已有）、`tests/test_orchestration_catalog.py`、`tests/test_staging_match.py`（新）
  - Steps: 测试（缺少 description 报错并含类型名；二元组 Jaccard；相似匹配、不相似不匹配；阈值可注入）→ 实现
  - Verify: `pytest tests/test_orchestration_catalog.py tests/test_staging_match.py -q` 通过
  - Depends on: 无

**检查点 CK1**：`pytest tests/ -q` 全量通过；行为无变化。

## 2. 接入 legacy 运行（开关默认关闭）

- [x] 2.1 开关与配置
  - Files: `configs/settings.yaml`（新增 `staging` 节，`enabled: false`）、`src/fractalclaw/agent/loader.py`、`tests/test_governance_config.py`（或新建 `tests/test_staging_config.py`）
  - Steps: 测试（默认关闭；非布尔值报错并含键名）→ 实现
  - Verify: `pytest tests/test_staging_config.py -q` 通过
  - Depends on: 无
- [x] 2.2 探索生成后写入暂存；工具只能是内置工具
  - Files: `src/fractalclaw/agent/factory.py`（`create_runtime_child`、`_resolve_runtime_tools`）、`tests/test_staging_runtime.py`（新）
  - Steps: 测试（开关开启时生成后写入暂存；开关关闭不写入；非内置工具被拒绝并报错含工具名；非暂存行为不变）→ 实现
  - Verify: `pytest tests/test_staging_runtime.py tests/test_factory.py -q` 通过
  - Depends on: 1.1、2.1
- [x] 2.3 规划者索引与按名称选择
  - Files: `src/fractalclaw/agent/base.py`（委派入口与 `SubAgentRequirement` 的可选字段 `stored_agent`）、`src/fractalclaw/agent/factory.py`、`src/fractalclaw/staging/index_view.py`（新）、`tests/test_staging_selection.py`（新）
  - Steps: 测试（索引只含名称、描述、来源；选中后取到完整提示词和工具；计划引用不存在的名称报错；计划中的提示词字段被忽略；未指定时仍按原方式生成）→ 实现
  - Verify: `pytest tests/test_staging_selection.py tests/test_recursive_execution.py -q` 通过
  - Depends on: 1.1、2.2
- [x] 2.4 事件记录来源与类型哈希，分组统计
  - Files: `src/fractalclaw/agent/factory.py`、`src/fractalclaw/monitor/events.py`（只增字段，如需）、`experiments/harness/metrics.py`、`tests/test_staging_metrics.py`（新）
  - Steps: 测试（`agent_spawned` 含 `source` 与 `type_hash`；指标按 builtin、promoted、staged 分组，两类不合并；原有输出格式不变）→ 实现
  - Verify: `pytest tests/test_staging_metrics.py tests/test_experiments.py -q` 通过
  - Depends on: 2.3

**检查点 CK2**：legacy 运行中生成的 agent 被暂存，索引可见、选中后取到完整配置；全量通过。

## 3. 审核转正与受限执行

- [ ] 3.1 审核写入类型目录
  - Files: `src/fractalclaw/staging/review.py`（新）、`src/fractalclaw/orchestration/catalog.py`（写入函数，与加载共用校验）、`tests/test_staging_review.py`（新）
  - Steps: 测试（列出待审核；批准后写入且可被加载；未指定取默认 small、restricted、python；校验失败不落盘且无部分文件；未批准不写入）→ 实现（临时文件、校验、改名）
  - Verify: `pytest tests/test_staging_review.py tests/test_orchestration_catalog.py -q` 通过
  - Depends on: 1.2、1.4
- [ ] 3.2 命令行入口
  - Files: `src/fractalclaw/entry/cli.py`（`fractal staged` 子命令组：list、mark、submit、review、approve、clean）、`tests/test_staged_cli.py`（新）
  - Steps: 测试（每个子命令的基本输出与退出码；批准需要显式确认参数；不带参数的 clean 不删除任何东西时给出提示）→ 实现
  - Verify: `pytest tests/test_staged_cli.py -q` 通过
  - Depends on: 3.1
- [ ] 3.3 暂存 agent 的受限执行
  - Files: `src/fractalclaw/agent/factory.py`（暂存 agent 的授权）、`src/fractalclaw/tools/manager.py`、`tests/test_staging_bash.py`（新）
  - Steps: 测试（暂存 agent 的 restricted 生效：白名单外被拒绝、审计事件；closed 不能用 bash；非暂存节点 bash 不变）→ 实现，复用 m4 的授权对象
  - Verify: `pytest tests/test_staging_bash.py tests/test_bash_restricted.py tests/test_access_audit.py -q` 通过
  - Depends on: 2.3

**检查点 CK3**：全量通过；非暂存节点行为与基线一致；ruff ≤1076，mypy ≤374。

## 4. 验证与记录

- [ ] 4.1 端到端：暂存、标记、转正、v2 中使用转正类型
  - Files: `tests/test_staging_e2e.py`（新）
  - Steps: 脚本化测试：legacy 生成一个 agent → 暂存 → 三次人工标记 → 提交 → 审核批准 → 类型目录可加载 → v2 执行者可用该类型（内置工具、受限执行）
  - Verify: `pytest tests/test_staging_e2e.py -q` 通过
  - Depends on: 3.2、3.3
- [ ] 4.2 变更说明与总回归
  - Files: `.viberigor/changes/agent-lifecycle-staging/verification.md`
  - Steps: 写变更说明（开关默认关闭，回退方法，暂存 agent 的受限执行不是沙箱，清理需要手动执行）→ 全量回归
  - Verify: `pytest tests/ -q`；`ruff check .` ≤1076；`mypy src/fractalclaw` ≤374
  - Depends on: 4.1
