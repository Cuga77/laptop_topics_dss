from abc import ABC, abstractmethod
from typing import Iterator

from sqlalchemy.orm import sessionmaker

from src.adapters.repository import (
    AbstractEventRepository,
    AbstractLaptopRepository,
    AbstractUserRepository,
    SqlAlchemyEventRepository,
    SqlAlchemyLaptopRepository,
    SqlAlchemyUserRepository,
)
from src.domain.events import Event


class AbstractUnitOfWork(ABC):
    laptops: AbstractLaptopRepository
    users: AbstractUserRepository
    events: AbstractEventRepository

    def __init__(self) -> None:
        self._pending_events: list[Event] = []

    def __enter__(self) -> "AbstractUnitOfWork":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if exc_type is not None:
            self.rollback()

    def add_event(self, event: Event) -> None:
        self._pending_events.append(event)

    def collect_new_events(self) -> Iterator[Event]:
        for laptop in self.laptops.seen:
            while laptop.events:
                yield laptop.events.pop(0)
        for user in self.users.seen:
            while user.events:
                yield user.events.pop(0)
        while self._pending_events:
            yield self._pending_events.pop(0)

    @abstractmethod
    def spawn(self) -> "AbstractUnitOfWork":
        """Создаёт изолированный экземпляр UoW для побочных обработчиков событий."""
        raise NotImplementedError

    @abstractmethod
    def commit(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def rollback(self) -> None:
        raise NotImplementedError


class SqlAlchemyUnitOfWork(AbstractUnitOfWork):
    def __init__(self, session_factory: sessionmaker) -> None:
        super().__init__()
        self.session_factory = session_factory

    def __enter__(self) -> "SqlAlchemyUnitOfWork":
        self.session = self.session_factory()
        self.laptops = SqlAlchemyLaptopRepository(self.session)
        self.users = SqlAlchemyUserRepository(self.session)
        self.events = SqlAlchemyEventRepository(self.session)
        return super().__enter__()

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        super().__exit__(exc_type, exc_val, exc_tb)
        self.session.close()

    def spawn(self) -> "SqlAlchemyUnitOfWork":
        return SqlAlchemyUnitOfWork(self.session_factory)

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
