"""按修正后的任务集重新评分已保存的结果（experiments/harness/rescore.py）。"""

import copy

import pytest
import yaml

from experiments.harness import taskset
from experiments.harness.rescore import changed_outcomes, rescore


def _taskset(tmp_path, checks):
    data = {
        "name": "t",
        "tasks": [{"id": "t1", "split": "dev", "category": "project",
                   "task": "do it", "checks": checks}],
    }
    path = tmp_path / "tasks.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def _source(workspace, **overrides):
    run = {
        "group": "A", "task_id": "t1", "run_id": "r", "success": False,
        "agent_success": True, "run_status": "completed", "checks": [],
        "cost": 0.1, "calls": 1, "input_tokens": 0, "output_tokens": 0,
        "unknown_cost_calls": 0, "duration": 1.0, "error": None,
        "workspace": str(workspace), "events_file": "missing/events.jsonl",
        "v2": None, "run_class": None,
    }
    run.update(overrides)
    return {"created_at": "x", "results": [run], "metrics": {}, "gates": []}


def test_fixed_check_turns_failure_into_success(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "slug.py").write_text("def slugify(): pass\n", encoding="utf-8")
    tasks = _taskset(tmp_path, [{"file": "slug.py", "pattern": "def slugify"}])
    source = _source(ws)
    before = copy.deepcopy(source)

    out = rescore(source, tasks)

    assert out["results"][0]["success"] is True
    assert source == before  # 原始结果不被修改
    assert changed_outcomes(source, out) == [("A", "t1", False, True)]


def test_failing_check_stays_failure(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    tasks = _taskset(tmp_path, [{"file": "missing.py"}])
    out = rescore(_source(ws), tasks)
    assert out["results"][0]["success"] is False
    assert changed_outcomes(_source(ws), out) == []


def test_stopped_run_stays_failure_even_if_checks_pass(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("x", encoding="utf-8")
    tasks = _taskset(tmp_path, [{"file": "a.py"}])
    out = rescore(_source(ws, run_status="budget_exceeded"), tasks)
    assert out["results"][0]["success"] is False


def test_environment_error_makes_run_invalid(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(taskset, "_run_command", lambda argv, workdir, timeout: (3221225794, ""))
    tasks = _taskset(tmp_path, [{"command": "python -c 'pass'"}])
    out = rescore(_source(ws, success=True), tasks)
    assert out["results"][0]["success"] is False
    assert out["results"][0]["environment_error"] is True


def test_metrics_and_gates_are_recomputed(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("x", encoding="utf-8")
    tasks = _taskset(tmp_path, [{"file": "a.py"}])
    out = rescore(_source(ws), tasks)
    assert out["metrics"]["A"]["successes"] == 1
    assert out["metrics"]["A"]["tasks"] == 1


def test_missing_task_is_reported(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    tasks = _taskset(tmp_path, [{"file": "a.py"}])
    source = _source(ws)
    source["results"][0]["task_id"] = "nope"
    with pytest.raises(KeyError, match="nope"):
        rescore(source, tasks)
