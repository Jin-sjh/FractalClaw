# agent-staging Specification

## Purpose
legacy 路径探索中按需生成的 agent 经暂存、人工标记和审核后才能转为可复用的类型；未被使用的暂存配置会被清理，元数据保留。生命周期只属于 legacy 路径，v2 的类型目录不受其影响。

## Requirements

### Requirement: 探索生成的 agent 进入暂存
legacy 路径在探索中生成子 agent 时，系统 SHALL 把该 agent 的配置写入暂存目录（每个 agent 一个 YAML 文件），并在同目录的元数据索引中登记名称、描述、创建时间、调用次数和最后调用时间。暂存目录 SHALL 被版本控制忽略。

#### Scenario: 生成后写入暂存
- **WHEN** legacy 路径委派生成一个子 agent
- **THEN** 暂存目录中出现该 agent 的 YAML 文件，且索引中有对应条目，调用次数为 0

### Requirement: 规划者的索引与按名称选择
规划者 SHALL 只看到索引：每项包含名称、一句话描述和来源（内置、已转正、暂存）。选中某项后系统 SHALL 才加载其完整提示词和工具。计划只能引用名称，名称不存在时计划校验失败，提示词 SHALL NOT 由模型内联。

#### Scenario: 选中暂存 agent 后才加载
- **GIVEN** 索引中有一个暂存 agent
- **WHEN** 规划者在计划中引用它的名称
- **THEN** 系统取出其存储的提示词和工具并运行该 agent

#### Scenario: 名称不存在
- **WHEN** 计划引用了索引中没有的名称
- **THEN** 计划校验失败，错误信息指出该名称

#### Scenario: 模型不能内联提示词
- **WHEN** 计划中的某项包含提示词字段
- **THEN** 该字段被忽略，提示词仍由系统按名称取得

### Requirement: 暂存 agent 的结果单独统计
暂存 agent 的每次运行结果 SHALL 与已转正 agent 分开记录和统计，统计中两类 SHALL NOT 合并。同一次运行里既有暂存 agent 又有已转正 agent 时，整次运行计入暂存行。

#### Scenario: 分开统计
- **GIVEN** 同一次实验中既有暂存 agent 也有已转正 agent 的运行
- **WHEN** 汇总指标
- **THEN** 两类分别给出成功数、总数和成本

### Requirement: 人工标记为准
人可以把暂存 agent 的一次运行标记为“可用”或“不可用”。模型自评 SHALL NOT 计入转正次数。

#### Scenario: 模型自评不计入
- **WHEN** 模型在运行结束时自评结果良好
- **THEN** 转正次数不增加

#### Scenario: 人工标记计入
- **WHEN** 人把一次运行标记为“可用”
- **THEN** 该 agent 的“可用”标记次数增加，并记录标记时间

### Requirement: 转正门槛
暂存 agent 在 30 天之内被人标记为“可用”至少 3 次，才可以提交转正审核。不足时 SHALL NOT 提交。

#### Scenario: 不足门槛
- **GIVEN** 30 天内有 2 次“可用”标记
- **WHEN** 提交转正审核
- **THEN** 提交被拒绝，说明还差几次

#### Scenario: 达到门槛
- **GIVEN** 30 天内有 3 次“可用”标记
- **WHEN** 提交转正审核
- **THEN** 该 agent 进入待审核列表

#### Scenario: 超出窗口的标记不计
- **GIVEN** 有 3 次“可用”标记，其中 1 次超过 30 天前
- **WHEN** 提交转正审核
- **THEN** 提交被拒绝

### Requirement: 超期清理
超过 30 天未被调用的暂存 agent，清理命令 SHALL 删除其配置文件，并保留元数据（名称、调用次数、最后调用时间、清除时间）。清理只在显式运行清理命令时进行，系统 SHALL NOT 启动常驻进程。

#### Scenario: 超期删除配置
- **GIVEN** 一个暂存 agent 最后调用时间在 31 天前
- **WHEN** 运行清理命令
- **THEN** 其配置文件被删除，索引中保留元数据并记录清除时间

#### Scenario: 未超期保留
- **GIVEN** 一个暂存 agent 最后调用时间在 29 天前
- **WHEN** 运行清理命令
- **THEN** 配置文件保留

### Requirement: 审核与转正
审核命令 SHALL 列出待审核项。审核人批准后，系统写入 v2 类型目录（`configs/agent_types/`）。审核人可以指定档位和命令级别；未指定时档位为 `small`，命令级别为 `restricted`，命令白名单为 `python`。未经批准 SHALL NOT 写入类型目录。

#### Scenario: 未指定时取默认值
- **WHEN** 审核人批准一个待审核项且未指定档位和命令级别
- **THEN** 写入的类型文件档位为 `small`，命令级别为 `restricted`，白名单为 `python`

#### Scenario: 未批准不写入
- **WHEN** 审核人只列出待审核项而未批准
- **THEN** 类型目录没有变化

### Requirement: 描述与复用
每个暂存 agent 和每个转正类型 SHALL 有一句话描述。生成新的探索 agent 之前，系统 SHALL 先在索引中查找描述相似的暂存或已转正 agent；找到时复用，不再生成。

#### Scenario: 相似则复用
- **GIVEN** 索引中有描述与新需求相似的暂存 agent
- **WHEN** 规划者需要生成类似的 agent
- **THEN** 复用该 agent，不新增暂存条目

#### Scenario: 不相似则生成
- **WHEN** 索引中没有相似描述
- **THEN** 生成新的 agent 并暂存

### Requirement: 探索生成的 agent 只能用内置工具
在开关 staging.enabled 开启时，探索模式生成的 agent 的工具 SHALL 全部为内置工具。配置引用非内置工具时，生成或转正 SHALL 被拒绝，并指出工具名。开关关闭时保持 legacy 原行为，不做此检查。

#### Scenario: 引用非内置工具
- **WHEN** 生成的配置包含一个非内置工具名
- **THEN** 生成被拒绝，错误信息包含该工具名

### Requirement: 版本与追溯
改进已转正的类型时直接覆盖其类型文件，历史由版本控制保存。每次运行 SHALL 记录所用类型文件的内容哈希。

#### Scenario: 运行记录哈希
- **WHEN** 一次运行使用某个转正类型
- **THEN** 运行的事件记录中有该类型文件的内容哈希
