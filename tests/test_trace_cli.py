"""用量汇总命令（execution-trace 规格"用量汇总命令"）。"""

import json

from fractalclaw.monitor import trace_cli


def _llm(agent_id, name, tokens_in, tokens_out, cost, duration=1.0, parent=None):
    return {
        "event_type": "llm_call", "task_id": "t1", "agent_id": agent_id, "agent_name": name,
        "parent_agent_id": parent, "success": True, "span_id": f"s_{agent_id}_{tokens_in}",
        "metadata": {"model": "m", "input_tokens": tokens_in, "output_tokens": tokens_out,
                     "cost": cost, "cost_known": cost is not None, "duration": duration},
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
        path = _write(tmp_path / "t1_events.jsonl", [_llm("root", "Root", 1, 1, None), _llm("root", "Root", 1, 1, 0.5)])
        summary = trace_cli.summarize(trace_cli.load_events(path))
        assert summary["totals"]["unknown_cost_calls"] == 1
        assert summary["totals"]["cost"] == 0.5

    def test_old_event_file(self, tmp_path, capsys):
        old = {"event_type": "tool_called", "task_id": "t1", "agent_id": "a", "agent_name": "A", "metadata": {}}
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
