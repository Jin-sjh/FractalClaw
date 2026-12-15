"""规划协议：计划结构与代码校验（planning-protocol 规格）。"""

import json

import pytest

from fractalclaw.orchestration.protocol import (
    CommandCheck,
    ExistsCheck,
    parse_and_validate,
)

TYPES = {"code_write", "code_modify", "research", "generic"}
ALLOW = ["python", "pytest"]


def subtask(id_, outputs, depends_on=(), type_="code_write", checks=None):
    return {
        "id": id_,
        "type": type_,
        "goal": f"goal of {id_}",
        "depends_on": list(depends_on),
        "outputs": list(outputs),
        "checks": checks
        if checks is not None
        else [{"kind": "matches", "path": outputs[0], "pattern": "def "}],
    }


def plan(*subtasks, contract="contract"):
    return json.dumps(
        {"protocol_version": 1, "interface_contract": contract, "subtasks": list(subtasks)}
    )


def validate(text):
    return parse_and_validate(text, TYPES, ALLOW)


def joined(result):
    return "\n".join(result.errors)


class TestValidPlan:
    def test_valid_plan_passes(self):
        result = validate(plan(subtask("a", ["a.py"]), subtask("b", ["b.py"], depends_on=["a"])))
        assert result.ok, result.errors
        assert [s.id for s in result.plan.subtasks] == ["a", "b"]
        assert result.plan.interface_contract == "contract"

    def test_exists_check_added_for_every_output(self):
        result = validate(plan(subtask("a", ["a.py", "b.json"])))
        checks = result.plan.subtasks[0].all_checks()
        exists = [c.path for c in checks if isinstance(c, ExistsCheck)]
        assert exists == ["a.py", "b.json"]

    def test_command_check_default_timeout(self):
        checks = [{"kind": "command", "command": "python -c 'print(1)'"}]
        result = validate(plan(subtask("a", ["a.py"], checks=checks)))
        assert result.ok, result.errors
        check = result.plan.subtasks[0].checks[0]
        assert isinstance(check, CommandCheck) and check.timeout > 0

    def test_dependent_subtasks_may_share_output(self):
        result = validate(
            plan(subtask("a", ["app.py"]), subtask("b", ["app.py"], depends_on=["a"]))
        )
        assert result.ok, result.errors

    def test_transitive_dependency_may_share_output(self):
        result = validate(plan(
            subtask("a", ["app.py"]),
            subtask("b", ["b.py"], depends_on=["a"]),
            subtask("c", ["app.py"], depends_on=["b"]),
        ))
        assert result.ok, result.errors

    def test_json_inside_code_fence_is_accepted(self):
        text = "```json\n" + plan(subtask("a", ["a.py"])) + "\n```"
        assert validate(text).ok


class TestStructureErrors:
    @pytest.mark.parametrize("text", ["", "   ", None])
    def test_empty_content(self, text):
        result = validate(text)
        assert not result.ok
        assert "为空" in joined(result)

    def test_not_json(self):
        result = validate("I think we should split this into two tasks.")
        assert not result.ok
        assert "JSON" in joined(result)

    def test_missing_field(self):
        broken = json.loads(plan(subtask("a", ["a.py"])))
        del broken["subtasks"][0]["outputs"]
        result = validate(json.dumps(broken))
        assert not result.ok
        assert "outputs" in joined(result)

    def test_no_subtasks(self):
        result = validate(plan())
        assert not result.ok

    def test_duplicate_ids(self):
        result = validate(plan(subtask("a", ["a.py"]), subtask("a", ["b.py"])))
        assert not result.ok
        assert "a" in joined(result)


class TestRules:
    def test_unknown_type(self):
        result = validate(plan(subtask("a", ["a.py"], type_="deploy")))
        assert not result.ok
        assert "deploy" in joined(result) and "a" in joined(result)

    def test_dependency_cycle(self):
        result = validate(plan(
            subtask("a", ["a.py"], depends_on=["b"]),
            subtask("b", ["b.py"], depends_on=["a"]),
        ))
        assert not result.ok
        assert "环" in joined(result)

    def test_self_dependency_is_cycle(self):
        result = validate(plan(subtask("a", ["a.py"], depends_on=["a"])))
        assert not result.ok
        assert "环" in joined(result)

    def test_unknown_dependency(self):
        result = validate(plan(subtask("a", ["a.py"], depends_on=["zzz"])))
        assert not result.ok
        assert "zzz" in joined(result)

    def test_independent_outputs_overlap(self):
        result = validate(plan(subtask("a", ["src/app.py"]), subtask("b", ["src/app.py"])))
        assert not result.ok
        message = joined(result)
        assert "src/app.py" in message and "a" in message and "b" in message

    def test_overlap_detected_after_path_normalization(self):
        result = validate(plan(subtask("a", ["src/app.py"]), subtask("b", ["./src//app.py"])))
        assert not result.ok

    def test_siblings_under_common_parent_overlap(self):
        result = validate(plan(
            subtask("root", ["r.py"]),
            subtask("a", ["x.py"], depends_on=["root"]),
            subtask("b", ["x.py"], depends_on=["root"]),
        ))
        assert not result.ok

    def test_only_exists_checks(self):
        checks = [{"kind": "exists", "path": "a.py"}]
        result = validate(plan(subtask("a", ["a.py"], checks=checks)))
        assert not result.ok
        assert "a" in joined(result)

    def test_no_checks(self):
        result = validate(plan(subtask("a", ["a.py"], checks=[])))
        assert not result.ok

    @pytest.mark.parametrize("path", ["/etc/passwd", "../outside.py", "C:/x.py", "a/../../b.py"])
    def test_output_outside_workspace(self, path):
        result = validate(plan(subtask("a", [path], checks=[
            {"kind": "command", "command": "python -c 'print(1)'"},
        ])))
        assert not result.ok
        assert path in joined(result)

    def test_check_path_outside_workspace(self):
        checks = [{"kind": "matches", "path": "../a.py", "pattern": "x"}]
        result = validate(plan(subtask("a", ["a.py"], checks=checks)))
        assert not result.ok

    def test_bad_regex(self):
        checks = [{"kind": "matches", "path": "a.py", "pattern": "([unclosed"}]
        result = validate(plan(subtask("a", ["a.py"], checks=checks)))
        assert not result.ok
        assert "正则" in joined(result)

    @pytest.mark.parametrize("command", ["rm -rf .", "bash -c 'ls'", "curl http://x", ""])
    def test_command_not_in_allowlist(self, command):
        checks = [{"kind": "command", "command": command}]
        result = validate(plan(subtask("a", ["a.py"], checks=checks)))
        assert not result.ok

    def test_unparseable_command(self):
        checks = [{"kind": "command", "command": "python -c 'unclosed"}]
        result = validate(plan(subtask("a", ["a.py"], checks=checks)))
        assert not result.ok

    def test_allowlisted_executable_with_path_or_suffix(self):
        checks = [{"kind": "command", "command": "pytest.exe -q"}]
        assert validate(plan(subtask("a", ["a.py"], checks=checks))).ok

    def test_all_errors_reported_together(self):
        result = validate(plan(
            subtask("a", ["a.py"], type_="deploy"),
            subtask("b", ["b.py"], depends_on=["zzz"]),
        ))
        assert not result.ok
        assert len(result.errors) >= 2


class TestPythonSnippetSyntax:
    """验收命令 `python -c` 的代码在计划阶段编译检查（I-009）。"""

    def _cmd(self, command):
        return plan(subtask("slug", ["slug.py"], checks=[
            {"kind": "matches", "path": "slug.py", "pattern": "def "},
            {"kind": "command", "command": command},
        ]))

    def test_single_line_try_except_is_rejected(self):
        bad = (
            'python -c "import slug; try: slug.slugify(\'x\', max_len=0); '
            "raise AssertionError('expected ValueError'); except ValueError: pass\""
        )
        result = validate(self._cmd(bad))
        assert result.plan is None
        assert "语法错误" in joined(result)
        assert "slug" in joined(result)

    def test_multiline_try_except_passes(self):
        good = (
            "python -c \"import slug\n"
            "try:\n    slug.slugify('x', max_len=0)\n"
            "except ValueError:\n    pass\n"
            "else:\n    raise AssertionError('x')\""
        )
        assert validate(self._cmd(good)).plan is not None

    def test_valid_one_liner_passes(self):
        one_liner = 'python -c "import slug; assert slug.slugify(\'a\') == \'a\'"'
        assert validate(self._cmd(one_liner)).plan is not None

    def test_non_python_command_is_not_compiled(self):
        assert validate(self._cmd("pytest -q tests/")).plan is not None

    def test_null_byte_in_snippet_is_reported_not_raised(self):
        # 不应在校验中抛出 ValueError（compile 对空字节会抛 ValueError）
        result = validate(self._cmd('python -c "x = 1\x00"'))
        assert result.plan is None
        assert "语法错误" in joined(result)
