# Spec Delta

## ADDED Requirements

### Requirement: 暂存 agent 的受限命令执行
legacy 路径上运行的暂存 agent 使用 `bash` 时，SHALL 按其审核级别受限执行，与 v2 执行者的受限执行一致：不经 shell、只允许白名单内的程序、工作目录固定为工作区、清除继承的密钥、有超时。`closed` 级别的暂存 agent 不能使用 `bash`。这不是沙箱。

#### Scenario: 白名单之外的程序被拒绝
- **GIVEN** 暂存 agent 的级别为 `restricted`，白名单为 `python`
- **WHEN** 它运行 `curl`
- **THEN** 命令被拒绝，并产生一条审计事件

#### Scenario: 非暂存节点不受影响
- **GIVEN** 根规划者或普通子节点（非暂存 agent）
- **WHEN** 它使用 `bash`
- **THEN** 行为与现状一致，不受本条约束

## MODIFIED Requirements

### Requirement: 路径越界的审计事件
文件类工具（含 `list_directory`）实际访问的路径在工作区之外时，SHALL 产生一条审计事件，带工具名、访问类型（读或写）、原始路径、解析后的路径、所属节点和决定（`allowed` 或 `denied`）；没有授权或模式为 `audit` 时操作照常进行。节点没有工作区时不做判定、不产生事件。legacy 路径的非暂存节点只产生审计事件，不拦截。

#### Scenario: 写入工作区之外
- **GIVEN** 节点工作区为 `W`，没有授权
- **WHEN** 模型以 `W/../outside.txt` 调用 `write`
- **THEN** 文件照常写入，并产生一条审计事件，访问类型为写，解析后的路径在 `W` 之外，决定为 `allowed`

#### Scenario: 工作区之内的访问
- **WHEN** 模型以 `notes.txt` 调用 `read`
- **THEN** 不产生审计事件
