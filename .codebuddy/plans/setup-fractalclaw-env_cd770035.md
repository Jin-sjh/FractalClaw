---
name: setup-fractalclaw-env
overview: 为 FractalClaw 项目搭建运行环境：安装 Miniconda（macOS arm64/x86_64 自动判定）→ 创建 Python 3.12 的 conda 环境 `fractalclaw` → 通过 `pip install -e .` 安装运行时依赖 → 交互式生成 `.env`（provider/API key/base url/model）→ 验证 `fractal` CLI 可用。
todos:
  - id: install-miniconda
    content: 检测 conda 是否存在；若无，按 `uname -m` 选择 arm64/x86_64 Miniconda 安装脚本，静默安装到 `$HOME/miniconda3`，并 `source` 激活脚本与 `conda init zsh`。
    status: completed
  - id: create-conda-env
    content: 使用 `conda create -n fractalclaw python=3.12 -y` 创建环境，激活后升级 pip，验证 `python --version` 为 3.12.x。
    status: completed
    dependencies:
      - install-miniconda
  - id: install-project
    content: 在 `fractalclaw` 环境中于仓库根执行 `pip install -e .`（仅运行时依赖），完成后用 `python -c "import fractalclaw"` 与 `fractal --help` 验证安装成功。
    status: completed
    dependencies:
      - create-conda-env
  - id: generate-env-file
    content: 交互式引导用户选择 provider 并按需收集 API key / base url / default model 与可选 Tavily key；如已有 `.env` 先备份为 `.env.bak.
    status: completed
    dependencies:
      - install-project
---

## 用户需求

帮助用户在 macOS 上为 FractalClaw 仓库搭建可运行的本地开发环境。

## 核心目标

- 在系统未安装 conda 的前提下，先安装 Miniconda（自动识别 Apple Silicon / Intel）。
- 创建名为 `fractalclaw` 的隔离 conda 环境，Python 版本固定为 3.12。
- 在该环境中通过 `pip install -e .` 安装仓库自身（仅运行时依赖，不含 dev）。
- 交互式引导用户填写 `.env`：provider、API key、base url、默认模型；可选 Tavily key 与任务级模型路由。
- 完成可验证的安装自检：`fractal --help` 正常输出、`import fractalclaw` 成功、`.env` 已就绪。

## 范围与边界

- 仅做环境搭建，不修改任何业务代码、不跑测试。
- 不污染系统全局 Python，所有依赖装入 conda 环境。
- 不在终端记录或回显用户的 API Key 明文（交互输入由用户自行键入）。
- 若 `.env` 已存在，先提示用户确认是否覆盖，避免误删既有配置。

## 方案概要

按"安装 conda → 创建环境 → 安装项目 → 配置 .env → 自检验证"五步顺序执行，每步均可独立验证、可回滚。

## 关键技术决策

- **Miniconda 而非 Anaconda**：体积小、安装快、足以满足需求；通过官方脚本 `https://repo.anaconda.com/miniconda/` 静默安装到 `$HOME/miniconda3`。
- **架构自动判定**：`uname -m` 返回 `arm64` → 选 `Miniconda3-latest-MacOSX-arm64.sh`；返回 `x86_64` → 选 `Miniconda3-latest-MacOSX-x86_64.sh`。
- **环境名 `fractalclaw` + Python 3.12**：3.12 是当前 stable，且满足项目 `>=3.10` 要求；环境名与项目同名便于识别。
- **`pip install -e .` 编辑安装**：与 README 推荐方式一致，方便后续调试源码；`hatchling` 构建后端会自动从 `pyproject.toml` 解析依赖。
- **`.env` 交互式生成策略**：先以 provider 为入口分支（openai / deepseek / anthropic / zhipu / qwen / moonshot / ollama / other），按分支只问需要的字段；其它注释项保持注释状态，避免污染。
- **不使用 `fractal config` 内置向导**：用户明确希望由助手引导。但向用户告知该命令存在，作为后续修改通道。

## 执行注意事项

- 安装 Miniconda 后必须 `source $HOME/miniconda3/etc/profile.d/conda.sh` 才能在当前 shell 使用 `conda activate`；同时调用 `conda init zsh` 写入用户 `~/.zshrc`，方便后续新开终端直接使用。
- 创建环境使用 `-y` 静默；安装项目使用 `-e .` 不带 `[dev]`。
- pip 安装步骤中显式升级 pip（`python -m pip install --upgrade pip`）避免老版本解析问题。
- 写入 `.env` 前检测已有文件：存在则备份为 `.env.bak.<timestamp>` 再覆盖。
- API Key 输入使用静默输入方式（如 `read -rs`），避免回显终端历史。
- 自检命令避免触发实际 LLM 调用，仅做 import 与 `--help` 检查。
- 全程不向 git 提交任何变更（`.env` 已被 .gitignore 排除，但仍需用户确认）。

## 涉及/产生的文件

```
FractalClaw/
├── .env                # [NEW] 由助手按用户回答交互式生成；包含 DEFAULT_PROVIDER、DEFAULT_MODEL，
│                       #       以及对应 provider 的 API_KEY / BASE_URL；其余 provider 与任务级模型保持注释。
└── .env.bak.<ts>       # [可能 NEW] 仅当 .env 已存在并被覆盖时生成的备份。
```

注：本计划不创建/修改其它仓库内文件；Miniconda 安装目录 `$HOME/miniconda3` 与 conda 环境 `fractalclaw` 位于用户主目录之外，不污染仓库。

## 验收标准

1. `conda env list` 输出包含 `fractalclaw` 行，路径指向 `$HOME/miniconda3/envs/fractalclaw`。
2. 在该环境中 `python --version` 返回 `Python 3.12.x`。
3. `python -c "import fractalclaw; print('ok')"` 输出 `ok`。
4. `fractal --help` 正常显示 Typer CLI 子命令（config/run/task/list/workspace/monitor）。
5. 仓库根目录存在 `.env`，至少包含非占位值的 `DEFAULT_PROVIDER`、`DEFAULT_MODEL` 与对应 provider 的 API key / base url。

# Agent Extensions

本任务为本地环境配置，不涉及代码探索、文档处理或多模态生成等场景，无需调用任何 Skill / SubAgent。