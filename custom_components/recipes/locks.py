"""One lock per recipe's media folder, pure Python (asyncio only; tested in test_parser.py).

Whoever writes into a recipe's folder holds that recipe's lock: the pipeline for the whole
reading, adding or removing a photo for a moment. Other recipes never wait for it.

``settle`` runs at the end of every hold, still under the lock, so work that had to wait
while the folder was busy (renaming it after a title change, removing the folder of a recipe
deleted meanwhile) is done by whoever releases it.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager


class _Entry:
    __slots__ = ("lock", "users")

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.users = 0  # holding or waiting; the entry goes when it is 0


class RecipeLocks:
    """A lock per recipe id, made when first needed and dropped when nobody uses it."""

    def __init__(self, settle: Callable[[str], Awaitable[None]]) -> None:
        self._settle = settle
        self._entries: dict[str, _Entry] = {}

    def busy(self, recipe_id: str) -> bool:
        """True while someone holds this recipe's lock."""
        entry = self._entries.get(recipe_id)
        return entry is not None and entry.lock.locked()

    def __len__(self) -> int:
        return len(self._entries)

    @asynccontextmanager
    async def hold(self, recipe_id: str) -> AsyncIterator[None]:
        """``async with locks.hold(id):`` waits only for the same recipe."""
        entry = self._entries.setdefault(recipe_id, _Entry())
        entry.users += 1
        try:
            async with entry.lock:
                try:
                    yield
                finally:
                    await self._settle(recipe_id)
        finally:
            entry.users -= 1
            if not entry.users and self._entries.get(recipe_id) is entry:
                del self._entries[recipe_id]
