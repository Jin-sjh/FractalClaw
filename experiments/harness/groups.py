"""对照组：所用模型、是否允许委派、硬上限。

    models:            # 角色到模型标识；实验所用模型在 M1 运行前由用户确定
      strong: null
      small: null
    defaults:
      budget: {max_tokens: ..., max_cost: ..., max_seconds: ...}   # 实验默认上限
    groups:
      A: {description: ..., model_role: strong, allow_delegation: false}
      X: {model: some-model-id, budget: {max_tokens: 1000}}       # 也可直接写模型

组没有写的上限项取 defaults.budget；实验运行默认开启硬上限。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from fractalclaw.agent.base import AgentConfig
from fractalclaw.llm.engine import LLMConfig
from fractalclaw.plan.manager import PlanConfig

BUDGET_KEYS = ("max_tokens", "max_cost", "max_seconds")


@dataclass
class GroupConfig:
    name: str
    description: str = ""
    model: Optional[str] = None
    model_role: Optional[str] = None
    allow_delegation: bool = True
    budget: dict[str, Any] = field(default_factory=dict)
    provider: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "group": self.name,
            "description": self.description,
            "model": self.model,
            "model_role": self.model_role,
            "allow_delegation": self.allow_delegation,
            "budget": dict(self.budget),
            "provider": self.provider,
        }


@dataclass
class GroupSet:
    groups: dict[str, GroupConfig]
    default_budget: dict[str, Any]
    models: dict[str, Optional[str]]
    source: Optional[str] = None

    def select(self, names: Optional[list[str]] = None) -> list[GroupConfig]:
        if not names:
            return list(self.groups.values())
        missing = [n for n in names if n not in self.groups]
        if missing:
            raise ValueError(
                f"未定义的对照组：{', '.join(missing)}（已定义：{', '.join(self.groups)}）"
            )
        return [self.groups[n] for n in names]


def _clean_budget(raw: Any, where: str) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"{where} 的 budget 必须是映射")
    unknown = set(raw) - set(BUDGET_KEYS)
    if unknown:
        raise ValueError(f"{where} 的 budget 有未知的键：{', '.join(sorted(unknown))}")
    return {k: v for k, v in raw.items() if v is not None}


def load_groups(path: str | Path) -> GroupSet:
    path = Path(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    models = dict(data.get("models") or {})
    default_budget = _clean_budget((data.get("defaults") or {}).get("budget"), "defaults")
    raw_groups = data.get("groups") or {}
    if not isinstance(raw_groups, dict) or not raw_groups:
        raise ValueError(f"{path} 没有定义对照组（groups）")

    groups: dict[str, GroupConfig] = {}
    for name, raw in raw_groups.items():
        raw = raw or {}
        role = raw.get("model_role")
        model = raw.get("model")
        if model is None and role is not None:
            if role not in models:
                raise ValueError(f"对照组 {name} 的 model_role {role!r} 不在 models 中")
            model = models[role]
        budget = {**default_budget, **_clean_budget(raw.get("budget"), f"对照组 {name}")}
        groups[str(name)] = GroupConfig(
            name=str(name),
            description=str(raw.get("description") or ""),
            model=model,
            model_role=role,
            allow_delegation=bool(raw.get("allow_delegation", True)),
            budget=budget,
            provider=raw.get("provider"),
        )
    return GroupSet(groups=groups, default_budget=default_budget, models=models, source=str(path))


def apply_group(config: AgentConfig, group: GroupConfig) -> AgentConfig:
    """按对照组调整根节点配置：不允许委派时规划深度为 0（根节点直接自己执行）；设置模型。"""
    config = copy.deepcopy(config)
    plan_config = copy.deepcopy(config.plan_config) if config.plan_config else PlanConfig()
    if not group.allow_delegation:
        plan_config.max_depth = 0
    config.plan_config = plan_config
    if group.model:
        llm_config = copy.deepcopy(config.llm_config) if config.llm_config else LLMConfig()
        llm_config.model = group.model
        config.llm_config = llm_config
    return config
