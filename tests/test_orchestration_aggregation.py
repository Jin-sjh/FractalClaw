"""v2 聚合与运行结果（artifact-aggregation 规格）。"""

import time

import pytest

from fractalclaw.monitor.events import EventCollector, EventType, set_event_collector
from fractalclaw.orchestration.orchestrator import Attempt, SubtaskOutcome
from fractalclaw.orchestration.protocol import Subtask
from fractalclaw.orchestration.verify import CheckResult, VerificationResult
from tests.fakes import text, tool_call
from tests.v2_helpers import (
    RoutedProvider,
    context,
    make_orchestrator,
    make_root,
    plan_text,
    subtask,
    writes,
)

NO_FILE = [text("done")]


@pytest.fixture
def collector(tmp_path):
    c = EventCollector(tmp_path)
    c.set_task("t1")
    set_event_collector(c)
    yield c
    set_event_collector(None)


async def run(strong_routes, small_routes, *subtasks, tmp_path, patch=None):
    strong = RoutedProvider(strong_routes, default=[plan_text(*subtasks)])
    small = RoutedProvider(small_routes)
    agent = make_root(strong, tmp_path / "ws")
    if patch:
        patch(agent)
    orch = make_orchestrator(agent, small)
    result = await orch.run(context())
    return orch, result, tmp_path / "ws"


class TestOnlyDeclaredPassingOutputs:
    async def test_undeclared_file_not_merged(self, tmp_path):
        script = [
            tool_call("write", {"file_path": "scratch.txt", "content": "junk"}),
            *writes("deps.py", "ok-a"),
        ]
        _, result, ws = await run(
            {}, {"GOAL-A": script}, subtask("a", ["deps.py"]), tmp_path=tmp_path
        )
        assert result.success
        assert (ws / "deps.py").read_text(encoding="utf-8") == "ok-a"
        assert not (ws / "scratch.txt").exists()
        assert not (ws / "CONTRACT.md").exists()

    async def test_failed_subtask_not_merged(self, tmp_path):
        wrong = writes("deps.py", "wrong")
        _, result, ws = await run(
            {"GOAL-A": wrong * 2},
            {"GOAL-A": wrong * 2},
            subtask("a", ["deps.py"]),
            tmp_path=tmp_path,
        )
        assert not result.success
        assert not (ws / "deps.py").exists()

    async def test_passing_attempt_version_is_used(self, tmp_path):
        orch, result, ws = await run(
            {"GOAL-A": writes("deps.py", "# ok-a from strong")},
            {"GOAL-A": writes("deps.py", "wrong") * 2},
            subtask("a", ["deps.py"]),
            tmp_path=tmp_path,
        )
        assert result.success
        assert orch.outcomes["a"].passed_attempt.level == "escalate"
        assert (ws / "deps.py").read_text(encoding="utf-8") == "# ok-a from strong"


class TestDependencyOrder:
    async def test_downstream_overwrites_upstream(self, tmp_path):
        checks_a = [{"kind": "matches", "path": "src/app.py", "pattern": "version-a"}]
        checks_b = [{"kind": "matches", "path": "src/app.py", "pattern": "version-b"}]
        _, result, ws = await run(
            {},
            {
                "GOAL-A": writes("src/app.py", "version-a"),
                "GOAL-B": writes("src/app.py", "version-a\nversion-b"),
            },
            subtask("a", ["src/app.py"], checks=checks_a),
            subtask("b", ["src/app.py"], depends_on=("a",), checks=checks_b),
            tmp_path=tmp_path,
        )
        assert result.success
        assert (ws / "src" / "app.py").read_text(encoding="utf-8") == "version-a\nversion-b"

    def test_same_wave_overlap_keeps_first_and_reports(self, tmp_path, collector):
        agent = make_root(RoutedProvider(), tmp_path / "ws")
        orch = make_orchestrator(agent, RoutedProvider())
        outcomes = []
        for index, name in enumerate(["first", "second"]):
            attempt_ws = tmp_path / name
            attempt_ws.mkdir()
            (attempt_ws / "same.py").write_text(name, encoding="utf-8")
            sub = Subtask(id=name, type="code_write", goal="g", outputs=["same.py"], checks=[])
            attempt = Attempt(
                subtask_id=name, number=1, level="initial", type_id="code_write",
                tier="small", model_id="m", workspace=attempt_ws,
                verification=VerificationResult([CheckResult("c", True, "ok")]),
            )
            outcome = SubtaskOutcome(subtask=sub, status="passed", attempts=[attempt])
            outcome.finished_at = time.monotonic() + index
            outcomes.append(outcome)

        orch._aggregate(list(reversed(outcomes)))

        assert (tmp_path / "ws" / "same.py").read_text(encoding="utf-8") == "first"
        collector.stop()
        violations = [
            e for e in collector.read_events("t1") if e.event_type is EventType.PROTOCOL_VIOLATION
        ]
        assert len(violations) == 1
        assert violations[0].metadata["kept"] == "first"
        assert violations[0].metadata["dropped"] == "second"


class TestRunResult:
    async def test_all_passed_is_success(self, tmp_path):
        _, result, ws = await run(
            {},
            {"GOAL-A": writes("a.py", "ok-a"), "GOAL-B": writes("b.py", "ok-b")},
            subtask("a", ["a.py"]),
            subtask("b", ["b.py"]),
            tmp_path=tmp_path,
        )
        assert result.success and result.error is None
        assert (ws / "a.py").exists() and (ws / "b.py").exists()
        assert result.metadata["execution_mode"] == "v2"

    async def test_failure_lists_failed_and_skipped(self, tmp_path):
        _, result, _ = await run(
            {"GOAL-A": NO_FILE * 5},
            {"GOAL-A": NO_FILE * 5},
            subtask("a", ["a.py"]),
            subtask("b", ["b.py"], depends_on=("a",)),
            tmp_path=tmp_path,
        )
        assert not result.success
        assert "未通过验收的子任务：a" in result.error
        assert "因上游失败而跳过的子任务：b" in result.error

    async def test_legacy_aggregation_not_called(self, tmp_path):
        def patch(agent):
            def boom(*a, **k):
                raise AssertionError("legacy aggregation must not run")

            agent._aggregate_child_outputs = boom

        _, result, _ = await run(
            {},
            {"GOAL-A": writes("a.py", "ok-a")},
            subtask("a", ["a.py"]),
            tmp_path=tmp_path,
            patch=patch,
        )
        assert result.success
