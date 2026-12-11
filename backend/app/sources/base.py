"""The interface every data source implements."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from backend.app.claims import Claim, SourceKind
from backend.app.schema import Reading


class Source(ABC):
    """A stream of validated readings. Only one source is active at a time.

    Usage: `await start()`, then `async for reading in source`, then `await stop()`.
    """

    kind: SourceKind
    rejected: int = 0  # malformed messages so far, shown in /api/health

    @property
    @abstractmethod
    def claim(self) -> Claim | None:
        """Label of the data before any session marks it as a real test."""

    @abstractmethod
    async def start(self) -> None:
        """Open the device or reset the clock."""

    @abstractmethod
    async def stop(self) -> None:
        """Release everything and end the iteration."""

    @abstractmethod
    def __aiter__(self) -> AsyncIterator[Reading]:
        """Yield readings until stopped."""
