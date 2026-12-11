# tool-contract Specification

## Purpose

工具执行的公共约定。本需求只覆盖统一超时，并补记工具管理器现有的执行行为；契约声明、分组和控制类工具留给后续需求。

## Requirements

### Requirement: 工具管理器的执行行为（补记现有行为）
`ToolManager.execute` SHALL 对未登记的工具名抛出 `ToolNotFoundError`；参数不符合工具的参数模式，或工具执行抛出异常时，SHALL 返回状态为失败、带错误信息的调用记录，不抛出。工具返回的结果超过输出长度上限时 SHALL 截断。

#### Scenario: 未登记的工具名
- **WHEN** 以未登记的工具名调用 `ToolManager.execute`
- **THEN** 抛出 `ToolNotFoundError`

#### Scenario: 工具执行抛出异常
- **GIVEN** 一个执行时抛出异常的假工具
- **WHEN** 通过 `ToolManager.execute` 调用它
- **THEN** 返回的调用记录状态为失败，错误信息为异常文本

### Requirement: 每次工具调用都有超时
每次工具调用 SHALL 受一个超时限制。超时值取工具自己声明的值；工具没有声明时取配置项 `tools.default_timeout`（默认 30 秒）。超时后 SHALL 中止该次执行，调用记录的状态为超时，模型收到说明超时及超时秒数的工具结果。

#### Scenario: 假工具超时
- **GIVEN** 一个声明超时为 0.2 秒、执行需要 1 秒的假工具
- **WHEN** 模型调用它
- **THEN** 调用在约 0.2 秒后结束，状态为超时，模型下一轮收到的结果说明超时

#### Scenario: 未声明超时的工具
- **GIVEN** 一个未声明超时的假工具，`tools.default_timeout` 设为 0.2 秒，执行需要 1 秒
- **WHEN** 调用它
- **THEN** 调用在约 0.2 秒后以超时结束

### Requirement: 内置工具的超时与现有行为一致
内置工具声明的超时 SHALL 不短于它们在修改前的实际可运行时长，使默认配置下不会有调用因统一超时而比以前提前结束。`bash` 的总超时 SHALL 不短于本次调用参数中的命令超时（默认 120 秒），命令超时的行为保持不变。

#### Scenario: bash 的命令超时不被提前截断
- **GIVEN** 模型以命令超时 150 秒调用 `bash`，命令运行 40 秒
- **WHEN** 调用执行
- **THEN** 命令正常完成，不因统一超时而中止

#### Scenario: 内置工具都有超时
- **WHEN** 列出所有内置工具的有效超时
- **THEN** 每个工具都有一个正数超时值，`llm_generate` 的超时不短于其模型调用的超时乘以重试次数
