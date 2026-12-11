"""用量汇总命令（execution-trace 规格"用量汇总命令"）。"""

import json

from fractalclaw.monitor import trace_cli


def _llm(agent_id, name, tokens_in, tokens_out, cost, duration=1.0, parent=None):
    return {
        "event_type": "llm_call",
        "task_id": "t1",
        "agent_id": agent_id,
        "agent_name": name,
        "parent_agent_id": parent,
        "success": True,
        "span_id": f"s_{agent_id}_{tokens_in}",
        "metadata": {
            "model": "m",
            "input_tokens": tokens_in,
            "output_tokens": tokens_out,
            "cost": cost,
            "cost_known": cost is not None,
            "duration": duration,
        },
    }


def _write(path, events):
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    return path


class TestSummary:
    def test_nodes_and_totals(self, tmp_path, capsys):
        events = [_llm("root", "Root", 100, 10, 0.01) for _ in range(2)] + [
            _llm("child", "Child", 200, 20, 0.02, parent="root") for _ in range(3)
        ]
        path = _write(tmp_path / "t1_events.jsonl", events)

        summary = trace_cli.summarize(trace_cli.load_events(path))
        root, child, totals = summary["nodes"]["root"], summary["nodes"]["child"], summary["totals"]
        assert (root["calls"], child["calls"], totals["calls"]) == (2, 3, 5)
        assert totals["input_tokens"] == root["input_tokens"] + child["input_tokens"] == 800
        assert totals["output_tokens"] == 80
        assert abs(totals["cost"] - (root["cost"] + child["cost"])) < 1e-9
        assert abs(totals["duration"] - 5.0) < 1e-9

        assert trace_cli.main(["summary", str(path)]) == 0
        out = capsys.readouterr().out
        assert "Root" in out and "Child" in out and "合计" in out

    def test_unknown_cost_is_marked(self, tmp_path):
        path = _write(
            tmp_path / "t1_events.jsonl",
            [_llm("root", "Root", 1, 1, None), _llm("root", "Root", 1, 1, 0.5)],
        )
        summary = trace_cli.summarize(trace_cli.load_events(path))
        assert summary["totals"]["unknown_cost_calls"] == 1
        assert summary["totals"]["cost"] == 0.5

    def test_old_event_file(self, tmp_path, capsys):
        old = {
            "event_type": "tool_called",
            "task_id": "t1",
            "agent_id": "a",
            "agent_name": "A",
            "metadata": {},
        }
        path = _write(tmp_path / "t1_events.jsonl", [old, {"event_type": "task_completed"}])

        assert trace_cli.main(["summary", str(path)]) == 0
        out = capsys.readouterr().out
        assert "未知" in out

    def test_task_id_resolves_under_workspace_root(self, tmp_path, capsys):
        monitor = tmp_path / ".monitor"
        monitor.mkdir()
        _write(monitor / "t1_events.jsonl", [_llm("root", "Root", 1, 1, 0.1)])
        assert trace_cli.main(["summary", "t1", "--workspace-root", str(tmp_path)]) == 0
        assert "Root" in capsys.readouterr().out

    def test_missing_file(self, tmp_path, capsys):
        assert trace_cli.main(["summary", str(tmp_path / "nope.jsonl")]) != 0


def _node(agent_id, name, success, reason=None, error=None, parent=None, ts="2026-12-10T00:00:00"):
    return {
        "event_type": "node_finished",
        "task_id": "t1",
        "agent_id": agent_id,
        "agent_name": name,
        "parent_agent_id": parent,
        "success": success,
        "timestamp": ts,
        "metadata": {
            "termination_reason": reason,
            "error": error,
            "run_status": "completed" if success else "failed",
        },
    }


def _finished(status, calls=0, tokens=(0, 0), cost=0.0, elapsed=1.0):
    return {
        "event_type": "run_finished",
        "task_id": "t1",
        "success": status == "completed",
        "metadata": {
            "run_status": status,
            "elapsed": elapsed,
            "totals": {
                "calls": calls,
                "input_tokens": tokens[0],
                "output_tokens": tokens[1],
                "cost": cost,
            },
        },
    }


class TestChain:
    def test_child_failure_then_root(self, tmp_path, capsys):
        events = [
            _node("ok", "Helper", True, "answered", parent="root", ts="2026-12-10T00:00:01"),
            _node(
                "leaf",
                "Writer",
                False,
                "tool_error_limit",
                "调用错误次数用尽：模型连续多轮调用了不存在的工具",
                parent="mid",
                ts="2026-12-10T00:00:02",
            ),
            _node(
                "mid",
                "Coordinator",
                False,
                None,
                "subtask failed",
                parent="root",
                ts="2026-12-10T00:00:03",
            ),
            _node("root", "Root", False, None, "plan failed", ts="2026-12-10T00:00:04"),
            _finished("failed"),
        ]
        path = _write(tmp_path / "t1_events.jsonl", events)

        chain = trace_cli.failure_chain(trace_cli.load_events(path))
        assert [link["name"] for link in chain] == ["Writer", "Coordinator", "Root"]
        assert chain[0]["termination_reason"] == "tool_error_limit"

        assert trace_cli.main(["chain", str(path)]) == 0
        out = capsys.readouterr().out
        assert out.index("Writer") < out.index("Coordinator") < out.index("Root")
        assert "调用错误次数用尽" in out

    def test_event_before_attach_does_not_cut_chain(self, tmp_path):
        # 子节点挂到父节点之前发出的事件 parent_agent_id 为空，不能让链路停在子节点
        early = {
            "event_type": "fallback",
            "task_id": "t1",
            "agent_id": "leaf",
            "agent_name": "Writer",
            "parent_agent_id": None,
            "timestamp": "2026-12-10T00:00:00",
            "metadata": {},
        }
        events = [
            early,
            _llm("leaf", "Writer", 10, 1, 0.0, parent=None),
            _node("leaf", "Writer", False, "idle", "空转", parent="root", ts="2026-12-10T00:00:02"),
            _node("root", "Root", False, None, "plan failed", ts="2026-12-10T00:00:03"),
            _finished("failed"),
        ]
        loaded = trace_cli.load_events(_write(tmp_path / "t1_events.jsonl", events))

        chain = trace_cli.failure_chain(loaded)
        assert [link["name"] for link in chain] == ["Writer", "Root"]
        assert trace_cli.summarize(loaded)["parents"]["leaf"] == "root"

    def test_earliest_failed_leaf_wins(self, tmp_path):
        events = [
            _node("b", "Late", False, "idle", "空转", parent="root", ts="2026-12-10T00:00:05"),
            _node(
                "a",
                "Early",
                False,
                "max_iterations",
                "too many",
                parent="root",
                ts="2026-12-10T00:00:02",
            ),
            _node("root", "Root", False, None, "failed", ts="2026-12-10T00:00:06"),
        ]
        chain = trace_cli.failure_chain(events)
        assert [link["name"] for link in chain] == ["Early", "Root"]

    def test_successful_run_has_no_chain(self, tmp_path, capsys):
        path = _write(
            tmp_path / "t1_events.jsonl",
            [_node("root", "Root", True, "answered"), _finished("completed")],
        )
        assert trace_cli.failure_chain(trace_cli.load_events(path)) == []
        assert trace_cli.main(["chain", str(path)]) == 0
        assert "没有失败" in capsys.readouterr().out


class TestDiff:
    def test_two_runs_and_delta(self, tmp_path, capsys):
        a = _write(
            tmp_path / "a_events.jsonl",
            [
                _llm("root", "Root", 100, 10, 0.01, duration=2.0),
                _finished("failed", 1, (100, 10), 0.01, 3.0),
            ],
        )
        b = _write(
            tmp_path / "b_events.jsonl",
            [_llm("root", "Root", 60, 5, 0.006) for _ in range(2)]
            + [_finished("completed", 2, (120, 10), 0.012, 2.5)],
        )

        diff = trace_cli.diff_runs(trace_cli.load_events(a), trace_cli.load_events(b))
        assert diff["a"]["run_status"] == "failed" and diff["b"]["run_status"] == "completed"
        assert diff["delta"]["calls"] == 1
        assert diff["delta"]["input_tokens"] == 20
        assert abs(diff["delta"]["cost"] - 0.002) < 1e-9
        assert abs(diff["delta"]["elapsed"] - (-0.5)) < 1e-9

        assert trace_cli.main(["diff", str(a), str(b)]) == 0
        out = capsys.readouterr().out
        assert "failed" in out and "completed" in out and "差值" in out

    def test_old_file_without_usage(self, tmp_path):
        old = _write(
            tmp_path / "old_events.jsonl", [{"event_type": "task_started", "task_id": "old"}]
        )
        new = _write(tmp_path / "new_events.jsonl", [_llm("root", "Root", 10, 1, 0.001)])
        diff = trace_cli.diff_runs(trace_cli.load_events(old), trace_cli.load_events(new))
        assert diff["a"]["calls"] is None
        assert diff["delta"]["calls"] is None

    def test_unknown_price_is_not_zero(self, tmp_path):
        finished = _finished("completed", 2, (100, 10), 0.0)
        finished["metadata"]["totals"]["unknown_cost_calls"] = 2
        a = _write(tmp_path / "a_events.jsonl", [finished])
        b = _write(tmp_path / "b_events.jsonl", [_llm("root", "Root", 10, 1, None)])

        diff = trace_cli.diff_runs(trace_cli.load_events(a), trace_cli.load_events(b))
        assert diff["a"]["cost"] is None
        assert diff["b"]["cost"] is None
        assert diff["delta"]["cost"] is None


def test_load_events_tolerates_broken_bytes(tmp_path):
    path = tmp_path / "t1_events.jsonl"
    good = json.dumps({"event_type": "llm_call", "task_id": "t1"})
    path.write_bytes(good.encode() + b"\n" + b'{"event_type": "x\xe4\xb8' + b"\n" + good.encode() + b"\n")
    assert len(trace_cli.load_events(path)) == 2
