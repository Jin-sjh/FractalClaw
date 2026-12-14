# FractalClaw 工程规则

## 编码准则

这四条准则针对 AI 编码时最常见的问题：没弄清就动手、做得比要求的多、顺手改了不相干的代码、没验证就说完成。它们偏向稳妥而不是速度，改一个错别字这类小事按常识处理即可。

### 1. 先弄清，再动手

- 把你的假设说出来。拿不准的地方直接问，不要自己选一个默默往下做。
- 需求有多种理解时，把几种理解都列出来，让用户选。
- 发现有更简单的做法，或者觉得要求本身有问题，说出来。
- 看不懂的地方先停下，指出具体哪里不明白。

### 2. 只做需要的

- 只实现被要求的功能，不加没人要的功能、配置项和扩展点。
- 只用一次的代码不抽象。
- 不为不可能发生的情况写错误处理。
- 写完回头看：如果能用明显更少的代码做到同样的事，就改短。判断标准是一位资深工程师会不会觉得它绕。

### 3. 改动要小而准

- 只碰完成任务必须改的地方。旁边的代码、注释和格式即使不合你的习惯也不动。
- 沿用文件里现有的写法。
- 没坏的东西不重构。看到无关的死代码，告诉用户，不要顺手删。
- 自己的改动造成的多余导入、变量和函数要清理干净；改动之前就存在的不清理，除非用户要求。
- 检查方法：每一行改动都能说出它对应需求里的哪一点。

### 4. 用可验证的目标驱动

- 动手前把任务换成能验证的目标：“加校验”换成“先写非法输入的测试，再让它们通过”；“修 Bug”换成“先写能复现的测试，再让它通过”；“重构”换成“改动前后测试都通过”。
- 多步任务先列出每一步和它的验证方式，再逐步执行。
- 验证通过了才算完成。目标写得含糊（“让它能用”）时，先把它问清楚。

这些准则起作用的表现是：改动里不相干的内容变少，因为做复杂了而返工的次数变少，问题在动手前被问出来而不是出错后才暴露。

---

## FractalClaw 全局约束

- 框架是 Python 包（`src/fractalclaw/`，Python ≥ 3.10），另有一个独立的前端子项目 `cyberpunk-portfolio/`（Vue 3 + Vite + TypeScript），两者互不依赖。
- 所有非 Anthropic 的模型提供方都走 OpenAI 兼容接口；`provider: other` 使用 `OPENAI_API_KEY` 与 `OPENAI_API_BASE`。来源：`CLAUDE.md`。
- 框架禁止 Agent 启动常驻服务（uvicorn、npm dev 等），Agent 只创建文件。来源：`CLAUDE.md`。
- Agent 的工作区路径是相对路径，由系统对各 Agent 的工作区根解析。来源：`CLAUDE.md`。
- 代码注释和界面字符串中英混用，中文为主；新增代码沿用所在文件的语言。来源：`CLAUDE.md` 与现有代码。
- 递归治理的安全阈值（最大深度 5、委派预算 20、分支预算 6）是确定性规则，改动前先读 `src/fractalclaw/agent` 的规则（见目录索引）。来源：`CLAUDE.md`。最大深度 5 来自 `configs/settings.yaml` 的 `planning.max_depth`。委派预算与分支预算的默认值是 20 与 6，定义在 `src/fractalclaw/plan/manager.py` 的 `PlanConfig`（174–175 行）；`src/fractalclaw/agent/factory.py` 从 `planning` 配置段读取 `max_total_delegations` 与 `max_branch_delegations`，`configs/settings.yaml` 没有列出这两项，因此使用默认值。
- 包内依赖方向（来源：`.viberigor/artifacts/project/architecture/architecture.md`，按 import 语句统计）：`common`、`memory` 处于最底层；`llm`、`plan` 只依赖 `common`；`tools` 依赖 `llm`；`agent` 依赖上面各层；`scheduler` 依赖 `agent`；`entry` 在最顶层。新增的依赖不得反向指向上层。
- `agent` 与 `scheduler`、`agent` 与 `monitor` 之间存在相互引用，目前靠函数内的延迟导入避开。改动这些导入时要确认不会引入模块级循环。
- 对外契约（改动前需同步检查调用方与文档）：CLI 命令及参数（`fractal config/run/task/list/monitor/workspace`）、`configs/*.yaml` 的键、`.env` 中的环境变量、监控事件的 JSONL 字段、`pyproject.toml` 中的 `fractal` 入口 `fractalclaw.entry.cli:main`。
- 2026-12-08 已删除根目录的旧副本 `entry/`。CLI 与应用入口只在 `src/fractalclaw/entry/`。

## 工程流程与恢复入口

- 开始工作前先读执行记录 `.viberigor/state/workflow-state.md`，核对未完成步骤的实际状态，再从那里继续。
- 工程流程：`.viberigor/workflow/engineering.md`
- 项目版 Engine（能力对应的 Skill）：`.viberigor/workflow/engine.md`
- 接入状态：历史项目，目标 Agent 为 Claude Code。前置阶段（概况、架构、测试基线）已于 2026-12-08 完成，产物在 `.viberigor/artifacts/project/`。

## 规则维护

- 沉淀新规则时，AI 提出内容、适用范围、三层落位与验证方式，经人审核确认后写入。
- 反复违反的 L3 规则评估提升到 L2 或 L1，L2 中能机械判定的评估提升到 L1。提升、迁移及原条目调整均提交审核。
- 一条规范只保留一份权威正文。其他位置以索引或链接引用。
- L2、L3 规则尽量配上验证方式，完成任务时报告实际执行的命令与结果。
- 每季度回顾规则，关注无人违反、已失效、重复或已被工具覆盖的条目。AI 提出保留、修订、提升或删除建议及依据，所有变动均经人审核确认后执行。

## 目录索引

Claude Code 按路径自动加载下表的规则入口（`.claude/rules/`）。入口只指向正文，正文在 `.viberigor/rules/scopes/`。

| 适用路径 | 规则正文 | 加载方式 |
|---|---|---|
| `src/fractalclaw/agent/**` | `.viberigor/rules/scopes/agent.md` | `.claude/rules/agent.md` 自动加载 |
| `src/fractalclaw/tools/**` | `.viberigor/rules/scopes/tools.md` | `.claude/rules/tools.md` 自动加载 |
| `src/fractalclaw/llm/**` | `.viberigor/rules/scopes/llm.md` | `.claude/rules/llm.md` 自动加载 |
| `cyberpunk-portfolio/**` | `.viberigor/rules/scopes/cyberpunk-portfolio.md` | `.claude/rules/cyberpunk-portfolio.md` 自动加载 |

其他 Agent 不支持路径自动加载时：分析、设计、修改或审查代码前，按计划涉及的文件路径匹配上表，读取全部命中的规则；父子目录同时命中时都读；任务范围扩大时先补读，再继续。

## 专题索引

| 任务条件 | 专题文件 | 对应的 Skill | 读取时机 |
|---|---|---|---|
| 提交、分支、PR、合并、版本与发布 | `.viberigor/rules/topics/git.md` | `vr-git-workflow-and-versioning` | 提交、开 PR 之前 |
| 代码任务的设计阶段 | 无专题文件，按 Skill 执行 | `vr-code-simplification` | 设计阶段 |
| 界面、组件、交互、状态或布局 | 无专题文件，按 Skill 执行；项目约定见 `cyberpunk-portfolio` 规则 | `vr-frontend-ui-engineering` | 修改界面之前 |
| 对外接口或跨模块契约 | 无专题文件，按 Skill 执行 | `vr-api-and-interface-design` | 接口与契约设计之前 |
| 改动模块边界、包之间的 import 关系，或新增模块 | `.viberigor/artifacts/project/architecture/architecture.md`（依赖方向与循环依赖） | `vr-codebase-design` | 改动之前 |
| 核心术语（Agent、Plan、Task、Wave、Workspace、Memory、Event 等）的含义 | `.viberigor/artifacts/project/architecture/domain-model.md` | `vr-domain-modeling` | 命名或改动术语之前 |

## 验证

| 改了 | 跑 | 检查状态 |
|---|---|---|
| `src/`、`tests/` 的 Python 代码 | `pytest tests/ -q` | 只能手工运行；未接入 CI 或 Hook。2026-12-11 实测：377 passed |
| `src/`、`tests/` 的 Python 代码 | `ruff check .` | 不作为门禁，仅供参考。2026-12-11 实测：基线 1077 条失败；决定只接 pytest 为门禁 |
| `src/fractalclaw` 的 Python 代码 | `mypy src/fractalclaw` | 不作为门禁，仅供参考。2026-12-11 实测：基线 374 条失败（strict 模式）；决定只接 pytest 为门禁 |
| `cyberpunk-portfolio/` | `npm ci` 后 `npm run build` | 只能手工运行；未接入 CI。2026-12-08 实测：`npm ci` 与构建通过 |

- 说「做完」前报实际跑过的命令和结果；没跑或跑不了要说明原因。
- 上表的基线失败是历史遗留，不属于任何任务。新增改动不得增加失败数；要新增的失败须在验证记录里分开列出。

## 安全与授权

- API 凭据放在 `.env`（格式见 `.env.example`），`.env` 已被 `.gitignore` 忽略，不得提交或写入文档。
- 运行时生成的 `configs/agents/*.yaml` 已被忽略，不得提交。
- 推送、开 PR、合并、部署、改线上数据：每次都要发起人在当前会话里明确同意。
- 修改安全相关的默认值（强制模式、清除密钥、存储位置等）：先加配置键并保持旧默认值，用测试显式验证新行为；再逐项翻转默认值，每项翻转前向发起人确认并记入执行记录，翻转用独立提交，保留设回旧值的回退方法。来源：`m4-secure-defaults` 的 `knowledge.md`。

## 审查

对照需求查正确性，跳过风格；按影响排序；不要为了过审查加抽象。
