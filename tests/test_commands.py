import pytest

from fractalclaw.common.commands import executable_name, split_command


def test_split_basic():
    assert split_command("python -c 'print(1)'") == ["python", "-c", "print(1)"]


def test_split_empty_raises():
    with pytest.raises(ValueError):
        split_command("   ")


def test_split_does_not_interpret_shell_operators():
    assert split_command("python x.py && echo hi") == ["python", "x.py", "&&", "echo", "hi"]


@pytest.mark.parametrize(
    "raw,name",
    [
        ("python", "python"),
        ("Python.EXE", "python"),
        ("a.bat", "a"),
        ("sub/python", "python"),
        ("C:\\x\\py.cmd", "py"),
    ],
)
def test_executable_name(raw, name):
    assert executable_name(raw) == name


def test_protocol_reexports():
    from fractalclaw.orchestration.protocol import executable_name as e
    from fractalclaw.orchestration.protocol import split_command as s

    assert e is executable_name and s is split_command
