"""类型目录（agent-type-catalog 规格）。"""

from pathlib import Path

import pytest

from fractalclaw.orchestration.catalog import (
    CatalogError,
    TypeCatalog,
    load_catalog,
)
from fractalclaw.orchestration.protocol import CommandCheck

REPO_TYPES = Path(__file__).parent.parent / "configs" / "agent_types"

VALID = """\
id: {id}
version: 1
protocol_version: 1
description: 测试用类型
prompt_template: |
  你是执行者。
tools: [read, write]
tier: small
"""


def write_type(directory: Path, name: str, text: str) -> None:
    (directory / f"{name}.yaml").write_text(text, encoding="utf-8")


class TestBuiltinCatalog:
    def test_four_types(self):
        catalog = load_catalog(REPO_TYPES)
        assert isinstance(catalog, TypeCatalog)
        assert set(catalog.ids()) == {"code_write", "code_modify", "research", "generic"}

    def test_tools_and_tiers(self):
        catalog = load_catalog(REPO_TYPES)
        assert catalog.get("research").tools == ["read", "write", "search", "find_files"]
        assert catalog.get("code_write").tools == ["read", "write", "edit", "bash", "find_files"]
        assert catalog.get("code_write").tier == "small"
        assert catalog.get("generic").tier == "strong"
        generic_tools = set(catalog.get("generic").tools)
        for type_id in ("code_write", "code_modify", "research"):
            assert set(catalog.get(type_id).tools) <= generic_tools

    def test_max_iterations_default_twenty(self):
        catalog = load_catalog(REPO_TYPES)
        assert all(catalog.get(t).max_iterations == 20 for t in catalog.ids())

    def test_prompt_templates_not_empty(self):
        catalog = load_catalog(REPO_TYPES)
        assert all(catalog.get(t).prompt_template.strip() for t in catalog.ids())

    def test_research_adds_json_parse_check_for_json_outputs(self):
        research = load_catalog(REPO_TYPES).get("research")
        checks = research.default_checks_for(["upgrade.json", "notes.md"])
        assert len(checks) == 1
        assert isinstance(checks[0], CommandCheck)
        assert "upgrade.json" in checks[0].command

    def test_code_write_has_no_default_checks(self):
        assert load_catalog(REPO_TYPES).get("code_write").default_checks_for(["a.py"]) == []


class TestCatalogErrors:
    def test_missing_field(self, tmp_path):
        write_type(tmp_path, "x", VALID.format(id="x").replace("tier: small\n", ""))
        with pytest.raises(CatalogError) as excinfo:
            load_catalog(tmp_path)
        assert "x" in str(excinfo.value) and "tier" in str(excinfo.value)

    def test_unknown_tool(self, tmp_path):
        write_type(tmp_path, "x", VALID.format(id="x").replace("[read, write]", "[read, teleport]"))
        with pytest.raises(CatalogError) as excinfo:
            load_catalog(tmp_path)
        assert "x" in str(excinfo.value) and "teleport" in str(excinfo.value)

    def test_bad_tier(self, tmp_path):
        write_type(tmp_path, "x", VALID.format(id="x").replace("tier: small", "tier: huge"))
        with pytest.raises(CatalogError):
            load_catalog(tmp_path)

    def test_id_must_match_filename(self, tmp_path):
        write_type(tmp_path, "x", VALID.format(id="y"))
        with pytest.raises(CatalogError):
            load_catalog(tmp_path)

    def test_empty_directory(self, tmp_path):
        with pytest.raises(CatalogError):
            load_catalog(tmp_path)

    def test_bad_default_check(self, tmp_path):
        text = VALID.format(id="x") + "default_checks:\n  - kind: teleport\n"
        write_type(tmp_path, "x", text)
        with pytest.raises(CatalogError):
            load_catalog(tmp_path)

    def test_custom_max_iterations(self, tmp_path):
        write_type(tmp_path, "x", VALID.format(id="x") + "max_iterations: 7\n")
        assert load_catalog(tmp_path).get("x").max_iterations == 7


class TestCommandAuthorization:
    def test_builtin_levels(self):
        catalog = load_catalog(REPO_TYPES)
        for type_id in ("code_write", "code_modify", "generic"):
            t = catalog.get(type_id)
            assert t.command_level == "restricted"
            assert t.command_allowlist == ("python",)
        assert catalog.get("research").command_level == "closed"

    def test_bash_without_level_is_contradiction(self, tmp_path):
        write_type(tmp_path, "x", VALID.format(id="x").replace("[read, write]", "[read, bash]"))
        with pytest.raises(CatalogError) as excinfo:
            load_catalog(tmp_path)
        assert "x" in str(excinfo.value) and "command_level" in str(excinfo.value)

    def test_bad_level(self, tmp_path):
        write_type(tmp_path, "x", VALID.format(id="x") + "command_level: open\n")
        with pytest.raises(CatalogError):
            load_catalog(tmp_path)

    def test_custom_allowlist(self, tmp_path):
        text = VALID.format(id="x").replace("[read, write]", "[read, bash]")
        extra = "command_level: restricted\ncommand_allowlist: [python, pytest]\n"
        write_type(tmp_path, "x", text + extra)
        assert load_catalog(tmp_path).get("x").command_allowlist == ("python", "pytest")

    def test_bad_allowlist(self, tmp_path):
        write_type(tmp_path, "x", VALID.format(id="x") + "command_allowlist: []\n")
        with pytest.raises(CatalogError):
            load_catalog(tmp_path)
