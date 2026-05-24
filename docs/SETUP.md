# FractalClaw 开发与测试上手指南

本文记录 clone 仓库后从零启动开发环境的标准流程，覆盖：装环境 → 配 `.env` → 跑测试 → 跑首个任务，以及实操中容易踩到的坑。

> 仓库根目录的 `README.md` 偏向"产品/架构"视角；本文偏向"开发者动手"视角。两者互补。

---

## 1. 环境准备

### Python

- 必需：Python **3.10 / 3.11 / 3.12**
- 强烈推荐使用独立环境（conda / venv / uv 任选），避免污染全局

### Conda 示例（macOS / Linux）

```bash
conda create -n fractalclaw python=3.10 -y
conda activate fractalclaw
```

### venv 示例

```bash
python3.10 -m venv .venv
source .venv/bin/activate     # Windows: .venv\Scripts\activate
```

---

## 2. 安装项目

仓库以 [PEP 621 + Hatchling] 打包，源码在 `src/fractalclaw`。

```bash
# 仅运行时依赖（用于使用 fractal CLI）
pip install -e .

# 运行时 + 开发依赖（用于跑测试 / lint / 类型检查）
pip install -e ".[dev]"
```

`[dev]` 额外引入：`pytest` / `pytest-asyncio` / `hypothesis` / `ruff` / `mypy`。
**想跑测试就必须装 `[dev]`**（`pyproject.toml` 已声明，pytest 配置 `asyncio_mode=auto` 也已就绪）。

验证：

```bash
fractal --help
python -c "import pytest, hypothesis; print('dev deps ok')"
```

---

## 3. 配置 `.env`

仓库根目录提供 `.env.example`（如有）作为模板。最简可用 `.env`：

```env
# ---------- LLM 提供商（默认走 OpenAI 兼容协议）----------
DEFAULT_PROVIDER=other          # openai / anthropic / deepseek / qwen / glm / moonshot / other
DEFAULT_MODEL=mimo-v2.5         # 必须在 configs/models.yaml 中注册才会进入"智能选型"候选
OPENAI_API_KEY=<your-key>       # 当 provider=other / openai / deepseek 等兼容端点都用这一把
OPENAI_API_BASE=<your-endpoint> # 当 provider=other 时**必填**，例如自建/第三方网关

# ---------- 联网搜索（可选）----------
TAVILY_API_KEY=<your-key>       # 启用 tavily_search / web_search 工具

# ---------- 任务路由（可选，按任务类型分发不同模型）----------
# MODEL_REASONING=...
# MODEL_CODE=deepseek/deepseek-coder
# MODEL_RESEARCH=...
```

### 关键要点

- **`DEFAULT_PROVIDER=other`** 走的就是 `OPENAI_API_KEY` + `OPENAI_API_BASE` 这套 OpenAI 兼容协议（见 `src/fractalclaw/llm/provider_pool.py`）。任何提供 OpenAI 兼容 `/v1/chat/completions` 的端点都能接入。
- `.env` 已被 `.gitignore` 双重覆盖（`.env` 与 `*.env`），不会意外 commit。
- 修改 `.env` 后**无需**重启 shell（`python-dotenv` 在进程启动时加载），但 long-running 进程要重启。

---

## 4. 运行测试

```bash
pytest tests/ -q              # 简洁输出
pytest tests/ -v              # 详细输出
pytest tests/ -k loader       # 仅跑名字含 loader 的用例
pytest tests/test_factory.py::TestAgentFactory::test_create_agent -v   # 单个用例
```

预期：**113 passed**。

### Fixture 自动化（重要）

测试套件依赖 4 份 agent yaml（`agent_a1b2c3d4_base_worker` / `agent_b2c3d4e5_coder` / `agent_c3d4e5f6_researcher` / `agent_d4e5f6a7_coordinator`）。这些**不入库**——`tests/conftest.py` 在 session 启动时自动生成它们到 `configs/agents/`，session 结束时仅清理本次创建的文件。

因此：

- `configs/agents/` 在 clone 后只有 `.gitkeep`，这是**预期状态**
- 跑完 `pytest` 后该目录仍只有 `.gitkeep`（清理是幂等的）
- 如果你**手工**在 `configs/agents/` 放了同名 yaml，conftest 会**保留**它（探测到已存在则跳过创建，也不加入清理列表）

---

## 5. 运行 fractal CLI

```bash
# 列出可用 agents
fractal list

# 跑一个最简单的任务（确保 .env 中 LLM 已配好）
fractal task "用一句话回复：你好"

# 进入交互式 REPL
fractal run

# 启动监控 server / web
fractal monitor --server --port 8765
fractal monitor --web --web-port 8080
```

---

## 6. 模型注册表 `configs/models.yaml`

任何想被 `ModelSelector`（基于 capability/pricing 的智能选型）认识的模型，**必须**在 `configs/models.yaml` 中注册。schema 概览：

```yaml
models:
  - id: <唯一标识>
    name: <模型名，传给 API>
    provider: openai | anthropic | deepseek | alibaba | zhipu | moonshot | other
    api_key_env: OPENAI_API_KEY    # 读取哪个环境变量取 key
    tags: [...]                    # text / reasoning / code / multimodal / cost_effective ...
    api_config:
      base_url: <端点>             # provider=other 时建议留空，由 OPENAI_API_BASE 注入
    pricing:
      input_price_per_1k: 0.001
      output_price_per_1k: 0.001
      currency: USD
    capabilities:                  # 0–10 评分
      reasoning: 5
      coding: 5
      creativity: 5
      analysis: 5
      instruction_following: 5
    context_window: 128000
    max_output_tokens: 4096
    description: "..."
    enabled: true
```

**`provider: other` 占位条目**：当你的实际端点不是上述任何品牌，又希望在 `models.yaml` 中可见，就用 `other`。本仓库已为 `mimo-v2.5` / `mimo-v2.5-pro` / `mimo-v2-omni` 注册了占位条目（capability 故意压低到 5，避免抢占 `deepseek-coder` 在 coder 类任务的选型）。

---

## 7. 常见坑（来自实操）

| 坑 | 现象 | 解法 |
|---|---|---|
| 没装 dev 依赖直接跑 pytest | `ModuleNotFoundError: No module named 'pytest'` | `pip install -e ".[dev]"` |
| `.env` 中 `DEFAULT_MODEL` 未在 `models.yaml` 注册 | 主流程能跑（直接传字符串调 API），但 `ModelSelector` / `fractal config` 看不到该模型 | 在 `configs/models.yaml` 追加对应条目（参考 §6） |
| macOS 默认无 `timeout` 命令 | `timeout: command not found` | 装 GNU coreutils（`brew install coreutils` → 用 `gtimeout`）或后台跑 + `sleep` + `kill` |
| `provider: other` 漏配 `OPENAI_API_BASE` | 调用时 404 / 连不上 | `.env` 必须同时设 `OPENAI_API_KEY` 与 `OPENAI_API_BASE` |
| 修改 yaml 后测试缓存命中老值 | 改了 fixture 但断言行为未变 | conftest fixture 是 session scope；重新跑 `pytest` 即可（无需手动清缓存） |
| `configs/agents/` 出现陌生 yaml | `pytest` 中断或外部进程写入 | 检查是否有 `fractal task` 残留；`tests/conftest.py` 不会清理外部创建的文件 |

---

## 8. 代码质量

```bash
ruff check .
ruff format --check .
mypy src/fractalclaw
```

---

## 9. 进一步阅读

- `README.md`：架构总览、核心概念、Agent 角色与树形委托
- `configs/settings.yaml`：全局默认（LLM / behavior / memory / planning / tools）
- `configs/models.yaml`：模型注册表
- `src/fractalclaw/agent/loader.py`：Agent 配置加载与父子继承合并
- `src/fractalclaw/agent/factory.py`：静态 + 运行时 agent 工厂
- `src/fractalclaw/llm/provider_pool.py`：多 provider 管理与 OpenAI 兼容协议适配
