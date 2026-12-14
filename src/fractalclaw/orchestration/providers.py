"""提供方解析器：模型标识 → 提供方实例。

同一次 v2 运行中，规划者和执行者可能用不同提供方（例如 DeepSeek 与本机 Ollama）。
解析器先查覆盖表（测试注册的脚本化提供方、根节点自己的提供方），再按模型登记表
（`configs/models.yaml`）中该模型的 `provider` 字段从 `ProviderPool` 取。
模型未登记或提供方不可用时报错，不退回默认提供方。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Protocol, Union

from fractalclaw.agent.harness_config import HarnessConfig
from fractalclaw.llm.model_profile import ModelRegistry


class ProviderResolverError(ValueError):
    """模型无法解析到提供方。"""


class _Pool(Protocol):
    def get_provider(self, provider_name: str) -> Any: ...


@dataclass
class ResolvedModel:
    model_id: str
    # 发给接口的模型名（登记表的 name；覆盖表里的模型即其标识）
    api_model: str
    provider: Any
    provider_name: str


class ProviderResolver:
    def __init__(self, registry: ModelRegistry, pool: Optional[_Pool] = None) -> None:
        if pool is None:
            from fractalclaw.llm.provider_pool import ProviderPool

            pool = ProviderPool()
        self._registry = registry
        self._pool = pool
        self._overrides: dict[str, Any] = {}

    @classmethod
    def from_models_file(
        cls, path: Union[str, Path], pool: Optional[_Pool] = None
    ) -> "ProviderResolver":
        registry = ModelRegistry()  # type: ignore[no-untyped-call]
        registry.load_from_yaml(Path(path))
        return cls(registry, pool=pool)

    def register(self, model_id: str, provider: Any) -> None:
        """把模型标识直接绑定到一个提供方实例，优先于登记表。"""
        self._overrides[model_id] = provider

    def tier_models(self, config: HarnessConfig, root_model: str) -> dict[str, str]:
        """各档位的模型标识：`strong` 未设置时取根节点模型，`small` 未设置时取 `strong`。"""
        strong = config.models.get("strong") or root_model
        small = config.models.get("small") or strong
        return {"strong": strong, "small": small}

    def resolve(self, model_id: str) -> ResolvedModel:
        if model_id in self._overrides:
            return ResolvedModel(
                model_id=model_id,
                api_model=model_id,
                provider=self._overrides[model_id],
                provider_name="override",
            )
        profile = self._registry.get(model_id) or self._registry.get_by_name(model_id)
        if profile is None:
            raise ProviderResolverError(
                f"模型 {model_id!r} 未登记在模型登记表（configs/models.yaml）中，无法确定提供方"
            )
        provider = self._pool.get_provider(profile.provider)
        if provider is None:
            raise ProviderResolverError(
                f"模型 {model_id!r} 的提供方 {profile.provider!r} 不可用，"
                "请检查 .env 中的凭据和地址"
            )
        return ResolvedModel(
            model_id=model_id,
            api_model=profile.name,
            provider=provider,
            provider_name=profile.provider,
        )
