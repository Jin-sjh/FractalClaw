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
- 真实模型的 v2 试跑（任务 5.2）尚未进行。

## 4.1 翻转 `security.scrub_subprocess_env` 为 `true`

用户于 2026-12-14 确认（CK4a）。全量 650 passed, 3 skipped；`SecurityConfig().scrub_subprocess_env` 输出 `True`；ruff 1076。回退：设 `security.scrub_subprocess_env: false`。
