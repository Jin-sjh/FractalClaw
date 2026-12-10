"""RunContext：取消令牌、停止异常、资源账本。"""

import pytest

from fractalclaw.common.run_context import (
    BudgetExceeded,
    BudgetLimits,
    CancelToken,
    ResourceLedger,
    RunCancelled,
    RunContext,
)


class TestResourceLedger:
    def test_accumulates_per_node_and_total(self):
        ledger = ResourceLedger()
        ledger.record("root", input_tokens=100, output_tokens=20, cost=0.01, duration=0.5)
        ledger.record("child", input_tokens=50, output_tokens=10, cost=0.02, duration=0.25)
        ledger.record("child", input_tokens=50, output_tokens=10, cost=None, duration=0.25)

        child = ledger.node("child")
        assert child.calls == 2
        assert child.input_tokens == 100
        assert child.output_tokens == 20
        assert child.cost == pytest.approx(0.02)
        assert child.unknown_cost_calls == 1

        total = ledger.totals()
        assert total.calls == 3
        assert total.input_tokens == 200
        assert total.output_tokens == 40
        assert total.total_tokens == 240
        assert total.cost == pytest.approx(0.03)
        assert total.unknown_cost_calls == 1
        assert total.duration == pytest.approx(1.0)

    def test_unknown_node_is_empty(self):
        assert ResourceLedger().node("nobody").calls == 0

    def test_no_limits_never_raises(self):
        ledger = ResourceLedger()
        ledger.record("root", input_tokens=10**9, output_tokens=10**9, cost=10**6, duration=10**5)
        ledger.check()

    def test_token_limit(self):
        ledger = ResourceLedger(BudgetLimits(max_tokens=1000))
        ledger.record("root", input_tokens=400, output_tokens=0, cost=None, duration=0)
        ledger.record("root", input_tokens=400, output_tokens=0, cost=None, duration=0)
        ledger.check()
        ledger.record("root", input_tokens=400, output_tokens=0, cost=None, duration=0)
        with pytest.raises(BudgetExceeded) as excinfo:
            ledger.check()
        assert excinfo.value.item == "tokens"
        assert excinfo.value.used == 1200
        assert excinfo.value.limit == 1000

    def test_cost_limit(self):
        ledger = ResourceLedger(BudgetLimits(max_cost=0.05))
        ledger.record("root", input_tokens=1, output_tokens=1, cost=0.06, duration=0)
        with pytest.raises(BudgetExceeded) as excinfo:
            ledger.check()
        assert excinfo.value.item == "cost"

    def test_time_limit(self):
        clock = [100.0]
        ledger = ResourceLedger(BudgetLimits(max_seconds=1.0), clock=lambda: clock[0])
        ledger.check()
        clock[0] = 101.5
        with pytest.raises(BudgetExceeded) as excinfo:
            ledger.check()
        assert excinfo.value.item == "seconds"
        assert excinfo.value.used == pytest.approx(1.5)

    def test_exceeded_message_names_item_and_usage(self):
        ledger = ResourceLedger(BudgetLimits(max_tokens=10))
        ledger.record("root", input_tokens=11, output_tokens=0, cost=None, duration=0)
        with pytest.raises(BudgetExceeded) as excinfo:
            ledger.check()
        assert "tokens" in str(excinfo.value)
        assert "11" in str(excinfo.value)


class TestCancelToken:
    def test_cancel(self):
        token = CancelToken()
        assert not token.is_cancelled()
        token.check()
        token.cancel("user")
        assert token.is_cancelled()
        assert token.reason == "user"
        with pytest.raises(RunCancelled):
            token.check()

    async def test_wait_returns_after_cancel(self):
        import asyncio

        token = CancelToken()
        waiter = asyncio.create_task(token.wait())
        await asyncio.sleep(0)
        assert not waiter.done()
        token.cancel()
        await asyncio.wait_for(waiter, timeout=1)


class TestRunContext:
    def test_check_prefers_budget_over_cancel(self):
        ctx = RunContext(run_id="r1", limits=BudgetLimits(max_tokens=1))
        ctx.ledger.record("root", input_tokens=5, output_tokens=0, cost=None, duration=0)
        ctx.cancel_token.cancel()
        with pytest.raises(BudgetExceeded):
            ctx.check()

    def test_check_raises_cancelled(self):
        ctx = RunContext(run_id="r1")
        ctx.check()
        ctx.cancel_token.cancel()
        with pytest.raises(RunCancelled):
            ctx.check()

    def test_budget_exceeded_also_trips_cancel_token(self):
        ctx = RunContext(run_id="r1", limits=BudgetLimits(max_tokens=1))
        ctx.ledger.record("root", input_tokens=5, output_tokens=0, cost=None, duration=0)
        with pytest.raises(BudgetExceeded):
            ctx.check()
        assert ctx.cancel_token.is_cancelled()

    def test_cost_for_known_and_unknown_model(self):
        ctx = RunContext(run_id="r1", prices={"m": (0.01, 0.03)})
        assert ctx.cost_for("m", 1000, 2000) == pytest.approx(0.07)
        assert ctx.cost_for("other", 1000, 2000) is None

    def test_first_time(self):
        ctx = RunContext(run_id="r1")
        assert ctx.first_time("secret_env")
        assert not ctx.first_time("secret_env")
        assert ctx.first_time("other")


def _imported_modules(path):
    import ast

    tree = ast.parse(open(path, encoding="utf-8").read())
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.append(("." * node.level) + (node.module or ""))
    return names


def test_module_depends_on_nothing_above_common():
    from pathlib import Path

    path = Path(__file__).parent.parent / "src" / "fractalclaw" / "common" / "run_context.py"
    for name in _imported_modules(path):
        assert not name.startswith("fractalclaw.") or name.startswith("fractalclaw.common"), name
        assert not name.startswith(".."), name
