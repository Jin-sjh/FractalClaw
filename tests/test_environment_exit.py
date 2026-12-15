"""操作系统层面的失败（环境错误）识别（0xC0000142 事件，见 I-010）。"""

import pytest

from fractalclaw.common.environment import is_environment_exit


@pytest.mark.parametrize("code", [3221225794, 0xC0000005, 0xC0000409, 0xC0000000])
def test_ntstatus_error_codes_are_environment(code):
    assert is_environment_exit(code) is True


@pytest.mark.parametrize("code", [0, 1, 2, 3, 255, 0x7FFFFFFF, None, -1])
def test_ordinary_exit_codes_are_not_environment(code):
    assert is_environment_exit(code) is False
