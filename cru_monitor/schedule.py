"""Business-hours scheduling for the periodic checker.

Restricts checks to administration office hours (default 08:00-17:00,
Monday-Friday, Europe/Warsaw) and optionally skips Polish public
holidays (dni ustawowo wolne od pracy), when the offices publishing to
the CRU are closed anyway.

Polish public holidays include movable feasts (Easter Monday, Corpus
Christi, Pentecost), so they are resolved with the optional ``holidays``
package. If that package is not installed, holiday skipping is disabled
with a warning and weekday/hours restrictions still apply.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time as dt_time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)


@dataclass
class ScheduleConfig:
    """When the periodic checker is allowed to run."""

    enabled: bool = True
    start_hour: int = 8
    end_hour: int = 18  # exclusive: last active minute is end_hour - 1 : 59
    skip_weekends: bool = True
    skip_holidays: bool = True
    timezone: str = "Europe/Warsaw"


class BusinessHours:
    """Decides whether the checker may run at a given moment and, if not,
    how long to wait until the next open window."""

    def __init__(self, config: ScheduleConfig):
        self.config = config
        self.tz = ZoneInfo(config.timezone)
        self._holidays = None
        if config.enabled and config.skip_holidays:
            try:
                import holidays

                self._holidays = holidays.Poland()
            except ImportError:
                logger.warning(
                    "skip_holidays is enabled but the 'holidays' package is not "
                    "installed; Polish public holidays will NOT be skipped. "
                    "Install it with 'pip install holidays'."
                )

    def now(self) -> datetime:
        return datetime.now(self.tz)

    def _is_business_day(self, day: date) -> bool:
        if self.config.skip_weekends and day.weekday() >= 5:  # Sat/Sun
            return False
        if self._holidays is not None and day in self._holidays:
            return False
        return True

    def is_open(self, dt: Optional[datetime] = None) -> bool:
        """True if checks are allowed at ``dt`` (defaults to now)."""
        if not self.config.enabled:
            return True
        if dt is None:
            dt = self.now()
        if not self._is_business_day(dt.date()):
            return False
        return self.config.start_hour <= dt.hour < self.config.end_hour

    def next_open(self, dt: Optional[datetime] = None) -> datetime:
        """The next datetime at which checks are allowed. Returns ``dt``
        itself if already open."""
        if dt is None:
            dt = self.now()
        if self.is_open(dt):
            return dt

        # Later today, if it's a business day and we're before opening.
        if self._is_business_day(dt.date()):
            today_open = dt.replace(
                hour=self.config.start_hour, minute=0, second=0, microsecond=0
            )
            if dt < today_open:
                return today_open

        # Otherwise the start of the next business day.
        for offset in range(1, 400):
            day = dt.date() + timedelta(days=offset)
            if self._is_business_day(day):
                return datetime.combine(
                    day, dt_time(hour=self.config.start_hour), tzinfo=self.tz
                )
        raise RuntimeError("No business day found within a year")

    def seconds_until_open(self, dt: Optional[datetime] = None) -> float:
        """Seconds to sleep until the next open window; 0.0 if open now."""
        if dt is None:
            dt = self.now()
        return max(0.0, (self.next_open(dt) - dt).total_seconds())
