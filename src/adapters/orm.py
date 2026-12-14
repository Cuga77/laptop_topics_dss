import json
from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from src.domain.model import CriteriaWeights, Laptop, User


class Base(DeclarativeBase):
    pass


class LaptopORM(Base):
    __tablename__ = "laptops"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    brand: Mapped[str] = mapped_column(String(100), nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    cpu_score: Mapped[float] = mapped_column(Float, nullable=False)
    ram_gb: Mapped[int] = mapped_column(Integer, nullable=False)
    ssd_gb: Mapped[int] = mapped_column(Integer, nullable=False)
    battery_hours: Mapped[float] = mapped_column(Float, nullable=False)
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    screen_score: Mapped[float] = mapped_column(Float, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    def to_domain(self) -> Laptop:
        return Laptop(
            id=self.id,
            name=self.name,
            brand=self.brand,
            price=self.price,
            cpu_score=self.cpu_score,
            ram_gb=self.ram_gb,
            ssd_gb=self.ssd_gb,
            battery_hours=self.battery_hours,
            weight_kg=self.weight_kg,
            screen_score=self.screen_score,
            notes=self.notes,
        )


class UserORM(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="user")
    weights_json: Mapped[str] = mapped_column(Text, nullable=False)

    def to_domain(self) -> User:
        raw_weights = json.loads(self.weights_json)
        return User(
            id=self.id,
            username=self.username,
            display_name=self.display_name,
            role=self.role,  # type: ignore[arg-type]
            weights=CriteriaWeights(raw_weights),
        )


class DomainEventORM(Base):
    __tablename__ = "domain_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def create_session_factory(database_url: str = "sqlite:///./laptops.db"):
    connect_args = (
        {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    )
    engine = create_engine(database_url, connect_args=connect_args)
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
