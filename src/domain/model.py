from collections.abc import Mapping
from dataclasses import dataclass, field
from math import isfinite
from types import MappingProxyType
from typing import Literal

from src.domain.events import Event, LaptopUpdated, UserPreferencesUpdated, UserUpdated

CriterionDirection = Literal["min", "max"]
UserRole = Literal["admin", "user"]
VALID_ROLES: tuple[str, ...] = ("admin", "user")


@dataclass(frozen=True)
class CriterionSpec:
    code: str
    title: str
    unit: str
    direction: CriterionDirection


CRITERIA_SPECS: tuple[CriterionSpec, ...] = (
    CriterionSpec("price", "Цена", "тыс. руб.", "min"),
    CriterionSpec("cpu_score", "Производительность CPU", "баллы", "max"),
    CriterionSpec("ram_gb", "Объём ОЗУ", "ГБ", "max"),
    CriterionSpec("ssd_gb", "Объём SSD", "ГБ", "max"),
    CriterionSpec("battery_hours", "Автономность", "ч", "max"),
    CriterionSpec("weight_kg", "Вес", "кг", "min"),
    CriterionSpec("screen_score", "Качество экрана", "баллы (1–10)", "max"),
)

CRITERIA_CODES: tuple[str, ...] = tuple(spec.code for spec in CRITERIA_SPECS)


@dataclass(frozen=True)
class CriteriaWeights:
    """Объект-значение: нормированные веса 7 критериев."""

    values: Mapping[str, float]

    def __post_init__(self) -> None:
        unknown = set(self.values.keys()) - set(CRITERIA_CODES)
        if unknown:
            raise ValueError(
                f"Неизвестные критерии: {', '.join(sorted(unknown))}"
            )

        cleaned: dict[str, float] = {}
        for code in CRITERIA_CODES:
            val = float(self.values.get(code, 0.0))
            if not isfinite(val):
                raise ValueError("Вес должен быть конечным числом.")
            if val < 0:
                raise ValueError(
                    f"Вес критерия '{code}' не может быть отрицательным: {val}"
                )
            cleaned[code] = val

        total = sum(cleaned.values())
        if not isfinite(total) or total <= 0:
            raise ValueError("Сумма весов критериев должна быть конечной и положительной.")

        normalized = {code: cleaned[code] / total for code in CRITERIA_CODES}
        object.__setattr__(self, "values", MappingProxyType(normalized))

    @classmethod
    def default(cls) -> "CriteriaWeights":
        return cls(
            {
                "price": 20,
                "cpu_score": 20,
                "ram_gb": 15,
                "ssd_gb": 10,
                "battery_hours": 15,
                "weight_kg": 10,
                "screen_score": 10,
            }
        )

    def as_vector(self) -> list[float]:
        return [self.values[code] for code in CRITERIA_CODES]


@dataclass
class Laptop:
    """Доменная сущность (агрегат): рабочий ноутбук."""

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
    id: int | None = None
    events: list[Event] = field(default_factory=list, repr=False, compare=False)

    def __post_init__(self) -> None:
        self._validate_and_normalize()

    def _validate_and_normalize(self) -> None:
        self.name = self.name.strip()
        self.brand = self.brand.strip()
        self.notes = self.notes.strip()

        if not self.name:
            raise ValueError("Название модели не может быть пустым.")
        if not self.brand:
            raise ValueError("Бренд не может быть пустым.")
        if not all(map(isfinite, self.criteria_vector())):
            raise ValueError("Значения критериев должны быть конечными.")
        if self.price <= 0:
            raise ValueError("Цена должна быть положительной.")
        if self.cpu_score <= 0:
            raise ValueError("Производительность CPU должна быть положительной.")
        if self.ram_gb <= 0 or self.ssd_gb <= 0:
            raise ValueError("Объём RAM и SSD должны быть положительными.")
        if self.battery_hours <= 0 or self.weight_kg <= 0:
            raise ValueError("Автономность и вес должны быть положительными.")
        if not (1.0 <= self.screen_score <= 10.0):
            raise ValueError("Оценка экрана должна находиться в диапазоне от 1 до 10.")

    def update(
        self,
        *,
        name: str,
        brand: str,
        price: float,
        cpu_score: float,
        ram_gb: int,
        ssd_gb: int,
        battery_hours: float,
        weight_kg: float,
        screen_score: float,
        notes: str = "",
    ) -> None:
        """Обновляет характеристики агрегата и порождает доменное событие."""
        self.name = name
        self.brand = brand
        self.price = price
        self.cpu_score = cpu_score
        self.ram_gb = ram_gb
        self.ssd_gb = ssd_gb
        self.battery_hours = battery_hours
        self.weight_kg = weight_kg
        self.screen_score = screen_score
        self.notes = notes
        self._validate_and_normalize()
        self.events.append(LaptopUpdated(laptop_id=self.id or 0, name=self.name))

    def criteria_vector(self) -> list[float]:
        return [
            float(self.price),
            float(self.cpu_score),
            float(self.ram_gb),
            float(self.ssd_gb),
            float(self.battery_hours),
            float(self.weight_kg),
            float(self.screen_score),
        ]


@dataclass
class User:
    """Доменная сущность (агрегат): пользователь системы и его предпочтения."""

    username: str
    display_name: str
    role: UserRole = "user"
    weights: CriteriaWeights = field(default_factory=CriteriaWeights.default)
    id: int | None = None
    events: list[Event] = field(default_factory=list, repr=False, compare=False)

    def __post_init__(self) -> None:
        self._validate_and_normalize()

    def _validate_and_normalize(self) -> None:
        self.username = self.username.strip().lower()
        self.display_name = self.display_name.strip()

        if not self.username:
            raise ValueError("Логин пользователя не может быть пустым.")
        if " " in self.username:
            raise ValueError("Логин пользователя не должен содержать пробелов.")
        if not self.display_name:
            raise ValueError("Отображаемое имя пользователя не может быть пустым.")
        if self.role not in VALID_ROLES:
            raise ValueError(
                f"Недопустимая роль '{self.role}'. Ожидается: {', '.join(VALID_ROLES)}."
            )

    def update(
        self,
        *,
        display_name: str,
        role: UserRole,
        weights: CriteriaWeights | None = None,
    ) -> None:
        self.display_name = display_name
        self.role = role
        if weights is not None:
            self.weights = weights
        self._validate_and_normalize()
        self.events.append(
            UserUpdated(user_id=self.id or 0, username=self.username, role=self.role)
        )

    def update_preferences(self, weights: CriteriaWeights) -> None:
        self.weights = weights
        self.events.append(
            UserPreferencesUpdated(user_id=self.id or 0, username=self.username)
        )


@dataclass(frozen=True)
class TopsisRankedItem:
    rank: int
    laptop: Laptop
    distance_ideal: float
    distance_anti_ideal: float
    closeness: float
    is_pareto: bool = False


@dataclass(frozen=True)
class TopsisResult:
    items: list[TopsisRankedItem]
    ideal_solution: dict[str, float]
    anti_ideal_solution: dict[str, float]
    ideal_raw_values: Mapping[str, float]
    anti_ideal_raw_values: Mapping[str, float]
    pareto_count: int = 0
