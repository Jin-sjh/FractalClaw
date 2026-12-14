# Tasks

约定：每个任务先写失败的测试，再实现，再跑 Verify 里的命令；默认值在第 4 组之前保持旧值（`governance.mode: audit`、`security.scrub_subprocess_env: false`、记忆沿用旧位置），行为无变化。改 `src/fractalclaw/agent/` 下的文件前先读 `.viberigor/rules/scopes/agent.md`。

## 1. 配置与授权骨架（旧默认值，无行为变化）

- [x] 1.1 抽出命令拆分，供工具层复用
  - Files: `src/fractalclaw/common/commands.py`（新）、`src/fractalclaw/orchestration/protocol.py`、`tests/test_commands.py`（新）
  - Steps: 先为 `split_command`、`executable_name`（含 `.exe`、`.cmd`、`.bat` 后缀、路径形式）写测试 → 把两个函数移到 `common/commands.py`，`protocol.py` 从那里导入并保持原名可导入
  - Verify: `pytest tests/test_commands.py tests/test_orchestration_protocol.py -q` 通过

- [x] 1.2 `governance`、`security` 配置的加载与校验
  - Files: `src/fractalclaw/common/governance.py`（新，`GovernanceConfig`、`SecurityConfig`）、`configs/settings.yaml`、`src/fractalclaw/agent/loader.py`、`src/fractalclaw/agent/factory.py`、`src/fractalclaw/agent/base.py`（`AgentConfig` 新字段）、`tests/test_governance_config.py`（新）
  - Steps: 写测试（默认值为 `audit` 与 `false`；合法值；非法的 `governance.mode`、非布尔的 `scrub_subprocess_env` 报错并含键名；加载时报错而不是运行时）→ 实现，`settings.yaml` 加两节并注明含义 → 工厂构造配置时带上
  - Verify: `pytest tests/test_governance_config.py tests/test_loader.py tests/test_factory.py -q` 通过
  - Depends on: 无

- [x] 1.3 授权对象与工具上下文的传递
  - Files: `src/fractalclaw/common/governance.py`（`Authorization`，不可变）、`src/fractalclaw/tools/context.py`、`src/fractalclaw/tools/manager.py`、`tests/test_authorization.py`（新）
  - Steps: 写测试（授权不可变；`ToolContextBuilder`、`create_child_context` 都带授权；`ToolManager._create_context` 放入授权；`execute` 收到外部上下文时在 `enforce` 下覆盖管理器的授权）→ 实现
  - Verify: `pytest tests/test_authorization.py tests/test_access_audit.py -q` 通过
  - Depends on: 1.2

- [x] 1.4 类型目录的命令授权声明
  - Files: `src/fractalclaw/orchestration/catalog.py`、`configs/agent_types/*.yaml`（`command_level`、`command_allowlist`；提示词里写明“一次一条命令、用相对路径、不用 shell 语法”）、`tests/test_orchestration_catalog.py`
  - Steps: 写测试（内置类型级别与白名单；缺省 `closed` 且含 `bash` 报错；级别不合法报错）→ 实现并改类型文件
  - Verify: `pytest tests/test_orchestration_catalog.py tests/test_orchestration_executor.py -q` 通过
  - Depends on: 1.1

**检查点 CK1**：全量 `pytest tests/ -q` 通过，行为无变化；本地提交作为恢复点。

## 2. 路径与命令的强制（`v2`，默认仍是 `audit`）

- [x] 2.1 `check_path` 的强制分支
  - Files: `src/fractalclaw/tools/context.py`、`tests/test_enforce_paths.py`（新）、`tests/test_access_audit.py`
  - Steps: 写测试（`enforce` 下写、读越界被拒绝且文件未创建；`..`、符号链接、Windows 连接点（无权限时跳过）；没有审计回调也拒绝；外部传入的上下文也拒绝；`audit` 下放行且事件决定为 `allowed`；工作区之内不产生事件；没有授权的节点不受影响）→ 实现：`enforce` 分支放在“没有审计回调就返回”之前，先上报 `decision: denied` 再抛 `PermissionDeniedError`
  - Verify: `pytest tests/test_enforce_paths.py tests/test_access_audit.py tests/test_paths.py -q` 通过
  - Depends on: 1.3

- [x] 2.2 工厂为 `v2` 执行者生成授权
  - Files: `src/fractalclaw/agent/factory.py`、`tests/test_orchestration_executor.py`
  - Steps: 写测试（授权的目录是 `set_workspace` 之后解析过的工作区；级别和白名单取自类型；`legacy` 节点和根节点没有授权）→ 在 `create_executor` 里 `set_workspace` 之后构造授权并交给工具管理器
  - Verify: `pytest tests/test_orchestration_executor.py tests/test_factory.py -q` 通过
  - Depends on: 1.3、1.4

- [x] 2.3 `bash` 的受限执行
  - Files: `src/fractalclaw/tools/builtin/bash.py`、`tests/test_bash_restricted.py`（新）
  - Steps: 写测试（`closed` 拒绝；白名单之外拒绝；带路径分隔符拒绝；Windows 工作区里放 `python.exe`、`python.bat` 不被执行；`&&` 不被当作第二条命令；`cwd`、`env` 参数被忽略；工作目录是工作区；超时；`audit` 下放行并记事件）→ 实现：参数列表加 `create_subprocess_exec`，`python`、`python3` 换成 `sys.executable`，其余用 `shutil.which` 在不含工作区的 `PATH` 上解析
  - Verify: `pytest tests/test_bash_restricted.py tests/test_access_audit.py -q` 通过
  - Depends on: 1.1、1.3

- [x] 2.4 `bash` 清除继承的密钥
  - Files: `src/fractalclaw/tools/builtin/bash.py`、`src/fractalclaw/tools/manager.py`（把 `security` 开关交给上下文）、`tests/test_access_audit.py`、`tests/test_bash_scrub.py`（新）
  - Steps: 写测试（`true` 时子进程读不到 `OPENAI_API_KEY`、显式 `env` 保留、`secret_env_scrubbed` 事件每次运行一次且不含值；`false` 时与 M0 一致；`v2` 受限执行强制清除）→ 实现；`test_access_audit.py` 里依赖继承全部环境的用例显式设为 `false`
  - Verify: `pytest tests/test_bash_scrub.py tests/test_access_audit.py -q` 通过
  - Depends on: 1.2、1.3

- [x] 2.5 `v2` 在 `enforce` 下的端到端和工具覆盖
  - Files: `tests/test_orchestration_e2e.py`、`tests/test_enforce_paths.py`
  - Steps: 加测试：`v2` 类型工具集里的每个工具都经过 `check_path`（新增工具不能漏）；脚本化的 C 组集成测试在 `governance.mode: enforce` 与受限命令下通过
  - Verify: `pytest tests/test_orchestration_e2e.py tests/test_experiments.py -k "enforce or CGroupIntegration" -q` 通过
  - Depends on: 2.1、2.2、2.3、2.4

**检查点 CK2**：全量测试通过；`ruff`、`mypy` 不高于基线（1076、374）；本地提交。

## 3. 全局记忆的位置与迁移（默认仍是旧位置）

- [x] 3.1 `FRACTALCLAW_HOME` 与测试不碰真实用户目录
  - Files: `src/fractalclaw/memory/location.py`（新，解析用户目录和默认位置）、`tests/conftest.py`、`tests/test_memory_location.py`（新）
  - Steps: 写测试（环境变量优先于 `~/.fractalclaw`；守卫测试：套件运行期间默认位置解析到真实用户目录就失败）→ 实现；`conftest.py` 在导入之前、会话范围内把它指向临时目录
  - Verify: `pytest tests/test_memory_location.py tests/test_memory_characterization.py -q` 通过

- [x] 3.2 迁移函数
  - Files: `src/fractalclaw/memory/migration.py`（新）、`tests/test_memory_migration.py`（新）
  - Steps: 写测试（首次迁移 20 个文件且旧位置不变；新位置已有文件不迁；新位置是空目录照常迁；核对不一致删除临时目录并回到旧位置；改名抛 `PermissionError` 清理；遗留的临时目录先清除；两个进程并发，后到者使用已有的 `memory`）→ 实现：复制到 `memory.migrating.<进程号>`、核对相对路径集合与文件大小、改名
  - Verify: `pytest tests/test_memory_migration.py -q` 通过
  - Depends on: 3.1

- [x] 3.3 接入 `GlobalMemoryStore`，默认位置用一个常量控制
  - Files: `src/fractalclaw/memory/global_store.py`、`src/fractalclaw/memory/manager.py`、`tests/test_memory_migration.py`
  - Steps: 写测试（配置了 `global_memory_path` 不迁移；默认位置在用户目录时迁移发生在 `initialize()` 之前；回退到旧位置读不到新写入的条目但新位置数据保留）→ 实现；默认位置由 `memory/location.py` 里的常量决定，此任务保持旧位置，测试通过打补丁切到用户目录
  - Verify: `pytest tests/test_memory_migration.py tests/test_memory_characterization.py -q` 通过
  - Depends on: 3.2

## 4. 翻转默认值（每项实施前向用户确认，确认记入执行记录）

- [ ] 4.1 翻转 `security.scrub_subprocess_env` 为 `true`（检查点 CK4a，先向用户确认）
  - Files: `configs/settings.yaml`、`src/fractalclaw/common/governance.py`、相关测试
  - Steps: 用户确认后：改默认值 → 更新依赖旧默认的测试 → 全量测试
  - Verify: `pytest tests/ -q` 通过；`python -c "from fractalclaw.common.governance import SecurityConfig; print(SecurityConfig().scrub_subprocess_env)"` 输出 `True`
  - Depends on: 2.4

- [ ] 4.2 翻转 `governance.mode` 为 `enforce`（检查点 CK4b，先向用户确认，并且 5.2 的真实试跑已通过）
  - Files: `configs/settings.yaml`、`src/fractalclaw/common/governance.py`、相关测试
  - Steps: 用户确认后：改默认值 → 全量测试
  - Verify: `pytest tests/ -q` 通过；默认配置下 `v2` 越界写入被拒绝（`tests/test_enforce_paths.py`）
  - Depends on: 2.5、5.2

- [ ] 4.3 翻转全局记忆的默认位置为用户目录（检查点 CK4c，先向用户确认，并且 5.1 的演练已通过）
  - Files: `src/fractalclaw/memory/location.py`、相关测试
  - Steps: 用户确认后：改常量 → 全量测试
  - Verify: `pytest tests/ -q` 通过；在没有 `global_memory_path` 的默认配置下，首次启动迁移并保留旧目录（`tests/test_memory_migration.py`）
  - Depends on: 3.3、5.1

## 5. 真实环境验证

- [x] 5.1 在真实数据的副本上演练迁移
  - Files: `.viberigor/changes/m4-secure-defaults/verification.md`
  - Steps: 复制 `src/fractalclaw/content/memory` 到临时位置，用 `FRACTALCLAW_HOME` 指向另一个临时目录，运行迁移；对比文件集合与大小；再演练一次“故意制造不一致”的中止路径；结果记入 `verification.md`
  - Verify: 迁移后新旧文件集合一致，旧目录哈希不变；中止路径回到旧位置
  - No test needed: 这是对真实数据副本的一次性演练，自动化测试已在 3.2 覆盖

- [ ] 5.2 `v2` 在 `enforce` 与受限命令下的真实试跑（检查点 CK3，先向用户确认费用上限）
  - Files: `experiments/groups.yaml`（如需临时组配置）、`.viberigor/changes/m4-secure-defaults/verification.md`
  - Steps: 用 C2 组配置在开发集上跑小规模（几个任务），设 `governance.mode: enforce`、`scrub_subprocess_env: true`；检查执行者的自查命令仍能运行，审计事件里没有合法访问被拒绝；记录拒绝次数
  - Verify: 结果文件里成功率不低于同配置的 `audit` 对照（用上一次 C2 重跑作参照），审计事件中 `denied` 的原因逐条可解释
  - No test needed: 真实模型运行，不是自动化测试
  - Depends on: 2.5

- [ ] 5.3 变更说明与总回归
  - Files: `.viberigor/changes/m4-secure-defaults/verification.md`、项目规则中与记忆位置有关的描述
  - Steps: 写变更说明（三项默认值变化、回退方法、“命令执行不是沙箱”、迁移后新位置数据在回退时不可见）→ 跑全量回归并对照测试基线
  - Verify: `pytest tests/ -q`；`ruff check .` 不高于 1076；`mypy src/fractalclaw` 不高于 374
  - Depends on: 4.1、4.2、4.3
