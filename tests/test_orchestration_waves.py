"""v2 派发：波次、执行者工作区、任务说明与节点报告（planning-protocol 规格）。"""

from fractalclaw.agent.harness_config import HarnessConfig
from fractalclaw.llm.engine import MessageRole
from tests.fakes import text, tool_call
from tests.v2_helpers import (
    SMALL,
    RoutedProvider,
    context,
    make_orchestrator,
    make_root,
    plan_text,
    subtask,
    user_text,
    writes,
)

FAIL = [text("I could not do it")] * 10


def overlaps(intervals):
    spans = sorted((s, e) for marker, s, e in intervals if marker)
    return any(spans[i + 1][0] < spans[i][1] for i in range(len(spans) - 1))


class TestWaves:
    async def test_downstream_sees_upstream_outputs(self, tmp_path):
        strong = RoutedProvider(default=[plan_text(
            subtask("a", ["a.py"]),
            subtask("b", ["b.py"], depends_on=("a",)),
        )])
        small = RoutedProvider({
            "GOAL-A": writes("a.py", "# ok-a"),
            "GOAL-B": writes("b.py", "# ok-b"),
        })
        agent = make_root(strong, tmp_path / "ws")
        orch = make_orchestrator(agent, small)

        result = await orch.run(context())

        assert result.success, result.error
        b_workspace = orch.outcomes["b"].attempts[0].workspace
        assert (b_workspace / "a.py").read_text(encoding="utf-8") == "# ok-a"
        assert "a.py" in user_text(small.calls[1])

    async def test_max_parallel_one_runs_one_at_a_time(self, tmp_path):
        strong = RoutedProvider(default=[plan_text(subtask("a", ["a.py"]), subtask("b", ["b.py"]))])
        small = RoutedProvider(
            {"GOAL-A": writes("a.py", "ok-a"), "GOAL-B": writes("b.py", "ok-b")}, delay=0.05
        )
        harness = HarnessConfig(
            protocol="v2", max_parallel=1, models={"strong": None, "small": SMALL}
        )
        agent = make_root(strong, tmp_path / "ws", harness=harness)
        assert (await make_orchestrator(agent, small).run(context())).success
        assert not overlaps(small.intervals)

    async def test_max_parallel_two_runs_concurrently(self, tmp_path):
        strong = RoutedProvider(default=[plan_text(subtask("a", ["a.py"]), subtask("b", ["b.py"]))])
        small = RoutedProvider(
            {"GOAL-A": writes("a.py", "ok-a"), "GOAL-B": writes("b.py", "ok-b")}, delay=0.05
        )
        harness = HarnessConfig(
            protocol="v2", max_parallel=2, models={"strong": None, "small": SMALL}
        )
        agent = make_root(strong, tmp_path / "ws", harness=harness)
        assert (await make_orchestrator(agent, small).run(context())).success
        assert overlaps(small.intervals)

    async def test_upstream_failure_skips_downstream(self, tmp_path):
        strong = RoutedProvider(
            {"GOAL-A": FAIL},
            default=[plan_text(subtask("a", ["a.py"]), subtask("b", ["b.py"], depends_on=("a",)))],
        )
        small = RoutedProvider({"GOAL-A": FAIL, "GOAL-B": writes("b.py", "ok-b")})
        agent = make_root(strong, tmp_path / "ws")
        orch = make_orchestrator(agent, small)

        result = await orch.run(context())

        assert not result.success
        assert orch.outcomes["a"].status == "failed"
        assert orch.outcomes["b"].status == "skipped"
        assert orch.outcomes["b"].attempts == []
        assert "a" in result.error and "b" in result.error
        assert not any("GOAL-B" in user_text(c) for c in small.calls)


class TestAttemptWorkspace:
    async def test_snapshot_of_root_without_framework_dirs_plus_contract(self, tmp_path):
        ws = tmp_path / "ws"
        strong = RoutedProvider(default=[plan_text(subtask("a", ["a.py"]), contract="SHARED-API")])
        small = RoutedProvider({"GOAL-A": writes("a.py", "ok-a")})
        agent = make_root(strong, ws)
        (ws / "data").mkdir()
        (ws / "data" / "input.csv").write_text("x,y", encoding="utf-8")
        (ws / ".monitor").mkdir()
        (ws / ".monitor" / "t1_events.jsonl").write_text("{}", encoding="utf-8")
        orch = make_orchestrator(agent, small)

        await orch.run(context())

        attempt_ws = orch.outcomes["a"].attempts[0].workspace
        assert (attempt_ws / "data" / "input.csv").read_text(encoding="utf-8") == "x,y"
        assert not (attempt_ws / ".monitor").exists()
        assert "SHARED-API" in (attempt_ws / "CONTRACT.md").read_text(encoding="utf-8")
        assert not str(attempt_ws).startswith(str(ws / "data"))


class TestBrief:
    async def test_brief_rendered_by_code_without_extra_calls(self, tmp_path):
        checks = [
            {"kind": "matches", "path": "a.py", "pattern": "ok-a"},
            {"kind": "command", "command": "python -c \"import a\""},
        ]
        strong = RoutedProvider(default=[plan_text(
            subtask("a", ["a.py"], checks=checks), subtask("b", ["b.py"]), contract="SHARED-API"
        )])
        small = RoutedProvider(
            {"GOAL-A": writes("a.py", "ok_a = 'ok-a'"), "GOAL-B": writes("b.py", "ok-b")}
        )
        agent = make_root(strong, tmp_path / "ws")

        await make_orchestrator(agent, small).run(context())

        assert strong.call_count == 1  # 只有规划请求
        brief = next(user_text(c) for c in small.calls if "GOAL-A" in user_text(c))
        for piece in ("GOAL-A", "a.py", "ok-a", 'python -c "import a"', "SHARED-API"):
            assert piece in brief
        first_call_a = next(c for c in small.calls if "GOAL-A" in user_text(c))
        assert len([m for m in first_call_a if m.role == MessageRole.USER]) == 1


class TestNodeReport:
    async def test_report_reflects_iteration_limit(self, tmp_path):
        from fractalclaw.orchestration.catalog import load_catalog
        from tests.v2_helpers import REPO_CONFIGS

        catalog = load_catalog(REPO_CONFIGS / "agent_types")
        for type_id in catalog.ids():
            catalog.get(type_id).max_iterations = 2
        looping = [tool_call("find_files", {"pattern": f"*{i}*"}) for i in range(40)]
        strong = RoutedProvider({"GOAL-A": looping}, default=[plan_text(subtask("a", ["a.py"]))])
        small = RoutedProvider({"GOAL-A": looping})
        agent = make_root(strong, tmp_path / "ws")
        orch = make_orchestrator(agent, small, catalog=catalog)

        await orch.run(context())

        report = orch.outcomes["a"].attempts[0].report
        assert report["status"] != "completed"
        assert report["blocked_reason"] == "达到迭代上限"
        assert report["outputs_present"] == []

    async def test_report_completed(self, tmp_path):
        strong = RoutedProvider(default=[plan_text(subtask("a", ["a.py"]))])
        small = RoutedProvider({"GOAL-A": writes("a.py", "ok-a", final="wrote a.py")})
        agent = make_root(strong, tmp_path / "ws")
        orch = make_orchestrator(agent, small)
        await orch.run(context())
        report = orch.outcomes["a"].attempts[0].report
        assert report["status"] == "completed"
        assert report["outputs_present"] == ["a.py"]
        assert report["conclusion"] == "wrote a.py"
        assert report["blocked_reason"] is None
