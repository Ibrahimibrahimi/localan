from ..extensions import socketio
from ..utils import now


def broadcast_change(message=None):
    socketio.emit("state:changed", {"message": message, "at": now()})


def broadcast_notify(message):
    socketio.emit("notify", {"message": message, "at": now()})
