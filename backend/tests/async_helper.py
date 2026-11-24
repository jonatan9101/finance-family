from typing import Any, Coroutine


def run_sync(coro: Coroutine[Any, Any, Any]) -> Any:
    """Synchronous runner for coroutines in environments where socketpair/loopback is restricted."""
    stack = [coro]
    val = None
    while stack:
        try:
            curr = stack[-1]
            if hasattr(curr, "send"):
                res = curr.send(val)
                val = None
                stack.append(res)
            else:
                val = curr
                stack.pop()
        except StopIteration as exc:
            val = exc.value
            stack.pop()
    return val
