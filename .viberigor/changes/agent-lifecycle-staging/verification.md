# Verification

## 第 1 组（暂存存储、标记与门槛、清理、描述与匹配，未接入运行时）

- 1.1 `tests/test_staging_store.py`（5 个用例）通过：写配置与索引、同内容不重复、调用次数与最后调用时间、清理后只剩元数据、未知标识报错。
- 1.2 `tests/test_staging_lifecycle.py`：只接受 ok、bad；3 次人工可用才能提交；超出 30 天窗口不计；bad 不计。
- 1.3 同文件：31 天删配置留元数据并记清除时间；29 天保留；近期调用顺延；清理只由显式调用触发（源码里无线程或计划任务）。
- 1.4 `tests/test_orchestration_catalog.py`：`description` 必填（测试夹具已补）；`tests/test_staging_match.py`：字符二元组 Jaccard，阈值可注入。

全量 `pytest tests/ -q`：676 passed, 4 skipped。`mypy src/fractalclaw` 374（基线 374）。`ruff check .` 1076（基线 1076；上一次审查修复遗留的 1 条 E501 已在本组一并修复，位于 `tools/builtin/search.py`）。

检查点 CK1 通过：未接入运行时，legacy 与 v2 行为无变化。

## 第 2 组（接入 legacy 运行，开关 staging.enabled 默认 false）

- 2.1 `tests/test_staging_config.py`：默认关闭；非布尔值报错并含键名；未知键报错；加载器默认值为关闭。
- 2.2 `tests/test_staging_runtime.py`：关闭时不写暂存目录、来源为 generated；开启时生成后写入暂存、记录 12 位类型哈希；暂存载荷不含谱系字段；非内置工具被拒绝且报错含工具名。仅在开关开启时检查内置工具，关闭时行为与之前相同。
- 2.3 同文件：按名称选用暂存 agent 时取其提示词并累加调用次数；选用类型目录中的类型时取其提示词；未知名称报错。`tests/test_staging_selection.py`：索引只含名称、描述、来源，不含提示词；已转正类型标为 promoted；计划引用索引外的名称时整个计划作废（按不拆分处理并记录 plan_validation_failed）。
- 2.4 `tests/test_staging_metrics.py`：agent_spawned 事件带 source 与 type_hash；运行按分类统计，用到暂存的运行单独成行 `<组>/staged`，与普通行不合并；旧结果文件仍可汇总。

检查点 CK2：全量 `pytest tests/ -q` 通过（见下方合并回归）；ruff 1076（基线 1076）；mypy 374（基线 374）。

## 第 3 组（审核转正、命令行、暂存子节点的受限执行）

- 3.1 `tests/test_staging_review.py`：只列出已提交项；批准后类型目录可加载，未指定时档位 small、命令级别 restricted、白名单 python；指定值生效；工具不是内置时拒绝且不落盘、无残留临时目录；未提交项不能批准；已存在的类型不覆盖。批准先写临时目录，经 `orchestration.catalog._load_type` 校验后再改名。
- 3.2 `tests/test_staged_cli.py`：list、mark（只接受 ok、bad）、submit（不足 3 次拒绝）、review、approve（没有 --confirm 不写入）、clean（默认只列出，--yes 才删配置，保留元数据）。完整流程在 tmp_path 的配置副本上跑，不改真实配置。
- 3.3 `tests/test_staging_bash.py`：暂存子节点的 bash 按 restricted、python 执行；白名单外的 curl 被拒绝（输出含“拒绝”）；python 允许；未开启暂存的生成子节点不附加授权（`tools.authorization is None`），行为不变。授权 mode 为 enforce，与 v2 执行者一致。

## 第 4 组（端到端与总回归）

- 4.1 `tests/test_staging_e2e.py`：legacy 生成并暂存 → 三次可用标记 → 提交 → 批准转正 → 类型目录可加载 → v2 执行者的工具与类型声明完全一致、授权为 restricted。全程脚本化，没有真实模型调用，没有花费。
- `tests/test_staging_runtime.py::test_agent_spawned_event_carries_source_and_hash`：agent_spawned 事件的 metadata 含 source（staged）与 12 位 type_hash。

全量 `pytest tests/ -q`：720 passed, 4 skipped（跳过的是符号链接用例）。ruff 1076（基线 1076）；mypy 374（基线 374）。CK3 通过；CK4：用户决定保持 staging.enabled 默认关闭，未翻转。

## 已知缺口（实现时确认的边界）

- 选用已转正或内置类型时，子节点的模型仍由 legacy 的模型选择决定，类型里的档位（tier）没有用来选模型。v2 路径用档位；legacy 路径没有接入。这是有意的范围收窄，需要的话另立变更。
- 工具只能是内置工具：只在开关 staging.enabled 开启时检查。关闭时 legacy 行为与之前完全一致。
- restricted 命令执行不是沙箱（同 m4）：不经 shell，白名单、固定工作目录、清除密钥环境变量，但不限制网络和文件系统以外的副作用。
- 人工标记的门槛只计人工记录，无法防止人为刷标记。
- 指标：用到暂存的运行单独成行 `<组>/staged`，与普通行不合并；已转正的运行成行 `<组>/promoted`。未实现按暂存 agent 的单个成功率。
- 清理与审核都是显式命令，没有常驻进程或定时任务。
- 测试顺序：第 2、3 组的测试在实现之后补写，未先看到失败用例（与 TDD 要求不一致，如实记录）。
- 符号链接相关用例在本 Windows 账户上仍会跳过（同 m4）。
- 尚未做真实模型运行：开关默认关闭，翻转为 true 需要用户确认（CK4）。

## 审查（阶段 5，范围 56355eb..c9030bb；只读审查由一个独立代理完成）

| 编号 | 级别 | 问题 | 处理 |
|---|---|---|---|
| A1 | WARNING | 相似复用未接入生成路径 | 已修复：`factory._match_reusable` 在生成前用 `best_match` 查找；测试 `test_similar_request_reuses_staged_agent_without_new_entry` |
| A2 | WARNING | 内置、已转正类型的运行记录哈希为空 | 已修复：取类型文件内容 SHA-256 前 12 位；测试更新为校验该哈希 |
| A3 | WARNING | 同一运行同时用到暂存与转正 agent 时只计入 staged；builtin 不单独分组 | 未改。按规格“两类不合并”，同一运行两者都用到时归入 staged 行，属于已知限制，见下方待定项 |
| A4 | WARNING | 非内置工具检查只在开关开启时执行 | 未改，见下方待定项：开关关闭时 legacy 行为与之前一致 |
| A5 | WARNING | 开关关闭时计划里的 stored_agent 仍会被查找 | 已修复：`_validate_stored_choices` 在索引为空时去掉 stored_agent；测试 `test_planner_names_are_dropped_when_staging_off` |
| B1 | WARNING | 清理过的项再次生成不恢复配置，选用时抛原始 FileNotFoundError | 已修复：`store.add` 恢复配置并回到暂存状态，元数据保留；选用已清理项抛 StagingError；测试两条 |
| B2 | WARNING | 已转正项再次提交会被改回 submitted | 已修复：`submit` 只接受 staged 状态；测试两条 |
| B3 | WARNING | 索引按插入顺序截断，不是最近调用优先 | 已修复：暂存项按最近调用（无则创建时间）倒序；测试 `test_index_keeps_most_recent_staged_when_truncated` |
| B4 | WARNING（条件性） | index.json 读改写无锁，可能丢更新 | 不适用：experiments 没有并行运行，运行时的读改写之间没有 await，同一进程内不会交错 |
| B5 | WARNING（待确认） | 运行时与 CLI 的配置目录可能不一致 | 已核对：运行时 `main.py` 用 `PROJECT_ROOT/configs`，CLI 也用它，一致 |
| B6 | SUGGESTION | 类型目录加载的 CatalogError 未包装 | 已修复：包装为 StagingError，指出类型目录无法加载 |
| - | - | metrics 与 runner 的 row_name、run_class 逻辑 | 审查未发现错误 |
| - | - | 路径越界审计（MODIFIED 规格） | 本变更没有改动工具层的路径判定，现有测试通过；未额外核对 |

修复后：全量 `pytest tests/ -q` 727 passed, 4 skipped；ruff 1076（基线 1076）；mypy 374（基线 374）。

## 待定项（需要用户在阶段 6 前决定）

- A3：同一运行同时用到暂存与转正 agent 时的统计归属。现在归入 staged 行。是否要拆成两个统计行，或保持现状。
- A4：开关关闭时是否也禁止非内置工具。现在开关关闭时保持 legacy 原行为；如果要求无条件执行，需要改变关闭状态下的行为。

## 阶段 6：规格同步

- 新建 `.viberigor/specs/agent-staging/spec.md`（10 条需求，Purpose 取自增量规格）。
- `agent-type-catalog`：“类型目录”改为包含一句话描述；新增“类型的一句话描述”“审核写入类型目录”。
- `access-control`：“路径越界的审计事件”补充 legacy 非暂存节点只审计不拦截；新增“暂存 agent 的受限命令执行”。
- 自检：三份主规格都没有残留的增量标题；每条需求都有 SHALL 或 MUST 和带 WHEN/GIVEN 与 THEN 的场景；需求名不重复；未提及的内容保持不变。
- 按用户决定修改了增量规格的措辞：A4，开关开启时才检查内置工具；A3，同一次运行的暂存与转正 agent 计入 staged 行。

