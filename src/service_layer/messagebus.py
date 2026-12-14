from typing import Any, Union

from src.domain import commands, events
from src.service_layer import handlers
from src.service_layer.unit_of_work import AbstractUnitOfWork

Message = Union[commands.Command, events.Event]


class MessageBus:
    """Шина сообщений: маршрутизирует команды и доменные события."""

    def __init__(self, uow: AbstractUnitOfWork) -> None:
        self.uow = uow

    def handle(self, message: Message) -> Any:
        # Команда и журнал всех порождённых событий фиксируются атомарно.
        with self.uow:
            results = None
            queue: list[Message] = [message]
            while queue:
                current = queue.pop(0)
                if isinstance(current, commands.Command):
                    results = self._handle_command(current)
                    queue.extend(self.uow.collect_new_events())
                elif isinstance(current, events.Event):
                    self._handle_event(current)
                    queue.extend(self.uow.collect_new_events())
                else:
                    raise TypeError(f"Неизвестный тип сообщения: {type(current)}")
            self.uow.commit()
        return results

    def _handle_command(self, command: commands.Command) -> Any:
        handler = handlers.COMMAND_HANDLERS.get(type(command))
        if handler is None:
            raise KeyError(f"Не найден обработчик для команды {type(command).__name__}")
        return handler(command, self.uow)

    def _handle_event(self, event: events.Event) -> None:
        for handler in handlers.EVENT_HANDLERS.get(type(event), []):
            handler(event, self.uow)
