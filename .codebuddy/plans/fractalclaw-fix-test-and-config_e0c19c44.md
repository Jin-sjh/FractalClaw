---
name: fractalclaw-fix-test-and-config
overview: 修复 FractalClaw 项目中的测试 fixture 缺失、模型注册表与运行时配置脱节、目录占位、文档缺失四类问题，使测试套件 100% 通过且新人可零摩擦上手。
todos:
  - id: verify-fixture-fields
    content: 使用 [subagent:code-explorer] 核验 AgentFactory/BaseAgent/AgentConfigData 对 4 份 fixture yaml 的必填字段集
    status: completed
  - id: add-conftest-and-gitkeep
    content: 编写 tests/conftest.py 实现 session-scope 自动生成与清理 4 份 fixture yaml，并新建 configs/agents/.gitkeep
    status: completed
    dependencies:
      - verify-fixture-fields
  - id: register-mimo-models
    content: 在 configs/models.yaml 末尾追加 3 条 provider:other 的 mimo 占位模型条目（capability=5, pricing=0.001）
    status: completed
  - id: write-setup-doc
    content: 新建 docs/SETUP.md 编写开发上手文档，并在 .gitignore 追加 !docs/SETUP.md 特例放行
    status: completed
  - id: run-and-verify
    content: 运行 pytest tests/ -q 验证 113 passed，并确认 configs/agents/ 仅留 .gitkeep、git status 干净
    status: completed
    dependencies:
      - add-conftest-and-gitkeep
      - register-mimo-models
      - write-setup-doc
---

## 用户需求

让 FractalClaw 项目测试套件 100% 通过、模型注册表与 `.env` 实际配置对齐、仓库目录结构完整、并补齐开发上手文档。

## 核心修复项

- **P0 测试 fixture 自动化**：4 个测试 yaml（`agent_a1b2c3d4_base_worker` / `agent_b2c3d4e5_coder` / `agent_c3d4e5f6_researcher` / `agent_d4e5f6a7_coordinator`）当前缺失，导致 9 个用例 FileNotFoundError；通过 `tests/conftest.py` 在 session 启动时**临时生成**到 `configs/agents/`，session 结束时清理，不入库。
- **P1 mimo 模型占位注册**：`configs/models.yaml` 追加 `mimo-v2.5` / `mimo-v2.5-pro` / `mimo-v2-omni` 三条 `provider: other` 条目，与 `.env` 中 `DEFAULT_MODEL=mimo-v2.5` 对齐；capability 给最低分确保不抢占 `deepseek-coder` 在 `test_simple_runtime_child_prefers_lower_cost_model` 中的选型位置。
- **P2 目录占位**：在 `configs/agents/` 创建 `.gitkeep`，保证 clone 仓库后目录存在。
- **P3 上手文档**：新建 `docs/SETUP.md`，记录 conda 环境激活、`pip install -e ".[dev]"`、`.env` 关键变量、`pytest` 运行方式、踩坑要点。

## 验收标准

1. `pytest tests/ -q` 输出 `113 passed, 0 failed`
2. session 结束后 `configs/agents/` 仅留 `.gitkeep`，无残留 yaml
3. `git status` 不出现新的 ignored-but-tracked 警告
4. `configs/models.yaml` 能被 `yaml.safe_load` 正常解析，`test_simple_runtime_child_prefers_lower_cost_model` 仍选出 `deepseek-coder`
5. `docs/SETUP.md` 内容齐备、可一步步复现「装环境 → 配 .env → 跑测试」流程

## 技术栈与约束

- **语言/运行时**：Python 3.10+（已有 conda env `fractalclaw`）
- **测试框架**：pytest + pytest-asyncio（`asyncio_mode=auto` 已在 `pyproject.toml` 配好）
- **配置格式**：YAML（pyyaml），与现有 `configs/*.yaml` schema 严格对齐
- **本计划不修改任何 `src/` 源码**，仅动 `tests/`、`configs/`、`docs/`、`.gitignore` 四处

## 实施策略

### Task 1 — `tests/conftest.py` session-scope autouse fixture

通过 pytest 的 `@pytest.fixture(scope="session", autouse=True)` 在测试会话开始时把 4 份 yaml 写入 `configs/agents/`，会话结束（fixture teardown）时仅删除「本次确实由我们创建」的文件。

关键设计：

- **写前检查**：若文件已存在（用户手工放过），跳过创建并**不加入清理列表**，避免误删
- **路径锁定**：通过 `Path(__file__).parent.parent / "configs" / "agents"` 计算，不依赖 cwd
- **目录幂等**：`agents_dir.mkdir(parents=True, exist_ok=True)`
- **清理保护**：teardown 中仅删除 `created_files` 列表里追踪的文件，绝不删 `.gitkeep` 或目录本身
- **YAML 字段精确性**（基于 `tests/test_loader.py` + `tests/test_factory.py` 断言反推）：

| 文件 | 关键字段 |
| --- | --- |
| `agent_a1b2c3d4_base_worker.yaml` | `name: BaseWorker`、`role: worker`、`llm.temperature: 0.3`、`llm.max_tokens: 8192`、`behavior.max_iterations: 15`（被 coder 继承）、最小化 `system_prompt` |
| `agent_b2c3d4e5_coder.yaml` | `name: CodeAgent`、`role: specialist`、`parent: agent_a1b2c3d4_base_worker`（`_merge_parent` 在合并后会把 `parent` 字段重置为 `""`，断言 `config.parent == ''` 自然成立）、`tools: [{name: read_file}, {name: write_file}]`、`description` 与 `system_prompt` 非空（`AgentFactory` 反序列化必需） |
| `agent_c3d4e5f6_researcher.yaml` | `name: ResearchAgent`、`role: specialist`、`tools` 含 `web_search` 等占位（仅需可加载即可，被 coordinator children 引用） |
| `agent_d4e5f6a7_coordinator.yaml` | `name: Coordinator`、`role: coordinator`、`children: [agent_b2c3d4e5_coder, agent_c3d4e5f6_researcher]` |


### Task 2 — `configs/models.yaml` 追加 mimo 占位条目

按现有 schema 在文件末尾追加 3 条（`enabled: true`、`provider: other`、`api_key_env: OPENAI_API_KEY`）：

- **capability 策略**：reasoning/coding/creativity/analysis/instruction_following 全部填 `5`（最低基线，**低于 deepseek-coder 的 9**），确保 ModelSelector 在 coder 类任务上不会优先选 mimo
- **pricing 策略**：input/output 都填 `0.001`（占位，**高于** deepseek-coder 的 `0.00014`），双重保险避免抢占
- **api_config.base_url**：填 `""` 空字符串占位（实际运行时由 `ProviderPool.other` 通过 `OPENAI_API_BASE` 环境变量注入），避免硬编码端点泄漏
- **context_window**：mimo-v2.5 / mimo-v2-omni 填 `128000`，mimo-v2.5-pro 填 `128000`（按公开经验值，仅供展示）

### Task 3 — `configs/agents/.gitkeep`

空文件。`.gitignore` 第 109 行规则 `configs/agents/*.yaml` 仅匹配 yaml 文件后缀，`.gitkeep`（无后缀）不受影响，无需改 ignore。

### Task 4 — `docs/SETUP.md`

注意：`.gitignore` 第 106 行 `docs/` 把整个 docs 目录都 ignore 了。需要**特例放行 SETUP.md**：在 `.gitignore` 中追加一行 `!docs/SETUP.md`（这是本计划中**唯一**的 .gitignore 修改，且仅放行单个文档文件）。

## Implementation Notes

- **避免误删**：conftest cleanup 必须基于「本次创建的精确文件路径列表」逐个 `unlink()`，不能用 glob 删除整个 `configs/agents/*.yaml`，防止用户在测试运行过程中并行手动放置的 yaml 被吞
- **Pytest hook 选择**：用 `@pytest.fixture(scope="session", autouse=True)` 比 `pytest_sessionstart`/`pytest_sessionfinish` 更现代、teardown 用 `yield` 后置代码自然完成
- **文件原子性**：写 yaml 用 `path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')`，避免半写状态
- **保持 deterministic**：fixture 内容硬编码不引入随机/时间戳，确保跨次运行一致
- **不污染输出**：fixture 不打印进度，`pytest -q` 模式保持简洁
- **回滚成本**：所有变更可通过 `git checkout -- tests/conftest.py configs/models.yaml configs/agents/.gitkeep docs/SETUP.md .gitignore` 完整回滚

## Directory Structure

```
FractalClaw/
├── tests/
│   └── conftest.py                  # [NEW] session-scope autouse fixture：测试启动时生成 4 份 fixture yaml 到 configs/agents/，结束时仅删除本次创建的文件（基于 created_files 路径列表）。包含写前 exists 检查避免误删，使用 Path(__file__) 锁定绝对路径，yaml.safe_dump 写入。
├── configs/
│   ├── models.yaml                  # [MODIFY] 文件末尾追加 3 条 provider:other 的 mimo 模型条目（mimo-v2.5 / mimo-v2.5-pro / mimo-v2-omni）。capability 全填 5、pricing 0.001 占位，确保不抢占 deepseek-coder 选型。schema 严格对齐现有条目（id/name/provider/api_key_env/tags/api_config/pricing/capabilities/context_window/max_output_tokens/description/enabled）。
│   └── agents/
│       └── .gitkeep                 # [NEW] 空文件，确保目录入库。.gitignore 第 109 行规则仅匹配 *.yaml，不影响该文件。
├── docs/
│   └── SETUP.md                     # [NEW] 开发上手文档：conda 环境创建/激活、pip install -e ".[dev]"、.env 关键变量说明（DEFAULT_PROVIDER/DEFAULT_MODEL/OPENAI_API_KEY/OPENAI_API_BASE/TAVILY_API_KEY，强调 provider=other 用法）、pytest 运行命令、常见坑（macOS 无 timeout 命令、DEFAULT_MODEL 必须在 models.yaml 注册才进入智能选型候选、dev 依赖必须显式装）。
└── .gitignore                       # [MODIFY] 在 docs/ 规则之后追加一行 !docs/SETUP.md，特例放行该文档；其他规则一律不动。
```

## 不在本计划范围

- 不修改 `pyproject.toml`（dev deps 与 pytest 配置已齐备）
- 不修改 `src/` 下任何源码
- 不修改 `loader.list_agents()` 或其他业务逻辑
- 不做 `fractal task` 端到端实战验证
- 不调整 `.gitignore` 中除 `!docs/SETUP.md` 之外的任何规则

## Agent Extensions

### SubAgent

- **code-explorer**
- Purpose: 在编写 4 份 fixture yaml 之前，一次性核验 `AgentFactory.create()` / `AgentFactory.create_from_config()` / `BaseAgent.__init__` / `loader.AgentConfigData` 四处对 yaml 字段的必填/可选要求，避免 fixture 字段缺失导致测试仍失败
- Expected outcome: 输出每份 fixture yaml 必须包含的最小字段集与可选字段建议，作为 `tests/conftest.py` 内 yaml 模板的精确依据