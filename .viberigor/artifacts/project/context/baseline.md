# 测试基线

记录日期：2026-12-11（small-model-delegation-harness 归档时更新；构建一行仍是 2026-12-08 在 ed4802c 上的结果）　基于提交：a5fcd8d　环境：Windows 11 Pro 10.0.26300；Python 3.12.10；Node 24.21.0；npm 12.2.3

## 检查结果

项目没有的检查写“不适用”，有但没能运行的写明原因。

| 类别 | 命令 | 结果 | 备注 |
|---|---|---|---|
| 构建（前端子项目） | `cd cyberpunk-portfolio && npm ci && npm run build` | 通过 | `npm ci` 需要 `package-lock.json`（已提交于 70d6e29）；构建会生成 `tsconfig.tsbuildinfo`，本次运行后已删除 |
| 构建（Python 包） | 不适用 | — | 项目没有定义构建命令；`pyproject.toml` 用 hatchling，未单独运行打包 |
| 类型检查 | `mypy src/fractalclaw` | 失败，374 条错误（39 个文件） | strict 模式；不作门禁。2026-12-05 记为 379 条，2026-12-08 记为 371 条，数字变化原因未查 |
| Lint | `ruff check .` | 失败，1077 条错误（724 条可自动修复） | 不作门禁 |
| 单元测试 | `python -m pytest tests/ -q` | 通过，377 passed，约 57 秒 | 当前门禁。small-model-delegation-harness 新增 230 个测试（循环、调用错误、超时、取消与预算、并行隔离、追踪、审计、兜底事件、`trace_cli`、实验层），此前的 147 个全部保留。全部使用脚本化模型，没有任何测试调用真实模型。运行时有 pytest-asyncio 的 loop-scope 弃用警告，不影响结果 |
| 集成测试 | 不适用 | — | 项目没有单独划分集成测试；`test_recursive_execution.py` 等文件属于单元测试层 |
| 端到端测试 | 不适用 | — | 没有 E2E 框架；CLI 与监控界面未自动化测试 |
| CI | 不适用 | — | 仓库没有 `.github/workflows`，没有 Hook；所有检查只能手工运行 |

## 已知失败

以后的运行里再出现这些失败，属于历史遗留，不算新增。

| 用例或检查 | 现象 | 原因（已知的话） | 处理计划 |
|---|---|---|---|
| `ruff check .` | 1077 条错误，其中 724 条可用 `--fix` 修复 | 历史代码未按 ruff 规则（E、F、I、N、W）整理 | 不作门禁；可在独立的清理任务中处理，见 [project.md](../../rules/project.md) 的验证表 |
| `mypy src/fractalclaw` | 374 条错误（strict），如 `src/fractalclaw/entry/cli.py:406` 调用无类型注解函数 | 历史代码缺少类型注解 | 不作门禁；同上 |

按 `project.md` 的约定，新增改动不得增加上述失败数；要新增的失败须在验证记录里分开列出。

## 覆盖缺口

按 `from fractalclaw.* import` 统计测试对各模块的引用。没有引用的模块，视为没有测试保护。

| 模块 | 测试引用数 | 状况 |
|---|---|---|
| `agent`（`base`、`factory`、`loader`、`tree`、`execution`、`config_generator`、`config_validator`） | 约 30 | 有保护，是覆盖最多的部分 |
| `llm` | 5 | 有少量保护；`provider_pool`、`engine` 的熔断与重试未单独覆盖 |
| `plan` | 4 | 有少量保护 |
| `scheduler`（`agent_workspace`、`scheduler`） | 4 | 有少量保护；`scheduler.py` 的执行与状态流转只通过入口间接覆盖 |
| `entry.main` | 5 | 有少量保护；`src/fractalclaw/entry/cli.py` 没有测试 |
| `tools` | 1 + 特征测试 | 部分保护：`tools/builtin/read.py` 与权限回调有特征测试（`test_tools_read_characterization.py`，10 个）。`write.py`、`bash.py`、`search.py`、`permission.py` 的规则判定仍没有直接测试 |
| `memory` | 1 + 特征测试 | 部分保护：`MarkdownStore` 的初始化、删除、读不存在条目，以及 `SessionManager` 的会话文件写入有特征测试（`test_memory_characterization.py`）。`MarkdownStore` 的读回已于 2026-12-08 修复（`MemoryEntry.from_markdown` 接受 YAML 解析出的 datetime），相关测试已去掉 xfail；`MemoryManager`、工作记忆、日志、共享没有测试；`MemoryManager.initialize` 会写包目录，因此未测 |
| `monitor` | 0 + 特征测试 | 部分保护：`FractalEvent` 序列化、`EventCollector` 落盘、读回、回调、缓冲阈值与 stop 有特征测试（`test_monitor_events_characterization.py`，13 个）。`monitor_server`、`monitor_web`、`fractal_tree.py` 仍没有测试 |
| `tools/mcp`、`tools/skills` | 0 | 没有保护 |
| `src/fractalclaw/entry/monitor_server.py`、`monitor_web.py` | 0 | 没有保护；只能手动运行 |

2026-12-08 按用户决定，为 tools（read 工具与权限回调）、memory（MarkdownStore、SessionManager）、monitor（事件模型与采集器）补写了特征测试。这些测试在当前代码上通过（写入后读回的缺陷已修复，相关测试去掉了 xfail），满足阶段 3 的“先确认在现有代码上通过，再作为基线”。仍未覆盖的部分见上表。补测试的改动尚未提交。

2026-12-11 small-model-delegation-harness 归档时更新：上表的引用数和状况仍是 2026-12-08 的统计，没有重新统计。该需求为 `agent` 的循环与运行生命周期、`llm.engine` 的重试与用量、`tools` 的超时与 `bash` 进程树、`monitor` 的追踪与 `trace_cli`、`memory` 的 `global_memory_path`、以及仓库根的 `experiments/` 增加了测试。仍然没有的保护：真实模型上的任何行为（该需求的任务 10.1、10.2 未做）；`monitor_server`、`monitor_web`、`tools/mcp`、`tools/skills`、`entry/cli.py`。

2026-12-15 agent-lifecycle-staging 归档时更新：单元测试 727 passed，4 skipped（跳过的是符号链接用例，本账户无创建符号链接权限）；ruff 1076 条错误（基线 1076，本变更未增加）；mypy 374 条错误（基线 374）。新增 staging、review、CLI、暂存子节点授权与端到端相关测试，全部使用脚本化或无模型调用，没有真实模型调用。仍然没有的保护：真实模型上的暂存行为（开关默认关闭，未做真实运行）。
