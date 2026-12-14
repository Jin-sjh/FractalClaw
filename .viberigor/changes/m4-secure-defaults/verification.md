# Verification

## 任务组 1–3（旧默认值合入，CK1、CK2）

| 任务 | 验证 | 结果 |
|---|---|---|
| 1.1 命令拆分抽出 | `pytest tests/test_commands.py tests/test_orchestration_protocol.py` | 通过 |
| 1.2 配置 | `tests/test_governance_config.py`、`test_loader.py`、`test_factory.py` | 通过 |
| 1.3 授权与上下文传递 | `tests/test_authorization.py`、`test_access_audit.py` | 通过 |
| 1.4 类型目录 | `tests/test_orchestration_catalog.py`、`test_orchestration_executor.py` | 通过 |
| 2.1 强制路径 | `tests/test_enforce_paths.py`（连接点用例在本机运行通过；符号链接用例因无权限跳过） | 通过，1 跳过 |
| 2.2 工厂授权 | `tests/test_orchestration_executor.py::TestExecutorAuthorization` | 通过 |
| 2.3 受限命令 | `tests/test_bash_restricted.py`（含 Windows 工作区里的 `python.exe`、`python.bat` 不被执行） | 通过 |
| 2.4 清除密钥 | `tests/test_bash_scrub.py`、`test_bash_restricted.py` | 通过 |
| 2.5 端到端 | `tests/test_orchestration_enforce_e2e.py`、`test_experiments.py::TestCGroupIntegrationEnforce` | 通过 |
| 3.1–3.3 记忆位置与迁移 | `tests/test_memory_location.py`、`test_memory_migration.py` | 通过 |

全量：`pytest tests/ -q` 650 passed, 3 skipped（含上述符号链接用例）。`ruff check .` 1076（基线 ≤1076），`mypy src/fractalclaw` 374（基线 ≤374）。

此时三项默认值仍是旧值（`governance.mode: audit`、`scrub_subprocess_env: false`、记忆沿用旧位置），行为无变化。

## 5.1 迁移演练（真实数据的副本）

把 `src/fractalclaw/content/memory`（7 个文件）复制到临时目录，用 `migrate_global_memory` 迁到另一个临时目录：
- 成功路径：新位置 7 个文件，逐文件 SHA-256 与旧位置一致；旧位置哈希不变。
- 故意制造不一致（复制后删一个文件）：返回旧位置，新位置目录不存在，没有遗留的临时目录，旧位置不变，记录了警告。
- 再次调用：新位置已有数据，直接使用，不再复制。

注意：真实数据只有 7 个文件，不是提案里写的约 20 个，条目数核对按实际文件集合和大小进行。

## 未验证

- 符号链接逃逸的用例在本机因没有创建符号链接的权限而跳过；连接点用例已运行。

## 4.1 翻转 `security.scrub_subprocess_env` 为 `true`

用户于 2026-12-14 确认（CK4a）。全量 650 passed, 3 skipped；`SecurityConfig().scrub_subprocess_env` 输出 `True`；ruff 1076。回退：设 `security.scrub_subprocess_env: false`。

## 5.2 真实试跑（enforce + 受限命令 + 清除密钥）

用户于 2026-12-14 批准：每次 0.30 美元、共 1 美元。C2 组（strong `deepseek-v4-pro` 规划，`deepseek-flash` 执行，不重试），`governance.mode: enforce`（运行脚本在进程内覆盖，`scrub_subprocess_env` 用新默认值 true），开发集 4 个任务：ttl-lru-cache、semver、ledger-fix、build-order（都是之前 C2 出过问题的）。结果文件在会话临时目录（不入库）。

- 结果：4/4 通过，共 0.498 美元，1113 秒；小模型 token 占比 43.9%，升级 0、接手 0、通用执行者 0、违规 0；计划首次校验失败 50%（2/4，重试后都通过，样本太小不下结论）。
- 对照：上一次 C2 重跑（audit，8 个任务）这 4 个任务里 3 个通过（ledger-fix 因任务描述歧义失败）；本次 4/4，不低于对照。
- 审计事件：路径拒绝 0 次，没有合法的文件访问被拒绝。命令拒绝 1 次：semver 的执行者运行了 `dir`（shell 内置命令，不在白名单），被拒绝后改用 `python` 完成，对结果无影响。每个任务一次 `secret_env_scrubbed`（只列名称）。
- 结论：执行者的自查命令（`python x.py`、`python -c ...`）在受限执行下都能运行；停止条件“因命令被拒绝而无法自查”没有触发。
- 累计真实运行花费约 2.8 美元（此前约 2.3 + 本次 0.5）。

## 4.2 翻转 `governance.mode` 为 `enforce`

用户于 2026-12-14 确认（CK4b），依据 5.2 的真实试跑。全量 650 passed, 3 skipped（另加默认配置下越界写入被拒绝的用例）；ruff 1076。只对 v2 执行者生效，legacy 不变。回退：设 `governance.mode: audit`。

## 4.3 翻转全局记忆默认位置

用户于 2026-12-14 确认（CK4c），依据 5.1 的迁移演练。全量 651 passed, 3 skipped（守卫测试通过：套件没有解析到真实用户目录）。在 `FRACTALCLAW_HOME` 指向空临时目录、没有配置 `global_memory_path` 的情况下新建 `GlobalMemoryStore`，位置为 `<HOME>/memory`，真实数据的 7 个文件已复制过去。

## 5.3 总回归与变更说明

全量 `pytest tests/ -q`：651 passed, 3 skipped。`ruff check .` 1076（基线 ≤1076），`mypy src/fractalclaw` 374（基线 ≤374）。

### 变更说明（给使用者）

三项默认值变了：
1. `security.scrub_subprocess_env: true`：`bash` 启动的子进程不再继承名称含 KEY/TOKEN/SECRET/PASSWORD 的环境变量（两条路径都适用；显式传入的 `env` 不动）。回退：设为 `false`。
2. `governance.mode: enforce`：`v2` 路径的执行者读写工作区之外的路径会被拒绝；`bash` 按类型授权（`code_write`、`code_modify`、`generic` 为受限，`research` 为关闭）：不经 shell、只允许白名单（默认 `python`）内的程序，工作目录固定为工作区，`cwd` 和 `env` 参数被忽略。`legacy` 路径不变。回退：设为 `audit`。
3. 全局记忆默认放在 `FRACTALCLAW_HOME`（缺省 `~/.fractalclaw`）下的 `memory`。首次启动把旧位置 `src/fractalclaw/content/memory` 的文件复制过去（先写临时目录、核对后改名；失败则继续用旧位置，下次再试），旧目录保留至少一个版本。回退：把 `global_memory_path` 指向 `src/fractalclaw/content`；回退后读不到迁移之后写入新位置的条目，新位置的数据不删。

**命令执行的“受限”不是沙箱**：白名单内的解释器（`python`）仍可访问任意路径和网络；它只限制程序、工作目录和环境。文件类工具的限制才是路径边界。

### 未覆盖
- 符号链接逃逸的用例因本机没有权限而跳过（连接点用例已运行）。
- 真实试跑只有 4 个任务，样本小。
