# 测试基线

记录日期：2026-12-08　基于提交：ed4802c　环境：Windows 11 Pro 10.0.26300；Python 3.12.10；Node 24.21.0；npm 12.2.3

## 检查结果

项目没有的检查写“不适用”，有但没能运行的写明原因。

| 类别 | 命令 | 结果 | 备注 |
|---|---|---|---|
| 构建（前端子项目） | `cd cyberpunk-portfolio && npm ci && npm run build` | 通过 | `npm ci` 需要 `package-lock.json`（已提交于 70d6e29）；构建会生成 `tsconfig.tsbuildinfo`，本次运行后已删除 |
| 构建（Python 包） | 不适用 | — | 项目没有定义构建命令；`pyproject.toml` 用 hatchling，未单独运行打包 |
| 类型检查 | `mypy src/fractalclaw` | 失败，371 条错误（39 个文件） | strict 模式；不作门禁。2026-12-05 记为 379 条，数字变化原因未查 |
| Lint | `ruff check .` | 失败，1105 条错误（802 条可自动修复） | 不作门禁 |
| 单元测试 | `python -m pytest tests/ -q` | 通过，145 passed，2 xfailed，约 6 秒 | 当前门禁。新增 34 个特征测试（monitor 13 个、tools/read 10 个、memory 11 个）；2 个 xfail 是已知缺陷（见下表）。运行时有 pytest-asyncio 的 loop-scope 弃用警告，不影响结果 |
| 集成测试 | 不适用 | — | 项目没有单独划分集成测试；`test_recursive_execution.py` 等文件属于单元测试层 |
| 端到端测试 | 不适用 | — | 没有 E2E 框架；CLI 与监控界面未自动化测试 |
| CI | 不适用 | — | 仓库没有 `.github/workflows`，没有 Hook；所有检查只能手工运行 |

## 已知失败

以后的运行里再出现这些失败，属于历史遗留，不算新增。

| 用例或检查 | 现象 | 原因（已知的话） | 处理计划 |
|---|---|---|---|
| `ruff check .` | 1105 条错误，其中 802 条可用 `--fix` 修复 | 历史代码未按 ruff 规则（E、F、I、N、W）整理 | 不作门禁；可在独立的清理任务中处理，见 [project.md](../../rules/project.md) 的验证表 |
| `mypy src/fractalclaw` | 371 条错误（strict），如 `entry/cli.py:406` 调用无类型注解函数 | 历史代码缺少类型注解 | 不作门禁；同上 |
| `tests/test_memory_characterization.py::TestMarkdownStore::test_store_then_retrieve_round_trip` 与 `::test_search_finds_stored_entry_by_content`（strict xfail） | 写入后读回时抛出 `TypeError: fromisoformat: argument must be str` | `MemoryEntry.from_markdown`（`memory/models.py:105`）对 YAML 解析出的 datetime 调用 `fromisoformat`；YAML 会把 `created` 字段解析成 datetime 对象 | 未修复；修复后 xfail 会转为失败，届时删除 xfail 标记 |

按 `project.md` 的约定，新增改动不得增加上述失败数；要新增的失败须在验证记录里分开列出。

## 覆盖缺口

按 `from fractalclaw.* import` 统计测试对各模块的引用。没有引用的模块，视为没有测试保护。

| 模块 | 测试引用数 | 状况 |
|---|---|---|
| `agent`（`base`、`factory`、`loader`、`tree`、`execution`、`config_generator`、`config_validator`） | 约 30 | 有保护，是覆盖最多的部分 |
| `llm` | 5 | 有少量保护；`provider_pool`、`engine` 的熔断与重试未单独覆盖 |
| `plan` | 4 | 有少量保护 |
| `scheduler`（`agent_workspace`、`scheduler`） | 4 | 有少量保护；`scheduler.py` 的执行与状态流转只通过入口间接覆盖 |
| `entry.main` | 5 | 有少量保护；`entry/cli.py` 没有测试 |
| `tools` | 1 + 特征测试 | 部分保护：`tools/builtin/read.py` 与权限回调有特征测试（`test_tools_read_characterization.py`，10 个）。`write.py`、`bash.py`、`search.py`、`permission.py` 的规则判定仍没有直接测试 |
| `memory` | 1 + 特征测试 | 部分保护：`MarkdownStore` 的初始化、删除、读不存在条目，以及 `SessionManager` 的会话文件写入有特征测试（`test_memory_characterization.py`）。`MarkdownStore` 的读回有已知缺陷（见已知失败）；`MemoryManager`、工作记忆、日志、共享没有测试；`MemoryManager.initialize` 会写包目录，因此未测 |
| `monitor` | 0 + 特征测试 | 部分保护：`FractalEvent` 序列化、`EventCollector` 落盘、读回、回调、缓冲阈值与 stop 有特征测试（`test_monitor_events_characterization.py`，13 个）。`monitor_server`、`monitor_web`、`fractal_tree.py` 仍没有测试 |
| `tools/mcp`、`tools/skills` | 0 | 没有保护 |
| `entry/monitor_server.py`、`monitor_web.py` | 0 | 没有保护；只能手动运行 |
| 根目录 `entry/` 副本 | 0 | 没有测试，也不在安装包中（见 [overview.md](overview.md) 的未验证事项） |

2026-12-08 按用户决定，为 tools（read 工具与权限回调）、memory（MarkdownStore、SessionManager）、monitor（事件模型与采集器）补写了特征测试。这些测试在当前代码上通过（2 个已知缺陷用 strict xfail 标记），满足阶段 3 的“先确认在现有代码上通过，再作为基线”。仍未覆盖的部分见上表。补测试的改动尚未提交。
