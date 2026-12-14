from dataclasses import asdict
from datetime import datetime, timezone
import logging

from src.domain import commands, events
from src.domain.model import CriteriaWeights, Laptop, TopsisResult, User
from src.domain.topsis import rank_laptops_topsis
from src.service_layer.unit_of_work import AbstractUnitOfWork

logger = logging.getLogger(__name__)


def _require_admin(uow: AbstractUnitOfWork, actor_user_id: int | None) -> User:
    if actor_user_id is None:
        raise PermissionError("Требуется авторизация с ролью администратора.")
    actor = uow.users.get(actor_user_id)
    if actor is None:
        raise PermissionError("Авторизованный пользователь не найден.")
    if actor.role != "admin":
        raise PermissionError("Операция доступна только пользователям с ролью 'admin'.")
    return actor


def add_laptop(cmd: commands.AddLaptop, uow: AbstractUnitOfWork) -> Laptop:
    with uow:
        _require_admin(uow, cmd.actor_user_id)
        laptop = Laptop(
            name=cmd.name,
            brand=cmd.brand,
            price=cmd.price,
            cpu_score=cmd.cpu_score,
            ram_gb=cmd.ram_gb,
            ssd_gb=cmd.ssd_gb,
            battery_hours=cmd.battery_hours,
            weight_kg=cmd.weight_kg,
            screen_score=cmd.screen_score,
            notes=cmd.notes,
        )
        saved = uow.laptops.add(laptop)
        saved.events.append(events.LaptopAdded(laptop_id=saved.id or 0, name=saved.name))
        uow.commit()
        return saved


def update_laptop(cmd: commands.UpdateLaptop, uow: AbstractUnitOfWork) -> Laptop:
    with uow:
        _require_admin(uow, cmd.actor_user_id)
        existing = uow.laptops.get(cmd.laptop_id)
        if existing is None:
            raise KeyError(f"Ноутбук с id={cmd.laptop_id} не найден.")
        existing.update(
            name=cmd.name,
            brand=cmd.brand,
            price=cmd.price,
            cpu_score=cmd.cpu_score,
            ram_gb=cmd.ram_gb,
            ssd_gb=cmd.ssd_gb,
            battery_hours=cmd.battery_hours,
            weight_kg=cmd.weight_kg,
            screen_score=cmd.screen_score,
            notes=cmd.notes,
        )
        saved = uow.laptops.update(existing)
        uow.commit()
        return saved


def delete_laptop(cmd: commands.DeleteLaptop, uow: AbstractUnitOfWork) -> bool:
    with uow:
        _require_admin(uow, cmd.actor_user_id)
        deleted = uow.laptops.delete(cmd.laptop_id)
        if not deleted:
            raise KeyError(f"Ноутбук с id={cmd.laptop_id} не найден.")
        uow.add_event(events.LaptopDeleted(laptop_id=cmd.laptop_id))
        uow.commit()
        return True


def create_user(cmd: commands.CreateUser, uow: AbstractUnitOfWork) -> User:
    with uow:
        existing_users = uow.users.list_all()
        # Первого администратора допускается создать при инициализации пустой БД
        if existing_users:
            _require_admin(uow, cmd.actor_user_id)

        if uow.users.get_by_username(cmd.username) is not None:
            raise ValueError(f"Пользователь '{cmd.username.strip().lower()}' уже существует.")

        weights = (
            CriteriaWeights(cmd.weights)
            if cmd.weights is not None
            else CriteriaWeights.default()
        )
        user = User(
            username=cmd.username,
            display_name=cmd.display_name,
            role=cmd.role,  # type: ignore[arg-type]
            weights=weights,
        )
        saved = uow.users.add(user)
        saved.events.append(
            events.UserCreated(
                user_id=saved.id or 0,
                username=saved.username,
                role=saved.role,
            )
        )
        uow.commit()
        return saved


def update_user(cmd: commands.UpdateUser, uow: AbstractUnitOfWork) -> User:
    with uow:
        _require_admin(uow, cmd.actor_user_id)
        existing = uow.users.get(cmd.user_id)
        if existing is None:
            raise KeyError(f"Пользователь с id={cmd.user_id} не найден.")

        if existing.role == "admin" and cmd.role != "admin":
            admins = [u for u in uow.users.list_all() if u.role == "admin"]
            if len(admins) <= 1:
                raise ValueError("Нельзя снять роль 'admin' с последнего администратора.")

        weights = CriteriaWeights(cmd.weights) if cmd.weights is not None else None
        existing.update(
            display_name=cmd.display_name,
            role=cmd.role,  # type: ignore[arg-type]
            weights=weights,
        )
        saved = uow.users.update(existing)
        uow.commit()
        return saved


def update_user_preferences(
    cmd: commands.UpdateUserPreferences,
    uow: AbstractUnitOfWork,
) -> User:
    with uow:
        if cmd.actor_user_id is None:
            raise PermissionError("Требуется авторизация для изменения предпочтений.")
        actor = uow.users.get(cmd.actor_user_id)
        if actor is None:
            raise PermissionError("Авторизованный пользователь не найден.")
        if actor.id != cmd.user_id and actor.role != "admin":
            raise PermissionError("Вы можете изменять только собственные предпочтения.")

        target = uow.users.get(cmd.user_id)
        if target is None:
            raise KeyError(f"Пользователь с id={cmd.user_id} не найден.")

        target.update_preferences(CriteriaWeights(cmd.weights))
        saved = uow.users.update(target)
        uow.commit()
        return saved


def delete_user(cmd: commands.DeleteUser, uow: AbstractUnitOfWork) -> bool:
    with uow:
        actor = _require_admin(uow, cmd.actor_user_id)
        if actor.id == cmd.user_id:
            raise ValueError("Нельзя удалить текущего авторизованного администратора.")

        target = uow.users.get(cmd.user_id)
        if target is None:
            raise KeyError(f"Пользователь с id={cmd.user_id} не найден.")
        if target.role == "admin":
            admins = [u for u in uow.users.list_all() if u.role == "admin"]
            if len(admins) <= 1:
                raise ValueError("Нельзя удалить последнего администратора системы.")

        uow.users.delete(cmd.user_id)
        uow.add_event(events.UserDeleted(user_id=cmd.user_id))
        uow.commit()
        return True


def calculate_topsis_ranking(
    cmd: commands.CalculateTopsisRanking,
    uow: AbstractUnitOfWork,
) -> tuple[CriteriaWeights, TopsisResult, str]:
    with uow:
        username = "anonymous"
        user_weights: CriteriaWeights | None = None
        if cmd.user_id is not None:
            user = uow.users.get(cmd.user_id)
            if user is None:
                raise KeyError(f"Пользователь с id={cmd.user_id} не найден.")
            username = user.username
            user_weights = user.weights

        if cmd.weights is not None:
            weights = CriteriaWeights(cmd.weights)
        elif user_weights is not None:
            weights = user_weights
        else:
            weights = CriteriaWeights.default()

        laptops = uow.laptops.list_all(
            max_price=cmd.max_price,
            min_ram_gb=cmd.min_ram_gb,
            min_ssd_gb=cmd.min_ssd_gb,
            max_weight_kg=cmd.max_weight_kg,
        )
        topsis_result = rank_laptops_topsis(laptops, weights)
        if topsis_result.items:
            top_item = topsis_result.items[0]
            uow.add_event(
                events.RankingRecalculated(
                    alternatives_count=len(topsis_result.items),
                    pareto_count=topsis_result.pareto_count,
                    top_laptop_name=top_item.laptop.name,
                    top_closeness=top_item.closeness,
                    username=username,
                )
            )
            uow.commit()
        return weights, topsis_result, username


def log_domain_event(event: events.Event, uow: AbstractUnitOfWork) -> None:
    payload = asdict(event)
    occurred_at = getattr(event, "occurred_at", datetime.now(timezone.utc))
    if "occurred_at" in payload:
        payload["occurred_at"] = payload["occurred_at"].isoformat()
    event_type = type(event).__name__
    with uow.spawn() as event_uow:
        event_uow.events.add(
            event_type=event_type,
            payload=payload,
            occurred_at=occurred_at,
        )
        event_uow.commit()
    logger.info("Domain event [%s]: %s", event_type, payload)


COMMAND_HANDLERS = {
    commands.AddLaptop: add_laptop,
    commands.UpdateLaptop: update_laptop,
    commands.DeleteLaptop: delete_laptop,
    commands.CreateUser: create_user,
    commands.UpdateUser: update_user,
    commands.UpdateUserPreferences: update_user_preferences,
    commands.DeleteUser: delete_user,
    commands.CalculateTopsisRanking: calculate_topsis_ranking,
}

EVENT_HANDLERS = {
    events.LaptopAdded: [log_domain_event],
    events.LaptopUpdated: [log_domain_event],
    events.LaptopDeleted: [log_domain_event],
    events.UserCreated: [log_domain_event],
    events.UserUpdated: [log_domain_event],
    events.UserPreferencesUpdated: [log_domain_event],
    events.UserDeleted: [log_domain_event],
    events.RankingRecalculated: [log_domain_event],
}
