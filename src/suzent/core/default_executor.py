"""A default executor that a stopped server does not wait for.

``asyncio.run`` ends by shutting down the loop's default executor and joining
its workers, for up to five minutes on Python 3.12. A worker still busy with a
long job -- the startup warm-up importing litellm, a git probe, a tool call --
then keeps a backend whose shutdown already finished alive, until whoever is
stopping it gives up and kills it with its children. The server exits through
``os._exit`` right after the loop closes, so nothing those workers would still
do is wanted.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

# The executor watchdog finds the workers by asyncio's own thread name prefix.
_THREAD_NAME_PREFIX = "asyncio"


class NonJoiningExecutor(ThreadPoolExecutor):
    """Drops queued jobs on shutdown and never waits for running ones."""

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        super().shutdown(wait=False, cancel_futures=True)


def install_non_joining_default_executor(
    loop: asyncio.AbstractEventLoop,
) -> NonJoiningExecutor:
    """Make `loop` run ``to_thread`` jobs on an executor it does not join at close."""
    executor = NonJoiningExecutor(thread_name_prefix=_THREAD_NAME_PREFIX)
    loop.set_default_executor(executor)
    return executor
