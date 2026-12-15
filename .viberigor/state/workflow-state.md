# 工程工作流执行记录

每次开始工作先读本文件。每步开始前把状态改为“进行中”，结束后立即写结果。新的执行段追加在后面，保留以前的记录。

## 当前摘要

- 项目类型（新项目／历史项目）与目标 Agent：历史项目；Claude Code（入口 `CLAUDE.md`）
- 活跃执行段：无（执行段 5 已关闭）
- 分支：main
- 当前阶段与步骤：执行段 5（M2：planner-executor-path）已完成并归档；等待下一个任务
- 当前需求及其目录：planner-executor-path，`.viberigor/changes/archive/2026-12-14-planner-executor-path/`。上一个需求 small-model-delegation-harness 已归档到 `.viberigor/changes/archive/2026-12-11-small-model-delegation-harness/`
- 本任务起点提交与最近一次提交：执行段 5（planner-executor-path）阶段 4 起点 9d41a18；执行段 4 起点 fc15750
- 阻塞与所需输入：任务集如何重选、强模型每次费用上限，待用户决定
- 推送：用户于 2026-12-11 要求把 main 直接推送到 origin（不开 PR），含执行段 4 的全部提交；此后的提交（含执行段 5 全部）未推送，用户于 2026-12-14 决定先不推送
- 下一动作：I-005、I-007、I-008 待用户决定；本地提交未推送；M2 的结论（C 组 4/8，低于 A 组）待用户决定下一步
- 最后更新时间：2026-12-14

### 待决事项

1. **【已决定】L1 门禁只接 pytest**：用户于 2026-12-08 选定。`pytest tests/ -q` 为门禁；`ruff check .`（基线 1105 条失败）和 `mypy src/fractalclaw`（基线 379 条失败）仅供参考，不作门禁。已同步 `.viberigor/rules/project.md` 的验证表。
2. **【已完成】前端依赖**：根 `.gitignore` 已加入 `node_modules/`。用户于 2026-12-08 允许远程包后，用 `npm install --package-lock-only --ignore-scripts --allow-remote=all` 生成 `cyberpunk-portfolio/package-lock.json`（仅本次命令放开，未写入 `.npmrc`；138 个 resolved 全部来自 registry.npmjs.org）。`npm ci` 与 `npm run build` 通过。构建产生的 `tsconfig.tsbuildinfo` 已删除，`dist/` 与 `node_modules/` 已被忽略。
3. **【已实测】路径加载**：2026-12-08 在会话里读取匹配文件时，三条规则都被自动加载：`src/fractalclaw/agent/__init__.py` 触发 `.claude/rules/agent.md`，`cyberpunk-portfolio/package.json` 触发 `cyberpunk-portfolio.md`，`src/fractalclaw/llm/__init__.py` 触发 `llm.md`。
4. **【已完成】前置阶段**：阶段 1 概况（70a77b7）、阶段 2 架构（ed4802c）、阶段 3 基线（2ac08c7）、特征测试（253b0b8）、收尾（c48f7b1）均已提交。2026-12-08 处理了三项待确认：删除根目录旧副本 `entry/`；修复 `MarkdownStore` 读回缺陷并去掉 xfail；委派预算 20 与分支预算 6 的来源已确认（`plan/manager.py` 的 `PlanConfig` 默认值，可由 `planning` 配置段覆盖）。测试 147 passed。这些改动已提交。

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

## 执行段 2

- 类型（接入／升级／前置阶段／首版建设／任务）：任务
- 目标与范围：把 harness 对准“强模型规划加小模型执行”的目标。总体设计按 M0–M5 分期；本需求只交付 M0（可信运行时与可观测性）和 M1（实验层与基线），M2–M5 在 CP1 之后另立需求。范围见需求目录的 `proposal.md`。
- 关联需求或任务编号、需求目录：`.viberigor/changes/small-model-delegation-harness/`
- 任务等级（L0–L4）：L3（C3、R2），用户于 2026-12-10 确认。拆分前为 L4（C4、R3）
- 开始时间：2026-12-09
- 结束时间：未结束

### 步骤表

| 步骤 ID（`S<执行段>-<阶段号>`） | 阶段 | 动作与完成条件 | 所用 Skill | 状态 | 产物与验证证据 | 下一动作 |
|---|---|---|---|---|---|---|
| S2-1 | 需求与分级 | 范围与验收清楚，定级，生成 `proposal.md`；用户确认 | vr-spec-propose | 已完成 | `proposal.md` 已收窄到 M0 和 M1：7 个能力、19 条验收条件、定级 L3；用户 2026-12-10 确认 | — |
| S2-2 | 方案 | 生成 `design.md`；L4 写明迁移顺序、兼容窗口、停止条件、回退；用户确认 | vr-spec-propose | 待确认 | `design.md` 已按十二个子系统重写并经工程评审修订；开头新增“本需求的范围”，标明只实现 M0、M1；用户 2026-12-10 确认 | — |
| S2-3 | 规格与任务 | 规格变更（7 个能力）与 `tasks.md`，覆盖 M0 和 M1 | vr-spec-propose | 已完成 | 7 个规格共 37 条需求、69 个场景；`tasks.md` 10 组 33 个任务，门禁自查通过；用户 2026-12-10 确认 | — |
| S2-4 | 开发 | 按 `tasks.md` 执行；CP0 在第 7 组和任务 10.1 后 | vr-test-driven-development、vr-incremental-implementation | 进行中 | 进度见 `tasks.md` 与 `verification.md`；范围外问题 I-001 见 `.viberigor/issues.md` | — |
| S2-5 | 回归与审查 | 规格一致性、六类验证、审查、QA，`verification.md` 补齐 | vr-spec-verify、vr-code-review-and-quality、vr-receiving-code-review | 已完成（真实模型部分除外） | `verification.md` 的规格一致性、回归验证、审查、QA、验收条件、未覆盖的范围；全量 375 passed，ruff 1075、mypy 374，基线 147 个测试全部存在 | 等用户决定：真实模型（10.1、10.2）何时做；是否进入阶段 6 交付 |
| S2-6 | 交付 | 规格同步、变更说明、`verification.md` 的“交付”一节 | vr-spec-sync | 已完成（真实模型部分除外） | 正式规格 `.viberigor/specs/` 7 个能力 39 条需求；全量 377 passed，ruff 1077、mypy 374 | 等用户决定：任务 10.1、10.2 何时补做；何时归档 |
| S2-7 | 沉淀与归档 | `knowledge.md`、归档、测试基线更新 | vr-spec-archive | 已完成 | `.viberigor/changes/archive/2026-12-11-small-model-delegation-harness/`（含 `knowledge.md`）；`baseline.md` 和 `project.md` 的验证表更新为 377 passed、ruff 1077、mypy 374；归档时 33 个任务完成 31 个 | 执行段关闭 |

### 事件历史

- `2026-12-09` S2-1：需求来自会话中的口述讨论，没有需求文档。讨论中确认：偏研究、后续可产品化；采用强模型规划加小模型执行；子 Agent 从自由生成改为类型目录；模型可在后期做专门化。
- `2026-12-09` S2-1：实验确认工具循环只跑一轮（脚本化模型三轮工具调用只执行一轮），根因是 `_should_continue` 读对话历史末尾（`agent/base.py:1578`）。实验脚本在会话临时目录，未入库，M0 转为回归测试。
- `2026-12-09` S2-1、S2-2：应用户要求一次写出 `proposal.md` 与 `design.md`。流程规定提案确认后再写设计，这里两者同时待确认，属于对流程顺序的偏离。
- `2026-12-09` S2-2：外部证据来自网页搜索摘要，未读论文原文，已在 `design.md` 标注，并安排在 M0 阅读。
- `2026-12-09` S2-2：L4 要求的工程评审未做。
- `2026-12-09` S2-1、S2-2：用户多轮指出设计缺口（记忆、工具、权限、可观测性、兜底措施），并要求按子系统重写、以专门化闭环为核心亮点。`design.md` 重写为总体架构加十二个子系统；`proposal.md` 同步更新，能力从 9 个增至 16 个，验收条件从 10 条增至 20 条，M4 的破坏性变更从 2 处增至 5 处。新增配置键 `harness.protocol`（`legacy`／`v2`）让新旧路径并存。
- `2026-12-09` S2-2：本轮新增的代码现状结论（设计文档“代码现状”第 4 到 26 条）来自读代码和搜索调用方，没有运行验证。
- `2026-12-09` S2-2：用户提到最终效果要对标“dsh”，随后说明意思是“质量比较高”，不是指某个具体系统。`design.md` 中的对应待确认项已删除，不需要对标分析。
- `2026-12-09` S2-2：工程评审完成。交给全新上下文的子 agent，只给 `design.md`、`proposal.md` 和流程的六项清单，另要求抽查代码现状。结论：必须解决 10 项，建议解决 11 项，可以不管 4 项；抽查代码现状 20 条均属实，更正两处细节（重规划上限配置为 5、代码默认 3；权限管理器的新建位置）。
- `2026-12-09` S2-2：按评审修订 `design.md`。必须解决的 10 项全部修订：记忆晋升的编排移到 `agent` 层；补“新增组件的归属”表；实测统计从长期记忆移到独立的运行统计存储；专门模型的状态不写回 `configs/models.yaml`；有依赖关系的任务允许同路径并规定波次间先聚合；评测门改为在冻结的节点级留出样本上重放；协议键改为内容哈希；兼容窗口与四种配置组合写明；全局记忆迁移补映射表；不变量由 10 条改为 9 条并标注适用路径和生效里程碑。建议解决的 11 项中修订了 10 项，其中第 21 项只写了集成验收的归因规则，“失败归因到某条记忆”的判定办法还没写；第 19 项（验收条件覆盖不全）留到各里程碑写规格时补齐；拆分 `BaseAgent.run` 和接入 CI 移出本需求。
- `2026-12-09` S2-2：评审建议本需求只保留 M0 和 M1、M2 及以后另立需求。未采纳也未否决，等用户决定，已列入 `design.md` 的 Open Questions。
- `2026-12-10` S2-1、S2-2：用户决定拆分，本需求只做 M0 和 M1。`proposal.md` 重写：能力从 16 个减为 7 个（名称与总体设计一致，各自注明本需求覆盖的部分）；验收条件改为 19 条，补上评审指出的 M0 覆盖缺口（统一超时、空转检测、审计事件、内容存储与脱敏、配置快照、兜底事件、追踪写入失败）和 M1 的归因链与运行对比；定级由 L4 改为 L3（C3、R2），待用户确认。`design.md` 开头新增“本需求的范围”，写明不引入 `harness.protocol` 和 `governance.mode`、账本只计量、归档时把总体架构沉淀到项目架构目录，并记下留给后续需求的评审意见；检查点注明 CP0、CP1 属于本需求；Open Questions 删去拆分一项。未提交。
- `2026-12-10` S2-1、S2-2：用户确认收窄后的提案（含 L3 定级）和设计，进入阶段 3。提交阶段 1、2 的规划产物。
- `2026-12-10` S2-3：写出 7 个能力的规格变更和 `tasks.md`。写之前重读了循环、模型引擎、工具管理器、bash、并行执行、事件、调度器的代码，更正两处此前的判断：参数校验失败（pydantic 的 `ValidationError`）不会被 `ToolManager` 重新抛出，而是返回失败记录，模型收到的是字符串 "None"；工具执行异常同样不终止运行，只有不存在的工具名会抛出并终止。设计上的取舍：空转检测在 M0 只做"连续相同调用"，"没有新产物"随 M2 做（已写入 `design.md`）；调用错误不计入节点成败，工具自身的错误结果仍使节点失败（保持现有规则）；`tools.default_timeout`（30 秒）此前未被使用，统一超时接入后，`bash`、`llm_generate`、`tavily_search` 各自声明更长的超时以保持现有行为。追踪目录放在已被忽略的 `workspace/.monitor/` 下，提案中的相应说明已更新。
- `2026-12-10` S2-3：用户确认规格变更与 `tasks.md`，提交阶段 3 产物，进入阶段 4。
- `2026-12-10` S2-4：第 1 到 7 组完成（M0 自动化部分），全量 294 passed，ruff 1046、mypy 375 均低于基线，原有 147 个测试全部存在。论文差异对照写在 `research/papers-diff.md`。范围外问题 I-001（openai 3.x 下真实提供方无法构造）经用户同意修复（acae21f）。用户决定暂缓任务 10.1（尚无真实模型的 API Key），10.2 随之暂缓；CP0 中需要真实模型的部分待补，先继续第 8、9 组。未解决：`_stream_and_collect` 重试时不清空已收到的分块（已有问题，在本任务改动的函数里），待用户决定。
- `2026-12-10` S2-4：第 8、9 组完成（M1 中不需要真实模型的部分），全量 342 passed，原有 147 个测试全部存在，ruff 1058、mypy 374。实验层放在仓库根的 `experiments/`：任务集与验收条件、对照组（`groups.yaml`，strong、small 模型留空待定）、经 `Scheduler` 的批量运行器、指标汇总、`python -m experiments.baseline`；结果目录 `experiments/results/` 已忽略。基线任务集为草案（12 个任务，dev 8、holdout 4），每个任务都用参考产物验证过验收条件，数量与难度待用户确认。追踪新增 `node_finished` 事件，`trace_cli` 新增 `chain` 和 `diff`；该事件需在归档时补进 execution-trace 规格。剩余任务 10.1、10.2 需要真实模型。
- `2026-12-11` S2-4：用户确认基线任务集草案的数量与难度（12 个任务，dev 8、holdout 4），按此使用。
- `2026-12-11` S2-4：用户提出让 Claude Agent SDK、Codex、WorkBuddy 等外部 Agent 作为子 Agent，按任务性质选择。经逐项讨论（18 个决定，均采用推荐答案）确定方向：作为创建子 Agent 的另一种方式，用于补能力，只在 `v2` 路径由类型目录选择，默认关闭，M2 交付后单独立项。写入 `design.md` 新增章节"后续方向：外部 Agent 子节点"，附各 SDK 的官方文档查询事实与未核实项。另在开放问题中新增"M1 是否加一组外部 Agent 基线"，与任务 10.1 的模型和费用一并决定。不改变本需求的范围和任务。
- `2026-12-11` S2-4：用户决定在本任务内修复此前列为未解决的流式重试问题：`_stream_and_collect` 的分块列表建在重试循环外，重试时失败尝试已收到的分块会拼进结果（测试复现为 `Hello woHello world`）。改为每次尝试从空列表开始，新增 `test_llm_engine.py::TestStreamRetry`；全量 343 passed，ruff 1058、mypy 374。`on_token` 回调在失败的尝试中已经发出的分块无法撤回，界面上可能仍会看到重复的片段，这一点没有改。
- `2026-12-11` S2-5：对第 1–9 组（6265d0c 至 b5ee882）做只读审查，三个独立的子 agent 分别看 Agent 运行时、LLM 与工具层、追踪与实验层，每条意见都对照代码核实。必须修复 7 项，用户选择连同 6 项与实验有效性相关的可选项一起修复（4e1f5b1 至 8501c49），每项先写失败的测试，逐项记入 `verification.md` 的“审查”表。其中提供方流式重试重复文本是本变更之前就有的问题。基线任务集只加严了验收条件，任务文本未变。全量 371 passed，原有 147 个测试全部存在，ruff 1074、mypy 374。未修的可选项和三处早已存在的问题（工作流后段步骤的工具调用不执行、工作流步骤不发送工具定义、`read_events` 遇到坏行抛 KeyError）尚未记入问题清单。
- `2026-12-11` S2-5：规格一致性检查（不带上下文的子 agent，只读）：无 CRITICAL；1 条 WARNING（停止的节点结果缺 `termination_reason`）已修（02497c4）；6 条 SUGGESTION 未改，记入“未覆盖的范围”或范围外问题。QA 实际运行了 `experiments.baseline` 和 `trace_cli`，修了 3 处：未配置模型时整批记为失败并以 0 退出（25bd6fc）；文件缺失或对照组未定义时打印调用栈（25bd6fc）；价格未知时每次成功成本不带星号（387a006）。回归：375 passed，147 个基线测试全部存在，ruff 1075、mypy 374。阶段 5 只剩需要真实模型的验收（第 14 条，第 17 条的人工部分）。
- `2026-12-11` S2-5：实验运行的记忆隔离（985e6c7）：每次运行的全局记忆放进各自的临时目录，项目记忆、会话、日志、工作记忆关闭；`MemoryManager` 开始遵守 `global_memory_path`。全量 377 passed，ruff 1077、mypy 374。
- `2026-12-11` S2-6：仓库里没有 `.env`，环境里也没有提供方的密钥，真实模型的运行无法开始。用户决定任务 10.1、10.2 继续暂缓，先进入阶段 6；验收条件第 14 条未进行，第 17 条的人工部分未做。修复前的代码（6265d0c）已用 `git archive` 解到会话临时目录并确认命令行可用，临时目录不保证保留。规格同步：7 个能力此前都没有正式规格，规格变更全部是新增，合并后共 39 条需求；同步前把“节点结束事件”补进了 execution-trace 的规格变更（代码和测试在阶段 4 已有）。变更说明写在 `verification.md` 的“交付”一节。推送、PR 未做，待用户同意。
- `2026-12-11` S2-6：用户同意后把 `main` 直接推送到 `origin`（29630da..7384ac0，61 个提交），不走 PR。范围外问题 I-002 至 I-004 的去向还没有决定。
- `2026-12-11` S2-6：用户决定 I-002 至 I-004 暂缓提交，保持待提交。阶段 6 结束；最后两次记录提交（2cd6811 及本次）只在本地，未推送。
- `2026-12-11` S2-7：仍然没有 `.env` 和密钥，用户决定现在归档。归档时 `tasks.md` 31 个任务完成、2 个未完成（10.1、10.2），用户知情后选择继续；验收条件第 14 条未进行，第 17 条只有自动化部分通过。7 个能力的规格变更与正式规格逐一比对，已同步。写了 `knowledge.md`，需求目录移到 `.viberigor/changes/archive/2026-12-11-small-model-delegation-harness/`，此前记录里的 `.viberigor/changes/small-model-delegation-harness/` 路径均指这个归档目录。测试基线和项目规则的验证表更新为 377 passed、ruff 1077、mypy 374，覆盖缺口表没有重新统计。执行段 2 关闭。本地有未推送的提交。

## 执行段 3

- 类型（接入／升级／前置阶段／首版建设／任务）：任务
- 目标与范围：处理问题清单中暂缓的 I-002 至 I-004。I-002、I-004 修复；I-003 核实不成立，标为已放弃。
- 关联需求或任务编号、需求目录：I-002、I-003、I-004（`.viberigor/issues.md`）；L1 不建需求目录
- 任务等级（L0–L4）：L1（C1、R1）：两处局部修复，各带回归测试。用户于 2026-12-11 确认等级和范围，并同意放弃 I-003
- 开始时间：2026-12-11
- 结束时间：2026-12-11

### 阶段小结

- **改了什么**：`agent/base.py` 的 `_run_workflow` 在每步的 `chat` 和续接的 `continue_chat` 中传入工具定义（I-002）；`monitor/events.py` 的 `read_events` 遇到坏行只跳过这一行（I-004）。
- **验证**：先写的 3 个测试中 2 个在修复前失败、修复后通过，第 3 个（没有工具时传 None）修复前后都通过，用来保住现有行为。全量 `pytest tests/ -q` 380 passed；任务前的 147 个基线测试按节点标识比对全部存在；`ruff check .` 1077，`mypy src/fractalclaw` 374，均未增加。
- **对使用的影响**：随项目提供的 Agent 中只有 `agent_search_tool` 是带工具的工作流，它的 3 个工具从此会发给模型，输出可能因此变化。
- **未解决**：两处修复都只在脚本化模型上验证，没有用真实模型跑过。
- **范围外问题**：本任务没有新记的条目。

## 执行段 4

- 类型（接入／升级／前置阶段／首版建设／任务）：任务
- 目标与范围：补做归档需求 small-model-delegation-harness 的任务 10.1（真实模型端到端，CP0）和 10.2（三组基线，CP1），为 M2 立项提供数据。用户于 2026-12-11 决定先跑基线、再立项 M2。只改配置、跑实验、记结果，不改业务代码；跑的过程中发现的缺陷记入问题清单
- 关联需求或任务编号、需求目录：归档需求 `.viberigor/changes/archive/2026-12-11-small-model-delegation-harness/` 的 10.1、10.2；L1 不建需求目录
- 任务等级（L0–L4）：L1（C1、R1）：只改实验配置，花费有上限。用户于 2026-12-11 确认，并同意 10.1 只在当前提交上跑一次（修复前的提交 6265d0c 在 openai 3.65 下无法构造提供方，即 I-001，不再做对比运行）
- 开始时间：2026-12-11
- 结束时间：未结束

### 用户的决定（2026-12-11）

- 提供方 DeepSeek，Key 由用户写入 `.env`（已被 `.gitignore` 忽略）
- 强模型 `deepseek-v4-pro`，小模型 `deepseek-flash`：用 DeepSeek 的 `/models` 接口查得可用的只有这两个；`deepseek-chat` 已不在列表中，`.env` 的 `DEFAULT_MODEL` 改为 `deepseek-v4-pro`
- 价格：取官方定价页的高峰价（每百万 token）：v4-pro 输入 1.32、输出 3.96 美元；flash 输入 0.3、输出 1.2 美元。低峰价减半，按高峰价计让上限偏保守
- 费用总上限 3 美元，10.1 与 10.2 合计。基线命令没有跨运行的总上限，所以按 26 次运行（10.1 两次加 8 条开发集任务乘 3 组）折算为每次 `max_cost: 0.10`
- CP1 门槛：A 与 B 的成功率相差 10 个百分点以内，判定任务集太简单、要重选

### 步骤表

| 步骤 ID | 阶段 | 动作与完成条件 | 所用 Skill | 状态 | 产物与验证证据 | 下一动作 |
|---|---|---|---|---|---|---|
| S4-1 | 准备 | 配置模型、价格、上限 | — | 已完成 | `configs/models.yaml` 新增 `deepseek-v4-pro`、`deepseek-flash`；`experiments/groups.yaml` 填入模型和 `max_cost: 0.10`；全量 `pytest tests/ -q` 380 passed（测试里 `DEEPSEEK_API_KEY` 由 conftest 先设成假值，`load_dotenv` 不覆盖，不会调用真实接口） | — |
| S4-2 | 10.1 / CP0 | 当前提交上用真实模型跑一次端到端，记录追踪汇总、检查无密钥明文和配置快照 | vr-verification-before-completion | 已完成 | `fractal task` 在 Git Bash 下意图分析后崩溃（I-005，已调用一次模型，未进入执行），改用 `python -m experiments.baseline`，任务集只含 calc-package、只跑 A 组：成功，4 项检查全过；`trace_cli summary` 结束状态 completed，5 次调用，输入 11658、输出 1435 token，16.1 s，0.0211 美元；`config_snapshot.json` 存在；结果目录中搜索 Key 全文与后 8 位均为 0 个文件；思考模式下工具调用正常。结果 `experiments/results/10.1/20261211-205449.json`（目录被忽略，不入库） | — |
| S4-3 | 10.2 / CP1 | 跑三组基线，记录指标表，按门槛判定 CP1 | vr-verification-before-completion | 已跑完，CP1 待判定 | 开发集 8 条 × 3 组，结果 `experiments/results/20261211-205716.json`。A：7/8（87.5%），0.2856 美元，唯一失败 csv-report 是成本到达每次上限 0.10（budget_exceeded）；B：8/8（100%），0.0986 美元；L：6/8（75%），0.5300 美元，三次运行以 400 结束（I-006），其中 csv-report 的检查仍全过。执行段 4 合计花费约 0.94 美元（含 10.1 与 `fractal task` 的一次意图分析）。判断：小模型全部通过、A 的失败来自费用上限而不是能力，任务集区分不出强弱模型，属于“任务集太简单”；L 组受 I-006 影响偏低。CP1 不通过的判定待用户确认 | 等用户决定：先修 I-006、再重选任务集后重跑 |
| S4-4 | I-006 修复（L1） | 回归测试先失败后通过，全量通过 | vr-systematic-debugging、vr-test-driven-development | 已完成 | `agent/base.py` 的 `_execute_self` 每步开始前检查迭代次数；新测试修复前失败（第 3 次请求带着没有结果的工具调用）、修复后通过；全量 `pytest tests/ -q` 381 passed，`ruff check .` 1077、`mypy src/fractalclaw` 374，均未增加。用户于 2026-12-11 决定先修 I-006 | 重选任务集，三组重跑 |
| S4-5 | 任务集 v2 草案 | 更难的任务集，验收条件经参考实现和错误写法验证 | — | 已完成（用户 2026-12-11 确认） | `experiments/tasks/baseline_v2.yaml`：dev 8 条（expr-eval、ttl-lru-cache、free-slots、semver、ledger-fix、build-order、cjk-table、upgrade-impact），holdout 4 条（roman-strict、sales-report、path-normalize、queue-decision）。12 份参考实现全部通过；每条任务各造一种典型错误写法，12 条全部至少一项检查失败。参考实现和错误写法放在会话临时目录，未入库。用户于 2026-12-11 要求起草 | — |
| S4-6 | v2 基线 / CP1 | 三组在 v2 开发集上重跑，判定 CP1 | vr-verification-before-completion | 已跑完，CP1 待判定 | 费用上限：A、L 每次 0.30，B 每次 0.10，总上限 6 美元（用户 2026-12-11 确认，ff83859）。主结果 `experiments/results/v2/20261211-214817.json`。运行期间电脑于 2026-12-11 22:02 进入待机、次日 08:11 才唤醒（系统日志 Kernel-Power 506/507），A 组 semver、ledger-fix 两次运行因此超时作废；开启保持唤醒后单独重跑，结果 `experiments/results/v2-rerun/20261212-084205.json`。合并后：A 6/8（75%）：expr-eval 答错（-2 ** 2 得 4，且用完迭代次数），semver 检查全过但费用超过 0.30；B 8/8（100%）；L 4/8（50%）：3 次超过 0.30，semver 用完迭代次数只写了一半却记为完成（I-007）。v2 合计花费约 3.54 美元，执行段 4 累计约 4.48 美元。判断：v2 能区分对错（12 种错误写法都被抓到），但 deepseek-flash（V4.1）在这套任务上不弱于 deepseek-v4-pro，这一对模型撑不起“强模型对小模型”的对照；另外 `max_iterations` 默认 10 是 A、L 的主要瓶颈 | 用户于 2026-12-12 选择换更弱的小模型，见 S4-7 |
| S4-7 | CP1 换小模型 | 小模型换成本机 Ollama 的 qwen2.5-coder 3B，在 v2 开发集上重跑 B 组 | vr-verification-before-completion | 已跑完，CP1 待判定 | 用户于 2026-12-12 选定：本机装 Ollama 用 CPU 跑，模型 qwen2.5-coder:3b，只重跑 B 组，A、L 沿用 v2 结果。安装 Ollama 0.40.21（winget）并拉取模型；用 Modelfile 派生 `qwen2.5-coder-32k:3b`（num_ctx 32768）。配置：`configs/models.yaml` 新增条目（价格 0）；`experiments/groups.yaml` 小模型改为它，B 组写 `provider: ollama`（不写会按 DEFAULT_PROVIDER 发给 DeepSeek，试跑时因此被 DeepSeek 以 400 拒绝一次，未计费）；`.env` 设 `OLLAMA_BASE_URL=http://127.0.0.1:11434/v1`（默认地址缺 /v1，记 I-008；localhost 解析慢会超时）。结果 `experiments/results/v2-qwen3b/20261212-215124.json`：B 0/8（0%），费用 0，总耗时约 23 分钟，每次调用约 70 秒。8 次运行全部只调用 2 次模型：模型没有按原生格式调用工具，而是把 write 调用写成 ```json 文本，文件一个都没写出；随后自评“已写好”，运行记为 completed（与 I-007 同类的假成功）。判断：按 10 个百分点的门槛，A 75% 对 B 0%，差距足够；但 B 的失败全部来自不会调用工具，不反映代码能力，M2 若让这个模型执行，同样会卡在工具调用上 | 用户于 2026-12-12 选择换 7B，见 S4-8 |
| S4-8 | CP1 换 7B 小模型 | 小模型换成 qwen2.5 7B（通用指令版），在 v2 开发集上重跑 B 组 | vr-verification-before-completion | 完成：用户于 2026-12-14 确认 CP1 通过 | qwen2.5-coder 7B（用户 2026-12-12 选定）单条试跑与直接调 Ollama 接口都确认：最简单的写文件请求也只输出 JSON 文本，不产生原生工具调用，是该系列在 Ollama 上的问题，未跑全组。用户改选 qwen2.5:7b；官方模型库下载约 95 KB/s，用户于 2026-12-13 同意改从魔搭下载 Qwen 官方 GGUF（Qwen/Qwen2.5-7B-Instruct-GGUF，q4_k_m 两个分片共 4.7 GB，SHA256 与魔搭列出的一致），放在 `D:/models/qwen2.5-7b-instruct-gguf/`，用 Modelfile 导入为 `qwen2.5-32k:7b`（两个 FROM 分片、num_ctx 32768、Qwen2.5 instruct 的工具提示模板；自加的 stop 参数会让工具调用输出被吞掉，已去掉）。直接调接口确认返回原生 tool_calls。B 组时间上限改为每次 3600 秒（本机 CPU 每次调用一到两分钟，单条试跑在 1270 秒被 1200 秒上限截断）；A、L 不变。结果 `experiments/results/v2-qwen7b/20261213-211607.json`：B 0/8（0%），费用 0，总耗时约 3.6 小时。这次是真实的能力不足：6 条写出了文件，验收条件合计过了 5/28（多为文件存在、类名匹配，逻辑检查全部失败）；ledger-fix 超过 3600 秒；ttl-lru-cache 用完迭代次数仍记为 completed（I-007）；upgrade-impact 三轮重规划都没调用工具；build-order 执行失败没写出文件。判断：A 75% 对 B 0%，差距 75 个百分点，超过用户定的 10 个百分点门槛，CP1 通过；B 为 0 也意味着 M2 需要把任务拆得足够小，小模型才有机会做对 | 划定 M2 范围 |

### M2 范围（用户于 2026-12-14 划定）

依据：总体设计 `.viberigor/changes/archive/2026-12-11-small-model-delegation-harness/design.md` 中标为 M2 的部分，以及 CP1 数据（A 75%、B 0%、L 50%；B 组为本机 qwen2.5 7B）。

- **核心**：新增 `v2` 执行路径（配置键 `harness.protocol`，默认 `legacy`），强模型做根规划者，小模型做执行者，深度 1（按评审意见）。
  - 规划协议：计划、任务说明、节点报告三种结构，带协议版本号；规划者填写依赖、产物路径、验收方式，由代码校验（不变量 I1）。
  - 类型目录：代码编写、代码修改、检索调研三个类型，另加兜底的通用执行者；执行者不能派生子节点（I4）。
  - 确定性验收：产物存在、格式、在工作区运行命令看退出码，由框架执行，不由被验收的节点自己执行。
  - 修复流程做三级：同模型重试 → 升级到强模型 → 父节点用强模型接手。“父节点修改任务说明后重派”“只重规划失败的子树”“向上报告”推后。
  - 聚合：每个波次后只合并通过验收、且声明过的产物。
- **附加**：修 I-007（用完迭代次数不再报告成功；至少在 `v2` 路径上生效）；M2 验收时在 v2 开发集上小规模试跑 C 组，开跑前另请用户确认预算。
- **推后到 M3 以后**：类型目录其余三个类型（测试编写、结果摘要、验收判定）；权限授权与目录分区（I2、I3、I6）；会话记忆与知识来源接口；治理策略拆分、队列优先级；节点重放；完整状态机与全局调度；上下文预算与提交工具；模型档案与运行统计存储；轨迹采集与协议键。

## 执行段 5

- 需求：planner-executor-path（总体设计的 M2），目录 `.viberigor/changes/archive/2026-12-14-planner-executor-path/`
- 等级：L4（C4 新增系统级执行路径；R2 默认 `legacy`、不迁移数据；需写兼容窗口与回退路径）
- 范围依据：执行段 4 末尾的“M2 范围（用户于 2026-12-14 划定）”

### 步骤表

| 步骤 | 阶段 | 内容 | 状态 | 结果 |
|---|---|---|---|---|
| S5-1 | 1 需求与分级 | 写 `proposal.md` | 完成：用户于 2026-12-14 确认 | 新能力 4 个（planning-protocol、agent-type-catalog、task-verification、artifact-aggregation），修改 3 个（agent-loop、execution-trace、experiment-harness），验收条件 13 条（第 12 条为真实模型的 C 组试跑） |
| S5-2 | 2 方案 | 写 `design.md`，工程评审 | 完成：用户于 2026-12-14 确认 | 工程评审（全新上下文的子 agent）提出必须解决 2 条（提供方从哪来、执行者如何构造与运行）、建议解决 7 条、可以不管 2 条，另有 2 处事实错误；已全部核实并修订：新增提供方解析器、`create_executor` 与 `run_as_executor`、规划用单独引擎、执行者工作区复制整个根工作区、每个子任务至少一条非 exists 检查、llm_call 带档位以计算小模型 token 占比、包名改为 `orchestration`。提案第 11 条的指标名同步改为“小模型承担的 token 占比” |
| S5-3 | 3 规格与任务 | 写 7 份规格变更和 `tasks.md` | 完成：用户于 2026-12-14 确认 | 规格：新能力 4 份、已有能力 3 份（都以 ADDED 追加，不改现有需求）。任务 24 个，分 5 组，含检查点 CK1–CK4；门禁检查通过：每个任务都有 Files、Steps、Verify，依赖都在前面、无循环，`design.md` 的未决问题不改变实现内容 |
| S5-4 | 4 开发 | 按 `tasks.md` 执行，检查点 CK1–CK4 | vr-incremental-implementation、vr-test-driven-development | 已完成 | 起点提交 9d41a18；第 1 组：cfe2dae、77ba5b5、f5aa811、40b06be（CK1，用户已确认）；第 2 组：d557b2e（2.1）、436b39f（2.2）、d983871（2.3）、1e46033（2.4）、46889ea（CK2，用户已确认）；第 3 组：c0f2966、58ac5cb、40739dd、198b8b2、995997c、d7dbd4a、37afeda、2694e31（CK3，用户已确认）；第 4、5 组：475974c（4.1）、fed39ea（4.2）、6f98d08（5.1）、f259700（5.2） | 用户确认 C 组费用上限后做 5.4、5.5 |
| S5-5 | 5 回归与审查 | 规格一致性、六类验证、代码审查、QA | vr-spec-verify、vr-code-review-and-quality | 已完成 | 规格一致性：无 CRITICAL，5 条 WARNING 已处理；审查 12 条，important 5 条中 4 条已修（e7f0544），命令验收的环境变量与沙箱留给用户；全量 546 passed，ruff 1076、mypy 374；符号链接修复未实测（环境无权限）；5.5 真实试跑 4/8，低于 A 组 | 验收条件 12 的“省钱且不降成功率”未达成，由用户在阶段 7 判断 |
| S5-6 | 6 交付 | 规格同步、变更说明、提交、推送和 PR | vr-spec-sync | 已完成（推送和 PR 未做） | 7 个能力同步进正式规格（新建 4、追加 3），3f8fbdd；变更说明在 verification.md；用户决定先不推送 | 本地比 origin/main 多 37 个提交 |
| S5-7 | 7 沉淀与归档 | `knowledge.md`、规则更新、归档 | vr-spec-archive | 已完成 | 两条规则写进 `.viberigor/rules/scopes/agent.md`（05eb96b）；7 个能力已同步，归档到 `.viberigor/changes/archive/2026-12-14-planner-executor-path/`；任务 24/24 完成 | 执行段 5 关闭 |
- `2026-12-14` M2 之后（L1）：C 组分析后用户选择选项 1、2、3：新增 `retry_limit` 对照组字段、规划提示约束 matches 检查（不限定写法）、C2 组（执行者 deepseek-flash、不重试）；脚本化测试通过（562 passed，ruff 1076、mypy 374），C2 的真实运行待用户确认费用上限。全量跑中出现过一次失败，重跑通过，未复现，推测是机器负载下的时序测试。
- `2026-12-14` C2 真实试跑（用户同意每次 0.30、总共 3 美元）：`experiments/results/v2-c2/20261214-175104.json`（目录被忽略），8 个任务通过 5 个（62.5%），共 0.600 美元，1235 秒；小模型 token 占比 83.4%，升级率 12.5%，接手率 12.5%，计划失败 0，违规 0。对照：A 5/8（1.07 美元；重跑 ledger-fix 后 6/8），B（deepseek-flash 单跑）8/8（0.237 美元，620 秒），C（本机 7B）4/8（0.985 美元，22199 秒）。失败 3 个：semver 三次尝试（含强模型升级和接手）都因单次输出撞到 `max_tokens` 4096，写文件的调用被截断，文件始终没生成；build-order、ledger-fix 通过了规划者写的验收，但没通过任务自带的验收（规划者的检查比任务要求弱）。ttl-lru-cache 这次通过，没有再被正则误杀。
- `2026-12-14` 执行者输出上限修复后重跑 C2（`experiments/results/v2-c2-rerun/20261214-181618.json`，目录被忽略）：8 个任务通过 7 个（87.5%），0.736 美元，2044 秒；小模型 token 占比 84.7%，升级率 0、接手率 0，通用执行者使用率 12.5%，计划校验第一次失败 25%（重试后都通过，没有退回自己执行），违规 0。semver、build-order 这次通过；ledger-fix 仍失败：执行者把 `balances` 改成了 `_balances`，任务自带验收按 `l.balances` 访问，而任务文字只要求保留类名和方法名，是任务描述的歧义，不是 v2 的问题。累计试跑花费约 2.3 美元（5.4 约 0.13、C 0.985、C2 0.600、重跑 0.736），低于总上限 3 美元。执行者最小 `max_tokens` 16384（b6a2e4b）。
- `2026-12-14` M3 起步，用户设定 CP3 门槛：①成功率：C 组不低于 A 组减 10 个百分点；②成本：每次成功的费用不超过 A 组的 60%；③“小模型”以托管便宜模型（deepseek-flash）为准，B 组和 C 组执行者都用它，因此需要换一套更难的任务集，使 B 与 A 的差距拉开（沿用 CP1 规则：A 与 B 差距小于 10 个百分点就判任务集太简单）。按现有 8 个任务的数据，C2 达标（7/8 对 A 的 5/8 至 6/8；每次成功约 0.105 美元对 A 的约 0.18，约 58%）。CP2 的“通用执行者使用率上限、计划校验失败率上限”、CP3 评测门的容差与最小样本数尚未设定；任务集规模与重复次数待定。下一步：选新任务集。

## 执行段 6

- 需求：m4-secure-defaults（总体设计的 M4 第一轮，L4），目录 `.viberigor/changes/m4-secure-defaults/`。范围由用户于 2026-12-14 划定：子进程环境清除密钥、全局记忆迁到用户目录、`governance` 强制模式（只管 `v2`，命令执行按类型授权、默认关闭）；不含 `harness.protocol` 默认切 `v2`、`planning.max_depth` 默认值、沙箱。用户同时表示跳过 M3 的更大规模验证（我已说明当前证据不足以称“已证明”，C2 只是按门槛勉强达标）。

| 步骤 | 阶段 | 内容 | 状态 | 结果 |
|---|---|---|---|---|
| S6-1 | 1 需求与分级 | 写 `proposal.md` | 完成：用户于 2026-12-14 确认 | L4；新增能力 memory-storage，修改 access-control、agent-type-catalog；11 条验收条件。待定：用户目录下的具体路径（设计阶段定） |
| S6-2 | 2 方案 | 写 `design.md`，工程评审 | 完成，待用户确认 | 评审（全新上下文的子代理）7 条 must-fix（`check_path` 在没有审计回调时不会拦截、授权在子上下文和外部上下文里丢失、Windows 当前目录里的 `python.exe`、bash `cwd` 与 `env` 参数、迁移的遗留临时目录与并发与 Windows 改名、测试夹具覆盖不全）和 6 条 should-fix 都已写进方案；翻转顺序改为清除密钥、`governance`、记忆位置 |
| S6-3 | 3 规格与任务 | 3 份规格变更（修改 access-control，修改 agent-type-catalog，新增 memory-storage）、`tasks.md` | 完成，待用户确认 | 15 个任务分 5 组，检查点 CK1、CK2、CK3 和三次翻转默认值前的 CK4 |
| S6-4 | 4 实施 | 任务组 1–3 和 5.1 | 完成，停在 CK4a | 650 passed，ruff 1076，mypy 374；三项默认值仍是旧值；等用户确认后翻转 `scrub_subprocess_env`（任务 4.1） |
| S6-5 | 4 实施 | 任务 4.1 翻转清除密钥默认值 | 完成：用户于 2026-12-14 确认 | 下一步 5.2 真实试跑（需确认费用上限），之后 4.2、4.3 |
| S6-6 | 4 实施 | 任务 5.2 真实试跑 | 完成 | 4/4 通过，0.498 美元；路径拒绝 0 次，命令拒绝 1 次（`dir`，已自行改正）；下一步 4.2 翻转 `governance.mode`（需用户确认）、4.3 记忆位置（需用户确认） |
| S6-7 | 4 实施 | 任务 4.2 翻转 governance.mode | 完成：用户于 2026-12-14 确认 | 下一步 4.3 记忆默认位置（需用户确认），然后 5.3 总回归和变更说明 |
| S6-8 | 4–5 实施与验证 | 任务 4.3、5.3 | 完成：用户于 2026-12-14 确认 4.3 | 15 个任务全部完成；下一步阶段 5 审查（独立评审、规格核对）、阶段 6 沉淀与归档；提交均未推送 |
| S6-9 | 5 审查 | 独立评审与修复 | 完成 | 2 条 must-fix、3 条 should-fix 已修复并加测试；656 passed；下一步阶段 6：沉淀规则、同步规格、归档 |
| S6-10 | 6 沉淀与归档 | knowledge.md、规格同步、归档 | 完成 | 规格同步：access-control（新增 5、修改 3）、agent-type-catalog（新增 1）、memory-storage（新建）；归档到 `.viberigor/changes/archive/2026-12-14-m4-secure-defaults/`。两条建议规则（新建 `scopes/tools.md`；安全默认值翻转流程）等用户审核，尚未写入。提交均未推送 |
| S6-11 | 6 沉淀 | 写入两条规则 | 完成：用户于 2026-12-14 确认 | 新建 `scopes/tools.md` 与 `.claude/rules/tools.md`，目录索引加一行；`project.md` 安全与授权加一条默认值翻转流程 |
- `2026-12-14` 任务集 v2（dev 8）上的 B2 组（deepseek-flash 单跑，CP3 口径的小模型）：7/8 通过（87.5%），0.332 美元，每次成功约 0.047 美元。失败的 semver 是组的 token 预算 300000 被用完（317767），不是验收不过。结论：这个任务集上小模型与 A 组（5/8，重跑 6/8）没有可分辨的差距，甚至 B2 更高，按 CP1 判定任务集不能区分强弱，需要重选。A 组与 C2 组按用户决定暂不跑（省下的钱不能证明 v2 可行，因为小模型单独已经做得好）。累计真实运行花费约 3.1 美元；本轮批准的 2.5 美元上限剩余约 2.2 美元。
- 未决（需用户定）：CP2 的通用执行者使用率与计划失败率上限；CP3 评测门的容差与最小样本数；B 组 token 预算（300000）是否调高；holdout 是否要跑。
- `2026-12-14` 起草任务集 v3（草稿，`experiments/tasks/baseline_v3_draft.yaml`，未确认，未参与任何真实运行）：先写了 2 道更难的题（version-range：^ 与 ~ 的边界、补齐与数值比较；interval-merge：相邻区间要合并、非法区间抛错）。本地用参考实现通过 YAML 中的验收命令；每题各一种常见错误写法失败。草稿还不够：一个能区分强弱的任务集至少需要 8 道 dev 题，目前只有 2 道。
| S7-1 | 1 需求与分级 | 写 `proposal.md`（agent-lifecycle-staging） | 待用户确认 | 四项默认规则由用户于 2026-12-15 确认：转正 30 天 3 次人工标记；清理删配置留元数据；未指定默认 small+restricted；暂存 agent 命令按审核级别限制。新增能力 agent-staging，修改 agent-type-catalog、access-control。L3 |
| S7-2 | 2 方案 | 规格变更（三份：agent-staging 新建、agent-type-catalog 与 access-control 修改） | 完成，待确认 | 每项需求都有 WHEN/THEN 场景。access-control 的修改：legacy 上的非暂存节点仍只审计；暂存 agent 的 bash 受限 |
| S7-3 | 2 方案 | design.md、tasks.md（4 组 17 个任务，3 个检查点 + 开关 CK4） | 完成，待确认 | 开关 staging.enabled 默认 false，翻转前需确认；清理与审核均为显式命令，无常驻进程 |
| S7-4 | 2 实施 | agent-lifecycle-staging 1.1-4.2 全部完成（开关默认关闭） | 完成，待确认 CK4 | 全量 720 passed；ruff 1076、mypy 374 与基线一致；未做真实模型运行 |
| S7-5 | 2 CK4 | staging.enabled 默认值 | 用户决定保持关闭（未翻转） | 翻转为开启需另行确认；三次本地提交未推送 |
| S7-6 | 5 审查 | agent-lifecycle-staging 审查（56355eb..c9030bb）修复 A1、A2、A5、B1、B2、B3、B6 | 完成，待用户确认 | A3、A4 待定；B4 不适用；B5 已核对一致 |
| S7-7 | 6 规格同步 | 同步 agent-staging（新建）、agent-type-catalog、access-control 到主规格 | 完成，待用户确认 | A3 选 staged 行；A4 选保持关闭时原样；自检通过 |
| S7-8 | 7 归档 | 归档 agent-lifecycle-staging 到 changes/archive/2026-12-15-agent-lifecycle-staging，写 knowledge.md | 完成 | 13 个任务全部勾选；规格已同步（阶段 6）；全量测试见 verification.md |
| S7-9 | 7 归档后 | 更新测试基线 baseline.md（727 passed、ruff 1076、mypy 374） | 完成 | 与阶段 7 的基线更新要求一致 |
| S8-1 | CP2/CP3 阈值 | 确认 CP2、CP3 的阈值并记入执行记录 | 用户于 2026-12-15 确认 | 见下方“阈值记录”；成本门按“不超过 A 组每次成功费用的 60%”理解；尚未改代码，未做真实运行 |

阈值记录（2026-12-15，用户确认）：
- CP2 通用执行者使用率上限：run 级别的 `v2_generic_rate` ≤ 0.25。
- CP2 计划失败率上限：`v2_plan_failure_rate`（只看第一次尝试）≤ 0.25。
- CP3 成功率容差：C 组成功率不低于 A 组减 10 个百分点（保持用户原定的规则）。
- CP3 最小样本：每组 20 次运行（5 pp 每次）。
- CP3 成本门：每次成功费用 ≤ A 组的 60%。按“不超过 A 组”理解，不是“不超过 160%”。
- 每组成功数只有 5–10 次时，用中位数而不是平均数计算每次成功费用，避免离群值影响。
- 成功率容差失败只差一次运行（由噪声引起）时，标记为软门（flagged），不直接判不通过。
- 以上阈值尚未写进代码；`experiments/harness/metrics.py` 的汇总仍按平均数计算，待下一轮实施。
| S8-2 | v2 根上限 | 实现方案 B：harness.ceiling 静态默认值（restricted、白名单 python、路径为根工作区），v2 编排器把根授权作为 parent 传给 create_executor，I2 在真实上限上运行 | 完成，待用户确认 | 默认值与配置文件一致，新增类型不能放宽；全量测试见提交说明；未写正式提案与规格（属于小变更，待用户决定是否补写变更目录） |
| S8-3 | 指标与门槛 | metrics 增加每次成功成本的中位数；新增 experiments/harness/gates.py，实现 CP2、CP3 的 pass/fail/soft-flag/insufficient 判断 | 完成，待用户确认 | 成本门按 C2 中位成本 ≤ A 的 60%；CP2 也按 n≥20 判样本不足；成功率软门为差距超出 10 pp 且不超过 1/n；全量测试 761 passed、4 skipped；ruff 1076、mypy 374 与基线一致 |
| S8-4 | 门槛接入 baseline | experiments/baseline.py 把 CP2/CP3 判断写入结果 JSON 的 gates 字段并打印；只评估汇总中存在的组 | 完成 | 全量 762 passed、4 skipped；ruff 1076、mypy 374 与基线一致 |
| S8-5 | 规划验收命令语法校验 | 计划校验编译 `python -c` 的代码，语法错误退回规划者（I-009） | 完成 | 新增 5 个用例（修复前有 2 个失败）；全量 767 passed、4 skipped；ruff 1076、mypy 374 与基线一致；未用真实模型验证 |
| S8-6 | 环境错误隔离 | 0xC0000142 等 NTSTATUS 错误码识别为环境错误：不进入修复阶段，评测时作废，组不能用于门槛（I-010） | 完成 | 新增 16 个用例（验收、修复停止、评分、指标、门槛）；全量 787 passed、4 skipped；ruff 1076、mypy 374 与基线一致；0xC0000142 的触发原因未确定；C2 未重跑 |
| S8-7 | 重新评分工具 | experiments/harness/rescore.py：按修正后的任务集重新评分已保存的结果，重算指标与门槛，写新文件，原文件不改；环境错误计入作废 | 完成 | 复现了 20261215-124933 的重新评分（A 19/20，C2 16/20）；新增 7 个用例；全量见提交说明；C2 未重跑 |

