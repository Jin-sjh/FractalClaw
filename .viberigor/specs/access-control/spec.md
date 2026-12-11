# access-control Specification

## Purpose

判定工具访问的路径是否在节点的工作区之内，并以审计事件记录越界访问和子进程继承密钥的情况。本需求只记录、不拦截；授权对象、角色矩阵和强制模式留给后续需求。

## Requirements

### Requirement: 文件类工具的路径解析（补记现有行为）
文件类工具（`read`、`write`、`edit`、`write_chunked`、`search`、`find_files`）收到相对路径时 SHALL 以节点的工作区为基准解析，收到绝对路径时 SHALL 按原样使用。`list_directory` 收到相对路径时 SHALL 以进程的当前目录为基准解析（现有行为，本需求不改）。默认的权限配置下，工作区之外的路径 SHALL 照常允许访问。

#### Scenario: 相对路径
- **GIVEN** 节点工作区为 `W`
- **WHEN** 模型以 `a/b.txt` 调用 `write`
- **THEN** 文件写入 `W/a/b.txt`

#### Scenario: 工作区之外的绝对路径
- **GIVEN** 节点工作区为 `W`，默认权限配置
- **WHEN** 模型以 `W` 之外的绝对路径调用 `read`
- **THEN** 读取照常完成

### Requirement: 单一的路径判定
系统 SHALL 提供一个路径判定函数，给定路径和工作区，返回规范化后的绝对路径以及它是否在工作区之内。判定 SHALL 在解析 `..` 和符号链接之后进行；工作区自身算在工作区之内。所有文件类工具 SHALL 用它判定路径。

#### Scenario: 用 .. 跳出工作区
- **WHEN** 判定 `W` 下的 `sub/../../x.txt`
- **THEN** 结果为不在工作区之内

#### Scenario: 指向工作区之外的符号链接
- **GIVEN** `W/link` 是指向工作区之外目录的符号链接
- **WHEN** 判定 `W/link/x.txt`
- **THEN** 结果为不在工作区之内

#### Scenario: 名称前缀相同的兄弟目录
- **GIVEN** 工作区为 `/data/ws`
- **WHEN** 判定 `/data/ws2/x.txt`
- **THEN** 结果为不在工作区之内

### Requirement: 路径越界的审计事件
文件类工具（含 `list_directory`）实际访问的路径在工作区之外时，SHALL 产生一条审计事件，带工具名、访问类型（读或写）、原始路径、解析后的路径和所属节点；操作本身 SHALL 照常进行。节点没有工作区时不做判定、不产生事件。

#### Scenario: 写入工作区之外
- **GIVEN** 节点工作区为 `W`
- **WHEN** 模型以 `W/../outside.txt` 调用 `write`
- **THEN** 文件照常写入，并产生一条审计事件，访问类型为写，解析后的路径在 `W` 之外

#### Scenario: 工作区之内的访问
- **WHEN** 模型以 `notes.txt` 调用 `read`
- **THEN** 不产生审计事件

### Requirement: 子进程继承密钥的审计事件
`bash` 启动子进程时，若传给子进程的环境变量中有名称匹配密钥模式（名称中含 `KEY`、`TOKEN`、`SECRET`、`PASSWORD`，不区分大小写）的变量，SHALL 产生一条审计事件，列出这些变量的名称，不含它们的值。同一次运行中 SHALL 只产生一次。子进程的环境 SHALL 保持不变。

#### Scenario: 环境中有密钥
- **GIVEN** 环境变量中有 `OPENAI_API_KEY`
- **WHEN** 同一次运行中模型两次调用 `bash`
- **THEN** 只产生一条审计事件，其中列出 `OPENAI_API_KEY`，不含它的值；子进程仍能读到该变量

#### Scenario: 环境中没有密钥
- **GIVEN** 子进程的环境变量中没有名称匹配密钥模式的变量
- **WHEN** 模型调用 `bash`
- **THEN** 不产生审计事件
