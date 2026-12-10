"""实验层（experiment-harness 规格）。"""

import sys
import textwrap

import pytest

from experiments.harness.taskset import TaskSetError, evaluate_task, load_taskset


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
            ("- id: dup\n  split: dev\n  task: a\n  checks: [{file: a}]\n- id: dup\n  split: dev\n  task: b\n  checks: [{file: b}]", "dup"),
            ("- id: bad-split\n  split: train\n  task: a\n  checks: [{file: a}]", "bad-split"),
            ("- id: no-text\n  split: dev\n  checks: [{file: a}]", "no-text"),
            ("- id: bad-check\n  split: dev\n  task: a\n  checks: [{foo: a}]", "bad-check"),
            ("- id: bad-regex\n  split: dev\n  task: a\n  checks: [{file: a, pattern: '('}]", "bad-regex"),
            ("- split: dev\n  task: a\n  checks: [{file: a}]", "#1"),
        ],
    )
    def test_malformed_tasks(self, tmp_path, task_body, needle):
        body = "tasks:\n" + textwrap.indent(task_body, "  ") + "\n"
        with pytest.raises(TaskSetError, match=needle):
            load_taskset(_write(tmp_path, body))


class TestChecks:
    def _task(self, tmp_path):
        return load_taskset(_write(tmp_path, VALID.replace("{python}", sys.executable.replace("\\", "/"))))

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

    def test_missing_workdir_fails(self, tmp_path):
        task = self._task(tmp_path).tasks[0]
        assert not evaluate_task(task, tmp_path / "does-not-exist").passed
