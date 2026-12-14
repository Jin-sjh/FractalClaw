# Spec Delta

## ADDED Requirements

### Requirement: 类型的命令执行授权
类型定义 SHALL 可以声明命令执行级别 `command_level`（`closed` 或 `restricted`，缺省 `closed`）和可执行程序白名单 `command_allowlist`（缺省 `python`）。类型的工具列表含 `bash` 而级别为 `closed` 时，加载类型目录 SHALL 报配置错误并指出类型名。内置类型 `code_write`、`code_modify`、`generic` 为 `restricted`；`research` 没有 `bash`，为 `closed`。执行者的授权 SHALL 取自它的类型。

#### Scenario: 内置类型的级别
- **WHEN** 加载类型目录
- **THEN** `code_write`、`code_modify`、`generic` 的级别为 `restricted`，白名单为 `python`；`research` 为 `closed`

#### Scenario: 声明自相矛盾
- **GIVEN** 一个类型的工具列表含 `bash`，没有声明 `command_level`
- **WHEN** 加载类型目录
- **THEN** 报配置错误，信息包含类型名

#### Scenario: 级别不合法
- **GIVEN** 类型声明 `command_level: open`
- **WHEN** 加载类型目录
- **THEN** 报配置错误

#### Scenario: 执行者取类型的授权
- **GIVEN** 类型声明白名单 `python`、`pytest`
- **WHEN** 框架构造该类型的执行者
- **THEN** 执行者的授权白名单为 `python`、`pytest`
