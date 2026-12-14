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

## 阶段 5 审查（独立子代理，2026-12-14）

审查范围：`b52e884..HEAD` 的代码、配置和测试，加三份规格变更的逐条核对。发现并已修复：

- **must-fix 1**：外部传入的、没有工作区的上下文，用相对路径写会落到进程当前目录（实测复现）。修复：`execute` 同时把上下文的 `workspace_path` 设为授权的工作区；`check_path` 的强制分支把相对路径以授权的工作区为基准再判定。新增测试 `TestReviewFixes::test_external_context_without_workspace_relative_path`。
- **must-fix 2**：`search` 的 `os.walk` 会读指向工作区之外的文件符号链接，`find_files` 会列出连接点下的文件名。修复：新增 `ToolContext.path_allowed`，`search` 和 `find_files` 逐个目录、文件判定，跳过指向授权目录之外的条目。新增连接点和符号链接用例（符号链接用例本机无权限，跳过）。
- **should-fix 3**：迁移的并发缺口。修复：遗留临时目录只清除超过 10 分钟的；临时目录名带随机后缀；清理 `new_base` 前重新检查是否已有文件，并且只自下而上删空目录，不再 `rmtree`。新增两个用例（别的进程的新临时目录不动；复制后出现的数据不被删）。
- **should-fix 4**：Windows 上 `shlex.split(posix=True)` 会吃掉反斜杠。修复：三个类型的提示词要求路径分隔符用 `/`；拆分函数不改（避免影响验收命令）。
- **should-fix 5**：白名单里的 `.cmd`、`.bat` 会经 cmd.exe 解释参数。修复：`resolve_restricted` 拒绝批处理脚本，新增用例。
- 未处理的 nit：含 NUL 字节的路径会抛 `ValueError`（仍是拒绝，但没有审计事件）；硬链接不检测；受限环境仍继承宿主进程的 `PYTHONPATH` 等（只忽略了模型给的 `env`）；每次构造 `GlobalMemoryStore` 扫描两次目录。后两条已在变更说明的口径内，不改。

规格核对：三份规格变更的所有场景都有对应的测试，除“legacy 节点在 enforce 下走工厂路径”只有管理器层的用例（工厂层由 `test_non_executor_agents_have_no_authorization` 覆盖）。

修复后全量：656 passed, 4 skipped；ruff 1076；mypy 374。
