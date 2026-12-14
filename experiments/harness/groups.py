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
from fractalclaw.agent.harness_config import HarnessConfig
from fractalclaw.llm.engine import LLMConfig
from fractalclaw.plan.manager import PlanConfig

BUDGET_KEYS = ("max_tokens", "max_cost", "max_seconds")
PROTOCOLS = ("legacy", "v2")


@dataclass
class GroupConfig:
    name: str
    description: str = ""
    model: Optional[str] = None
    model_role: Optional[str] = None
    allow_delegation: bool = True
    budget: dict[str, Any] = field(default_factory=dict)
    provider: Optional[str] = None
    # 执行路径：legacy（默认）或 v2；v2 下 model 是规划者和强模型档位，executor_model 是小模型档位
    protocol: str = "legacy"
    executor_model: Optional[str] = None
    executor_model_role: Optional[str] = None
    max_parallel: Optional[int] = None
    # v2：验收不过时同模型重试的次数；不写取 harness 的默认值
    retry_limit: Optional[int] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "group": self.name,
            "description": self.description,
            "model": self.model,
            "model_role": self.model_role,
            "allow_delegation": self.allow_delegation,
            "budget": dict(self.budget),
            "provider": self.provider,
            "protocol": self.protocol,
            "executor_model": self.executor_model,
            "executor_model_role": self.executor_model_role,
            "max_parallel": self.max_parallel,
            "retry_limit": self.retry_limit,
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
        protocol = str(raw.get("protocol") or "legacy")
        if protocol not in PROTOCOLS:
            raise ValueError(
                f"对照组 {name} 的 protocol {protocol!r} 不合法，合法取值为 {', '.join(PROTOCOLS)}"
            )
        executor_role = raw.get("executor_model_role")
        executor_model = raw.get("executor_model")
        if executor_model is None and executor_role is not None:
            if executor_role not in models:
                raise ValueError(
                    f"对照组 {name} 的 executor_model_role {executor_role!r} 不在 models 中"
                )
            executor_model = models[executor_role]
        max_parallel = raw.get("max_parallel")
        if max_parallel is not None and (
            isinstance(max_parallel, bool) or not isinstance(max_parallel, int) or max_parallel < 1
        ):
            raise ValueError(f"对照组 {name} 的 max_parallel 必须是不小于 1 的整数")
        retry_limit = raw.get("retry_limit")
        if retry_limit is not None and (
            isinstance(retry_limit, bool) or not isinstance(retry_limit, int) or retry_limit < 0
        ):
            raise ValueError(f"对照组 {name} 的 retry_limit 必须是不小于 0 的整数")
        budget = {**default_budget, **_clean_budget(raw.get("budget"), f"对照组 {name}")}
        groups[str(name)] = GroupConfig(
            name=str(name),
            description=str(raw.get("description") or ""),
            model=model,
            model_role=role,
            allow_delegation=bool(raw.get("allow_delegation", True)),
            budget=budget,
            provider=raw.get("provider"),
            protocol=protocol,
            executor_model=executor_model,
            executor_model_role=executor_role,
            max_parallel=max_parallel,
            retry_limit=retry_limit,
        )
    return GroupSet(groups=groups, default_budget=default_budget, models=models, source=str(path))


def apply_group(config: AgentConfig, group: GroupConfig) -> AgentConfig:
    """按对照组调整根节点配置：不允许委派时规划深度为 0（根节点直接自己执行）；设置模型。"""
    config = copy.deepcopy(config)
    plan_config = copy.deepcopy(config.plan_config) if config.plan_config else PlanConfig()
    if not group.allow_delegation:
        plan_config.max_depth = 0
    config.plan_config = plan_config
    if group.protocol == "v2":
        harness = copy.deepcopy(config.harness_config) if config.harness_config else HarnessConfig()
        harness.protocol = "v2"
        harness.models = {"strong": group.model, "small": group.executor_model}
        if group.max_parallel is not None:
            harness.max_parallel = group.max_parallel
        if group.retry_limit is not None:
            harness.retry_limit = group.retry_limit
        config.harness_config = harness
    if group.model:
        llm_config = copy.deepcopy(config.llm_config) if config.llm_config else LLMConfig()
        llm_config.model = group.model
        config.llm_config = llm_config
    return config
