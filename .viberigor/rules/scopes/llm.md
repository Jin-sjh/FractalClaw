# LLM 目录规则（src/fractalclaw/llm）

适用于 `src/fractalclaw/llm/` 下的全部文件。通用做法见 Skill，本文只写这里特有的约定。

## 约定

- 所有非 Anthropic 的提供方都走 OpenAI 兼容接口（`OpenAICompatibleProvider`，`engine.py`）。新增提供方时沿用这一接口，不另写一套调用。来源：`CLAUDE.md`。
- `provider: other` 的凭据和地址来自 `OPENAI_API_KEY`、`OPENAI_API_BASE`（`provider_pool.py` 的 `base_url_env`）。不在代码里写死地址或密钥。来源：`CLAUDE.md`、`provider_pool.py`。
- 熔断器 `CircuitBreaker`（`engine.py`）控制故障时的降级与恢复；改状态转换时保持 CLOSED → OPEN → HALF_OPEN 的语义不变。来源：`engine.py`。
- 智能选模依赖 `configs/models.yaml` 中的能力与定价；缺少该文件时选模功能不可用，改选模逻辑时不得把它变成可选依赖。来源：`CLAUDE.md`。
- 任务类型到模型的路由通过环境变量（如 `MODEL_REASONING`、`MODEL_CODE`）配置，新增路由项时同步 `.env.example`。来源：`CLAUDE.md`。

## 验证

- 改 LLM 层：`pytest tests/ -q`（目前没有只针对 LLM 层的专门测试文件，全量运行）。
- 涉及真实调用的改动不在测试里访问外部网络；凭据用占位值。
