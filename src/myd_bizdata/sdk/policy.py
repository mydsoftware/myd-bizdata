"""سیاست‌های عمومی کنترل نرخ و retry."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Type

from .errors import RetryableExtractionError


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0
    retry_on: tuple[Type[Exception], ...] = (RetryableExtractionError,)

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts باید حداقل 1 باشد")
        if self.base_delay_seconds < 0 or self.max_delay_seconds < 0:
            raise ValueError("زمان‌های retry نمی‌توانند منفی باشند")
        if self.max_delay_seconds < self.base_delay_seconds:
            raise ValueError("max_delay_seconds نباید از base_delay_seconds کمتر باشد")

    def delay_for(self, failed_attempt: int) -> float:
        if failed_attempt < 1:
            raise ValueError("شماره تلاش باید مثبت باشد")
        delay = self.base_delay_seconds * (2 ** (failed_attempt - 1))
        return min(delay, self.max_delay_seconds)

    def should_retry(self, error: Exception, failed_attempt: int) -> bool:
        return failed_attempt < self.max_attempts and isinstance(error, self.retry_on)


class AsyncRateLimiter:
    """حداقل فاصله بین شروع درخواست‌ها؛ مستقل از کتابخانه HTTP."""

    def __init__(self, min_interval_seconds: float = 1.0) -> None:
        if min_interval_seconds < 0:
            raise ValueError("min_interval_seconds نمی‌تواند منفی باشد")
        self.min_interval_seconds = min_interval_seconds
        self._lock = asyncio.Lock()
        self._last_started: float | None = None

    async def acquire(self) -> None:
        async with self._lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            if self._last_started is not None:
                wait_for = self.min_interval_seconds - (now - self._last_started)
                if wait_for > 0:
                    await asyncio.sleep(wait_for)
            self._last_started = loop.time()
