# VibeRigor 工程体系索引

本目录是 FractalClaw 的工程体系（由 `vr-onboard` 接入）。开始工作前按下面的顺序读取。

## 读取顺序

1. [执行记录](state/workflow-state.md)：中断后恢复的唯一依据。先读，核对未完成步骤的实际状态再继续。
2. [工程流程](workflow/engineering.md)：项目命令与文档位置、前置阶段、任务流程。
3. [项目版 Engine](workflow/engine.md)：每项能力对应哪个 Skill，以及阶段推进与确认规则。
4. [项目规则](rules/project.md)：编码准则、全局约束、目录索引、专题索引、验证矩阵。按其中的目录索引补读命中的目录规则。
5. [模板](workflow/templates/)：验证记录、经验记录、架构、测试基线、项目概况、PR 描述。

## 目录规则（L2）

- [agent](rules/scopes/agent.md)：`src/fractalclaw/agent/`
- [llm](rules/scopes/llm.md)：`src/fractalclaw/llm/`
- [cyberpunk-portfolio](rules/scopes/cyberpunk-portfolio.md)：`cyberpunk-portfolio/`

## 专题（L3）

- [Git 工作流](rules/topics/git.md)

## 其他产物

- `manifest.json`：接入清单，记录受管文件的哈希与版本。由 `vr-onboard` 维护，不手工改。
- `artifacts/project/context/overview.md`：项目概况（代码地图、运行与测试命令、核心链路、未验证事项）。
- `artifacts/project/context/baseline.md`：测试基线（检查结果、已知失败、覆盖缺口）。
- `artifacts/project/architecture/architecture.md`：架构（模块、依赖方向、数据流、接口契约、兼容约束）。
- `artifacts/project/architecture/domain-model.md`：术语表。
- `artifacts/project/architecture/decisions/`：ADR，尚无可确认的历史决策，尚未生成。
- `changes/<需求名>/`：单个需求的文档，第一个需求建立时生成。尚未生成。
- `specs/<能力>/spec.md`：正式规格，第一个需求同步时生成。尚未生成。
- `issues.md`：范围外问题清单，第一次记录时生成。尚未生成。
