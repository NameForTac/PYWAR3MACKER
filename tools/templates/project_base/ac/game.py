from .event import event_dispatch
from .event import event_notify
from .event import event_register


class Game:
    def __init__(self):
        self.events = {}

    def event_dispatch(self, name, *args, **kwargs):
        return event_dispatch(self, name, *args, **kwargs)

    def event_notify(self, name, *args, **kwargs):
        return event_notify(self, name, *args, **kwargs)

    def event(self, name):
        return event_register(self, name)


game = Game()
