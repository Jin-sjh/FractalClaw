# agent-type-catalog Specification

## Purpose

`v2` 路径下执行者从类型目录中选择类型生成，而不是由模型自由生成配置。类型决定提示词模板、工具集、模型档位和迭代上限，使每种类型的结果可统计、可复现。

## Requirements

### Requirement: 类型目录
系统 SHALL 从 `configs/agent_types/` 加载类型定义，每个文件一个类型，包含标识、版本、协议版本、一句话描述、提示词模板、工具名列表、模型档位（`small` 或 `strong`）和迭代上限。起步提供 `code_write`、`code_modify`、`research` 三个类型和通用执行者 `generic`。类型文件缺少必填字段、引用不存在的工具或档位不合法时 SHALL 报配置错误。

#### Scenario: 加载内置类型
- **WHEN** 加载类型目录
- **THEN** 得到 `code_write`、`code_modify`、`research`、`generic` 四个类型

#### Scenario: 类型引用未知工具
- **GIVEN** 一个类型文件的工具列表中有不存在的工具名
- **WHEN** 加载类型目录
- **THEN** 报配置错误，指出该类型和工具名

### Requirement: 按类型生成执行者
系统 SHALL 按子任务的类型生成执行者：系统提示为该类型的模板，只注册该类型声明的工具，迭代上限取该类型的值。生成执行者 SHALL NOT 调用配置生成或模型选择。

#### Scenario: 执行者只有类型声明的工具
- **GIVEN** 类型 `research` 声明工具 `read`、`write`、`search`、`find_files`
- **WHEN** 生成该类型的执行者并让它调用模型
- **THEN** 发给模型的工具定义恰好是这四个工具

#### Scenario: 不调用配置生成
- **WHEN** 生成一个执行者
- **THEN** 没有发生配置生成的模型调用

### Requirement: 模型档位与提供方
执行者的模型 SHALL 由类型档位决定：`harness.models.strong` 和 `harness.models.small` 指定各档位的模型标识；未设置时 `strong` 取根节点的模型，`small` 取 `strong` 的值，并在运行开始时发出一条说明事件。每个模型的提供方 SHALL 按模型登记表中该模型的提供方确定，同一次运行中不同节点可以使用不同提供方。模型未登记或提供方不可用时，运行 SHALL 以失败结束并说明原因，不退回默认提供方。

#### Scenario: 两个提供方混用
- **GIVEN** 强模型和小模型登记在两个不同的提供方下
- **WHEN** 运行一个计划中含 `small` 档位子任务的 `v2` 任务
- **THEN** 规划请求发往强模型的提供方，执行者的请求发往小模型的提供方，追踪中每次模型调用的模型标识与节点档位一致

#### Scenario: 模型未登记
- **GIVEN** `harness.models.small` 指向一个不在模型登记表中的标识
- **WHEN** 派发 `small` 档位的执行者
- **THEN** 运行以失败结束，错误说明该模型未登记

### Requirement: 通用执行者
计划为子任务指定 `generic` 类型时，系统 SHALL 使用通用模板和强模型档位生成执行者，并为每次使用发出一条通用执行者使用事件。

#### Scenario: 记录通用执行者的使用
- **GIVEN** 计划中一个子任务的类型为 `generic`
- **WHEN** 派发该子任务
- **THEN** 追踪中有一条通用执行者使用事件，执行者使用强模型

### Requirement: 执行者不能派生子节点
执行者 SHALL NOT 派生子节点。执行者的派生请求 SHALL 被拒绝，并发出违规事件。

#### Scenario: 执行者请求派生被拒绝
- **GIVEN** 一个执行者
- **WHEN** 它请求派生子节点
- **THEN** 不产生子节点，返回错误，追踪中有一条违规事件

#### Scenario: 执行者运行后没有子节点
- **WHEN** 一个执行者完成运行
- **THEN** 它没有子节点，运行中没有规划请求

### Requirement: 执行者的输出上限
执行者的模型调用 SHALL 使用不小于 16384 的输出 token 上限；根节点配置的上限更大时沿用根节点的。

#### Scenario: 根节点上限较小
- **GIVEN** 根节点的输出上限为 4096
- **WHEN** 框架构造执行者
- **THEN** 执行者的上限为 16384，根节点的上限不变

#### Scenario: 根节点上限较大
- **GIVEN** 根节点的输出上限为 32768
- **WHEN** 框架构造执行者
- **THEN** 执行者的上限为 32768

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
