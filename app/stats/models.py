"""Database models for statistics."""

from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass
class UserActivity:
    """One row of the users table."""

    user_id: int
    username: Optional[str]
    first_name: Optional[str]
    last_activity: date
    total_requests: int = 0


@dataclass(frozen=True)
class DailyStats:
    """Aggregated counters for one calendar day."""

    date: date
    active_users: int
    total_requests: int
    new_users: int = 0
