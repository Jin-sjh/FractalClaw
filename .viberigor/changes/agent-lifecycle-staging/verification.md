# Verification

## 第 1 组（暂存存储、标记与门槛、清理、描述与匹配，未接入运行时）

- 1.1 `tests/test_staging_store.py`（5 个用例）通过：写配置与索引、同内容不重复、调用次数与最后调用时间、清理后只剩元数据、未知标识报错。
- 1.2 `tests/test_staging_lifecycle.py`：只接受 ok、bad；3 次人工可用才能提交；超出 30 天窗口不计；bad 不计。
- 1.3 同文件：31 天删配置留元数据并记清除时间；29 天保留；近期调用顺延；清理只由显式调用触发（源码里无线程或计划任务）。
- 1.4 `tests/test_orchestration_catalog.py`：`description` 必填（测试夹具已补）；`tests/test_staging_match.py`：字符二元组 Jaccard，阈值可注入。

全量 `pytest tests/ -q`：676 passed, 4 skipped。`mypy src/fractalclaw` 374（基线 374）。`ruff check .` 1076（基线 1076；上一次审查修复遗留的 1 条 E501 已在本组一并修复，位于 `tools/builtin/search.py`）。

检查点 CK1 通过：未接入运行时，legacy 与 v2 行为无变化。
