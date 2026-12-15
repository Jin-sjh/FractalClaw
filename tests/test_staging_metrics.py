"""指标按运行分类分开统计（agent-staging 规格：暂存与已转正的结果不合并）。"""

from experiments.harness.metrics import collect_run_class, row_name, summarize_groups
from experiments.harness.runner import TaskRunResult


def spawned(source):
    return {"event_type": "agent_spawned", "metadata": {"source": source} if source else {}}


def result(group, run_class, success, cost):
    return TaskRunResult(
        group=group,
        task_id="t",
        run_id=None,
        success=success,
        agent_success=None,
        run_status="completed",
        cost=cost,
        run_class=run_class,
    )


def test_staged_run_is_classified_staged():
    assert collect_run_class([spawned("generated"), spawned("staged")]) == "staged"


def test_promoted_only_is_promoted():
    assert collect_run_class([spawned("promoted"), spawned("builtin")]) == "promoted"


def test_builtin_or_generated_only_has_no_class():
    assert collect_run_class([spawned("builtin"), spawned(None)]) is None


def test_old_events_without_source_count_as_generated():
    assert collect_run_class([{"event_type": "agent_spawned", "metadata": {}}]) is None


def test_row_name_suffix_only_when_classified():
    assert row_name("A", None) == "A"
    assert row_name("A", "staged") == "A/staged"


def test_staged_and_plain_runs_are_not_merged():
    summary = summarize_groups(
        [
            result("A", None, True, 0.10),
            result("A", None, False, 0.10),
            result("A", "staged", True, 0.05),
        ]
    )
    assert summary["A"]["tasks"] == 2 and summary["A"]["successes"] == 1
    assert summary["A/staged"]["tasks"] == 1 and summary["A/staged"]["successes"] == 1
    assert summary["A/staged"]["total_cost"] == 0.05


def test_old_result_without_run_class_still_summarizes():
    old = TaskRunResult(
        group="B",
        task_id="t",
        run_id=None,
        success=True,
        agent_success=None,
        run_status="completed",
    )
    assert "B" in summarize_groups([old])
