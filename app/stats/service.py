"""Service for managing bot statistics."""

import asyncio
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import aiosqlite
from loguru import logger

from app.stats.models import DailyStats

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_activity DATE,
        total_requests INTEGER DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS daily_stats (
        date DATE PRIMARY KEY,
        active_users INTEGER DEFAULT 0,
        total_requests INTEGER DEFAULT 0,
        new_users INTEGER DEFAULT 0
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_users_last_activity
    ON users(last_activity)
    """,
)


class StatsService:
    """SQLite counters: who writes to the bot, and how many rates they asked for.

    ``record_user_activity`` always registers the user as seen today
    (new-user and active-user counters). It only increments the request
    counters when ``count_request`` is set, so opening the custom-code
    dialog or sending gibberish does not inflate the request numbers.
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._write_lock = asyncio.Lock()

    async def initialize(self) -> None:
        """Create the database file and tables if they do not exist yet."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as conn:
            for statement in SCHEMA:
                await conn.execute(statement)
            await conn.commit()
            logger.info(f"Statistics database initialized: {self.db_path}")

    async def record_user_activity(
        self,
        user_id: int,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
        *,
        count_request: bool = False,
    ) -> None:
        """Register a user sighting; optionally count one currency request."""
        today = date.today()

        async with self._write_lock, aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                "SELECT last_activity, total_requests FROM users WHERE user_id = ?",
                (user_id,),
            )
            row = await cursor.fetchone()
            request_delta = 1 if count_request else 0

            if row is None:
                await conn.execute(
                    """
                    INSERT INTO users (user_id, username, first_name, last_activity, total_requests)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (user_id, username, first_name, today.isoformat(), request_delta),
                )
                await self._add_daily(conn, today, active=1, requests=request_delta, new_users=1)
            else:
                last_activity = datetime.fromisoformat(row["last_activity"]).date() if row["last_activity"] else None
                await conn.execute(
                    """
                    UPDATE users
                    SET username = ?, first_name = ?, last_activity = ?, total_requests = ?
                    WHERE user_id = ?
                    """,
                    (username, first_name, today.isoformat(), row["total_requests"] + request_delta, user_id),
                )
                if last_activity != today or request_delta:
                    await self._add_daily(
                        conn,
                        today,
                        active=1 if last_activity != today else 0,
                        requests=request_delta,
                        new_users=0,
                    )

            await conn.commit()

    async def _add_daily(
        self,
        conn: aiosqlite.Connection,
        day: date,
        *,
        active: int,
        requests: int,
        new_users: int,
    ) -> None:
        """Add deltas to one daily_stats row, creating it on first use."""
        await conn.execute(
            """
            INSERT INTO daily_stats (date, active_users, total_requests, new_users)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                active_users = active_users + excluded.active_users,
                total_requests = total_requests + excluded.total_requests,
                new_users = new_users + excluded.new_users
            """,
            (day.isoformat(), active, requests, new_users),
        )

    async def get_total_users(self) -> int:
        """Get total number of registered users."""
        async with aiosqlite.connect(self.db_path) as conn:
            cursor = await conn.execute("SELECT COUNT(*) FROM users")
            row = await cursor.fetchone()
            return int(row[0]) if row else 0

    async def get_daily_stats(self, day: Optional[date] = None) -> DailyStats:
        """Get statistics for a specific day (default: today)."""
        if day is None:
            day = date.today()

        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                "SELECT * FROM daily_stats WHERE date = ?",
                (day.isoformat(),),
            )
            row = await cursor.fetchone()

            if row:
                return DailyStats(
                    date=day,
                    active_users=row["active_users"],
                    total_requests=row["total_requests"],
                    new_users=row["new_users"],
                )
            return DailyStats(date=day, active_users=0, total_requests=0, new_users=0)

    async def get_stats_for_period(self, start_date: date, end_date: date) -> list[DailyStats]:
        """Get statistics for a date range."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                SELECT * FROM daily_stats
                WHERE date BETWEEN ? AND ?
                ORDER BY date DESC
                """,
                (start_date.isoformat(), end_date.isoformat()),
            )
            rows = await cursor.fetchall()

            return [
                DailyStats(
                    date=datetime.fromisoformat(row["date"]).date(),
                    active_users=row["active_users"],
                    total_requests=row["total_requests"],
                    new_users=row["new_users"],
                )
                for row in rows
            ]

    async def get_recent_stats(self, days: int = 7) -> list[DailyStats]:
        """Get statistics for the last N days, today included."""
        end_date = date.today()
        start_date = date.fromordinal(end_date.toordinal() - days + 1)
        return await self.get_stats_for_period(start_date, end_date)
