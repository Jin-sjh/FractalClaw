# 工程工作流执行记录

每次开始工作先读本文件。每步开始前把状态改为“进行中”，结束后立即写结果。新的执行段追加在后面，保留以前的记录。

## 当前摘要

- 项目类型（新项目／历史项目）与目标 Agent：历史项目；Claude Code（入口 `CLAUDE.md`）
- 活跃执行段：执行段 1（接入）
- 分支：main
- 当前阶段与步骤：接入 S1-6 写入口并验收（进行中）
- 当前需求及其目录：无
- 本任务起点提交与最近一次提交：起点 1fa8948（chore: install VibeRigor skills）；接入产物尚未提交
- 阻塞与所需输入：待用户决定以下事项（见“待决事项”），决定前不改动这些事项涉及的文件
- 下一动作：写入 `CLAUDE.md` 的受管区块，登记哈希，按协议验收，向用户汇报并询问是否提交接入产物
- 最后更新时间：2026-12-05

### 待决事项

1. **【已决定】L1 门禁只接 pytest**：用户于 2026-12-08 选定。`pytest tests/ -q` 为门禁；`ruff check .`（基线 1105 条失败）和 `mypy src/fractalclaw`（基线 379 条失败）仅供参考，不作门禁。已同步 `.viberigor/rules/project.md` 的验证表。
2. **【已完成】前端依赖**：根 `.gitignore` 已加入 `node_modules/`。用户于 2026-12-08 允许远程包后，用 `npm install --package-lock-only --ignore-scripts --allow-remote=all` 生成 `cyberpunk-portfolio/package-lock.json`（仅本次命令放开，未写入 `.npmrc`；138 个 resolved 全部来自 registry.npmjs.org）。`npm ci` 与 `npm run build` 通过。构建产生的 `tsconfig.tsbuildinfo` 已删除，`dist/` 与 `node_modules/` 已被忽略。
3. **【已实测】路径加载**：2026-12-08 在会话里读取匹配文件时，三条规则都被自动加载：`src/fractalclaw/agent/__init__.py` 触发 `.claude/rules/agent.md`，`cyberpunk-portfolio/package.json` 触发 `cyberpunk-portfolio.md`，`src/fractalclaw/llm/__init__.py` 触发 `llm.md`。
4. **【进行中】前置阶段**：阶段 1 已提交（70a77b7），阶段 2 已提交（ed4802c）。阶段 3（测试基线）产物 `context/baseline.md` 已提交（2ac08c7）。2026-12-08 按用户决定补写特征测试：`tests/test_tools_read_characterization.py`（10）、`tests/test_memory_characterization.py`（11，含 2 个 strict xfail 记录的读回缺陷）、`tests/test_monitor_events_characterization.py`（13），pytest 为 145 passed、2 xfailed。这些测试与 baseline.md 的更新已提交。2026-12-08 实测：pytest 113 通过，前端 build 通过，ruff 1105 条、mypy 371 条（不作门禁）。待确认：根目录 `entry/` 与 `src/fractalclaw/entry/` 内容不同；委派预算 20 与分支预算 6 在代码中未找到。

## 安装结果

| Skill | 结果（已安装／缺失） | 是否已实测（Agent 在会话里按名称加载过并照它执行过） | 备注 |
|---|---|---|---|
| `vr-accessibility-engineering` | 已安装 | 否（待验证） |  |
| `vr-api-and-interface-design` | 已安装 | 否（待验证） |  |
| `vr-brainstorming` | 已安装 | 否（待验证） |  |
| `vr-browser-testing-with-devtools` | 已安装 | 否（待验证） |  |
| `vr-ci-cd-and-automation` | 已安装 | 否（待验证） |  |
| `vr-code-review-and-quality` | 已安装 | 否（待验证） |  |
| `vr-code-simplification` | 已安装 | 否（待验证） |  |
| `vr-codebase-design` | 已安装 | 否（待验证） |  |
| `vr-context-engineering` | 已安装 | 否（待验证） |  |
| `vr-deprecation-and-migration` | 已安装 | 否（待验证） |  |
| `vr-documentation-and-adrs` | 已安装 | 否（待验证） |  |
| `vr-domain-modeling` | 已安装 | 否（待验证） |  |
| `vr-doubt-driven-development` | 已安装 | 否（待验证） |  |
| `vr-frontend-ui-engineering` | 已安装 | 否（待验证） |  |
| `vr-git-workflow-and-versioning` | 已安装 | 否（待验证） |  |
| `vr-grilling` | 已安装 | 否（待验证） | 用户级目录 `~/.claude/skills/grilling` 有同名（去掉 vr- 前缀）Skill，建议用户停用其一 |
| `vr-idea-refine` | 已安装 | 否（待验证） |  |
| `vr-improve-codebase-architecture` | 已安装 | 否（待验证） |  |
| `vr-incremental-implementation` | 已安装 | 否（待验证） |  |
| `vr-issue-capture` | 已安装 | 否（待验证） |  |
| `vr-observability-and-instrumentation` | 已安装 | 否（待验证） |  |
| `vr-onboard` | 已安装 | 否（待验证） |  |
| `vr-performance-optimization` | 已安装 | 否（待验证） |  |
| `vr-planning-and-task-breakdown` | 已安装 | 否（待验证） |  |
| `vr-receiving-code-review` | 已安装 | 否（待验证） |  |
| `vr-requesting-code-review` | 已安装 | 否（待验证） |  |
| `vr-rule-system` | 已安装 | 否（待验证） |  |
| `vr-security-and-hardening` | 已安装 | 否（待验证） |  |
| `vr-shipping-and-launch` | 已安装 | 否（待验证） |  |
| `vr-source-driven-development` | 已安装 | 否（待验证） |  |
| `vr-spec-archive` | 已安装 | 否（待验证） |  |
| `vr-spec-explore` | 已安装 | 否（待验证） |  |
| `vr-spec-propose` | 已安装 | 否（待验证） |  |
| `vr-spec-sync` | 已安装 | 否（待验证） |  |
| `vr-spec-verify` | 已安装 | 否（待验证） |  |
| `vr-systematic-debugging` | 已安装 | 否（待验证） |  |
| `vr-test-driven-development` | 已安装 | 否（待验证） |  |
| `vr-verification-before-completion` | 已安装 | 否（待验证） |  |
| `vr-workflow-setup` | 已安装 | 否（待验证） |  |

另外：`vr-onboard`、`vr-workflow-setup`、`vr-rule-system` 已确认存在。浏览器工具：Claude Code 会话未确认有内置浏览器工具，浏览器测试按端到端测试退化，在验证记录里注明。

## 执行段 1

- 类型（接入／升级／前置阶段／首版建设／任务）：接入
- 目标与范围：完整接入。目标项目 `D:ProjectsFractalClaw`，目标 Agent Claude Code，历史项目。用户未指定范围，按完整接入处理。
- 关联需求或任务编号、需求目录：无
- 任务等级（L0–L4）：不适用
- 开始时间：2026-12-05
- 结束时间：未结束

### 步骤表

一步等于一个阶段。状态用：待执行、进行中、已完成、阻塞、待确认、已跳过。重试沿用原步骤 ID。阶段 4 内部的任务进度看需求目录的 `tasks.md`。

| 步骤 ID（`S<执行段>-<阶段号>`） | 阶段 | 动作与完成条件 | 所用 Skill | 状态 | 产物与验证证据 | 下一动作 |
|---|---|---|---|---|---|---|
| S1-1 | 确定范围 | 目标、范围、Agent、项目类型明确 | vr-onboard | 已完成 | 范围见“执行段 1” | — |
| S1-2 | 读协议和现状 | 列出待建与待更新文件；询问未提交改动 | vr-onboard | 已完成 | 用户选择先提交 Skill | — |
| S1-3 | 安装核对 | 39 个 `vr-` Skill 的目录与 name 一致；提交 Skill 与 skills-lock.json | vr-onboard | 已完成 | 提交 1fa8948；核对见“安装结果” | — |
| S1-4 | 配置工作流 | 写 engineering.md、engine.md、模板、索引 | vr-workflow-setup | 已完成 | 见下方事件历史；engine 表 36 个 Skill 全部存在 | — |
| S1-5 | 建设规则 | L2 目录规则、L3 全局正文与专题、L2 加载入口；L1 待决 | vr-rule-system | 已完成（L1 待决） | 3 个 scope、1 个专题、project.md、3 个 `.claude/rules` 入口；ruff、mypy、pytest、npm build 已实测 | 等待用户决定待决事项 1、2 |
| S1-6 | 写入口并验收 | 受管区块写入 CLAUDE.md；登记哈希；按协议验收；stamp 版本 | vr-onboard | 已完成 | CLAUDE.md 受管区块 1 对标记；18 个受管文件 verify 全部 ok；version step none（0.5.0） | — |
| S1-7 | 汇报与提交询问 | 汇报文件、安装结果、缺口、下次起点；询问是否提交接入产物 | vr-onboard | 进行中 | — | 等用户决定是否提交接入产物 |

### 事件历史

- `2026-12-05` S1-1：用户执行 /vr-onboard；未指定范围，按完整接入、Claude Code、历史项目处理
- `2026-12-05` S1-2：读协议、现状；工作区有未提交的 `.claude/` 与 `skills-lock.json`，用户选择先提交
- `2026-12-05` S1-3：提交 1fa8948 `chore: install VibeRigor skills`；工作区干净
- `2026-12-05` S1-4：生成 `workflow/engineering.md`（前置阶段与任务流程，删去新项目专属段落）、`workflow/engine.md`（删去说明段，Skill 位置改为 `.claude/skills/`）、6 个模板
- `2026-12-05` S1-5：ruff 1105 条、mypy 379 条失败，pytest 113 通过，`npm run build` 通过（为实测安装了开发依赖，构建后删除了 node_modules、dist、package-lock.json、tsconfig.tsbuildinfo）
- `2026-12-05` S1-5：生成规则正文与 3 个 L2 范围、1 个专题；加载入口 3 个

### 本次交付

- 已交付范围与证据：待 S1-6、S1-7 完成
- 剩余事项：见“待决事项”；前置阶段未执行
- 下次从哪里开始：读本文件，若用户已决定待决事项，从 S1-5 的 L1 部分继续；否则从 S1-6 的写入口继续
