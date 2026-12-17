from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.adapters.orm import create_session_factory
from src.domain import commands
from src.domain.model import CRITERIA_SPECS, Laptop, User
from src.seed import seed_if_empty
from src.service_layer.messagebus import MessageBus
from src.service_layer.unit_of_work import SqlAlchemyUnitOfWork

STATIC_DIR = Path(__file__).resolve().parent / "static"


class CriterionOutSchema(BaseModel):
    code: str
    title: str
    unit: str
    direction: Literal["min", "max"]


class LaptopCreateSchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    brand: str = Field(..., min_length=1, max_length=100)
    price: float = Field(..., gt=0, description="Цена, тыс. руб.")
    cpu_score: float = Field(..., gt=0, description="Производительность CPU (баллы)")
    ram_gb: int = Field(..., gt=0, description="Объём ОЗУ, ГБ")
    ssd_gb: int = Field(..., gt=0, description="Объём SSD, ГБ")
    battery_hours: float = Field(..., gt=0, description="Автономность, ч")
    weight_kg: float = Field(..., gt=0, description="Вес, кг")
    screen_score: float = Field(
        ..., ge=1.0, le=10.0, description="Качество экрана (1–10)"
    )
    notes: str = ""


class LaptopOutSchema(BaseModel):
    id: int
    name: str
    brand: str
    price: float
    cpu_score: float
    ram_gb: int
    ssd_gb: int
    battery_hours: float
    weight_kg: float
    screen_score: float
    notes: str

    @classmethod
    def from_domain(cls, laptop: Laptop) -> "LaptopOutSchema":
        return cls(
            id=laptop.id or 0,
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


class UserCreateSchema(BaseModel):
    username: str = Field(..., min_length=1, max_length=80)
    display_name: str = Field(..., min_length=1, max_length=150)
    role: Literal["admin", "user"] = "user"
    weights: Optional[dict[str, float]] = None


class UserUpdateSchema(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=150)
    role: Literal["admin", "user"] = "user"
    weights: Optional[dict[str, float]] = None


class UserPreferencesSchema(BaseModel):
    weights: dict[str, float]


class LoginRequestSchema(BaseModel):
    username: str = Field(..., min_length=1, max_length=80)


class UserOutSchema(BaseModel):
    id: int
    username: str
    display_name: str
    role: Literal["admin", "user"]
    weights: dict[str, float]

    @classmethod
    def from_domain(cls, user: User) -> "UserOutSchema":
        return cls(
            id=user.id or 0,
            username=user.username,
            display_name=user.display_name,
            role=user.role,
            weights=dict(user.weights.values),
        )


class RankingRequestSchema(BaseModel):
    user_id: Optional[int] = None
    weights: Optional[dict[str, float]] = None
    max_price: Optional[float] = Field(default=None, gt=0)
    min_ram_gb: Optional[int] = Field(default=None, gt=0)
    min_ssd_gb: Optional[int] = Field(default=None, gt=0)
    max_weight_kg: Optional[float] = Field(default=None, gt=0)


class RankedItemOutSchema(BaseModel):
    rank: int
    distance_ideal: float
    distance_anti_ideal: float
    closeness: float
    is_pareto: bool
    laptop: LaptopOutSchema


class RankingResponseSchema(BaseModel):
    username: str
    normalized_weights: dict[str, float]
    pareto_count: int
    ideal_solution: dict[str, float]
    anti_ideal_solution: dict[str, float]
    ideal_raw_values: dict[str, float]
    anti_ideal_raw_values: dict[str, float]
    results: list[RankedItemOutSchema]


class DeleteResponseSchema(BaseModel):
    deleted: bool
    id: int


def _handle_domain_errors(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    raise exc


def create_app(database_url: str = "sqlite:///./laptops.db") -> FastAPI:
    session_factory = create_session_factory(database_url)
    seed_if_empty(SqlAlchemyUnitOfWork(session_factory))

    app = FastAPI(
        title="СППР подбора рабочего ноутбука (TOPSIS + Парето)",
        description=(
            "Веб-сервис многокритериального выбора с ролевой моделью, "
            "предпочтениями пользователей, анализом Парето и архитектурой DDD / Event-Driven."
        ),
        version="3.0.0",
    )

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def get_bus() -> MessageBus:
        return MessageBus(SqlAlchemyUnitOfWork(session_factory))

    @app.get("/", include_in_schema=False)
    def serve_ui() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/criteria", response_model=list[CriterionOutSchema])
    def get_criteria() -> list[CriterionOutSchema]:
        return [
            CriterionOutSchema(
                code=s.code,
                title=s.title,
                unit=s.unit,
                direction=s.direction,
            )
            for s in CRITERIA_SPECS
        ]

    # --- Пользователи и простая авторизация ---

    @app.post("/api/auth/login", response_model=UserOutSchema)
    def login(payload: LoginRequestSchema) -> UserOutSchema:
        uow = SqlAlchemyUnitOfWork(session_factory)
        with uow:
            user = uow.users.get_by_username(payload.username)
            if user is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Пользователь '{payload.username}' не найден.",
                )
            return UserOutSchema.from_domain(user)

    @app.get("/api/users", response_model=list[UserOutSchema])
    def list_users() -> list[UserOutSchema]:
        uow = SqlAlchemyUnitOfWork(session_factory)
        with uow:
            return [UserOutSchema.from_domain(u) for u in uow.users.list_all()]

    @app.post("/api/users", status_code=201, response_model=UserOutSchema)
    def create_user(
        payload: UserCreateSchema,
        x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    ) -> UserOutSchema:
        bus = get_bus()
        try:
            saved = bus.handle(
                commands.CreateUser(
                    username=payload.username,
                    display_name=payload.display_name,
                    role=payload.role,
                    weights=payload.weights,
                    actor_user_id=x_user_id,
                )
            )
        except (PermissionError, KeyError, ValueError) as exc:
            raise _handle_domain_errors(exc) from exc
        return UserOutSchema.from_domain(saved)

    @app.put("/api/users/{user_id}", response_model=UserOutSchema)
    def update_user(
        user_id: int,
        payload: UserUpdateSchema,
        x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    ) -> UserOutSchema:
        bus = get_bus()
        try:
            saved = bus.handle(
                commands.UpdateUser(
                    user_id=user_id,
                    display_name=payload.display_name,
                    role=payload.role,
                    weights=payload.weights,
                    actor_user_id=x_user_id,
                )
            )
        except (PermissionError, KeyError, ValueError) as exc:
            raise _handle_domain_errors(exc) from exc
        return UserOutSchema.from_domain(saved)

    @app.put("/api/users/{user_id}/preferences", response_model=UserOutSchema)
    def update_user_preferences(
        user_id: int,
        payload: UserPreferencesSchema,
        x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    ) -> UserOutSchema:
        bus = get_bus()
        try:
            saved = bus.handle(
                commands.UpdateUserPreferences(
                    user_id=user_id,
                    weights=payload.weights,
                    actor_user_id=x_user_id,
                )
            )
        except (PermissionError, KeyError, ValueError) as exc:
            raise _handle_domain_errors(exc) from exc
        return UserOutSchema.from_domain(saved)

    @app.delete("/api/users/{user_id}", response_model=DeleteResponseSchema)
    def delete_user(
        user_id: int,
        x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    ) -> DeleteResponseSchema:
        bus = get_bus()
        try:
            bus.handle(commands.DeleteUser(user_id=user_id, actor_user_id=x_user_id))
        except (PermissionError, KeyError, ValueError) as exc:
            raise _handle_domain_errors(exc) from exc
        return DeleteResponseSchema(deleted=True, id=user_id)

    # --- База альтернатив (ноутбуков) ---

    @app.get("/api/laptops", response_model=list[LaptopOutSchema])
    def list_laptops(
        max_price: Optional[float] = None,
        min_ram_gb: Optional[int] = None,
        min_ssd_gb: Optional[int] = None,
        max_weight_kg: Optional[float] = None,
    ) -> list[LaptopOutSchema]:
        uow = SqlAlchemyUnitOfWork(session_factory)
        with uow:
            items = uow.laptops.list_all(
                max_price=max_price,
                min_ram_gb=min_ram_gb,
                min_ssd_gb=min_ssd_gb,
                max_weight_kg=max_weight_kg,
            )
            return [LaptopOutSchema.from_domain(item) for item in items]

    @app.post("/api/laptops", status_code=201, response_model=LaptopOutSchema)
    def create_laptop(
        payload: LaptopCreateSchema,
        x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    ) -> LaptopOutSchema:
        bus = get_bus()
        try:
            saved = bus.handle(
                commands.AddLaptop(
                    **payload.model_dump(),
                    actor_user_id=x_user_id,
                )
            )
        except (PermissionError, KeyError, ValueError) as exc:
            raise _handle_domain_errors(exc) from exc
        return LaptopOutSchema.from_domain(saved)

    @app.put("/api/laptops/{laptop_id}", response_model=LaptopOutSchema)
    def update_laptop(
        laptop_id: int,
        payload: LaptopCreateSchema,
        x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    ) -> LaptopOutSchema:
        bus = get_bus()
        try:
            saved = bus.handle(
                commands.UpdateLaptop(
                    laptop_id=laptop_id,
                    **payload.model_dump(),
                    actor_user_id=x_user_id,
                )
            )
        except (PermissionError, KeyError, ValueError) as exc:
            raise _handle_domain_errors(exc) from exc
        return LaptopOutSchema.from_domain(saved)

    @app.delete("/api/laptops/{laptop_id}", response_model=DeleteResponseSchema)
    def delete_laptop(
        laptop_id: int,
        x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    ) -> DeleteResponseSchema:
        bus = get_bus()
        try:
            bus.handle(
                commands.DeleteLaptop(laptop_id=laptop_id, actor_user_id=x_user_id)
            )
        except (PermissionError, KeyError, ValueError) as exc:
            raise _handle_domain_errors(exc) from exc
        return DeleteResponseSchema(deleted=True, id=laptop_id)

    # --- Ранжирование TOPSIS + Парето ---

    @app.post("/api/rank", response_model=RankingResponseSchema)
    def rank_laptops(
        payload: RankingRequestSchema,
        x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    ) -> RankingResponseSchema:
        bus = get_bus()
        if x_user_id is None:
            raise HTTPException(status_code=401, detail="Выберите профиль.")
        if payload.user_id is not None and payload.user_id != x_user_id:
            raise HTTPException(status_code=403, detail="Профиль не совпадает с текущим.")
        try:
            weights, topsis_result, username = bus.handle(
                commands.CalculateTopsisRanking(
                    weights=payload.weights,
                    user_id=x_user_id,
                    max_price=payload.max_price,
                    min_ram_gb=payload.min_ram_gb,
                    min_ssd_gb=payload.min_ssd_gb,
                    max_weight_kg=payload.max_weight_kg,
                )
            )
        except (PermissionError, KeyError, ValueError) as exc:
            raise _handle_domain_errors(exc) from exc

        return RankingResponseSchema(
            username=username,
            normalized_weights={k: round(v, 4) for k, v in weights.values.items()},
            pareto_count=topsis_result.pareto_count,
            ideal_solution=topsis_result.ideal_solution,
            anti_ideal_solution=topsis_result.anti_ideal_solution,
            ideal_raw_values=topsis_result.ideal_raw_values,
            anti_ideal_raw_values=topsis_result.anti_ideal_raw_values,
            results=[
                RankedItemOutSchema(
                    rank=r.rank,
                    distance_ideal=r.distance_ideal,
                    distance_anti_ideal=r.distance_anti_ideal,
                    closeness=r.closeness,
                    is_pareto=r.is_pareto,
                    laptop=LaptopOutSchema.from_domain(r.laptop),
                )
                for r in topsis_result.items
            ],
        )

    @app.get("/api/events")
    def get_recent_events() -> list[dict[str, Any]]:
        uow = SqlAlchemyUnitOfWork(session_factory)
        with uow:
            return uow.events.list_recent(limit=50)

    return app
