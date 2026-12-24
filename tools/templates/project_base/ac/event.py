from dataclasses import dataclass
from typing import Any, Callable




@dataclass
class Subscription:
    _event_list: list["Subscription"] | None
    callback: Callable | None
    enable_flag: bool = True
    removed: bool = False

    def disable(self):
        """暂停当前订阅的响应。"""
        self.enable_flag = False

    def enable(self):
        """恢复当前订阅的响应。"""
        self.enable_flag = True

    def is_enable(self) -> bool:
        """当前订阅是否处于启用状态。"""
        return self.enable_flag

    def __call__(self, *args, **kwargs):
        if self.removed or self.callback is None:
            return None
        if self.enable_flag:
            return self.callback(*args, **kwargs)
        return None

    def remove(self):
        """从事件列表中移除当前订阅，并断开内部引用。"""
        if self.removed:
            return
        self.removed = True
        event_list = self._event_list
        self._event_list = None
        self.callback = None
        if event_list is None:
            return
        try:
            event_list.remove(self)
        except ValueError:
            pass


def _get_events(obj, create: bool = False) -> dict[str, list[Subscription]] | None:
    events = getattr(obj, "events", None)
    if events is None and create:
        events = {}
        setattr(obj, "events", events)
    return events


def event_dispatch(obj, name: str, *args, **kwargs):
    events = _get_events(obj, create=False)
    if not events:
        return None

    event = events.get(name)
    if not event:
        return None

    for index in range(len(event) - 1, -1, -1):
        result = event[index](*args, **kwargs)
        if result is not None:
            return result
    return None


def event_notify(obj, name: str, *args, **kwargs):
    events = _get_events(obj, create=False)
    if not events:
        return

    event = events.get(name)
    if not event:
        return

    for index in range(len(event) - 1, -1, -1):
        event[index](*args, **kwargs)


def event_on(obj, name: str, callback: Callable) -> Subscription:
    events = _get_events(obj, create=True)
    event = events.setdefault(name, [])
    sub = Subscription(event, callback)
    event.append(sub)
    return sub


def event_register(obj, name: str):
    def binder(callback: Callable):
        return event_on(obj, name, callback)

    return binder
