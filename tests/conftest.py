"""Test bootstrap for local src imports and session-scope fixtures.

Two responsibilities:

1. **Path/env bootstrap (module-level)** — make the repo's ``src/`` layout
   importable and provide placeholder API-key env vars so that
   ``ModelProfile.is_configured()`` treats yaml-registered models as
   "available" during tests. Without this, every model is filtered out by
   selectors and tests that rely on smart model selection break.

2. **Agent YAML fixtures (session-scope autouse fixture)** — auto-generate
   the four agent yaml files that the test suite expects under
   ``configs/agents/``:

    - agent_a1b2c3d4_base_worker.yaml
    - agent_b2c3d4e5_coder.yaml
    - agent_c3d4e5f6_researcher.yaml
    - agent_d4e5f6a7_coordinator.yaml

   These fixtures are runtime-only (the repo's ``.gitignore`` excludes
   ``configs/agents/*.yaml``), so we materialise them at session start and
   remove them at session teardown. We track the exact files this session
   created so we never delete files the user (or another tooling layer)
   put in place independently.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

# 全局记忆的用户目录：在任何 fractalclaw 导入之前、整个会话范围内指向临时目录，
# 子进程继承它，测试和实验都不会写到真实的用户目录
import tempfile  # noqa: E402

_TEST_HOME = tempfile.mkdtemp(prefix="fractalclaw-test-home-")
os.environ["FRACTALCLAW_HOME"] = _TEST_HOME

# fixtures/ 下是测试数据（如基线任务集的参考产物，其中含有它自己的测试文件），不作为本套件的测试收集
collect_ignore_glob = ["fixtures/*"]


# ---------------------------------------------------------------------------
# Path & environment bootstrap (must run at import time, before any test
# imports ``fractalclaw.*`` and triggers model registry loading).
# ---------------------------------------------------------------------------

_ROOT = Path(__file__).resolve().parent.parent
_SRC = _ROOT / "src"

for _path in (_ROOT, _SRC):
    _path_str = str(_path)
    if _path_str not in sys.path:
        sys.path.insert(0, _path_str)

# Provide placeholder API keys so that registered model entries pass the
# ``is_configured()`` check used by ModelSelector / SmartModelSelector.
os.environ.setdefault("OPENAI_API_KEY", "test-openai-key")
os.environ.setdefault("DEEPSEEK_API_KEY", "test-deepseek-key")


# ---------------------------------------------------------------------------
# Fixture YAML payloads
# ---------------------------------------------------------------------------
# Field choices below are derived from the assertions in
# ``tests/test_loader.py`` and ``tests/test_factory.py`` and the merge
# semantics implemented in ``src/fractalclaw/agent/loader.py``. See the
# project plan for the full rationale.

_FIXTURE_AGENTS: dict[str, dict[str, Any]] = {
    "agent_a1b2c3d4_base_worker": {
        "name": "BaseWorker",
        "description": "Base worker agent providing shared LLM/behavior defaults",
        "role": "worker",
        "llm": {
            "temperature": 0.3,
            "max_tokens": 8192,
        },
        "behavior": {
            "max_iterations": 15,
        },
        "system_prompt": "You are a worker agent.",
        "tools": [
            {"name": "read_file"},
        ],
    },
    "agent_b2c3d4e5_coder": {
        "name": "CodeAgent",
        "description": "Specialist agent for code tasks",
        "role": "specialist",
        "parent": "agent_a1b2c3d4_base_worker",
        "llm": {
            "temperature": 0.3,
            "max_tokens": 8192,
        },
        "behavior": {
            "max_iterations": 15,
        },
        "system_prompt": "You are CodeAgent, a coding specialist.",
        "tools": [
            {"name": "read_file"},
            {"name": "write_file"},
        ],
    },
    "agent_c3d4e5f6_researcher": {
        "name": "ResearcherAgent",
        "description": "Specialist agent for research tasks",
        "role": "specialist",
        "parent": "agent_a1b2c3d4_base_worker",
        "system_prompt": "You are a research specialist.",
        "tools": [
            {"name": "web_search"},
            {"name": "read_file"},
        ],
    },
    "agent_d4e5f6a7_coordinator": {
        "name": "CoordinatorAgent",
        "description": "Coordinator agent that delegates to coder and researcher",
        "role": "coordinator",
        "system_prompt": "You are the coordinator.",
        "children": [
            "agent_b2c3d4e5_coder",
            "agent_c3d4e5f6_researcher",
        ],
        "tools": [
            {"name": "read_file"},
            {"name": "write_file"},
        ],
    },
}


def _agents_dir() -> Path:
    """Resolve ``<repo>/configs/agents`` from this file's location."""
    return Path(__file__).resolve().parent.parent / "configs" / "agents"


@pytest.fixture(scope="session", autouse=True)
def _provision_agent_fixtures() -> Any:
    """Materialise fixture YAMLs for the test session and clean up after.

    Safety properties:
      - Never overwrites a pre-existing file.
      - Only deletes files this fixture actually created (tracked in
        ``created``); ``.gitkeep`` and any unrelated YAMLs are untouched.
      - Idempotent on directory creation.
    """
    agents_dir = _agents_dir()
    agents_dir.mkdir(parents=True, exist_ok=True)

    created: list[Path] = []
    for agent_id, payload in _FIXTURE_AGENTS.items():
        target = agents_dir / f"{agent_id}.yaml"
        if target.exists():
            # Respect any pre-existing file; do NOT overwrite or schedule
            # for deletion.
            continue
        target.write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        created.append(target)

    try:
        yield
    finally:
        for path in created:
            try:
                path.unlink()
            except FileNotFoundError:
                # Already gone — fine.
                pass
