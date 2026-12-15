"""staging 配置段（默认关闭，类型必须正确）。"""

import pytest

from fractalclaw.staging.config import StagingConfig, StagingConfigError


def test_default_is_disabled():
    assert StagingConfig.from_dict(None).enabled is False
    assert StagingConfig.from_dict({}).enabled is False


def test_enabled_true():
    assert StagingConfig.from_dict({"enabled": True}).enabled is True


def test_non_bool_is_rejected_with_key_name():
    with pytest.raises(StagingConfigError, match="staging.enabled"):
        StagingConfig.from_dict({"enabled": "yes"})


def test_unknown_key_is_rejected():
    with pytest.raises(StagingConfigError, match="未知"):
        StagingConfig.from_dict({"enabled": True, "ttl": 3})


def test_loader_default_keeps_staging_off(tmp_path):
    from pathlib import Path

    from fractalclaw.agent.loader import ConfigLoader

    settings = Path(__file__).parent.parent / "configs"
    assert ConfigLoader(settings).load_settings().staging == {"enabled": False}
