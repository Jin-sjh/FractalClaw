"""密钥脱敏：把名称像密钥的环境变量的值从文本和数据结构中替换掉。

本模块只依赖标准库。
"""

from __future__ import annotations

import os
from typing import Any, Iterable, Mapping, Optional

PLACEHOLDER = "***REDACTED***"
SECRET_NAME_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD")
MIN_SECRET_LENGTH = 8


def is_secret_name(name: str) -> bool:
    """环境变量名中含 KEY、TOKEN、SECRET、PASSWORD（不区分大小写）时视为密钥。"""
    upper = name.upper()
    return any(marker in upper for marker in SECRET_NAME_MARKERS)


def secret_names(env: Optional[Mapping[str, str]] = None) -> list[str]:
    """环境中名称像密钥的变量名，按名称排序。"""
    source = os.environ if env is None else env
    return sorted(name for name in source if is_secret_name(name))


def secret_values(
    env: Optional[Mapping[str, str]] = None,
    min_length: int = MIN_SECRET_LENGTH,
) -> list[str]:
    """名称像密钥、且值不短于 min_length 的变量值，按长度从长到短排序。"""
    source = os.environ if env is None else env
    values = {
        value
        for name, value in source.items()
        if is_secret_name(name) and value and len(value) >= min_length
    }
    return sorted(values, key=len, reverse=True)


def redact(data: Any, secrets: Optional[Iterable[str]] = None) -> Any:
    """返回脱敏后的副本。secrets 为空时取当前进程环境中的密钥值。"""
    values = list(secrets) if secrets is not None else secret_values()
    values.sort(key=len, reverse=True)
    return _redact(data, values)


def _redact(data: Any, values: list[str]) -> Any:
    if isinstance(data, str):
        for value in values:
            if value in data:
                data = data.replace(value, PLACEHOLDER)
        return data
    if isinstance(data, Mapping):
        return {key: _redact(item, values) for key, item in data.items()}
    if isinstance(data, list):
        return [_redact(item, values) for item in data]
    if isinstance(data, tuple):
        return tuple(_redact(item, values) for item in data)
    return data
