"""类型目录：`configs/agent_types/<type_id>.yaml`，每个文件一个执行者类型。

类型决定执行者的系统提示、可用工具、模型档位和迭代上限。执行者不经配置生成、
不经模型选择，结果才可统计、可复现。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Union

import yaml  # type: ignore[import-untyped]
from pydantic import TypeAdapter, ValidationError

from fractalclaw.common.governance import COMMAND_LEVELS, DEFAULT_COMMAND_ALLOWLIST

from .protocol import Check, CommandCheck, ExistsCheck, MatchesCheck

DEFAULT_MAX_ITERATIONS = 20
TIERS = ("small", "strong")
REQUIRED_FIELDS = (
    "id",
    "version",
    "protocol_version",
    "description",
    "prompt_template",
    "tools",
    "tier",
)
GENERIC_TYPE = "generic"

_CHECK_ADAPTER: TypeAdapter[Union[ExistsCheck, MatchesCheck, CommandCheck]] = TypeAdapter(Check)


class CatalogError(ValueError):
    """类型目录或类型文件不合法。"""


def builtin_tool_names() -> set[str]:
    from fractalclaw.tools.builtin import _BUILTIN_TOOLS

    return {tool_class.name for tool_class in _BUILTIN_TOOLS}


@dataclass
class DefaultCheck:
    """类型自带的验收条件模板。

    对每个以 `when_suffix` 结尾的产物展开一条，`{output}` 换成产物路径。
    """

    template: dict[str, Any]
    when_suffix: Optional[str] = None

    def expand(self, output: str) -> Optional[Union[ExistsCheck, MatchesCheck, CommandCheck]]:
        if self.when_suffix and not output.lower().endswith(self.when_suffix.lower()):
            return None
        filled = {
            key: value.replace("{output}", output) if isinstance(value, str) else value
            for key, value in self.template.items()
        }
        return _CHECK_ADAPTER.validate_python(filled)


@dataclass
class AgentType:
    id: str
    version: int
    protocol_version: int
    prompt_template: str
    tools: list[str]
    tier: str
    max_iterations: int = DEFAULT_MAX_ITERATIONS
    description: str = ""
    default_checks: list[DefaultCheck] = field(default_factory=list)
    # 命令执行授权：closed 不允许 bash；restricted 只允许白名单内的程序（不是沙箱）
    command_level: str = "closed"
    command_allowlist: tuple[str, ...] = DEFAULT_COMMAND_ALLOWLIST

    def default_checks_for(
        self, outputs: list[str]
    ) -> list[Union[ExistsCheck, MatchesCheck, CommandCheck]]:
        expanded = []
        for default in self.default_checks:
            for output in outputs:
                check = default.expand(output)
                if check is not None:
                    expanded.append(check)
        return expanded


@dataclass
class TypeCatalog:
    types: dict[str, AgentType]

    def ids(self) -> list[str]:
        return list(self.types)

    def get(self, type_id: str) -> AgentType:
        try:
            return self.types[type_id]
        except KeyError:
            raise CatalogError(f"类型目录中没有类型 {type_id!r}") from None


def load_catalog(directory: Union[str, Path]) -> TypeCatalog:
    directory = Path(directory)
    files = sorted(directory.glob("*.yaml")) if directory.is_dir() else []
    if not files:
        raise CatalogError(f"类型目录 {directory} 中没有类型文件")
    valid_tools = builtin_tool_names()
    types: dict[str, AgentType] = {}
    for path in files:
        agent_type = _load_type(path, valid_tools)
        types[agent_type.id] = agent_type
    return TypeCatalog(types=types)


def _load_type(path: Path, valid_tools: set[str]) -> AgentType:
    name = path.stem
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise CatalogError(f"类型文件 {path.name} 不是合法的 YAML：{exc}") from exc
    if not isinstance(raw, dict):
        raise CatalogError(f"类型文件 {path.name} 的内容必须是映射")

    missing = [key for key in REQUIRED_FIELDS if raw.get(key) in (None, "", [])]
    if missing:
        raise CatalogError(f"类型 {name} 缺少必填字段：{missing}")
    if raw["id"] != name:
        raise CatalogError(f"类型文件 {path.name} 的 id {raw['id']!r} 与文件名不一致")

    tools = raw["tools"]
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
        raise CatalogError(f"类型 {name} 的 tools 必须是工具名列表")
    unknown = [t for t in tools if t not in valid_tools]
    if unknown:
        raise CatalogError(f"类型 {name} 引用了不存在的工具：{unknown}")

    tier = raw["tier"]
    if tier not in TIERS:
        raise CatalogError(f"类型 {name} 的 tier {tier!r} 不合法，合法取值为 {', '.join(TIERS)}")

    max_iterations = raw.get("max_iterations", DEFAULT_MAX_ITERATIONS)
    valid_count = isinstance(max_iterations, int) and not isinstance(max_iterations, bool)
    if not valid_count or max_iterations < 1:
        raise CatalogError(f"类型 {name} 的 max_iterations 必须是正整数")

    command_level = raw.get("command_level", "closed")
    if command_level not in COMMAND_LEVELS:
        raise CatalogError(
            f"类型 {name} 的 command_level {command_level!r} 不合法，"
            f"合法取值为 {', '.join(COMMAND_LEVELS)}"
        )
    allowlist = raw.get("command_allowlist", list(DEFAULT_COMMAND_ALLOWLIST))
    if (
        not isinstance(allowlist, list)
        or not allowlist
        or not all(isinstance(item, str) and item for item in allowlist)
    ):
        raise CatalogError(f"类型 {name} 的 command_allowlist 必须是非空的程序名列表")
    if "bash" in tools and command_level == "closed":
        raise CatalogError(
            f"类型 {name} 的工具列表含 bash，但 command_level 是 closed："
            "请声明 command_level: restricted"
        )

    defaults = []
    for item in raw.get("default_checks") or []:
        if not isinstance(item, dict):
            raise CatalogError(f"类型 {name} 的 default_checks 每项必须是映射")
        template = dict(item)
        when_suffix = template.pop("when_suffix", None)
        default = DefaultCheck(template=template, when_suffix=when_suffix)
        try:
            default.expand("probe" + (when_suffix or ""))
        except ValidationError as exc:
            raise CatalogError(f"类型 {name} 的默认验收条件不合法：{exc}") from exc
        defaults.append(default)

    return AgentType(
        id=name,
        version=int(raw["version"]),
        protocol_version=int(raw["protocol_version"]),
        prompt_template=str(raw["prompt_template"]),
        tools=list(tools),
        tier=tier,
        max_iterations=max_iterations,
        description=str(raw["description"]),
        default_checks=defaults,
        command_level=command_level,
        command_allowlist=tuple(allowlist),
    )
