"""提供方解析器（agent-type-catalog 规格“模型档位与提供方”）。"""

from pathlib import Path

import pytest

from fractalclaw.agent.harness_config import HarnessConfig
from fractalclaw.llm.model_profile import ModelProfile, ModelRegistry
from fractalclaw.orchestration.providers import ProviderResolver, ProviderResolverError
from tests.fakes import ScriptedProvider


def registry(*entries):
    reg = ModelRegistry()
    for model_id, provider, name in entries:
        data = {"id": model_id, "name": name or model_id, "provider": provider}
        reg.register(ModelProfile.from_dict(data))
    return reg


class FakePool:
    def __init__(self, available=("deepseek", "ollama")):
        self.available = set(available)
        self.requested = []
        self.instances = {}

    def get_provider(self, name):
        self.requested.append(name)
        if name not in self.available:
            return None
        return self.instances.setdefault(name, object())


class TestTiers:
    def test_unset_tiers_fall_back_to_root_model(self):
        resolver = ProviderResolver(registry(), pool=FakePool())
        tiers = resolver.tier_models(HarnessConfig(), root_model="strong-x")
        assert tiers == {"strong": "strong-x", "small": "strong-x"}

    def test_unset_small_falls_back_to_strong(self):
        resolver = ProviderResolver(registry(), pool=FakePool())
        config = HarnessConfig(models={"strong": "s", "small": None})
        assert resolver.tier_models(config, root_model="root") == {"strong": "s", "small": "s"}

    def test_both_set(self):
        resolver = ProviderResolver(registry(), pool=FakePool())
        config = HarnessConfig(models={"strong": "s", "small": "q"})
        assert resolver.tier_models(config, root_model="root") == {"strong": "s", "small": "q"}


class TestResolve:
    def test_override_returns_registered_instance(self):
        pool = FakePool()
        resolver = ProviderResolver(registry(), pool=pool)
        strong, small = ScriptedProvider([]), ScriptedProvider([])
        resolver.register("strong-x", strong)
        resolver.register("small-y", small)
        assert resolver.resolve("strong-x").provider is strong
        assert resolver.resolve("small-y").provider is small
        assert pool.requested == []

    def test_override_keeps_model_id_as_api_name(self):
        resolver = ProviderResolver(registry(), pool=FakePool())
        resolver.register("unlisted-model", ScriptedProvider([]))
        assert resolver.resolve("unlisted-model").api_model == "unlisted-model"

    def test_registry_provider_used_for_pool(self):
        pool = FakePool()
        reg = registry(("qwen2.5-32k:7b", "ollama", None), ("deepseek-v4-pro", "deepseek", None))
        resolver = ProviderResolver(reg, pool=pool)
        small = resolver.resolve("qwen2.5-32k:7b")
        strong = resolver.resolve("deepseek-v4-pro")
        assert pool.requested == ["ollama", "deepseek"]
        assert small.provider is pool.instances["ollama"]
        assert strong.provider is pool.instances["deepseek"]
        assert small.provider_name == "ollama"

    def test_api_model_uses_registry_name(self):
        reg = registry(("gpt-4-vision", "openai", "gpt-4-vision-preview"))
        resolver = ProviderResolver(reg, pool=FakePool(available=("openai",)))
        assert resolver.resolve("gpt-4-vision").api_model == "gpt-4-vision-preview"

    def test_unregistered_model_is_error_without_default(self):
        pool = FakePool()
        resolver = ProviderResolver(registry(), pool=pool)
        with pytest.raises(ProviderResolverError) as excinfo:
            resolver.resolve("ghost-model")
        assert "ghost-model" in str(excinfo.value) and "未登记" in str(excinfo.value)
        assert pool.requested == []

    def test_unavailable_provider_is_error(self):
        reg = registry(("m", "zhipu", None))
        resolver = ProviderResolver(reg, pool=FakePool(available=()))
        with pytest.raises(ProviderResolverError) as excinfo:
            resolver.resolve("m")
        assert "zhipu" in str(excinfo.value)

    def test_from_models_file(self, tmp_path: Path):
        (tmp_path / "models.yaml").write_text(
            "models:\n  - id: local-q\n    name: local-q\n    provider: ollama\n", encoding="utf-8"
        )
        pool = FakePool()
        resolver = ProviderResolver.from_models_file(tmp_path / "models.yaml", pool=pool)
        assert resolver.resolve("local-q").provider_name == "ollama"
