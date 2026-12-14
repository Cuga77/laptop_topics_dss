import json
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Optional

from sqlalchemy.orm import Session

from src.adapters.orm import DomainEventORM, LaptopORM, UserORM
from src.domain.model import Laptop, User


class AbstractLaptopRepository(ABC):
    def __init__(self) -> None:
        self.seen: list[Laptop] = []

    def add(self, laptop: Laptop) -> Laptop:
        saved = self._add(laptop)
        self.seen.append(saved)
        return saved

    def get(self, laptop_id: int) -> Optional[Laptop]:
        laptop = self._get(laptop_id)
        if laptop is not None:
            self.seen.append(laptop)
        return laptop

    def update(self, laptop: Laptop) -> Laptop:
        updated = self._update(laptop)
        if updated not in self.seen:
            self.seen.append(updated)
        return updated

    def delete(self, laptop_id: int) -> bool:
        return self._delete(laptop_id)

    def list_all(
        self,
        max_price: Optional[float] = None,
        min_ram_gb: Optional[int] = None,
        min_ssd_gb: Optional[int] = None,
        max_weight_kg: Optional[float] = None,
    ) -> list[Laptop]:
        return self._list_all(
            max_price=max_price,
            min_ram_gb=min_ram_gb,
            min_ssd_gb=min_ssd_gb,
            max_weight_kg=max_weight_kg,
        )

    @abstractmethod
    def _add(self, laptop: Laptop) -> Laptop:
        raise NotImplementedError

    @abstractmethod
    def _get(self, laptop_id: int) -> Optional[Laptop]:
        raise NotImplementedError

    @abstractmethod
    def _update(self, laptop: Laptop) -> Laptop:
        raise NotImplementedError

    @abstractmethod
    def _delete(self, laptop_id: int) -> bool:
        raise NotImplementedError

    @abstractmethod
    def _list_all(
        self,
        max_price: Optional[float] = None,
        min_ram_gb: Optional[int] = None,
        min_ssd_gb: Optional[int] = None,
        max_weight_kg: Optional[float] = None,
    ) -> list[Laptop]:
        raise NotImplementedError


class AbstractUserRepository(ABC):
    def __init__(self) -> None:
        self.seen: list[User] = []

    def add(self, user: User) -> User:
        saved = self._add(user)
        self.seen.append(saved)
        return saved

    def get(self, user_id: int) -> Optional[User]:
        user = self._get(user_id)
        if user is not None:
            self.seen.append(user)
        return user

    def get_by_username(self, username: str) -> Optional[User]:
        user = self._get_by_username(username)
        if user is not None:
            self.seen.append(user)
        return user

    def update(self, user: User) -> User:
        updated = self._update(user)
        if updated not in self.seen:
            self.seen.append(updated)
        return updated

    def delete(self, user_id: int) -> bool:
        return self._delete(user_id)

    def list_all(self) -> list[User]:
        return self._list_all()

    @abstractmethod
    def _add(self, user: User) -> User:
        raise NotImplementedError

    @abstractmethod
    def _get(self, user_id: int) -> Optional[User]:
        raise NotImplementedError

    @abstractmethod
    def _get_by_username(self, username: str) -> Optional[User]:
        raise NotImplementedError

    @abstractmethod
    def _update(self, user: User) -> User:
        raise NotImplementedError

    @abstractmethod
    def _delete(self, user_id: int) -> bool:
        raise NotImplementedError

    @abstractmethod
    def _list_all(self) -> list[User]:
        raise NotImplementedError


class AbstractEventRepository(ABC):
    @abstractmethod
    def add(
        self,
        event_type: str,
        payload: dict[str, Any],
        occurred_at: datetime,
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        raise NotImplementedError


class SqlAlchemyLaptopRepository(AbstractLaptopRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self.session = session

    def _add(self, laptop: Laptop) -> Laptop:
        record = LaptopORM(
            name=laptop.name,
            brand=laptop.brand,
            price=laptop.price,
            cpu_score=laptop.cpu_score,
            ram_gb=laptop.ram_gb,
            ssd_gb=laptop.ssd_gb,
            battery_hours=laptop.battery_hours,
            weight_kg=laptop.weight_kg,
            screen_score=laptop.screen_score,
            notes=laptop.notes,
        )
        self.session.add(record)
        self.session.flush()
        laptop.id = record.id
        return laptop

    def _get(self, laptop_id: int) -> Optional[Laptop]:
        record = self.session.get(LaptopORM, laptop_id)
        return record.to_domain() if record else None

    def _update(self, laptop: Laptop) -> Laptop:
        if laptop.id is None:
            raise ValueError("Невозможно обновить ноутбук без id.")
        record = self.session.get(LaptopORM, laptop.id)
        if record is None:
            raise KeyError(f"Ноутбук с id={laptop.id} не найден.")
        record.name = laptop.name
        record.brand = laptop.brand
        record.price = laptop.price
        record.cpu_score = laptop.cpu_score
        record.ram_gb = laptop.ram_gb
        record.ssd_gb = laptop.ssd_gb
        record.battery_hours = laptop.battery_hours
        record.weight_kg = laptop.weight_kg
        record.screen_score = laptop.screen_score
        record.notes = laptop.notes
        self.session.flush()
        return laptop

    def _delete(self, laptop_id: int) -> bool:
        record = self.session.get(LaptopORM, laptop_id)
        if record is None:
            return False
        self.session.delete(record)
        self.session.flush()
        return True

    def _list_all(
        self,
        max_price: Optional[float] = None,
        min_ram_gb: Optional[int] = None,
        min_ssd_gb: Optional[int] = None,
        max_weight_kg: Optional[float] = None,
    ) -> list[Laptop]:
        query = self.session.query(LaptopORM)
        if max_price is not None:
            query = query.filter(LaptopORM.price <= max_price)
        if min_ram_gb is not None:
            query = query.filter(LaptopORM.ram_gb >= min_ram_gb)
        if min_ssd_gb is not None:
            query = query.filter(LaptopORM.ssd_gb >= min_ssd_gb)
        if max_weight_kg is not None:
            query = query.filter(LaptopORM.weight_kg <= max_weight_kg)
        return [row.to_domain() for row in query.order_by(LaptopORM.id).all()]


class SqlAlchemyUserRepository(AbstractUserRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self.session = session

    def _add(self, user: User) -> User:
        record = UserORM(
            username=user.username,
            display_name=user.display_name,
            role=user.role,
            weights_json=json.dumps(dict(user.weights.values), ensure_ascii=False),
        )
        self.session.add(record)
        self.session.flush()
        user.id = record.id
        return user

    def _get(self, user_id: int) -> Optional[User]:
        record = self.session.get(UserORM, user_id)
        return record.to_domain() if record else None

    def _get_by_username(self, username: str) -> Optional[User]:
        record = (
            self.session.query(UserORM)
            .filter(UserORM.username == username.strip().lower())
            .first()
        )
        return record.to_domain() if record else None

    def _update(self, user: User) -> User:
        if user.id is None:
            raise ValueError("Невозможно обновить пользователя без id.")
        record = self.session.get(UserORM, user.id)
        if record is None:
            raise KeyError(f"Пользователь с id={user.id} не найден.")
        record.display_name = user.display_name
        record.role = user.role
        record.weights_json = json.dumps(dict(user.weights.values), ensure_ascii=False)
        self.session.flush()
        return user

    def _delete(self, user_id: int) -> bool:
        record = self.session.get(UserORM, user_id)
        if record is None:
            return False
        self.session.delete(record)
        self.session.flush()
        return True

    def _list_all(self) -> list[User]:
        rows = self.session.query(UserORM).order_by(UserORM.id).all()
        return [row.to_domain() for row in rows]


class SqlAlchemyEventRepository(AbstractEventRepository):
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(
        self,
        event_type: str,
        payload: dict[str, Any],
        occurred_at: datetime,
    ) -> None:
        record = DomainEventORM(
            event_type=event_type,
            payload_json=json.dumps(payload, ensure_ascii=False),
            occurred_at=occurred_at,
        )
        self.session.add(record)
        self.session.flush()

    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = (
            self.session.query(DomainEventORM)
            .order_by(DomainEventORM.id.desc())
            .limit(limit)
            .all()
        )
        result: list[dict[str, Any]] = []
        for row in rows:
            data = json.loads(row.payload_json)
            data["event_type"] = row.event_type
            result.append(data)
        return result
