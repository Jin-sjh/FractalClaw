"""实验层（experiment-harness 规格）。"""

import json
import shutil
import sys
import textwrap
import time
from pathlib import Path

import pytest

from experiments.harness.groups import apply_group, load_groups
from experiments.harness.metrics import format_table, summarize_groups
from experiments.harness.runner import ExperimentRunner
from experiments.harness.taskset import (
    Check,
    ExperimentTask,
    TaskSetError,
    evaluate_task,
    load_taskset,
)
from fractalclaw.agent.base import BaseAgent
from fractalclaw.llm.engine import LLMConfig, LLMEngine
from fractalclaw.memory.manager import MemoryManager
from fractalclaw.memory.models import MemoryConfig
from fractalclaw.tools.builtin import WriteTool
from fractalclaw.tools.manager import ToolManager
from tests.fakes import ScriptedProvider, text, tool_call


def _write(tmp_path, body, name="tasks.yaml"):
    path = tmp_path / name
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return path


VALID = """
name: demo
tasks:
  - id: hello
    split: dev
    task: 写一个 hello.py，定义函数 hello() 返回 "hi"
    checks:
      - file: hello.py
        pattern: "def hello"
  - id: runs
    split: holdout
    task: 写一个能运行的 main.py
    checks:
      - file: main.py
      - command: '"{python}" main.py'
"""


class TestTaskSetLoading:
    def test_valid_taskset(self, tmp_path):
        taskset = load_taskset(_write(tmp_path, VALID))
        assert taskset.name == "demo"
        assert [t.id for t in taskset.tasks] == ["hello", "runs"]
        hello = taskset.tasks[0]
        assert hello.split == "dev"
        assert hello.checks[0].kind == "file"
        assert hello.checks[0].pattern == "def hello"
        assert taskset.tasks[1].checks[1].kind == "command"

    def test_split_selection(self, tmp_path):
        taskset = load_taskset(_write(tmp_path, VALID))
        assert [t.id for t in taskset.select("dev")] == ["hello"]
        assert [t.id for t in taskset.select("holdout")] == ["runs"]
        assert len(taskset.select(None)) == 2

    def test_missing_checks_names_task(self, tmp_path):
        body = """
        tasks:
          - id: no-checks-task
            split: dev
            task: 做点什么
        """
        with pytest.raises(TaskSetError, match="no-checks-task"):
            load_taskset(_write(tmp_path, body))

    @pytest.mark.parametrize(
        "task_body,needle",
        [
            (
                "- id: dup\n  split: dev\n  task: a\n  checks: [{file: a}]\n- id: dup\n  split: dev\n  task: b\n  checks: [{file: b}]",
                "dup",
            ),
            ("- id: bad-split\n  split: train\n  task: a\n  checks: [{file: a}]", "bad-split"),
            ("- id: no-text\n  split: dev\n  checks: [{file: a}]", "no-text"),
            ("- id: bad-check\n  split: dev\n  task: a\n  checks: [{foo: a}]", "bad-check"),
            (
                "- id: bad-regex\n  split: dev\n  task: a\n  checks: [{file: a, pattern: '('}]",
                "bad-regex",
            ),
            ("- split: dev\n  task: a\n  checks: [{file: a}]", "#1"),
            (
                "- id: bad-timeout\n  split: dev\n  task: a\n  checks: [{command: python x.py, timeout: soon}]",
                "bad-timeout",
            ),
        ],
    )
    def test_malformed_tasks(self, tmp_path, task_body, needle):
        body = "tasks:\n" + textwrap.indent(task_body, "  ") + "\n"
        with pytest.raises(TaskSetError, match=needle):
            load_taskset(_write(tmp_path, body))


class TestChecks:
    def _task(self, tmp_path):
        return load_taskset(
            _write(tmp_path, VALID.replace("{python}", sys.executable.replace("\\", "/")))
        )

    def test_file_check(self, tmp_path):
        task = self._task(tmp_path).tasks[0]
        work = tmp_path / "work"
        work.mkdir()
        assert not evaluate_task(task, work).passed

        (work / "hello.py").write_text("x = 1\n", encoding="utf-8")
        result = evaluate_task(task, work)
        assert not result.passed
        assert "def hello" in result.checks[0]["detail"]

        (work / "hello.py").write_text("def hello():\n    return 'hi'\n", encoding="utf-8")
        assert evaluate_task(task, work).passed

    def test_command_check(self, tmp_path):
        task = self._task(tmp_path).tasks[1]
        work = tmp_path / "work"
        work.mkdir()
        (work / "main.py").write_text("raise SystemExit(3)\n", encoding="utf-8")
        result = evaluate_task(task, work)
        assert not result.passed
        assert result.checks[1]["passed"] is False

        (work / "main.py").write_text("print('ok')\n", encoding="utf-8")
        assert evaluate_task(task, work).passed

    @staticmethod
    def _command(command, timeout=120.0):
        return ExperimentTask(
            id="c", text="t", split="dev", checks=[Check(kind="command", command=command, timeout=timeout)]
        )

    def test_timeout_stops_grandchild_holding_output(self, tmp_path):
        # 子进程再启动一个长时间运行的孙进程：超时后不能一直等孙进程放开输出管道
        command = (
            'python -c "import subprocess, sys, time; '
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            'time.sleep(60)"'
        )
        started = time.monotonic()
        result = evaluate_task(self._command(command, timeout=2), tmp_path)
        assert time.monotonic() - started < 15
        assert not result.passed
        assert "超时" in result.checks[0]["detail"]

    def test_python_in_workdir_cannot_fake_a_pass(self, tmp_path):
        # 产物目录里的 python.bat / python 脚本不能顶替解释器
        (tmp_path / "python.bat").write_text("@exit /b 0\n", encoding="utf-8")
        (tmp_path / "python").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        result = evaluate_task(self._command('python -c "raise SystemExit(1)"'), tmp_path)
        assert not result.passed

    def test_command_does_not_see_secret_env(self, tmp_path, monkeypatch):
        monkeypatch.setenv("FAKE_PROVIDER_API_KEY", "sk-fake-secret-value")
        command = "python -c \"import os, sys; sys.exit(1 if 'FAKE_PROVIDER_API_KEY' in os.environ else 0)\""
        assert evaluate_task(self._command(command), tmp_path).passed

    def test_command_output_is_redacted(self, tmp_path, monkeypatch):
        monkeypatch.setenv("FAKE_PROVIDER_API_KEY", "sk-fake-secret-value")
        result = evaluate_task(self._command("python -c \"print('sk-fake-secret-value')\""), tmp_path)
        assert "sk-fake-secret-value" not in result.checks[0]["output_tail"]

    def test_command_gets_empty_stdin(self, tmp_path):
        result = evaluate_task(self._command('python -c "import sys; sys.exit(len(sys.stdin.read()))"', 10), tmp_path)
        assert result.passed

    def test_missing_workdir_fails(self, tmp_path):
        task = self._task(tmp_path).tasks[0]
        assert not evaluate_task(task, tmp_path / "does-not-exist").passed


# ---- 对照组与批量运行器（任务 8.2）

GROUPS = """
models:
  strong: strong-model
  small: small-model
defaults:
  budget:
    max_tokens: 50000
    max_seconds: 600
groups:
  A:
    description: 强模型单独完成
    model_role: strong
    allow_delegation: false
  B:
    description: 小模型单独完成
    model_role: small
    allow_delegation: false
    budget:
      max_tokens: 1000
  L:
    description: 现有规划方式加强模型
    model_role: strong
    allow_delegation: true
"""


def _groups(tmp_path):
    return load_groups(_write(tmp_path, GROUPS, "groups.yaml"))


class TestGroups:
    def test_load_and_resolve(self, tmp_path):
        groups = _groups(tmp_path)
        assert set(groups.groups) == {"A", "B", "L"}
        a = groups.groups["A"]
        assert a.model == "strong-model"
        assert a.allow_delegation is False
        assert groups.groups["L"].allow_delegation is True

    def test_default_budget_and_override(self, tmp_path):
        groups = _groups(tmp_path)
        assert groups.groups["A"].budget == {"max_tokens": 50000, "max_seconds": 600}
        assert groups.groups["B"].budget == {"max_tokens": 1000, "max_seconds": 600}

    def test_apply_group(self, tmp_path):
        from fractalclaw.agent.base import AgentConfig, AgentRole

        groups = _groups(tmp_path)
        base = AgentConfig(name="root", role=AgentRole.ROOT)
        a = apply_group(base, groups.groups["A"])
        assert a.plan_config.max_depth == 0
        assert a.llm_config.model == "strong-model"
        legacy = apply_group(base, groups.groups["L"])
        assert legacy.plan_config.max_depth > 0

    def test_shipped_groups_have_limits(self):
        groups = load_groups(Path(__file__).parent.parent / "experiments" / "groups.yaml")
        assert list(groups.groups) == ["A", "B2", "B", "L", "C", "C2"]
        assert [g.allow_delegation for g in groups.groups.values()][:4] == [False, False, False, True]
        for group in groups.groups.values():
            assert group.budget.get("max_tokens") and group.budget.get("max_seconds")

    def test_unknown_model_role_errors(self, tmp_path):
        body = "groups:\n  X:\n    model_role: huge\n"
        with pytest.raises(ValueError, match="X"):
            load_groups(_write(tmp_path, body, "g.yaml"))


class ScriptedBuilder:
    """按任务标识取脚本，构造用脚本化模型和真实 write 工具的根节点。"""

    def __init__(self, scripts, fail_for=()):
        self.scripts = scripts
        self.fail_for = set(fail_for)
        self.agents = {}

    def __call__(self, group, task, config):
        if task.id in self.fail_for:
            raise RuntimeError(f"builder exploded for {task.id}")
        cfg = apply_group(config, group)
        cfg.enable_reflection = False
        provider = ScriptedProvider(list(self.scripts[task.id]))
        engine = LLMEngine(
            LLMConfig(model=group.model, stream=False, max_retries=0), provider=provider
        )
        tools = ToolManager()
        tools.register_tool(WriteTool())
        memory = MemoryManager(
            MemoryConfig(
                enable_persistence=False, enable_session_save=False, enable_daily_log=False
            )
        )
        agent = BaseAgent(cfg, llm_engine=engine, memory_manager=memory, tool_manager=tools)
        self.agents[(group.name, task.id)] = agent
        return agent


def _task(task_id, path="hello.py", pattern="def hello"):
    return ExperimentTask(
        id=task_id,
        text=f"create {path}",
        split="dev",
        checks=[Check(kind="file", path=path, pattern=pattern)],
    )


def _writes(path="hello.py", content="def hello():\n    return 'hi'\n"):
    usage = {"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60}
    return [
        tool_call("write", {"file_path": path, "content": content}, usage=usage),
        text("done", usage=usage),
    ] + [text("ok")] * 3


class TestRunner:
    async def test_no_delegation_group_self_executes(self, tmp_path):
        builder = ScriptedBuilder({"t1": _writes()})
        runner = ExperimentRunner(_groups(tmp_path), builder, tmp_path / "out")
        [result] = await runner.run([_task("t1")], ["A"])

        agent = builder.agents[("A", "t1")]
        assert agent.tree.children == []
        assert result.success is True
        assert result.run_id

    async def test_error_outside_execution_does_not_stop_batch(self, tmp_path, monkeypatch):
        # 验收本身抛出异常（如读事件文件失败）时，记为该任务失败，后面的任务照常运行
        import experiments.harness.runner as runner_module

        real_evaluate = runner_module.evaluate_task

        def flaky_evaluate(task, workdir):
            if task.id == "t1":
                raise OSError("disk went away")
            return real_evaluate(task, workdir)

        monkeypatch.setattr(runner_module, "evaluate_task", flaky_evaluate)
        builder = ScriptedBuilder({"t1": _writes(), "t2": _writes()})
        runner = ExperimentRunner(_groups(tmp_path), builder, tmp_path / "out")

        first, second = await runner.run([_task("t1"), _task("t2")], ["A"])

        assert first.success is False and "disk went away" in first.error
        assert second.success is True

    async def test_default_budget_in_snapshot(self, tmp_path):
        builder = ScriptedBuilder({"t1": _writes()})
        runner = ExperimentRunner(_groups(tmp_path), builder, tmp_path / "out")
        [result] = await runner.run([_task("t1")], ["A"])

        snapshot = json.loads(
            (
                Path(result.workspace_root) / ".monitor" / result.run_id / "config_snapshot.json"
            ).read_text(encoding="utf-8")
        )
        assert snapshot["limits"]["max_tokens"] == 50000
        assert snapshot["limits"]["max_seconds"] == 600
        assert snapshot["settings"]["experiment"]["group"] == "A"

    async def test_agent_claims_success_but_checks_fail(self, tmp_path):
        builder = ScriptedBuilder(
            {"t1": [text("I created hello.py, all done.")] + [text("ok")] * 3}
        )
        runner = ExperimentRunner(_groups(tmp_path), builder, tmp_path / "out")
        [result] = await runner.run([_task("t1")], ["A"])

        assert result.agent_success is True
        assert result.success is False
        assert result.checks[0]["passed"] is False

    async def test_one_task_error_does_not_stop_batch(self, tmp_path):
        builder = ScriptedBuilder({"t1": _writes(), "t3": _writes()}, fail_for={"t2"})
        runner = ExperimentRunner(_groups(tmp_path), builder, tmp_path / "out")
        results = await runner.run([_task("t1"), _task("t2"), _task("t3")], ["A"])

        by_id = {r.task_id: r for r in results}
        assert [r.task_id for r in results] == ["t1", "t2", "t3"]
        assert by_id["t2"].success is False
        assert "builder exploded" in by_id["t2"].error
        assert by_id["t1"].success and by_id["t3"].success

    async def test_budget_exceeded_counts_as_failure(self, tmp_path):
        heavy = {"prompt_tokens": 500, "completion_tokens": 100, "total_tokens": 600}
        script = [
            tool_call(
                "write", {"file_path": "hello.py", "content": "def hello(): pass\n"}, usage=heavy
            )
        ] + [
            tool_call("write", {"file_path": f"x{i}.py", "content": "x"}, usage=heavy)
            for i in range(5)
        ]
        builder = ScriptedBuilder({"t1": script})
        runner = ExperimentRunner(_groups(tmp_path), builder, tmp_path / "out")
        [result] = await runner.run([_task("t1")], ["B"])

        assert result.run_status == "budget_exceeded"
        assert result.success is False
        assert result.checks[0]["passed"] is True


# ---- 指标汇总与基线命令（任务 8.3）


class TestMetrics:
    async def test_two_groups_three_tasks(self, tmp_path):
        scripts = {"t1": _writes(), "t2": [text("claims done")] + [text("ok")] * 3, "t3": _writes()}

        runner = ExperimentRunner(_groups(tmp_path), ScriptedBuilder(scripts), tmp_path / "out")
        results = await runner.run([_task("t1"), _task("t2"), _task("t3")], ["A", "B"])

        assert len(results) == 6
        assert all(r.run_id and Path(r.events_file).exists() for r in results)
        summary = summarize_groups(results)
        assert set(summary) == {"A", "B"}
        for metrics in summary.values():
            assert metrics["tasks"] == 3
            assert metrics["successes"] == 2
            assert abs(metrics["success_rate"] - 2 / 3) < 1e-9
            assert set(metrics) >= {
                "tasks",
                "successes",
                "success_rate",
                "total_cost",
                "cost_per_success",
                "total_duration",
            }
        table = format_table(summary)
        assert "A" in table and "B" in table

    def test_unknown_price_marks_both_cost_columns(self):
        from experiments.harness.runner import TaskRunResult

        result = TaskRunResult(
            group="A", task_id="t", run_id="r", success=True, agent_success=True,
            run_status="completed", calls=2, unknown_cost_calls=2,
        )
        row = format_table(summarize_groups([result])).splitlines()[1]
        assert row.count("0.0000*") == 2

    def test_cost_per_success_without_success(self):
        from experiments.harness.runner import TaskRunResult

        results = [
            TaskRunResult(
                group="A",
                task_id="t",
                run_id="r",
                success=False,
                agent_success=False,
                run_status="failed",
                cost=1.5,
            )
        ]
        summary = summarize_groups(results)
        assert summary["A"]["cost_per_success"] is None
        assert summary["A"]["total_cost"] == 1.5


class TestBaselineCommand:
    async def test_runs_three_groups_and_writes_results(self, tmp_path, capsys):
        from experiments import baseline

        tasks = _write(
            tmp_path,
            """
        tasks:
          - id: t1
            split: dev
            task: create hello.py
            checks:
              - file: hello.py
                pattern: "def hello"
        """,
        )
        groups_file = _write(tmp_path, GROUPS, "groups.yaml")
        builder = ScriptedBuilder({"t1": _writes()})
        out_dir = tmp_path / "results"

        code = await baseline.run_baseline(
            [
                "--tasks",
                str(tasks),
                "--groups-file",
                str(groups_file),
                "--output-dir",
                str(out_dir),
                "--work-dir",
                str(tmp_path / "runs"),
            ],
            agent_builder=builder,
        )

        assert code == 0
        out = capsys.readouterr().out
        for name in ("A", "B", "L"):
            assert name in out
        [result_file] = list(out_dir.glob("*.json"))
        data = json.loads(result_file.read_text(encoding="utf-8"))
        assert set(data["metrics"]) == {"A", "B", "L"}
        assert [(r["group"], r["task_id"]) for r in data["results"]] == [
            ("A", "t1"),
            ("B", "t1"),
            ("L", "t1"),
        ]
        assert all(r["run_id"] for r in data["results"])

    def test_real_builder_requires_model(self):
        from experiments.baseline import build_real_agent
        from experiments.harness.groups import GroupConfig
        from fractalclaw.agent.base import AgentConfig, AgentRole

        with pytest.raises(ValueError, match="A"):
            build_real_agent(
                GroupConfig(name="A", model=None),
                _task("t1"),
                AgentConfig(name="r", role=AgentRole.ROOT),
            )

    def test_results_dir_is_ignored(self):
        ignore = (Path(__file__).parent.parent / ".gitignore").read_text(encoding="utf-8")
        assert "experiments/results/" in ignore


# ---- 基线任务集（任务 8.4）

BASELINE = Path(__file__).parent.parent / "experiments" / "tasks" / "baseline.yaml"

# 每个任务一份手工准备的正确产物（tests/fixtures/baseline_reference/<任务标识>/），
# 用来确认验收条件本身没有写错
REFERENCE_DIR = Path(__file__).parent / "fixtures" / "baseline_reference"
REFERENCE_IDS = sorted(p.name for p in REFERENCE_DIR.iterdir() if p.is_dir())


class TestBaselineTaskSet:
    def test_loads_with_both_splits(self):
        taskset = load_taskset(BASELINE)
        assert taskset.select("dev") and taskset.select("holdout")
        assert {t.category for t in taskset.tasks} == {"project", "research"}
        assert set(REFERENCE_IDS) == {t.id for t in taskset.tasks}

    @pytest.mark.parametrize("task_id", REFERENCE_IDS)
    def test_empty_dir_fails_reference_passes(self, tmp_path, task_id):
        task = load_taskset(BASELINE).get(task_id)
        empty = tmp_path / "empty"
        empty.mkdir()
        assert not evaluate_task(task, empty).passed

        done = tmp_path / "done"
        shutil.copytree(REFERENCE_DIR / task_id, done)
        result = evaluate_task(task, done)
        assert result.passed, result.checks

    @pytest.mark.parametrize(
        "task_id, path, content",
        [
            # 推荐了错误的方案
            ("api-design-decision", "decision.md", "方案 A 与方案 B 对比。\n\n## 推荐\n推荐方案 A，不推荐方案 B。\n"),
            # 天数取了绝对值
            (
                "date-utils",
                "dates.py",
                "from datetime import date\n\ndef days_between(a, b):\n"
                "    return abs((date.fromisoformat(b) - date.fromisoformat(a)).days)\n\n"
                "def is_weekend(d):\n    return date.fromisoformat(d).weekday() >= 5\n",
            ),
            # 空栈 pop 返回 None，peek 缺失
            (
                "data-structures",
                "ds/stack.py",
                "class Stack:\n    def __init__(self):\n        self._d = []\n"
                "    def push(self, x):\n        self._d.append(x)\n"
                "    def pop(self):\n        return self._d.pop() if self._d else None\n"
                "    def __len__(self):\n        return len(self._d)\n",
            ),
            # 删除不存在的条目时静默
            (
                "inventory-package",
                "inventory/store.py",
                "class Inventory:\n    def __init__(self):\n        self.items = {}\n"
                "    def add(self, item):\n        self.items[item.name] = item\n"
                "    def remove(self, name):\n        self.items.pop(name, None)\n"
                "    def total_value(self):\n        return sum(i.price * i.quantity for i in self.items.values())\n",
            ),
            # 只有一个测试
            (
                "wordcount-with-tests",
                "tests/test_wordcount.py",
                "from wordcount import count_words\n\ndef test_a():\n    assert count_words('a a') == {'a': 2}\n",
            ),
            # 没有真正的表格，只在正文里用了竖线
            (
                "cache-strategy-notes",
                "notes/comparison.md",
                "LRU | LFU | FIFO 三种策略各有用途。\n\n## 结论\n默认用 LRU。\n",
            ),
        ],
    )
    def test_wrong_answer_fails(self, tmp_path, task_id, path, content):
        task = load_taskset(BASELINE).get(task_id)
        done = tmp_path / "done"
        shutil.copytree(REFERENCE_DIR / task_id, done)
        (done / path).write_text(content, encoding="utf-8")
        assert not evaluate_task(task, done).passed


class TestBaselineCommandErrors:
    """命令行的错误路径：配置不全时在运行任何任务之前报错退出，不写结果文件。"""

    TASKS = "tasks:\n  - id: t1\n    split: dev\n    task: create hello.py\n    checks:\n      - file: hello.py\n"

    async def _run(self, tmp_path, *extra):
        from experiments import baseline

        out_dir = tmp_path / "results"
        code = await baseline.run_baseline(["--output-dir", str(out_dir), *extra])
        return code, out_dir

    async def test_group_without_model_stops_before_running(self, tmp_path, capsys):
        tasks = _write(tmp_path, self.TASKS)
        groups_file = _write(
            tmp_path, GROUPS.replace("strong: strong-model", "strong: null"), "groups.yaml"
        )

        code, out_dir = await self._run(
            tmp_path, "--tasks", str(tasks), "--groups-file", str(groups_file), "--groups", "A,B"
        )

        assert code == 2
        assert not out_dir.exists()
        err = capsys.readouterr().err
        assert "A" in err and "strong" in err

    async def test_missing_task_file(self, tmp_path, capsys):
        code, out_dir = await self._run(tmp_path, "--tasks", str(tmp_path / "missing.yaml"))
        assert code == 2
        assert "missing.yaml" in capsys.readouterr().err
        assert not out_dir.exists()

    async def test_unknown_group(self, tmp_path, capsys):
        tasks = _write(tmp_path, self.TASKS)
        groups_file = _write(tmp_path, GROUPS, "groups.yaml")
        code, _ = await self._run(
            tmp_path, "--tasks", str(tasks), "--groups-file", str(groups_file), "--groups", "Z"
        )
        assert code == 2
        assert "Z" in capsys.readouterr().err


class TestRealAgentMemory:
    def test_root_and_children_use_isolated_memory(self, monkeypatch):
        # 不调用真实模型：替换提供方后，检查根节点和工厂为子节点构造的记忆配置
        from experiments import baseline
        from experiments.harness.groups import GroupConfig
        from fractalclaw.agent.base import AgentConfig, AgentRole

        monkeypatch.setattr(baseline, "_make_provider", lambda group: object())
        group = GroupConfig(name="A", description="d", model="m", model_role="strong", allow_delegation=False)
        task = _task("t1")

        agent = baseline.build_real_agent(group, task, AgentConfig(name="root", role=AgentRole.ROOT))

        root_memory = agent.config.memory_config
        child_memory = agent._factory._build_memory_config()
        for memory in (root_memory, child_memory):
            assert memory.enable_persistence is False
            assert memory.enable_session_save is False
            assert memory.enable_daily_log is False
            assert memory.enable_working_memory is False
        assert root_memory.global_memory_path
        assert child_memory.global_memory_path == root_memory.global_memory_path
        assert "content" not in Path(root_memory.global_memory_path).parts[-3:]


# ---- 对照组的执行路径与执行者模型、C 组（planner-executor-path 任务 4.1）

V2_GROUPS = """
models:
  strong: strong-model
  small: small-model
groups:
  A:
    model_role: strong
    allow_delegation: false
  C:
    description: 强模型规划、小模型执行
    protocol: v2
    model_role: strong
    executor_model_role: small
    max_parallel: 1
    budget:
      max_seconds: 3600
"""


class TestV2Groups:
    def test_legacy_groups_unchanged(self, tmp_path):
        groups = _groups(tmp_path)
        for group in groups.groups.values():
            assert group.protocol == "legacy"
            assert group.executor_model is None and group.max_parallel is None

    def test_new_fields_are_read(self, tmp_path):
        c = load_groups(_write(tmp_path, V2_GROUPS, "g.yaml")).groups["C"]
        assert (c.protocol, c.model, c.executor_model, c.max_parallel) == (
            "v2", "strong-model", "small-model", 1,
        )
        assert c.to_dict()["protocol"] == "v2"
        assert c.to_dict()["executor_model"] == "small-model"

    def test_unknown_executor_model_role_errors(self, tmp_path):
        body = V2_GROUPS.replace("executor_model_role: small", "executor_model_role: huge")
        with pytest.raises(ValueError, match="C"):
            load_groups(_write(tmp_path, body, "g.yaml"))

    def test_invalid_protocol_errors(self, tmp_path):
        body = V2_GROUPS.replace("protocol: v2", "protocol: v3")
        with pytest.raises(ValueError, match="protocol"):
            load_groups(_write(tmp_path, body, "g.yaml"))

    def test_apply_group_sets_harness_for_v2_only(self, tmp_path):
        from fractalclaw.agent.base import AgentConfig, AgentRole

        groups = load_groups(_write(tmp_path, V2_GROUPS, "g.yaml"))
        base = AgentConfig(name="root", role=AgentRole.ROOT)
        v2 = apply_group(base, groups.groups["C"])
        assert v2.harness_config.protocol == "v2"
        assert v2.harness_config.models == {"strong": "strong-model", "small": "small-model"}
        assert v2.harness_config.max_parallel == 1
        assert v2.llm_config.model == "strong-model"
        legacy = apply_group(base, groups.groups["A"])
        assert legacy.harness_config is None

    def test_shipped_c_group(self):
        groups = load_groups(Path(__file__).parent.parent / "experiments" / "groups.yaml")
        c = groups.groups["C"]
        assert c.protocol == "v2" and c.max_parallel == 1
        assert c.model == groups.models["strong"] and c.executor_model == groups.models["small"]
        assert c.budget["max_seconds"] == 3600
        assert c.budget.get("max_tokens") and c.budget.get("max_cost")
        assert list(groups.groups)[:4] == ["A", "B2", "B", "L"]

    def test_v2_provider_comes_from_model_entry_not_default_provider(self, monkeypatch):
        import dotenv

        from experiments import baseline
        from experiments.harness.groups import GroupConfig
        from fractalclaw.llm import provider_pool

        requested = []

        class FakePool:
            def get_provider(self, name):
                requested.append(name)
                return object()

        monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: None)
        monkeypatch.setenv("DEFAULT_PROVIDER", "openai")
        monkeypatch.setattr(provider_pool, "ProviderPool", FakePool)
        group = GroupConfig(
            name="C", model="qwen2.5-32k:7b", model_role="strong", protocol="v2",
            executor_model="deepseek-v4-pro",
        )
        provider = baseline._make_v2_provider(group)
        assert provider is not None
        assert requested == ["ollama"]


# ---- v2 路径的指标（planner-executor-path 任务 4.2）


def _ev(event_type, **metadata):
    return {"event_type": event_type, "metadata": metadata}


def _llm(tier, tokens, role="executor"):
    meta = {"input_tokens": tokens - 10, "output_tokens": 10, "harness_role": role}
    if tier:
        meta["harness_tier"] = tier
    return _ev("llm_call", **meta)


def _events_with_escalation():
    return [
        _ev("plan_validated", attempt=1, errors=[]) | {"success": True},
        _llm("strong", 1000, role="planner"),
        _llm("small", 400),
        _ev("task_verified", subtask="a", level="initial", passed=False),
        _ev("task_verified", subtask="b", level="initial", passed=True),
        _ev("repair_escalated", subtask="a", to_level="escalate"),
        _llm("strong", 600),  # 升级后的强模型调用，不算小模型
        _ev("task_verified", subtask="a", level="escalate", passed=True),
    ]


class TestV2Metrics:
    def test_collect_counts_from_events(self):
        from experiments.harness.metrics import collect_v2_stats

        stats = collect_v2_stats(_events_with_escalation())
        assert stats["small_tokens"] == 400
        assert stats["total_tokens"] == 2000
        assert stats["subtasks"] == 2
        assert stats["escalated"] == 1 and stats["takeover"] == 0
        assert stats["plan_invalid_first"] is False
        assert stats["violations"] == 0 and stats["generic_used"] == 0

    def test_collect_plan_failure_generic_takeover_violation(self):
        from experiments.harness.metrics import collect_v2_stats

        events = [
            {**_ev("plan_validated", attempt=1, errors=["x"]), "success": False},
            {**_ev("plan_validated", attempt=2, errors=[]), "success": True},
            _ev("task_verified", subtask="a", level="initial", passed=False),
            _ev("repair_escalated", subtask="a", to_level="takeover"),
            _ev("generic_executor_used", subtask="a"),
            _ev("protocol_violation", violation="same_wave_output_overlap"),
        ]
        stats = collect_v2_stats(events)
        assert stats["plan_invalid_first"] is True
        assert stats["takeover"] == 1 and stats["generic_used"] == 1 and stats["violations"] == 1

    def test_run_without_v2_events_has_no_stats(self):
        from experiments.harness.metrics import collect_v2_stats

        assert collect_v2_stats([_llm("small", 100)]) is None
        assert collect_v2_stats([]) is None

    def _result(self, group, v2):
        from experiments.harness.runner import TaskRunResult

        return TaskRunResult(
            group=group, task_id="t", run_id="r", success=True, agent_success=True,
            run_status="completed", v2=v2,
        )

    def test_group_metrics_and_blank_for_groups_without_data(self):
        from experiments.harness.metrics import collect_v2_stats

        stats = collect_v2_stats(_events_with_escalation())
        summary = summarize_groups([self._result("C", stats), self._result("A", None)])
        c, a = summary["C"], summary["A"]
        assert c["v2_small_token_share"] == pytest.approx(400 / 2000)
        assert c["v2_escalation_rate"] == pytest.approx(1 / 2)
        assert c["v2_takeover_rate"] == 0
        assert c["v2_plan_failure_rate"] == 0
        assert c["v2_violations"] == 0
        assert all(v is None for k, v in a.items() if k.startswith("v2_"))
        table = format_table(summary)
        lines = table.splitlines()
        c_line = next(line for line in lines if line.startswith("C") and "20.0%" in line)
        a_line = next(
            line for line in lines if line.startswith("A") and line.rstrip().endswith("-")
        )
        assert c_line and a_line

    def test_table_unchanged_without_any_v2_group(self):
        summary = summarize_groups([self._result("A", None)])
        assert len(format_table(summary).splitlines()) == 2

    @pytest.mark.parametrize(
        "path",
        [
            "v2/20261211-214817.json",
            "v2-rerun/20261212-084205.json",
            "v2-qwen7b/20261213-211607.json",
        ],
    )
    def test_old_result_files_still_summarize(self, path):
        import json as _json

        from experiments.harness.runner import TaskRunResult

        file = Path(__file__).parent.parent / "experiments" / "results" / path
        if not file.exists():
            pytest.skip("结果文件不在本机（experiments/results 不入库）")
        data = _json.loads(file.read_text(encoding="utf-8"))
        known = set(TaskRunResult.__dataclass_fields__)
        results = [
            TaskRunResult(**{k: v for k, v in r.items() if k in known}) for r in data["results"]
        ]
        summary = summarize_groups(results)
        assert all(m["v2_small_token_share"] is None for m in summary.values())
        assert "v2" not in format_table(summary).lower()


# ---- C 组在脚本化模型上跑通（planner-executor-path 任务 5.1）


class TestCGroupIntegration:
    TASKS = """
    tasks:
      - id: t1
        split: dev
        task: create one.py
        checks:
          - file: one.py
            pattern: "ok-one"
      - id: t2
        split: dev
        task: create two.py
        checks:
          - file: two.py
            pattern: "ok-two"
    """

    def _builder(self, small_id, small_provider, monkeypatch):
        from fractalclaw.orchestration import orchestrator as orch_module
        from fractalclaw.orchestration.providers import ProviderResolver
        from tests.v2_helpers import RoutedProvider, plan_text, subtask, writes

        real_init = orch_module.V2Orchestrator.__init__

        def init(self, agent, **kwargs):
            from fractalclaw.llm.model_profile import ModelRegistry

            resolver = ProviderResolver(ModelRegistry())
            resolver.register(small_id, small_provider)
            kwargs.setdefault("resolver", resolver)
            real_init(self, agent, **kwargs)

        monkeypatch.setattr(orch_module.V2Orchestrator, "__init__", init)

        strong_scripts = {
            "t1": [plan_text(subtask("one", ["one.py"], goal="GOAL-ONE"))],
            "t2": [
                plan_text(subtask("two", ["two.py"], goal="GOAL-TWO")),
                *writes("two.py", "ok-two"),  # 升级后强模型的执行者
            ],
        }
        agents = {}

        def build(group, task, config):
            cfg = apply_group(config, group)
            cfg.enable_reflection = False
            routes = {"GOAL-TWO": strong_scripts["t2"][1:]} if task.id == "t2" else {}
            strong = RoutedProvider(routes, default=strong_scripts[task.id][:1])
            engine = LLMEngine(
                LLMConfig(model=group.model, stream=False, max_retries=0), provider=strong
            )
            memory = MemoryManager(
                MemoryConfig(
                    enable_persistence=False, enable_session_save=False, enable_daily_log=False
                )
            )
            agent = BaseAgent(
                cfg, llm_engine=engine, memory_manager=memory, tool_manager=ToolManager()
            )
            agents[task.id] = agent
            return agent

        return build, agents

    async def test_c_group_runs_two_tasks_with_one_escalation(
        self, tmp_path, capsys, monkeypatch
    ):
        from experiments import baseline
        from tests.v2_helpers import RoutedProvider, writes

        groups = load_groups(Path(__file__).parent.parent / "experiments" / "groups.yaml")
        c = groups.groups["C"]
        no_file = [text("done")]
        small = RoutedProvider({
            "GOAL-ONE": writes("one.py", "ok-one"),
            "GOAL-TWO": no_file * 2,  # 初次与重试都不产出文件，触发升级
        })
        builder, agents = self._builder(c.executor_model, small, monkeypatch)

        tasks = _write(tmp_path, self.TASKS)
        out_dir = tmp_path / "results"
        code = await baseline.run_baseline(
            [
                "--tasks", str(tasks),
                "--groups", "C",
                "--output-dir", str(out_dir),
                "--work-dir", str(tmp_path / "runs"),
            ],
            agent_builder=builder,
        )

        assert code == 0
        out = capsys.readouterr().out
        assert "v2 指标" in out
        [result_file] = list(out_dir.glob("*.json"))
        data = json.loads(result_file.read_text(encoding="utf-8"))
        assert [r["task_id"] for r in data["results"]] == ["t1", "t2"]
        assert all(r["run_id"] and r["success"] for r in data["results"])
        metrics = data["metrics"]["C"]
        assert set(metrics) >= {
            "tasks", "successes", "success_rate", "total_cost",
            "cost_per_success", "total_duration",
        }
        assert metrics["successes"] == 2
        assert metrics["v2_escalation_rate"] == pytest.approx(0.5)
        assert metrics["v2_takeover_rate"] == 0
        assert 0 < metrics["v2_small_token_share"] < 1
        assert data["groups"]["C"]["protocol"] == "v2"
        assert all(a.config.harness_config.protocol == "v2" for a in agents.values())


class TestRetryLimitAndC2:
    def test_retry_limit_is_read_and_applied(self, tmp_path):
        from fractalclaw.agent.base import AgentConfig, AgentRole

        body = V2_GROUPS.replace("max_parallel: 1", "max_parallel: 1\n    retry_limit: 0")
        group = load_groups(_write(tmp_path, body, "g.yaml")).groups["C"]
        assert group.retry_limit == 0 and group.to_dict()["retry_limit"] == 0
        agent_config = apply_group(AgentConfig(name="root", role=AgentRole.ROOT), group)
        assert agent_config.harness_config.retry_limit == 0

    def test_retry_limit_defaults_to_the_harness_default(self, tmp_path):
        from fractalclaw.agent.base import AgentConfig, AgentRole

        group = load_groups(_write(tmp_path, V2_GROUPS, "g.yaml")).groups["C"]
        assert group.retry_limit is None
        agent_config = apply_group(AgentConfig(name="root", role=AgentRole.ROOT), group)
        assert agent_config.harness_config.retry_limit == 1

    @pytest.mark.parametrize("value", ["-1", "1.5", "true", "'x'"])
    def test_invalid_retry_limit_errors(self, tmp_path, value):
        body = V2_GROUPS.replace("max_parallel: 1", f"max_parallel: 1\n    retry_limit: {value}")
        with pytest.raises(ValueError, match="retry_limit"):
            load_groups(_write(tmp_path, body, "g.yaml"))

    def test_shipped_c2_group_uses_a_hosted_cheap_executor_without_retry(self):
        groups = load_groups(Path(__file__).parent.parent / "experiments" / "groups.yaml")
        c2 = groups.groups["C2"]
        assert c2.protocol == "v2" and c2.model == groups.groups["C"].model
        assert c2.executor_model == "deepseek-flash"
        assert c2.retry_limit == 0
        assert groups.groups["C"].retry_limit is None  # C 组保持第一次试跑的配置


class TestCGroupIntegrationEnforce(TestCGroupIntegration):
    """同一组集成测试，在 governance.mode: enforce 与受限命令下再跑一遍。"""

    @pytest.fixture(autouse=True)
    def _enforce(self, monkeypatch):
        from fractalclaw.agent.factory import AgentFactory
        from fractalclaw.common.governance import GovernanceConfig

        monkeypatch.setattr(
            AgentFactory, "_build_governance_config", lambda self: GovernanceConfig(mode="enforce")
        )
