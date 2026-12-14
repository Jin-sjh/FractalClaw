# memory-storage Specification

## Purpose

全局记忆在用户目录下有稳定的默认位置，从旧的包目录迁移时数据不丢失、失败可回退，并且配置的显式位置始终优先。记忆内容本身的结构不属于本能力。

## Requirements

### Requirement: 全局记忆的默认位置
没有配置 `global_memory_path` 时，全局记忆 SHALL 存放在用户目录下的 `memory` 子目录，位置取环境变量 `FRACTALCLAW_HOME`，未设置时为用户主目录下的 `.fractalclaw`。配置了 `global_memory_path` 时 SHALL 使用它，不做迁移。

#### Scenario: 默认位置
- **GIVEN** 没有配置 `global_memory_path`，`FRACTALCLAW_HOME` 为 `H`
- **WHEN** 初始化全局记忆
- **THEN** 使用 `H/memory`

#### Scenario: 显式位置优先
- **GIVEN** 配置了 `global_memory_path: P`
- **WHEN** 初始化全局记忆
- **THEN** 使用 `P/memory`，不读取也不改动旧位置和用户目录

### Requirement: 从旧位置迁移
没有配置 `global_memory_path`、用户目录下的 `memory` 里没有任何文件、旧位置（包目录）里有文件时，系统 SHALL 把旧位置的全部文件复制到新位置，不删除、不移动旧位置的内容。复制 SHALL 先写入临时目录，核对文件相对路径集合和每个文件的大小一致后才改名为 `memory`。

#### Scenario: 首次迁移
- **GIVEN** 旧位置有 20 个文件，新位置没有文件
- **WHEN** 初始化全局记忆
- **THEN** 新位置有同样的 20 个文件，旧位置原样保留

#### Scenario: 新位置已有数据
- **GIVEN** 新位置已经有文件
- **WHEN** 初始化全局记忆
- **THEN** 不迁移，不改动新位置

#### Scenario: 新位置是空目录
- **GIVEN** 新位置的 `memory` 目录存在但没有文件，旧位置有文件
- **WHEN** 初始化全局记忆
- **THEN** 照常迁移

### Requirement: 迁移失败时回到旧位置
复制后的核对不一致、复制或改名出错（包括 Windows 上的改名被锁定）时，系统 SHALL 删除本次创建的临时目录、继续使用旧位置、记录警告，下次启动再试；SHALL NOT 留下半成品作为新位置。上次被强制结束遗留的临时目录 SHALL 在下次迁移前清除。另一个进程已经完成迁移（改名时目标已存在）时 SHALL 视为成功并使用目标。

#### Scenario: 核对不一致
- **GIVEN** 复制后新位置少了一个文件
- **WHEN** 迁移核对
- **THEN** 临时目录被删除，继续使用旧位置，记录一条警告，`memory` 目录不存在

#### Scenario: 改名失败
- **GIVEN** 改名时抛出权限错误
- **WHEN** 迁移
- **THEN** 临时目录被清理，继续使用旧位置

#### Scenario: 遗留的临时目录
- **GIVEN** 上次迁移被强制结束，留下临时目录
- **WHEN** 再次迁移
- **THEN** 遗留的临时目录先被清除，迁移照常完成

#### Scenario: 并发启动
- **GIVEN** 两个进程同时迁移
- **WHEN** 后改名的进程发现 `memory` 已存在
- **THEN** 它删除自己的临时目录并使用已有的 `memory`，数据完整

### Requirement: 回退到旧位置
把 `global_memory_path` 指向旧位置的上一级目录 SHALL 恢复旧位置的使用；回退之后读不到迁移之后写入新位置的条目，新位置的数据保留不删。

#### Scenario: 回退
- **GIVEN** 迁移后又在新位置写入一条记忆，然后配置 `global_memory_path` 指向旧位置的上一级目录
- **WHEN** 初始化全局记忆
- **THEN** 使用旧位置，读不到新写入的那条，新位置的数据没有被删除
