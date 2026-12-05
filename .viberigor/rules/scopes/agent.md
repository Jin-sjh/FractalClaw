# Agent 目录规则（src/fractalclaw/agent）

适用于 `src/fractalclaw/agent/` 下的全部文件。通用做法见 Skill，本文只写这里特有的约定。

## 约定

- 递归治理在 `DelegationGovernance`（`execution.py`）：最大深度、委派预算、分支预算、指纹去重、无收益拆分检测。阈值来自它的配置（`max_depth` 等），项目默认值见 `CLAUDE.md`。改阈值或判定逻辑时，同步更新 `tests/test_recursive_execution.py`。来源：`CLAUDE.md`、`execution.py`。
- 两阶段规划：LLM 只决定是否委派和派生哪些 Agent，结构字段（子任务、依赖、执行波次）由代码构造，不让 LLM 生成。新增结构字段时保持这一边界。来源：`CLAUDE.md`。
- 子 Agent 使用隔离的工作区；输出汇总回父 Agent 时，`requirements.txt`、`package.json` 有专门的合并逻辑，不做普通覆盖。来源：`CLAUDE.md`。
- Agent 配置的父子继承在 `loader.py` 的 `_merge_parent` 中完成，子配置未声明的字段取父配置。改合并规则时检查 `tests/test_loader.py`。来源：`loader.py`。

## 验证

- 改治理或执行逻辑：`pytest tests/test_recursive_execution.py -q`
- 改工厂、配置加载：`pytest tests/test_factory.py tests/test_loader.py -q`
- 以上命令通过不代表全量通过，完成前仍要跑 `pytest tests/ -q`。
