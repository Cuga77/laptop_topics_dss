from dataclasses import dataclass, field
from datetime import datetime, timezone


class Event:
    """Базовый класс доменного события."""


@dataclass(frozen=True)
class LaptopAdded(Event):
    laptop_id: int
    name: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class LaptopUpdated(Event):
    laptop_id: int
    name: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class LaptopDeleted(Event):
    laptop_id: int
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class UserCreated(Event):
    user_id: int
    username: str
    role: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class UserUpdated(Event):
    user_id: int
    username: str
    role: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class UserPreferencesUpdated(Event):
    user_id: int
    username: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class UserDeleted(Event):
    user_id: int
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class RankingRecalculated(Event):
    alternatives_count: int
    pareto_count: int
    top_laptop_name: str
    top_closeness: float
    username: str = "anonymous"
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
