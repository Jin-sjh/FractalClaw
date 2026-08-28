---
name: fractalclaw-architecture-doc-and-readme-mermaid
overview: 新增中英双语 docs/ARCHITECTURE.md（标准版，含 6 张 mermaid 图与各子系统协作/配置说明），并完全重写 README.md 的 Architecture 章节为 mermaid 多图版本。
todos:
  - id: verify-symbols
    content: 复核 agent/llm/memory/tools/scheduler/monitor/entry 的 __init__ 与关键类导出，敲定 ARCHITECTURE.md 的类名清单
    status: completed
  - id: draft-diagrams
    content: 设计并定稿 6 张 mermaid 图（分层架构、Agent 树、Plan-ReAct stateDiagram、委派 sequenceDiagram、波次并行、模块依赖），确保 GitHub 原生可渲染
    status: completed
    dependencies:
      - verify-symbols
  - id: write-architecture-md
    content: 新增 docs/ARCHITECTURE.md：中英双语标题 + 中文正文，写完 8 大章节并嵌入全部 6 张 mermaid 图，控制在 600-900 行
    status: completed
    dependencies:
      - draft-diagrams
  - id: rewrite-readme-architecture
    content: "重写 README.md 的 ## Architecture 章节为 mermaid 多图版本（4 张关键图）并添加 docs/ARCHITECTURE.md 入口链接，其余章节保持不变"
    status: completed
    dependencies:
      - draft-diagrams
  - id: self-review
    content: 通读两份文档，校验类名/路径与代码一致、mermaid 语法正确、双语标题规范、行数与图数符合约束
    status: completed
    dependencies:
      - write-architecture-md
      - rewrite-readme-architecture
---

## 用户需求

为 FractalClaw 项目沉淀一份高质量的架构文档，并对 README 的架构章节做可视化升级。具体两件事：

1. **新增** `docs/ARCHITECTURE.md`：中英双语标题 + 中文正文，标准版深度（600-900 行），覆盖 9 大子系统的关键类、协作时序、配置项与设计要点，包含全部 6 张 mermaid 图。
2. **重写** `README.md` 的 `## Architecture` 章节：完全用 mermaid 多图替换当前 ASCII 框图，并加入指向 `docs/ARCHITECTURE.md` 的入口链接；其余章节保持不变。

## 核心交付内容

- 分层架构图（flowchart）
- Agent 树递归示意（graph）
- Plan-ReAct 主循环（stateDiagram-v2）
- 委派一次任务的时序图（sequenceDiagram）
- 波次并行执行示意（flowchart 或 gantt）
- 模块依赖关系图（flowchart）
- 9 大子系统职责说明 + 关键类清单 + 关键配置项 + 设计要点
- 不修改任何源码与配置；纯文档产出

## 文档技术方案

### 写作策略

- **基于真实代码**：所有类名、文件路径、配置项均来自已确认的代码探索结果（见 relative_history），不编造。
- **双语标题 + 中文正文**：章节标题使用 `## 1. 整体架构 / Overall Architecture` 形式，正文中文，便于中英读者扫读。
- **mermaid GitHub 原生可渲染**：仅使用 `flowchart`、`graph`、`stateDiagram-v2`、`sequenceDiagram`、`gantt`，不使用 GitHub 不支持的语法。所有 mermaid 块必须使用 ` ```mermaid ` 显式标注语言。
- **章节深度控制在标准版**：每个子系统约 60-100 行，避免过度堆砌源码细节，保证 600-900 行总量。

### 内容组织

ARCHITECTURE.md 章节顺序：

1. 整体架构 / Overall Architecture（分层架构图）
2. 核心概念 / Core Concepts（Agent 树递归示意 + 角色矩阵）
3. 执行流程 / Execution Flow（Plan-ReAct 主循环 + 委派时序图 + 波次并行示意）
4. 子系统详解 / Subsystem Details（9 大子系统：Entry / Scheduler / Agent / Plan / Execution & Governance / LLM / Memory / Tools / Monitor，每节含关键类、文件路径、协作要点、关键配置项）
5. 模块依赖 / Module Dependencies（模块依赖关系图）
6. 配置体系 / Configuration（settings.yaml / models.yaml / basic_agents/ / agents/ 概览）
7. 设计要点与权衡 / Design Highlights（两阶段规划、深度衰减路由、写域冲突检测、工作区聚合等）
8. 扩展指引 / Extension Guide（如何新增工具/Skill、如何注册新模型、如何定义预设 Agent）

README 重写策略：

- 保留 `## Architecture` 标题位置，把整段 ASCII 替换为：一段简短引导文字 + 6 张 mermaid 图（可放 4 张关键图，引用其余至 ARCHITECTURE.md 避免 README 过长）+ 一句 `For deeper details, see docs/ARCHITECTURE.md`。
- 其余章节（What is / Key Highlights / Core Concepts / Quick Start / Project Structure / Configuration / Built-in Tools / Development）逐字保留。

### 关键图设计要点

- **分层架构图**：6 层（Entry → Scheduler → Agent Tree → Plan & Governance → 横向 LLM/Memory/Tools/Monitor → Configs），用 subgraph 分组。
- **Agent 树递归示意**：Root → Coordinator/Worker/Specialist → Sub-agents，体现"分形"自相似。
- **Plan-ReAct stateDiagram-v2**：Plan / Execute / Evaluate / Reflect / Replan 五状态 + Replan 回边，带 `max_replan_attempts` 守卫注释。
- **委派时序图**：参与者 = User → FractalClawApp → Scheduler → BaseAgent(Parent) → DelegationGovernance → AgentConfigGenerator → ConfigValidator → AgentFactory → BaseAgent(Child) → MemorySharing → 父级聚合。
- **波次并行执行**：用 flowchart 展示 Wave1/Wave2，按 `parallel_safe` + `write_scope` 标注并行/串行；附一段说明文字。
- **模块依赖图**：以 `BaseAgent` 为中心，向外辐射 LLM/Memory/Tools/Plan/Execution/Tree。

### 实施注意

- **零代码改动**：仅新增/修改 markdown 文件。
- **类名核对**：写作时再次 `read_file` 入口 `__init__.py` 和 `agent/base.py` 头部以最终确认导出符号；不再做大规模搜索。
- **README 修改最小化**：只动 `## Architecture` 这一段，前后行号不溢出至其他章节。
- **mermaid 语法兜底**：节点名含特殊字符时使用 `["..."]` 包裹；中文标签放引号内；箭头优先 `-->`。
- **行数控制**：单图节点不超过 25 个，避免 GitHub 渲染溢出。

## 目录结构

```
FractalClaw/
├── README.md            # [MODIFY] 仅重写 ## Architecture 章节为 mermaid 多图版本（4 张关键图 + 链接到 ARCHITECTURE.md），其余章节保持不变；末尾或开头追加一句引导链接
└── docs/
    └── ARCHITECTURE.md  # [NEW] 中英双语标题 + 中文正文，标准版 600-900 行；含 8 大章节与全部 6 张 mermaid 图；覆盖 Entry/Scheduler/Agent/Plan/Execution&Governance/LLM/Memory/Tools/Monitor 9 大子系统的关键类、文件路径、协作要点、关键配置项；末附设计要点与扩展指引
```