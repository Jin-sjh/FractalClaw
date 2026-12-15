# Spec Delta

## ADDED Requirements

### Requirement: 类型的一句话描述
每个类型定义 SHALL 有一句话描述字段（`description`），用于规划者的索引。缺少描述时加载类型目录 SHALL 报配置错误并指出类型名。

#### Scenario: 缺少描述
- **GIVEN** 类型文件没有 `description`
- **WHEN** 加载类型目录
- **THEN** 报配置错误，信息包含类型名

### Requirement: 审核写入类型目录
转正审核批准后，系统 SHALL 把类型文件写入类型目录，写入的内容 SHALL 通过与内置类型相同的加载校验。写入失败 SHALL 不留下部分文件。

#### Scenario: 写入后可被加载
- **WHEN** 审核批准一个待审核项
- **THEN** 类型目录加载成功并包含该类型

#### Scenario: 写入校验失败不落盘
- **GIVEN** 待审核项引用了不存在的工具
- **WHEN** 审核批准
- **THEN** 写入被拒绝，类型目录没有新文件

## MODIFIED Requirements

### Requirement: 类型目录
系统 SHALL 从 `configs/agent_types/` 加载类型定义，每个文件一个类型，包含标识、版本、协议版本、一句话描述、提示词模板、工具名列表、模型档位（`small` 或 `strong`）和迭代上限。起步提供 `code_write`、`code_modify`、`research` 三个类型和通用执行者 `generic`。类型文件缺少必填字段、引用不存在的工具或档位不合法时 SHALL 报配置错误。

#### Scenario: 加载内置类型
- **WHEN** 加载类型目录
- **THEN** 得到 `code_write`、`code_modify`、`research`、`generic` 四个类型

#### Scenario: 类型引用未知工具
- **GIVEN** 一个类型文件的工具列表中有不存在的工具名
- **WHEN** 加载类型目录
- **THEN** 报配置错误，指出该类型和工具名
