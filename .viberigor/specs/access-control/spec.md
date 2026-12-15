# access-control Specification

## Purpose

判定工具访问的路径是否在节点的工作区之内，并以审计事件记录越界访问和子进程继承密钥的情况。本需求只记录、不拦截；授权对象、角色矩阵和强制模式留给后续需求。

## Requirements

### Requirement: 文件类工具的路径解析（补记现有行为）
文件类工具（`read`、`write`、`edit`、`write_chunked`、`search`、`find_files`）收到相对路径时 SHALL 以节点的工作区为基准解析，收到绝对路径时 SHALL 按原样使用。`list_directory` 收到相对路径时 SHALL 以进程的当前目录为基准解析（现有行为，本需求不改）。没有授权的节点（`legacy` 路径的节点、`v2` 的根规划者）和 `governance.mode` 为 `audit` 时，工作区之外的路径 SHALL 照常允许访问。

#### Scenario: 相对路径
- **GIVEN** 节点工作区为 `W`
- **WHEN** 模型以 `a/b.txt` 调用 `write`
- **THEN** 文件写入 `W/a/b.txt`

#### Scenario: 工作区之外的绝对路径
- **GIVEN** 节点工作区为 `W`，没有授权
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
文件类工具（含 `list_directory`）实际访问的路径在工作区之外时，SHALL 产生一条审计事件，带工具名、访问类型（读或写）、原始路径、解析后的路径、所属节点和决定（`allowed` 或 `denied`）；没有授权或模式为 `audit` 时操作照常进行。节点没有工作区时不做判定、不产生事件。legacy 路径的非暂存节点只产生审计事件，不拦截。

#### Scenario: 写入工作区之外
- **GIVEN** 节点工作区为 `W`，没有授权
- **WHEN** 模型以 `W/../outside.txt` 调用 `write`
- **THEN** 文件照常写入，并产生一条审计事件，访问类型为写，解析后的路径在 `W` 之外，决定为 `allowed`

#### Scenario: 工作区之内的访问
- **WHEN** 模型以 `notes.txt` 调用 `read`
- **THEN** 不产生审计事件

### Requirement: 子进程继承密钥的审计事件
`security.scrub_subprocess_env` 为 `false` 时，`bash` 启动子进程时，若传给子进程的环境变量中有名称匹配密钥模式（名称中含 `KEY`、`TOKEN`、`SECRET`、`PASSWORD`，不区分大小写）的变量，SHALL 产生一条审计事件，列出这些变量的名称，不含它们的值。同一次运行中 SHALL 只产生一次。子进程的环境 SHALL 保持不变。

#### Scenario: 环境中有密钥
- **GIVEN** 环境变量中有 `OPENAI_API_KEY`，`scrub_subprocess_env: false`
- **WHEN** 同一次运行中模型两次调用 `bash`
- **THEN** 只产生一条审计事件，其中列出 `OPENAI_API_KEY`，不含它的值；子进程仍能读到该变量

#### Scenario: 环境中没有密钥
- **GIVEN** 子进程的环境变量中没有名称匹配密钥模式的变量
- **WHEN** 模型调用 `bash`
- **THEN** 不产生审计事件

### Requirement: 治理与清除密钥的配置
系统 SHALL 提供配置键 `governance.mode`（取值 `audit` 或 `enforce`）和 `security.scrub_subprocess_env`（布尔值）。取值不合法时加载配置 SHALL 报错并指出键名。`governance.mode` 只对 `v2` 路径的执行者生效；`legacy` 路径的节点在任何取值下都只做审计。

#### Scenario: 合法取值
- **WHEN** 配置 `governance.mode: enforce` 和 `security.scrub_subprocess_env: true`
- **THEN** 配置加载成功

#### Scenario: 不合法的模式
- **WHEN** 配置 `governance.mode: strict`
- **THEN** 加载报错，信息包含 `governance.mode`

#### Scenario: legacy 路径不受模式影响
- **GIVEN** `governance.mode: enforce`，节点走 `legacy` 路径
- **WHEN** 节点用 `write` 写工作区之外的路径
- **THEN** 写入照常完成并产生审计事件

### Requirement: 执行者的授权对象
系统 SHALL 在构造 `v2` 执行者时按该执行者的工作区和类型生成一份授权，之后不可变：可读写的目录（执行者自己的工作区）、命令执行级别（`closed` 或 `restricted`）和可执行程序白名单。工具调用 SHALL 带着这份授权；调用方自带的上下文不能绕过它。

#### Scenario: 授权不可变
- **GIVEN** 一个 `v2` 执行者的授权
- **WHEN** 有代码尝试修改它的字段
- **THEN** 修改被拒绝

#### Scenario: 外部传入的上下文
- **GIVEN** `enforce` 模式下的执行者，调用方传入自己构造的工具上下文
- **WHEN** 通过该上下文调用 `write` 写工作区之外的路径
- **THEN** 写入被拒绝

#### Scenario: 嵌套调用
- **GIVEN** 带授权的工具上下文
- **WHEN** 由它创建子上下文
- **THEN** 子上下文带同一份授权

### Requirement: 强制模式下越界访问被拒绝
`governance.mode` 为 `enforce` 时，带授权的执行者用文件类工具访问授权目录之外的路径 SHALL 被拒绝：操作不执行，拒绝原因作为工具结果返回给模型，并产生一条审计事件（决定为 `denied`）。判定 SHALL 在解析 `..`、符号链接和 Windows 连接点之后进行。没有审计回调时 SHALL 同样拒绝。

#### Scenario: 写工作区之外
- **GIVEN** `enforce`，执行者工作区为 `W`
- **WHEN** 模型以 `W/../outside.txt` 调用 `write`
- **THEN** 文件没有被创建，工具结果说明被拒绝，并产生一条决定为 `denied` 的审计事件

#### Scenario: 读工作区之外
- **WHEN** 模型以 `W` 之外的绝对路径调用 `read`
- **THEN** 读取被拒绝，工具结果说明原因

#### Scenario: 工作区内的符号链接指向外面
- **GIVEN** `W/link` 是指向工作区之外的符号链接
- **WHEN** 模型读 `W/link/x.txt`
- **THEN** 被拒绝

#### Scenario: 工作区之内
- **WHEN** 模型以 `notes.txt` 调用 `read`
- **THEN** 照常完成，不产生审计事件

#### Scenario: 审计模式只记录
- **GIVEN** `governance.mode: audit`
- **WHEN** 模型写工作区之外的路径
- **THEN** 写入照常完成，审计事件的决定为 `allowed`

### Requirement: 受限的命令执行
带授权的执行者使用 `bash` 时，`enforce` 下 SHALL 按授权的命令执行级别处理：`closed` 时拒绝；`restricted` 时命令 SHALL 拆成参数列表、不经 shell 运行，第一个参数不含路径分隔符且其名字在白名单内，`python` 和 `python3` 换成当前解释器，其余名字在不含工作区的 `PATH` 上解析；工作目录 SHALL 固定为工作区，模型给的 `cwd` 和 `env` 参数被忽略；子进程环境 SHALL 清除名称匹配密钥模式的变量；超时照常生效。这不是沙箱：白名单内的解释器仍可访问任意路径和网络。

#### Scenario: 级别为关闭
- **GIVEN** `enforce`，执行者的命令执行级别为 `closed`
- **WHEN** 模型调用 `bash`
- **THEN** 命令没有运行，工具结果说明被拒绝

#### Scenario: 白名单之外的程序
- **GIVEN** `restricted`，白名单为 `python`
- **WHEN** 模型运行 `curl http://example.com`
- **THEN** 被拒绝

#### Scenario: 带路径的程序名
- **WHEN** 模型运行 `./python x.py` 或 `sub/python x.py`
- **THEN** 被拒绝

#### Scenario: 工作区里放了同名可执行文件
- **GIVEN** Windows 下工作区有 `python.exe` 或 `python.bat`
- **WHEN** 模型运行 `python x.py`
- **THEN** 运行的是当前解释器，工作区里的文件没有被执行

#### Scenario: 不经 shell
- **WHEN** 模型运行 `python -c "print(1)" && echo hi`
- **THEN** `&&` 及其后面的内容作为 python 的参数，不被当作第二条命令

#### Scenario: cwd 和 env 参数被忽略
- **WHEN** 模型运行 `python x.py`，并给出 `cwd` 为工作区之外、`env` 为 `PATH=...`
- **THEN** 命令在工作区里运行，环境里没有这个 `PATH`

#### Scenario: 审计模式
- **GIVEN** `governance.mode: audit`
- **WHEN** 模型运行白名单之外的程序
- **THEN** 命令照常运行，并产生一条决定为 `allowed` 的审计事件

### Requirement: 子进程环境清除密钥
`security.scrub_subprocess_env` 为 `true` 时，`bash` 启动子进程前 SHALL 从继承的环境中去掉名称匹配密钥模式的变量，并在同一次运行中产生一次审计事件，列出被清除的变量名，不含值；模型通过参数显式给出的环境变量 SHALL 保持不变。两条路径都适用。进程自身仍可使用这些密钥。

#### Scenario: 子进程读不到密钥
- **GIVEN** 环境变量中有 `OPENAI_API_KEY`，`scrub_subprocess_env: true`
- **WHEN** 模型运行打印该环境变量的命令
- **THEN** 子进程读不到它，并产生一条审计事件列出 `OPENAI_API_KEY`

#### Scenario: 显式给出的变量保留
- **WHEN** 模型调用 `bash` 并显式给出 `env` 为 `MY_TOKEN=abc`（legacy 路径）
- **THEN** 子进程能读到 `MY_TOKEN`

#### Scenario: 关闭开关
- **GIVEN** `scrub_subprocess_env: false`
- **WHEN** 模型调用 `bash`
- **THEN** 子进程继承全部环境，行为与审计模式的密钥继承事件一致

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
