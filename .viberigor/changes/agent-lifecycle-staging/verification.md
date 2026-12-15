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

