"""Async utilities for concurrent operations."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, TypeVar

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

T = TypeVar("T")


async def gather_with_concurrency(
    *awaitables: Awaitable[T],
    limit: int = 5,
    return_exceptions: bool = False,
) -> list[T | Exception]:
    """Run awaitables with concurrency limit."""
    semaphore = asyncio.Semaphore(limit)

    async def run_with_semaphore(awaitable: Awaitable[T]) -> T:
        async with semaphore:
            return await awaitable

    limited_awaitables = [run_with_semaphore(awaitable) for awaitable in awaitables]
    return await asyncio.gather(
        *limited_awaitables, return_exceptions=return_exceptions
    )


async def run_with_timeout(
    awaitable: Awaitable[T],
    timeout_seconds: float,
    timeout_message: str | None = None,
) -> T:
    """Run awaitable with timeout."""
    try:
        return await asyncio.wait_for(awaitable, timeout=timeout_seconds)
    except TimeoutError as e:
        message = timeout_message or f"Operation timed out after {timeout_seconds}s"
        raise TimeoutError(message) from e


async def retry_async(
    func: Callable[..., Awaitable[T]],
    *args: Any,
    max_retries: int = 3,
    delay: float = 1.0,
    backoff_factor: float = 2.0,
    exceptions: tuple[type[Exception], ...] = (Exception,),
    **kwargs: Any,
) -> T:
    """Retry an async function with exponential backoff."""
    current_delay = delay
    last_exception = None

    for attempt in range(max_retries + 1):
        try:
            return await func(*args, **kwargs)
        except exceptions as e:
            last_exception = e

            if attempt == max_retries:
                break

            await asyncio.sleep(current_delay)
            current_delay *= backoff_factor

    # Re-raise the last exception
    if last_exception:
        raise last_exception

    # Should not reach here, but just in case
    raise RuntimeError("Retry failed without exception")


async def run_in_executor(
    func: Callable[..., T],
    *args: Any,
    executor: Any | None = None,
    **kwargs: Any,
) -> T:
    """Run a sync function in an executor."""
    loop = asyncio.get_event_loop()

    if kwargs:
        # If we have keyword arguments, create a partial function
        import functools

        func = functools.partial(func, **kwargs)

    return await loop.run_in_executor(executor, func, *args)


class AsyncContextStack:
    """Async context manager for managing multiple async context managers."""

    def __init__(self) -> None:
        self._contexts: list[Any] = []
        self._entered: list[Any] = []

    def enter_context(self, context_manager: Any) -> None:
        """Add an async context manager to the stack."""
        self._contexts.append(context_manager)

    async def __aenter__(self) -> AsyncContextStack:
        """Enter all context managers."""
        for context in self._contexts:
            entered = await context.__aenter__()
            self._entered.append((context, entered))
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Exit all context managers in reverse order."""
        exceptions = []

        for context, _entered in reversed(self._entered):
            try:
                await context.__aexit__(exc_type, exc_val, exc_tb)
            except Exception as e:
                exceptions.append(e)

        if exceptions:
            # If we have exceptions during cleanup, raise the first one
            raise exceptions[0]


async def wait_for_condition(
    condition: Callable[[], bool | Awaitable[bool]],
    timeout: float,
    poll_interval: float = 0.1,
    timeout_message: str | None = None,
) -> None:
    """Wait for a condition to become true."""
    start_time = asyncio.get_event_loop().time()

    while True:
        try:
            # Check if condition is an async function
            result = condition()
            if asyncio.iscoroutine(result):
                is_ready = await result
            else:
                is_ready = result

            if is_ready:
                return

        except Exception:
            # Condition check failed, continue polling
            pass

        # Check timeout
        elapsed = asyncio.get_event_loop().time() - start_time
        if elapsed >= timeout:
            message = timeout_message or f"Condition not met within {timeout}s"
            raise TimeoutError(message)

        # Wait before next check
        await asyncio.sleep(poll_interval)


class TaskGroup:
    """Simplified task group for managing concurrent tasks."""

    def __init__(self) -> None:
        self._tasks: list[asyncio.Task[Any]] = []

    def create_task(self, coro: Awaitable[T]) -> asyncio.Task[T]:
        """Create a task and add it to the group."""
        task = asyncio.create_task(coro)
        self._tasks.append(task)
        return task

    async def wait_all(self, timeout: float | None = None) -> list[Any]:
        """Wait for all tasks to complete."""
        if not self._tasks:
            return []

        done, pending = await asyncio.wait(
            self._tasks,
            timeout=timeout,
            return_when=asyncio.ALL_COMPLETED,
        )

        # Cancel any pending tasks
        for task in pending:
            task.cancel()

        # Gather results, including exceptions
        results = []
        for task in done:
            try:
                result = await task
                results.append(result)
            except Exception as e:
                results.append(e)

        return results

    async def wait_first(self, timeout: float | None = None) -> Any:
        """Wait for the first task to complete."""
        if not self._tasks:
            return None

        done, pending = await asyncio.wait(
            self._tasks,
            timeout=timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )

        # Cancel remaining tasks
        for task in pending:
            task.cancel()

        if done:
            task = done.pop()
            return await task

        raise TimeoutError("No tasks completed within timeout")

    def cancel_all(self) -> None:
        """Cancel all tasks in the group."""
        for task in self._tasks:
            if not task.done():
                task.cancel()


async def aenumerate(async_iterable: Any, start: int = 0) -> Any:
    """Async version of enumerate."""
    index = start
    async for item in async_iterable:
        yield index, item
        index += 1


async def anext(async_iterator: Any, default: Any = None) -> Any:
    """Async version of next()."""
    try:
        return await async_iterator.__anext__()
    except StopAsyncIteration:
        if default is not None:
            return default
        raise
