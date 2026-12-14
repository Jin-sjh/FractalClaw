# Proposal

## Why

总体设计的 M4 要把三项安全与整洁方面的默认值改掉：子进程默认继承全部环境变量（含 API 密钥）、全局记忆放在包目录里、工作区之外的读写只记审计、不拦截。现在 `v2` 路径已经可用，执行者的权限边界也已经足够清楚（只在自己的工作区里读写、工具集由类型声明），可以先在它身上把拦截打开。用户于 2026-12-14 划定第一轮范围：子进程清除密钥、全局记忆迁到用户目录、`governance` 强制模式（只管 `v2`）；不含默认切到 `v2`、`planning.max_depth` 默认值和沙箱。

## Classification

- **Type**: feature（含配置默认值变更和数据迁移）
- **Level**: L4。复杂度 C3：涉及 `tools`、`common`、`agent`、`memory`、`orchestration`、`configs`，迁移要在真实数据的副本上演练；风险 R3：三项都是破坏性的默认值变更（每一项实施前要用户当次确认），其中一项移动用户数据，强制模式会拒绝以前被放行的访问。

## What Changes

总体设计见 `.viberigor/changes/archive/2026-12-11-small-model-delegation-harness/design.md`（子系统 6、8 和 Compatibility 一节中标为 M4 的部分）。

- **子进程环境清除密钥**：新增配置键 `security.scrub_subprocess_env`，默认 `true`。`bash` 启动子进程时去掉名称匹配密钥模式（含 `KEY`、`TOKEN`、`SECRET`、`PASSWORD`）的环境变量；两条路径都生效。设为 `false` 恢复现状（继承全部环境并产生一次审计事件）。**BREAKING**：依赖在命令里读取环境变量密钥的脚本会读不到。
- **`governance.mode`**：新增配置键，取值 `audit` 和 `enforce`，默认 `enforce`，只对 `v2` 路径生效；`legacy` 路径在任何取值下都保持现状（只审计）。**BREAKING**：`v2` 节点原来被放行的越界访问被拒绝。
  - 授权对象：`v2` 执行者创建时由代码生成一份，之后不可变：可读写目录（自己的工作区）、可用工具（类型声明）、命令执行级别（关闭或受限）。授权对象是本需求的最小实现，角色矩阵里的协调者、验收者角色不在本需求内。
  - `enforce` 下，文件类工具访问工作区之外的路径被拒绝，原因作为工具结果返回，模型可以改用授权内的方式；仍然产生审计事件。`audit` 下行为与 M0 相同。
  - 命令执行按类型授权，默认关闭：类型目录里声明该类型能否使用 `bash`，以及可执行程序白名单；受限执行时工作目录固定在工作区，有超时，环境已清除密钥。**这不是沙箱**：白名单内的程序（如 `python`）仍可执行任意代码，设计和变更说明里写明。
- **全局记忆迁到用户目录**：默认位置从包目录（`src/fractalclaw/content/memory`）改为用户目录（路径取值见 `design.md`）。首次启动时若新位置没有数据而旧位置有，复制（不删除、不移动）；复制后核对条目数，不一致就中止，继续使用旧位置并报告原因。旧目录保留至少一个版本。`global_memory_path` 配置项指定的位置优先于默认位置，实验为每次运行指定的独立目录不受影响。**BREAKING**：默认位置变化；迁移之后写入新位置的记忆，回退到旧位置后读不到。
- **回退**：每项对应一个配置键，设回旧值即恢复原行为：`security.scrub_subprocess_env: false`、`governance.mode: audit`、`global_memory_path` 指向旧目录。
- **不在本需求内**：`harness.protocol` 默认切到 `v2`；`planning.max_depth` 默认值；沙箱（容器或系统级隔离）；`legacy` 路径上的强制拦截；协调者、验收者的角色权限；会话记忆与知识来源接口；MCP 适配。

## Existing Behavior To Preserve

下列各项已对照 `.viberigor/specs/access-control/spec.md`、`src/fractalclaw/tools/`、`src/fractalclaw/memory/` 和 `src/fractalclaw/orchestration/` 核实。

- `legacy` 路径的行为不变：文件类工具对工作区之外的路径照常放行并产生审计事件；`bash` 不受授权约束。`legacy` 路径只受清除密钥这一项影响，设为 `false` 可恢复。
- M0 的审计事件格式不变（路径越界：工具名、访问类型、原始路径、解析后路径、所属节点；密钥继承：变量名，不含值）。
- 框架自己执行的验收命令（`orchestration/verify.py`）已经清除密钥，保持不变，不依赖本需求的开关。
- `global_memory_path` 的语义不变：配置了就用它，不迁移、不拷贝。
- 实验层（`experiments/`）的对照组 A、B、L、C、C2 的运行方式不变；`v2` 路径上的现有测试（编排、验收、聚合）在 `enforce` 下仍通过。
- 与现有正式规格的冲突：`access-control` 现有需求“工作区之外的路径照常允许”“本需求只记录、不拦截”“子进程环境保持不变”在 `v2` 的 `enforce` 和默认清除密钥下不再成立，在 Capabilities 里作为修改列出。

## Acceptance Criteria

1. 配置键 `governance.mode`（`audit` 或 `enforce`，默认 `enforce`）、`security.scrub_subprocess_env`（默认 `true`）可以加载；取值不合法时加载报错并指出键名。
2. `v2` 路径、`enforce` 下：执行者用 `write`、`edit`、`read` 访问工作区之外的路径，操作被拒绝，文件没有被创建或改动，拒绝原因作为工具结果返回，并产生一条审计事件；访问工作区之内的路径照常。（单元测试）
3. `v2` 路径、`audit` 下：同样的越界访问被放行并产生审计事件，与 M0 行为一致。（单元测试）
4. `legacy` 路径在 `enforce` 和 `audit` 两种取值下行为一致，都是放行加审计；原有的旧路径测试全部通过。
5. 类型目录可以声明命令执行授权；`research` 类型没有 `bash`，`enforce` 下声明为关闭的类型调用 `bash` 被拒绝；允许的类型里，白名单之外的程序被拒绝，工作目录是工作区，超时生效。（单元测试，含 Windows 路径形式）
6. `security.scrub_subprocess_env: true` 时，`bash` 的子进程读不到名称匹配密钥模式的环境变量（用子进程打印环境变量验证），父进程里的提供方仍能使用密钥；`false` 时子进程继承并产生一次审计事件，与 M0 一致。两条路径都成立。
7. 全局记忆：默认位置为用户目录；新位置为空、旧位置有数据时启动会复制全部条目，旧位置不被改动；条目数不一致时中止、继续使用旧位置并报告；配置了 `global_memory_path` 时不迁移。迁移在一份真实数据的副本上演练一次并把结果记入 `verification.md`。
8. 回退：把三个键分别设回旧值，对应行为恢复原样，各有测试覆盖。
9. 每一项破坏性默认值变更（`enforce` 默认、清除密钥默认、记忆默认位置）在实施前得到用户当次确认，确认记入执行记录。
10. 全量测试不低于当前基线（564 passed，2 skipped）；`ruff` 不高于 1076，`mypy src/fractalclaw` 不高于 374。
11. 变更说明写明三项默认值变化、回退方法，以及“命令执行不是沙箱”。

## Capabilities

### New Capabilities
- `memory-storage`: 全局记忆的默认位置、从包目录到用户目录的迁移步骤与中止条件、`global_memory_path` 的优先级。

### Modified Capabilities
- `access-control`: 文件类工具越界访问在 `v2` 的 `enforce` 下被拒绝（`legacy` 和 `audit` 不变）；新增 `governance.mode`、`v2` 执行者的授权对象、按类型的命令执行授权；子进程环境默认清除密钥，并新增对应的开关。
- `agent-type-catalog`: 类型定义新增命令执行授权的声明（能否使用 `bash`、可执行程序白名单）。

## Impact

- 代码：`src/fractalclaw/tools/`（上下文、`bash`、文件类工具）、`src/fractalclaw/common/`（路径判定、授权对象）、`src/fractalclaw/agent/`（配置加载、工厂构造执行者时生成授权，改前先读 `.viberigor/rules/scopes/agent.md`）、`src/fractalclaw/orchestration/catalog.py` 与 `configs/agent_types/`、`src/fractalclaw/memory/`（默认位置与迁移）、`configs/settings.yaml`。
- 配置：新增 `governance.mode`、`security.scrub_subprocess_env`；`global_memory_path` 的默认来源变化。
- 数据：用户目录下新增全局记忆目录；包目录里的旧数据保留。
- 文档：变更说明、`.env.example`（如涉及）、项目规则里与记忆位置有关的描述。
- 风险：强制模式可能拒绝 `v2` 执行者的合法访问（例如读取 Python 标准库路径的工具行为），需要用现有的 `v2` 测试和一次真实运行确认；清除密钥会影响依赖环境变量密钥的命令。
