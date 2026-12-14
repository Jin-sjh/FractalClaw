# Design

## Context

总体设计（`.viberigor/changes/archive/2026-12-11-small-model-delegation-harness/design.md`，子系统 6、8 和 Compatibility）把 M4 的默认值变更排在最后。现状（已读代码核实）：

- 路径判定函数 `common/paths.py: judge_path` 和审计回调在 M0 交付：文件类工具经 `ToolContext.check_path` 只上报 `path_outside_workspace`，不拦截；`bash` 经 `_audit_secret_env` 只上报 `secret_env_inherited`，子进程环境是 `os.environ.copy()`，命令经 `create_subprocess_shell` 运行。
- 没有 `governance`、`security` 配置节，没有授权对象。M2（planner-executor-path）把权限授权与目录分区推后了，所以本需求要补一个最小实现。
- `ToolManager` 每个 Agent 一份，`_create_context` 为每次调用生成 `ToolContext`，带工作区和审计回调；`PermissionDeniedError` 抛出后，工具调用按失败返回，错误回灌给模型（M0）。
- `v2` 执行者由 `AgentFactory.create_executor` 构造，工具集来自类型目录；类型 `code_write`、`code_modify`、`generic` 带 `bash`，提示词要求执行者用 `bash` 运行 `python` 自查。
- 全局记忆默认位置是 `GlobalMemoryStore` 里写死的包目录 `src/fractalclaw/content/memory`（约 20 个文件）；`global_memory_path` 配置项指定其上一级目录。
- 归档经验：planner-executor-path 的 `knowledge.md` 指出，处理模型产物的代码要拒绝符号链接和工作区外路径，且异常要转成失败结果。本设计的拒绝路径沿用既有的工具错误回灌，拒绝不抛出到运行层；授权判定复用 `judge_path`（已解析符号链接）。

## Goals / Non-Goals

**Goals:**
- `v2` 执行者的文件类工具限定在自己的工作区，越界被拒绝并回灌给模型；`legacy` 不变。`bash` 不在此列：受限命令执行只限制程序、工作目录和环境，白名单内的解释器仍可访问任意路径。
- 命令执行按类型授权，受限执行不经 shell，工作目录固定，环境清除密钥，有超时。
- 子进程默认清除密钥（两条路径）。
- 全局记忆默认放在用户目录，迁移只复制、有校验、可中止、可回退。
- 每一项都有配置键，设回旧值恢复原行为；默认值最后翻转，每项经用户当次确认。

**Non-Goals:**
- 沙箱；`legacy` 路径的拦截；协调者、验收者角色；`harness.protocol` 默认值；`planning.max_depth`；记忆的会话、项目、长期分层；MCP。

## Impact Analysis

- **Direct changes**:
  - 新增 `src/fractalclaw/common/governance.py`（`GovernanceConfig`、`SecurityConfig`、`Authorization`、`AccessDenied` 判定）和 `common/commands.py`（命令拆分、可执行名；`orchestration/protocol.py` 改为从这里导入并保持原名可用）。
  - 编辑 `tools/context.py`（授权字段、`check_path` 拒绝、`create_child_context`、`ToolContextBuilder`）、`tools/manager.py`（持有授权，`_create_context` 和 `execute` 都传入）、`tools/builtin/bash.py`（清除密钥、受限执行、`cwd` 解析）、`tools/builtin/{read,write,search,write_chunked}.py`（确认都经过 `check_path`，必要时补测试）、`agent/loader.py`、`agent/factory.py`、`agent/base.py`（`AgentConfig` 新字段，改前读 `.viberigor/rules/scopes/agent.md`）。
  - 编辑 `orchestration/catalog.py` 与 `configs/agent_types/*.yaml`（命令授权声明，以及提示词里关于命令写法的说明）、`configs/settings.yaml`（两个新节）。
  - 新增 `memory/migration.py`，编辑 `memory/global_store.py`、`memory/manager.py`。
  - 测试：新增若干测试文件；`tests/conftest.py` 增加把 `FRACTALCLAW_HOME` 指到临时目录的自动夹具；`tests/test_access_audit.py` 中依赖“子进程继承全部环境”的用例显式关闭清除密钥。
- **Upstream / downstream and interfaces**:
  - 监控事件：`audit` 事件新增字段 `decision`（`allowed`/`denied`）和 `mode`；只增不改。
  - 配置：新增 `governance.mode`、`security.scrub_subprocess_env`；类型文件新增 `command_level`、`command_allowlist`。
  - 工具对外的参数和返回结构不变；被拒绝时返回错误结果。
- **Existing data and state**:
  - 全局记忆：新位置 `<用户主目录>/.fractalclaw/memory`（可由环境变量 `FRACTALCLAW_HOME` 改到 `<该目录>/memory`）；旧位置保留。
  - 不涉及数据库、生产数据或外部系统。

## Decisions

1. **配置与默认值的落地顺序：先加键、旧默认，最后翻转。** 键和逻辑先以旧默认值（`governance.mode: audit`、`scrub_subprocess_env: false`、记忆沿用旧位置）合入，所有新行为由测试显式打开验证；最后三个任务各自翻转一个默认值，每个任务前需要用户当次确认（CP4）。备选：直接以新默认值合入。不选的原因：三项都是破坏性变更，需要逐项确认和逐项回退。
2. **授权对象是不可变的数据类，由工厂在构造 `v2` 执行者时生成。** 字段：`mode`、`readable`、`writable`（都是工作区路径元组）、`command_level`（`closed`/`restricted`）、`command_allowlist`、`tools`。授权在 `set_workspace` 之后用解析过的工作区路径构造，挂在该执行者的 `ToolManager` 上；`ToolContext` 数据类、`ToolContextBuilder` 和 `create_child_context` 都带这个字段，`_create_context` 放进每次调用的上下文；`ToolManager.execute` 收到调用方自带的上下文时，在授权存在且 `mode` 为 `enforce` 的情况下把管理器的授权覆盖上去，调用方不能绕过。没有授权（根节点、`legacy` 节点）时一切照旧。备选：在 `PermissionManager` 上加黑白名单。不选的原因：它每个 Agent 一份、默认全放行，没有父子关系，也不能“只减不增”（总体设计子系统 8 已论证）。
3. **拒绝复用 `PermissionDeniedError`。** `enforce` 下 `check_path` 对越界路径先上报审计事件（`decision: denied`），再抛 `PermissionDeniedError`；现有的工具错误回灌把原因交给模型。`enforce` 的分支放在“没有审计回调就直接返回”之前：有授权时，工作区取自授权，没有审计回调也照样拒绝（失败时关闭，不放行）。`audit` 下行为与 M0 相同，事件带 `decision: allowed`。备选：新增异常类型。不选的原因：错误回灌链路已经认这个异常，不增加新分支。
4. **受限命令执行不经 shell。** 用 `shlex` 拆成参数列表，第一个参数取可执行名（不含路径分隔符、按基名匹配白名单、去掉 `.exe` 等后缀），用 `create_subprocess_exec` 启动。可执行文件的解析：`python`、`python3` 换成 `sys.executable`（Windows 会先在当前目录找裸的 `python`，工作区里放一个 `python.exe` 就会被执行，`verify.py` 已为此做过同样的替换）；其余白名单内的名字用 `shutil.which` 在不含工作区的 `PATH` 上解析；第一个参数含路径分隔符一律拒绝。工作目录固定为工作区，模型给的 `cwd` 参数在受限模式下被忽略。模型给的 `env` 参数在受限模式下被忽略（`PATH`、`PYTHONPATH`、`PYTHONSTARTUP`、`PYTHONHOME`、`LD_PRELOAD` 都能改变被执行的代码）。环境清除密钥，超时沿用现有逻辑。不经 shell 之后 `;`、`&&`、`|`、重定向和 `$VAR` 都不再被解释，这是有意的：白名单检查一个 shell 命令串没有意义（总体设计子系统 8）。代价：`cd x && python y.py`、管道不能用，执行者提示词要说明用相对路径、一次一条命令。**这不是沙箱**：`python -c` 仍能执行任意代码，也不限制网络；变更说明里写明。备选：对命令串做元字符黑名单。不选的原因：黑名单可被绕过，且比不经 shell 更复杂。
5. **类型目录声明命令授权。** 新增字段 `command_level`（`closed`/`restricted`，缺省 `closed`）和 `command_allowlist`（缺省 `[python]`，是执行者用的白名单，与验收命令用的 `harness.command_allowlist` 分开；`pytest` 会执行工作区里的 `conftest.py`，类型需要时自己加）。类型的工具集含 `bash` 但 `command_level` 是 `closed` 时，加载类型目录报错（声明自相矛盾）。`code_write`、`code_modify`、`generic` 设为 `restricted`；`research` 没有 `bash`，缺省 `closed`。
6. **清除密钥只作用于继承的环境。** `scrub_subprocess_env: true` 时，`bash` 从 `os.environ.copy()` 中去掉 `is_secret_name` 为真的变量；模型通过参数显式传入的 `env` 不动（那是模型自己给的值，不是继承的密钥）。`true` 时不再产生 `secret_env_inherited` 审计事件，改为在被清除时产生一次 `secret_env_scrubbed`（只列名称）。`v2` 的受限执行强制清除，不受开关影响；`secret_env_scrubbed` 事件经 `_emit_audit` 的 `once_key` 去重，同一次运行一次。验收命令（`orchestration/verify.py`）早已自己清除，不改。
7. **全局记忆迁移用“复制到临时目录、校验、原子改名”。** 触发条件：没有配置 `global_memory_path`、新位置的 `memory` 下没有任何文件（“不存在”或“存在但没有文件”都算空，因为 `MarkdownStore.initialize` 会先建空目录，所以迁移必须在 `initialize()` 之前判断）、旧位置有文件。步骤：先删除遗留的 `memory.migrating.*`（上次被强制结束留下的）；复制到 `memory.migrating.<进程号>`；对比相对路径集合与每个文件大小，不一致就删除这个临时目录（它是本次创建的）、继续使用旧位置、产生一条警告日志，下次启动再试；一致则改名为 `memory`。改名时目标已存在（另一个进程已完成迁移）视为成功：删除自己的临时目录，使用目标；Windows 上改名可能因杀毒或索引器锁定抛 `PermissionError`，捕获后清理临时目录、继续使用旧位置、下次再试。旧目录不动，至少保留一个版本。条目数校验：文件数、总字节数一致，是本需求的“条目数”口径（`MarkdownStore` 一个条目一个文件）。新位置之后写入的记忆在回退到旧位置后读不到。备选：移动旧目录。不选的原因：失败后无法恢复。
8. **用户目录由 `FRACTALCLAW_HOME` 决定，缺省 `~/.fractalclaw`。** `tests/conftest.py` 在导入之前、整个会话范围内把它指向临时目录（会拉起子进程的测试也能继承），并有一条守卫测试：套件运行期间默认的全局记忆存储解析到真实用户目录就失败。唯一的调用方是 `MemoryManager.initialize`。实验为每次运行指定的 `global_memory_path` 优先，不触发迁移。
9. **角色矩阵只实现执行者一行。** 根规划者没有文件类和命令类工具，不需要授权；协调者、验收者不属于 `v2`。

## Compatibility

- 兼容窗口：三个键按旧值合入后，用户升级不受影响；翻转默认值的那个版本起，旧行为需要显式设回旧值。`governance.mode` 在翻转前就可以设为 `enforce` 试用。
- `legacy` 路径：任何取值下只审计；只受 `scrub_subprocess_env` 影响。
- `access-control` 正式规格中三条现有需求在翻转后对 `v2` 不再成立，通过规格变更（MODIFIED）修改；`legacy` 的场景保留。
- `orchestration.protocol` 的 `split_command`、`executable_name` 保持可从原位置导入。
- 事件只新增字段。配置只新增键。

## Regression Scope

- 新增必测：符号链接和 Windows 连接点（junction）逃逸被拒；授权经 `create_child_context` 和外部传入的上下文都不丢；工作区里放 `python.exe` 或 `python.bat` 不会被执行；`enforce` 下没有审计回调也拒绝；受限模式下 `cwd`、`env` 参数被忽略；迁移的遗留临时目录、并发启动、复制不全、改名失败；守卫测试；`v2` 类型工具集里的每个工具都经过 `check_path`。
- 全量测试，重点：`tests/test_access_audit.py`、`tests/test_paths.py`、`tests/test_memory_characterization.py`、所有 `tests/test_orchestration_*.py`、`tests/test_loader.py`、`tests/test_factory.py`、`tests/test_experiments.py`。
- `v2` 在 `enforce` 下的脚本化端到端（C 组集成测试）要通过。
- 一次真实模型的 `v2` 运行（`enforce` 加清除密钥），确认执行者的自查命令仍能运行；用 C2 组配置的小规模试跑，费用上限开跑前由用户确认。
- 迁移在真实数据副本上演练一次。

## Rollback

- `governance.mode: audit`、`security.scrub_subprocess_env: false`、`global_memory_path: <包目录>/content` 分别恢复三项行为（`global_memory_path` 指向旧的上一级目录，因为存储会在其下追加 `memory`）。记忆的回退有时序要求：迁移发生后，旧位置不再更新；回退到旧位置会读不到迁移之后写入新位置的条目。
- 记忆迁移回退时，新位置的数据保留不删，旧位置从迁移那一刻起不再更新；用户如需合并，自行处理，变更说明写明。
- 代码回退：三个默认值翻转各是独立提交，可单独还原。
- 迁移的备份与验证：旧目录不改动本身就是备份；在副本上演练的结果记入 `verification.md`。

## Checkpoints

- **CK1（任务组 1 后）**：配置、授权对象、命令拆分抽出，全部以旧默认值合入，行为无变化；全量测试通过。
- **CK2（任务组 3 后）**：`v2` 在 `enforce`、受限命令执行、清除密钥下，脚本化测试全部通过，包括 C 组集成测试；记忆迁移单元测试通过。
- **CK3（真实运行前）**：确认真实 `v2` 试跑的费用上限。
- **CK4（每次翻转默认值前，共三次）**：就这一项向用户确认，记入执行记录，再翻转并提交。翻转顺序：先 `security.scrub_subprocess_env`（影响面最小，两个取值都已测过），再 `governance.mode`，最后记忆的默认位置，并且只在迁移已经在真实数据的副本上演练过之后。
- 每个检查点留下一个本地提交作为恢复点；这些点只恢复代码，不涉及外部状态。

**停止条件**：记忆迁移校验不一致时中止并保持旧位置（运行时即如此）；`v2` 在 `enforce` 下的脚本化测试出现合法访问被拒绝，先修判定，不翻转默认值；真实试跑中执行者因命令被拒绝而无法完成自查，先调整类型的白名单或提示词，不翻转 `governance.mode`。

## Risks / Trade-offs

- [`enforce` 拒绝执行者的合法访问（如绝对路径、工作区外的辅助文件）] → 执行者的输入都在工作区快照里；脚本化测试和一次真实运行覆盖；被拒绝时原因回灌，模型能改正。
- [不经 shell 后，执行者原来的命令写法失效（`cd`、`&&`、管道、重定向）] → 提示词改为一次一条命令、相对路径；`python -c` 仍可用；真实试跑检验。
- [清除密钥影响依赖环境变量密钥的命令] → 开关可关；`v2` 执行者本来不该用密钥；变更说明写明。
- [迁移到一半失败留下残余] → 先写临时目录，校验后才改名；失败时删除临时目录，不动旧位置。
- [测试或实验误写真实用户目录] → `FRACTALCLAW_HOME` 自动夹具；迁移代码在 `global_memory_path` 配置时不触发。
- [“受限执行”被误认为安全边界] → 设计、变更说明和类型文件注释都写“这不是沙箱”；目标和验收条件只说“文件类工具被限制”。
- [执行者提示词没说明命令写法的限制，模型写 `cd x && python y.py`] → 类型文件的提示词改为“一次一条命令、用相对路径、不用 shell 语法”，列入任务。

## Open Questions

- 新位置在 Windows 上用 `~/.fractalclaw`（`C:\Users\<用户>\.fractalclaw`）还是 `%APPDATA%` 下：本方案取前者；改位置只影响缺省值，不影响规格和任务。
- 是否在 `enforce` 下为 `list_directory` 也加路径限制：它不在 `v2` 类型的工具集里，本需求不处理。
