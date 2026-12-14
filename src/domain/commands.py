from dataclasses import dataclass
from typing import Optional


class Command:
    """Базовый класс команды сервисного слоя."""


@dataclass(frozen=True)
class AddLaptop(Command):
    name: str
    brand: str
    price: float
    cpu_score: float
    ram_gb: int
    ssd_gb: int
    battery_hours: float
    weight_kg: float
    screen_score: float
    notes: str = ""
    actor_user_id: Optional[int] = None


@dataclass(frozen=True)
class UpdateLaptop(Command):
    laptop_id: int
    name: str
    brand: str
    price: float
    cpu_score: float
    ram_gb: int
    ssd_gb: int
    battery_hours: float
    weight_kg: float
    screen_score: float
    notes: str = ""
    actor_user_id: Optional[int] = None


@dataclass(frozen=True)
class DeleteLaptop(Command):
    laptop_id: int
    actor_user_id: Optional[int] = None


@dataclass(frozen=True)
class CreateUser(Command):
    username: str
    display_name: str
    role: str
    weights: Optional[dict[str, float]] = None
    actor_user_id: Optional[int] = None


@dataclass(frozen=True)
class UpdateUser(Command):
    user_id: int
    display_name: str
    role: str
    weights: Optional[dict[str, float]] = None
    actor_user_id: Optional[int] = None


@dataclass(frozen=True)
class UpdateUserPreferences(Command):
    user_id: int
    weights: dict[str, float]
    actor_user_id: Optional[int] = None


@dataclass(frozen=True)
class DeleteUser(Command):
    user_id: int
    actor_user_id: Optional[int] = None


@dataclass(frozen=True)
class CalculateTopsisRanking(Command):
    weights: Optional[dict[str, float]] = None
    user_id: Optional[int] = None
    max_price: Optional[float] = None
    min_ram_gb: Optional[int] = None
    min_ssd_gb: Optional[int] = None
    max_weight_kg: Optional[float] = None
